"""
HPT Installation Orchestrator.

Coordinates the full install/upgrade/remove pipeline:
  1. Dependency resolution
  2. User confirmation & plan display
  3. Parallel download
  4. Ordered installation via hpkg
  5. Transaction recording
  6. Snapshot creation (optional)
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Optional

from hpt import ui, db, hpkg, repo, resolver
from hpt.config import Paths
from hpt.repo import RemotePackage, download_packages_parallel
from hpt.resolver import (
    DependencyResolver, ResolutionError, ResolvedPlan, topological_sort
)


# ── Install pipeline ───────────────────────────────────────────────────────

def cmd_get(
    names:        list[str],
    paths:        Paths,
    simulate:     bool  = False,
    yes:          bool  = False,
    no_recommends:bool  = False,
    no_suggests:  bool  = False,
    max_dl_workers: int = 4,
) -> int:
    """
    Main install command: resolve → plan → confirm → download → install.
    Returns exit code.
    """
    ui.print_banner()

    # ── 1. Load state ──────────────────────────────────────────────────────
    remote_index = repo.build_remote_index(paths)
    if not remote_index:
        ui.warn("Remote package index is empty. Run [bold]hpt sync[/bold] first.")

    installed = hpkg.get_installed_map(paths)
    held      = db.get_held(paths.hpt_db)
    auto_inst = db.get_auto_installed(paths.hpt_db)

    # ── 2. Resolve ─────────────────────────────────────────────────────────
    ui.rule("Resolving Dependencies")
    res_obj = DependencyResolver(remote_index, installed, held)
    try:
        plan = res_obj.resolve(names)
    except ResolutionError as e:
        ui.die(str(e))

    # ── 3. Handle conflicts ────────────────────────────────────────────────
    if plan.conflicts:
        ui.error("Dependency resolution failed due to conflicts:")
        for pkg_name, reason in plan.conflicts.items():
            ui.error(f"  [hpt.pkg]{pkg_name}[/hpt.pkg]: {reason}")
        return 1

    # ── 4. Recommends ──────────────────────────────────────────────────────
    to_install = list(plan.to_install)
    if plan.recommended and not no_recommends:
        rec_display = [
            {"name": p.name, "version": p.version, "old_version": "—",
             "size_str": p.size_str, "repo": p.repo_label}
            for p in plan.recommended
        ]
        if not yes:
            ui.console.print(
                "\n[hpt.info]The following [bold]recommended[/bold] packages will be installed:[/hpt.info]"
            )
            for p in plan.recommended:
                ui.console.print(f"  [hpt.accent]·[/hpt.accent] [hpt.pkg]{p.name}[/hpt.pkg] {p.version}")
            if ui.confirm("Include recommended packages?", default=True):
                to_install += plan.recommended
        else:
            to_install += plan.recommended

    # ── 5. Suggests ────────────────────────────────────────────────────────
    extra_suggested: list[RemotePackage] = []
    if plan.suggested and not no_suggests and not yes:
        ui.console.print(
            "\n[hpt.info]The following [bold]suggested[/bold] packages are optional:[/hpt.info]"
        )
        for p in plan.suggested:
            ui.console.print(
                f"  [hpt.accent]·[/hpt.accent] [hpt.pkg]{p.name}[/hpt.pkg] "
                f"[hpt.ver]{p.version}[/hpt.ver]  [hpt.dim]{p.description}[/hpt.dim]"
            )
        if ui.confirm("Install suggested packages?", default=False):
            extra_suggested = list(plan.suggested)
            to_install += extra_suggested

    # ── 6. Topological sort ────────────────────────────────────────────────
    to_install = topological_sort(to_install, remote_index)

    # ── 7. Build plan display ──────────────────────────────────────────────
    install_display = [
        {
            "name":        p.name,
            "version":     p.version,
            "old_version": "—",
            "size_str":    p.size_str,
            "repo":        p.repo_label,
        }
        for p in to_install
    ]
    suggested_display = [
        {
            "name":        p.name,
            "version":     p.version,
            "old_version": "—",
            "size_str":    p.size_str,
            "repo":        p.repo_label,
        }
        for p in (plan.suggested if (plan.suggested and not extra_suggested) else [])
    ] if (not yes and not no_suggests) else []

    if not install_display and not plan.to_upgrade and not plan.to_remove:
        ui.success("All requested packages are already installed.")
        return 0

    ui.console.print()
    ui.print_package_plan(
        to_install=install_display,
        to_upgrade=plan.to_upgrade,
        to_remove=plan.to_remove,
        suggested=suggested_display or None,
    )

    # ── 8. Simulate mode ───────────────────────────────────────────────────
    if simulate:
        ui.rule("Dry-Run Simulation")
        for pkg in to_install:
            # We need the .hpkg file to simulate — download metadata only
            ui.info(
                f"[hpt.pkg]{pkg.name}[/hpt.pkg] [hpt.ver]{pkg.version}[/hpt.ver] "
                f"→ would be linked from store"
            )
        ui.warn("Simulation complete. No changes were made.")
        return 0

    # ── 9. User confirmation ───────────────────────────────────────────────
    if not yes:
        ui.console.print()
        if not ui.confirm("Do you want to continue?", default=True):
            ui.info("Aborted.")
            return 0

    # ── 10. Download ───────────────────────────────────────────────────────
    ui.rule("Downloading Packages")
    pkgs_to_dl = [p for p in to_install if p.filename]
    local_paths: dict[str, Path] = {}

    if pkgs_to_dl:
        local_paths = download_packages_parallel(
            pkgs_to_dl, paths, max_workers=max_dl_workers
        )
        # Check all downloaded
        failed = [p.name for p in pkgs_to_dl if p.name not in local_paths]
        if failed:
            ui.error("Download failed for: " + ", ".join(failed))
            return 1

    # ── 11. Install in topological order ───────────────────────────────────
    ui.rule("Installing Packages")
    new_names: list[str] = []

    for i, pkg in enumerate(to_install, 1):
        hpkg_path = local_paths.get(pkg.name)
        if hpkg_path is None:
            ui.warn(f"  Skipping [hpt.pkg]{pkg.name}[/hpt.pkg] (no local archive)")
            continue

        ui.step(i, len(to_install),
                f"Installing [hpt.pkg]{pkg.name}[/hpt.pkg] [hpt.ver]{pkg.version}[/hpt.ver]")
        try:
            hpkg.install(hpkg_path, paths)
            new_names.append(pkg.name)
            ui.success(f"  [hpt.pkg]{pkg.name}[/hpt.pkg] installed successfully")
        except hpkg.HpkgError as e:
            ui.error(f"  Failed installing {pkg.name}: {e}")
            return 1

    # ── 12. Handle upgrades ────────────────────────────────────────────────
    for upg in plan.to_upgrade:
        hpkg_path = local_paths.get(upg["name"])
        if hpkg_path is None:
            continue
        ui.info(
            f"Upgrading [hpt.pkg]{upg['name']}[/hpt.pkg] "
            f"[hpt.dim]{upg['old_version']}[/hpt.dim] → [hpt.ver]{upg['version']}[/hpt.ver]"
        )
        try:
            hpkg.upgrade_pkg(hpkg_path, paths)
            ui.success(f"  [hpt.pkg]{upg['name']}[/hpt.pkg] upgraded")
        except hpkg.HpkgError as e:
            ui.error(f"  Failed upgrading {upg['name']}: {e}")

    # ── 13. Mark auto-installed ────────────────────────────────────────────
    auto_names = [
        p.name for p in to_install
        if p.name not in names  # not explicitly requested
    ]
    if auto_names:
        db.mark_auto_installed(paths.hpt_db, auto_names)
    # Explicitly requested are not auto
    db.mark_manual_installed(paths.hpt_db, names)

    # ── 14. Record transaction ─────────────────────────────────────────────
    db.record_transaction(
        paths.hpt_db,
        kind="install",
        summary=f"Installed {len(new_names)} package(s): " + ", ".join(names),
        detail={"installed": new_names, "upgraded": [u["name"] for u in plan.to_upgrade]},
    )

    ui.console.print()
    ui.success(
        f"Done. [hpt.ver]{len(new_names)}[/hpt.ver] package(s) installed, "
        f"[hpt.upgrade]{len(plan.to_upgrade)}[/hpt.upgrade] upgraded."
    )
    return 0


# ── Remove pipeline ────────────────────────────────────────────────────────

def cmd_remove(
    names: list[str],
    paths: Paths,
    yes:   bool = False,
    purge: bool = False,
) -> int:
    ui.print_banner()

    installed = hpkg.get_installed_map(paths)

    to_remove = []
    not_found = []
    for name in names:
        if name not in installed:
            not_found.append(name)
        else:
            to_remove.append({
                "name":        name,
                "version":     installed[name].get("version", ""),
                "old_version": installed[name].get("version", ""),
                "size_str":    "?",
                "repo":        "local",
            })

    if not_found:
        ui.warn("Not installed: " + ", ".join(not_found))

    if not to_remove:
        ui.info("Nothing to remove.")
        return 0

    # Check reverse dependencies
    ui.rule("Checking Reverse Dependencies")
    blocked: dict[str, list[str]] = {}
    for name in names:
        rdeps = hpkg.rdepends(name, paths)
        active_rdeps = [r for r in rdeps if r in installed and r not in names]
        if active_rdeps:
            blocked[name] = active_rdeps

    if blocked:
        ui.error("Cannot remove — other packages depend on these:")
        for pkg_name, dependents in blocked.items():
            ui.error(
                f"  [hpt.pkg]{pkg_name}[/hpt.pkg] ← required by: "
                + ", ".join(f"[hpt.pkg]{d}[/hpt.pkg]" for d in dependents)
            )
        return 1

    ui.print_package_plan(to_install=[], to_upgrade=[], to_remove=to_remove)

    if not yes:
        if not ui.confirm("Remove these packages?", default=False):
            ui.info("Aborted.")
            return 0

    ui.rule("Removing Packages")
    removed: list[str] = []
    for info in to_remove:
        name = info["name"]
        ui.info(f"Removing [hpt.pkg]{name}[/hpt.pkg] [hpt.ver]{info['version']}[/hpt.ver]")
        try:
            hpkg.remove(name, paths)
            removed.append(name)
            ui.success(f"  [hpt.pkg]{name}[/hpt.pkg] removed")
        except hpkg.HpkgError as e:
            ui.error(f"  Failed removing {name}: {e}")

    db.record_transaction(
        paths.hpt_db, kind="remove",
        summary=f"Removed {len(removed)} package(s): " + ", ".join(removed),
        detail={"removed": removed},
    )
    ui.success(f"Done. {len(removed)} package(s) removed.")
    return 0


# ── Upgrade pipeline ───────────────────────────────────────────────────────

def cmd_upgrade(
    paths:  Paths,
    yes:    bool = False,
    max_dl: int  = 4,
) -> int:
    """Upgrade all installed packages that have a newer version in the index."""
    ui.print_banner()

    remote_index = repo.build_remote_index(paths)
    installed    = hpkg.get_installed_map(paths)
    held         = db.get_held(paths.hpt_db)

    upgradeable: list[dict] = []
    pkgs_to_dl:  list[RemotePackage] = []

    for name, inst_meta in installed.items():
        if name in held:
            continue
        remote = remote_index.get(name)
        if not remote:
            continue
        inst_ver   = inst_meta.get("version", "")
        remote_ver = remote.version
        if _version_gt(remote_ver, inst_ver):
            upgradeable.append({
                "name":        name,
                "old_version": inst_ver,
                "version":     remote_ver,
                "size_str":    remote.size_str,
                "repo":        remote.repo_label,
            })
            pkgs_to_dl.append(remote)

    if not upgradeable:
        ui.success("All packages are up to date.")
        return 0

    ui.print_package_plan(to_install=[], to_upgrade=upgradeable, to_remove=[])

    if not yes:
        if not ui.confirm("Upgrade these packages?", default=True):
            ui.info("Aborted.")
            return 0

    ui.rule("Downloading Upgrades")
    local_paths = download_packages_parallel(pkgs_to_dl, paths, max_workers=max_dl)

    ui.rule("Applying Upgrades")
    upgraded = []
    for upg in upgradeable:
        name = upg["name"]
        hpkg_path = local_paths.get(name)
        if not hpkg_path:
            ui.warn(f"  Skipping {name} (download failed)")
            continue
        ui.info(
            f"Upgrading [hpt.pkg]{name}[/hpt.pkg] "
            f"[hpt.dim]{upg['old_version']}[/hpt.dim] → [hpt.ver]{upg['version']}[/hpt.ver]"
        )
        try:
            hpkg.upgrade_pkg(hpkg_path, paths)
            upgraded.append(name)
            ui.success(f"  ✔ {name} upgraded")
        except hpkg.HpkgError as e:
            ui.error(f"  ✘ {name}: {e}")

    db.record_transaction(
        paths.hpt_db, kind="upgrade",
        summary=f"Upgraded {len(upgraded)} package(s)",
        detail={"upgraded": upgraded},
    )
    ui.success(f"Done. {len(upgraded)} package(s) upgraded.")
    return 0


def _version_gt(a: str, b: str) -> bool:
    """Return True if version a > b."""
    try:
        from packaging.version import Version
        return Version(a) > Version(b)
    except Exception:
        return a != b and a > b
