"""
HPT autoremove — Garbage collection orchestration.

Identifies and removes packages that were installed as dependencies
but are no longer required by any manually-installed package,
then runs hpkg gc to clean up the store.
"""
from __future__ import annotations

from hpt import ui, db, hpkg, repo
from hpt.config import Paths
from hpt.resolver import find_orphaned


def cmd_autoremove(paths: Paths, yes: bool = False) -> int:
    """Remove orphaned auto-installed packages and run store GC."""
    ui.print_banner()
    ui.rule("Finding Orphaned Packages")

    installed    = hpkg.get_installed_map(paths)
    auto_inst    = db.get_auto_installed(paths.hpt_db)
    remote_index = repo.build_remote_index(paths)

    orphans = find_orphaned(installed, auto_inst, remote_index)

    if not orphans:
        ui.success("No orphaned packages found. System is clean.")
        # Still offer to run GC
        ui.info("Running store garbage collection…")
        try:
            hpkg.gc(paths)
            ui.success("Store garbage collection complete.")
        except hpkg.HpkgError as e:
            ui.warn(f"GC warning: {e}")
        return 0

    to_remove = [
        {
            "name":        name,
            "version":     installed[name].get("version", ""),
            "old_version": installed[name].get("version", ""),
            "size_str":    "?",
            "repo":        "local",
        }
        for name in orphans
    ]

    ui.print_package_plan(to_install=[], to_upgrade=[], to_remove=to_remove)
    ui.console.print(
        f"\n[hpt.dim]These packages were installed as dependencies and are "
        f"no longer needed.[/hpt.dim]"
    )

    if not yes:
        ui.console.print()
        if not ui.confirm("Remove these packages?", default=True):
            ui.info("Aborted.")
            return 0

    ui.rule("Removing Orphaned Packages")
    removed = []
    for name in orphans:
        ui.info(f"Removing [hpt.pkg]{name}[/hpt.pkg]")
        try:
            hpkg.remove(name, paths)
            removed.append(name)
            ui.success(f"  ✔ {name} removed")
        except hpkg.HpkgError as e:
            ui.error(f"  ✘ {name}: {e}")

    # Run GC to clean store
    ui.rule("Store Garbage Collection")
    ui.info("Running hpkg gc to clean up orphaned store entries…")
    try:
        hpkg.gc(paths)
        ui.success("Store GC complete.")
    except hpkg.HpkgError as e:
        ui.warn(f"GC warning: {e}")

    db.record_transaction(
        paths.hpt_db, kind="autoremove",
        summary=f"Autoremoved {len(removed)} orphaned package(s)",
        detail={"removed": removed},
    )

    ui.success(
        f"Done. [hpt.ver]{len(removed)}[/hpt.ver] orphaned package(s) removed "
        f"and store cleaned."
    )
    return 0


def cmd_clean(paths: Paths, yes: bool = False) -> int:
    """Clean the package download cache."""
    ui.print_banner()

    cache_dir = paths.hpt_cache
    if not cache_dir.exists():
        ui.success("Cache is already empty.")
        return 0

    files = list(cache_dir.glob("*.hpkg"))
    if not files:
        ui.success("Cache is already empty.")
        return 0

    total_bytes = sum(f.stat().st_size for f in files)
    total_mb = total_bytes / (1024 * 1024)

    ui.info(
        f"Cache directory: [hpt.path]{cache_dir}[/hpt.path]\n"
        f"  [hpt.ver]{len(files)}[/hpt.ver] file(s), "
        f"[hpt.info]{total_mb:.1f} MB[/hpt.info] total"
    )

    if not yes:
        if not ui.confirm("Clear the download cache?", default=False):
            ui.info("Aborted.")
            return 0

    for f in files:
        f.unlink(missing_ok=True)

    ui.success(f"Cleared {len(files)} cached archive(s) ({total_mb:.1f} MB freed).")
    return 0
