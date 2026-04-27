"""
HPT Snapshot System — Atomic system snapshots and rollback.

Snapshots record the exact {name → version} state of every installed package.
Restoring a snapshot re-runs `hpkg switch name version` for each entry.
"""
from __future__ import annotations

from pathlib import Path

from hpt import ui, db, hpkg
from hpt.config import Paths


def cmd_snapshot_save(name: str, paths: Paths, note: str = "") -> int:
    """Save a snapshot of the current system state."""
    ui.print_banner()
    ui.rule("Saving Snapshot")

    installed = hpkg.get_installed_map(paths)
    if not installed:
        ui.warn("No packages installed — snapshot will be empty.")

    pkgs = [
        {"name": n, "version": m.get("version", "")}
        for n, m in installed.items()
    ]

    db.save_snapshot(paths.hpt_db, name=name, pkgs=pkgs, note=note)

    ui.success(
        f"Snapshot [bold]{name}[/bold] saved with "
        f"[hpt.ver]{len(pkgs)}[/hpt.ver] package(s)."
    )
    db.record_transaction(
        paths.hpt_db, kind="snapshot",
        summary=f"Saved snapshot '{name}' ({len(pkgs)} packages)",
        detail={"snapshot": name, "packages": pkgs},
    )
    return 0


def cmd_snapshot_restore(name: str, paths: Paths, yes: bool = False) -> int:
    """Restore system to a saved snapshot."""
    ui.print_banner()
    ui.rule(f"Restoring Snapshot: {name}")

    pkgs = db.load_snapshot(paths.hpt_db, name)
    if pkgs is None:
        ui.die(f"Snapshot '{name}' not found. Use [bold]hpt snapshot list[/bold] to see available snapshots.")

    installed = hpkg.get_installed_map(paths)

    # Build diff
    to_switch:   list[dict] = []
    to_install:  list[dict] = []
    to_remove:   list[str]  = []

    snap_map = {p["name"]: p["version"] for p in pkgs}
    inst_map = {n: m.get("version","") for n, m in installed.items()}

    for pkg_name, target_ver in snap_map.items():
        if pkg_name not in inst_map:
            to_install.append({"name": pkg_name, "version": target_ver})
        elif inst_map[pkg_name] != target_ver:
            to_switch.append({
                "name":    pkg_name,
                "from_ver": inst_map[pkg_name],
                "to_ver":   target_ver,
            })

    for pkg_name in inst_map:
        if pkg_name not in snap_map:
            to_remove.append(pkg_name)

    # Display plan
    if not to_switch and not to_install and not to_remove:
        ui.success("System already matches snapshot. Nothing to do.")
        return 0

    ui.console.print()
    if to_switch:
        from rich.table import Table
        from rich import box
        t = Table(box=box.ROUNDED, border_style="hpt.brand",
                  header_style="hpt.header", padding=(0, 1))
        t.add_column("Package",  style="hpt.pkg")
        t.add_column("Current",  style="hpt.remove")
        t.add_column("→ Target", style="hpt.success")
        for s in to_switch:
            t.add_row(s["name"], s["from_ver"], s["to_ver"])
        from rich.panel import Panel
        ui.console.print(
            Panel(t, title="[hpt.upgrade]● Version Switches[/hpt.upgrade]",
                  border_style="hpt.upgrade")
        )
    if to_install:
        ui.console.print(
            "[hpt.new]● Packages to reinstall:[/hpt.new] " +
            ", ".join(f"[hpt.pkg]{p['name']}[/hpt.pkg] {p['version']}" for p in to_install)
        )
    if to_remove:
        ui.console.print(
            "[hpt.remove]● Packages to remove:[/hpt.remove] " +
            ", ".join(f"[hpt.pkg]{n}[/hpt.pkg]" for n in to_remove)
        )

    if not yes:
        ui.console.print()
        if not ui.confirm(f"Restore snapshot [bold]{name}[/bold]?", default=False):
            ui.info("Aborted.")
            return 0

    ui.rule("Applying Rollback")

    # Switch versions for packages already in store
    errors = 0
    for s in to_switch:
        ui.info(
            f"Switching [hpt.pkg]{s['name']}[/hpt.pkg] "
            f"[hpt.dim]{s['from_ver']}[/hpt.dim] → [hpt.ver]{s['to_ver']}[/hpt.ver]"
        )
        try:
            hpkg.switch(s["name"], s["to_ver"], paths)
            ui.success(f"  ✔ {s['name']} switched")
        except hpkg.HpkgError as e:
            ui.error(f"  ✘ {s['name']}: {e}")
            errors += 1

    # Remove extra packages
    for pkg_name in to_remove:
        ui.info(f"Removing [hpt.pkg]{pkg_name}[/hpt.pkg]")
        try:
            hpkg.remove(pkg_name, paths)
            ui.success(f"  ✔ {pkg_name} removed")
        except hpkg.HpkgError as e:
            ui.error(f"  ✘ {pkg_name}: {e}")
            errors += 1

    db.record_transaction(
        paths.hpt_db, kind="rollback",
        summary=f"Restored snapshot '{name}'",
        detail={"snapshot": name, "switches": len(to_switch), "removed": to_remove},
    )

    if errors:
        ui.warn(f"Rollback completed with {errors} error(s).")
        return 1
    ui.success(f"System restored to snapshot [bold]{name}[/bold].")
    return 0


def cmd_snapshot_list(paths: Paths) -> int:
    """List all saved snapshots."""
    ui.print_banner()
    snapshots = db.list_snapshots(paths.hpt_db)
    ui.print_snapshots(snapshots)
    return 0


def cmd_snapshot_delete(name: str, paths: Paths, yes: bool = False) -> int:
    """Delete a saved snapshot."""
    if not yes:
        if not ui.confirm(f"Delete snapshot [bold]{name}[/bold]?", default=False):
            ui.info("Aborted.")
            return 0
    if db.delete_snapshot(paths.hpt_db, name):
        ui.success(f"Snapshot [bold]{name}[/bold] deleted.")
    else:
        ui.error(f"Snapshot '{name}' not found.")
        return 1
    return 0
