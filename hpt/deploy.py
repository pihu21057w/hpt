"""
HPT Deploy — manifest-based system enforcement.

`hpt deploy system.txt` reads a manifest file with lines:
    pkgname
    pkgname=version
    pkgname>=version
    # comment

It ensures the system matches exactly: installs missing, removes extras, switches versions.
"""
from __future__ import annotations

import re
from pathlib import Path

from hpt import ui, db, hpkg, repo
from hpt.config import Paths
from hpt.installer import cmd_get, cmd_remove
from hpt.resolver import PkgRef


def _parse_manifest(text: str) -> list[PkgRef]:
    refs: list[PkgRef] = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        # Support pkgname=version and pkgname>=version etc.
        m = re.match(r"^([a-zA-Z0-9_+\-.]+)([><=!]+.*)?$", line)
        if not m:
            continue
        name = m.group(1)
        constraint = m.group(2) or ""
        if constraint:
            op_m = re.match(r"([><=!]+)(.*)", constraint)
            if op_m:
                refs.append(PkgRef(name=name, op=op_m.group(1), ver=op_m.group(2).strip()))
            else:
                refs.append(PkgRef(name=name))
        else:
            refs.append(PkgRef(name=name))
    return refs


def cmd_deploy(
    manifest_path: str,
    paths:         Paths,
    yes:           bool = False,
    remove_extra:  bool = True,
) -> int:
    """Deploy: make system match a manifest file."""
    ui.print_banner()
    ui.rule(f"Deploying Manifest: {manifest_path}")

    try:
        text = Path(manifest_path).read_text()
    except FileNotFoundError:
        ui.die(f"Manifest file not found: {manifest_path}")

    refs = _parse_manifest(text)
    if not refs:
        ui.warn("Manifest is empty.")
        return 0

    ui.info(f"Manifest specifies [hpt.ver]{len(refs)}[/hpt.ver] package(s).")

    installed   = hpkg.get_installed_map(paths)
    remote_idx  = repo.build_remote_index(paths)

    # Packages to install/switch
    to_get: list[str] = []
    to_switch_to: list[tuple[str, str]] = []  # (name, version)

    manifest_names = {r.name for r in refs}

    for ref in refs:
        if ref.name not in installed:
            to_get.append(ref.name if not (ref.op and ref.ver) else
                          f"{ref.name} ({ref.op} {ref.ver})")
        else:
            inst_ver = installed[ref.name].get("version", "")
            if ref.op and ref.ver and not ref.satisfied_by(inst_ver):
                # Need a specific version → try switch
                target_ver = ref.ver
                to_switch_to.append((ref.name, target_ver))

    # Extra packages to remove (not in manifest)
    to_remove_names: list[str] = []
    if remove_extra:
        to_remove_names = [n for n in installed if n not in manifest_names]

    # Display plan
    if not to_get and not to_switch_to and not to_remove_names:
        ui.success("System already matches manifest.")
        return 0

    if to_get:
        ui.console.print(
            f"\n[hpt.new]● To install:[/hpt.new] " +
            ", ".join(f"[hpt.pkg]{n}[/hpt.pkg]" for n in to_get)
        )
    if to_switch_to:
        ui.console.print("[hpt.upgrade]● To switch versions:[/hpt.upgrade]")
        for name, ver in to_switch_to:
            cur = installed[name].get("version", "?")
            ui.console.print(
                f"  [hpt.pkg]{name}[/hpt.pkg] "
                f"[hpt.dim]{cur}[/hpt.dim] → [hpt.ver]{ver}[/hpt.ver]"
            )
    if to_remove_names:
        ui.console.print(
            f"\n[hpt.remove]● Extra packages to remove:[/hpt.remove] " +
            ", ".join(f"[hpt.pkg]{n}[/hpt.pkg]" for n in to_remove_names)
        )

    if not yes:
        ui.console.print()
        if not ui.confirm("Apply deploy plan?", default=True):
            ui.info("Aborted.")
            return 0

    errors = 0

    # Install missing
    if to_get:
        ui.rule("Installing missing packages")
        rc = cmd_get(to_get, paths, yes=True)
        if rc != 0:
            errors += 1

    # Switch versions
    for name, ver in to_switch_to:
        ui.info(f"Switching [hpt.pkg]{name}[/hpt.pkg] → [hpt.ver]{ver}[/hpt.ver]")
        try:
            hpkg.switch(name, ver, paths)
            ui.success(f"  ✔ {name} switched to {ver}")
        except hpkg.HpkgError as e:
            ui.error(f"  ✘ {name}: {e}")
            errors += 1

    # Remove extras
    if to_remove_names:
        ui.rule("Removing extra packages")
        rc = cmd_remove(to_remove_names, paths, yes=True)
        if rc != 0:
            errors += 1

    db.record_transaction(
        paths.hpt_db, kind="deploy",
        summary=f"Deployed manifest {manifest_path}",
        detail={"installed": to_get, "removed": to_remove_names},
    )

    if errors:
        ui.warn("Deploy completed with errors.")
        return 1
    ui.success("Deploy complete. System matches manifest.")
    return 0
