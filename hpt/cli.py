"""
HPT CLI — main entry point using Click.
"""
from __future__ import annotations

import sys
import click
from pathlib import Path

from hpt.config import Paths, load_sources, resolve_root
from hpt import ui


# ── Global context ─────────────────────────────────────────────────────────

class HptContext:
    def __init__(self, root: str | None = None, profile: str = "default"):
        r = resolve_root(root)
        self.paths = Paths(root=r, profile=profile)


pass_ctx = click.make_pass_decorator(HptContext, ensure=True)


# ── Root command ───────────────────────────────────────────────────────────

@click.group(
    context_settings={"help_option_names": ["-h", "--help"], "max_content_width": 100},
    invoke_without_command=True,
)
@click.version_option("1.0.0", "-v", "--version", prog_name="hpt")
@click.option("--root",    default=None,      help="Alternate filesystem root (default: /)")
@click.option("--profile", default="default", help="hpkg profile name (default: default)")
@click.pass_context
def cli(ctx: click.Context, root: str | None, profile: str) -> None:
    """
    \b
    ██╗  ██╗██████╗ ████████╗
    ██║  ██║██╔══██╗╚══██╔══╝
    ███████║██████╔╝   ██║
    ██╔══██║██╔═══╝    ██║
    ██║  ██║██║        ██║
    ╚═╝  ╚═╝╚═╝        ╚═╝   HyperOS Packaging Tool

    A modern, beautiful frontend for the hpkg package manager.
    """
    ctx.ensure_object(HptContext)
    ctx.obj = HptContext(root=root, profile=profile)

    if ctx.invoked_subcommand is None:
        ui.print_banner()
        click.echo(ctx.get_help())


# ── hpt sync ──────────────────────────────────────────────────────────────

@cli.command("sync")
@click.option("-j", "--jobs", default=4, show_default=True, help="Parallel download threads")
@pass_ctx
def cmd_sync(ctx: HptContext, jobs: int) -> None:
    """Download repository indexes from all configured sources."""
    from hpt import repo

    ui.print_banner()
    ctx.paths.ensure_dirs()

    sources = load_sources(ctx.paths)
    if not sources:
        ui.die(
            "No sources configured.\n"
            f"  Add entries to [hpt.path]{ctx.paths.sources_file}[/hpt.path] "
            f"or [hpt.path]{ctx.paths.sources_dir}/*.list[/hpt.path]"
        )

    ui.rule("Syncing Package Lists")
    ui.info(f"Sources: [hpt.ver]{len(sources)}[/hpt.ver]")

    total = repo.sync_all(sources, ctx.paths, parallel=jobs)

    ui.console.print()
    ui.success(f"Sync complete. [hpt.ver]{total}[/hpt.ver] package(s) indexed.")


# ── hpt get ───────────────────────────────────────────────────────────────

@cli.command("get")
@click.argument("packages", nargs=-1, required=True)
@click.option("-y", "--yes",            is_flag=True, help="Assume yes to all prompts")
@click.option("--simulate",             is_flag=True, help="Dry-run: show what would happen")
@click.option("--no-recommends",        is_flag=True, help="Skip recommended packages")
@click.option("--no-suggests",          is_flag=True, help="Skip suggested packages")
@click.option("-j", "--jobs", default=4, show_default=True, help="Parallel download threads")
@pass_ctx
def cmd_get(
    ctx: HptContext,
    packages: tuple[str, ...],
    yes: bool,
    simulate: bool,
    no_recommends: bool,
    no_suggests: bool,
    jobs: int,
) -> None:
    """Install one or more packages (resolves dependencies automatically)."""
    from hpt.installer import cmd_get as _get
    ctx.paths.ensure_dirs()
    rc = _get(
        list(packages), ctx.paths,
        simulate=simulate, yes=yes,
        no_recommends=no_recommends,
        no_suggests=no_suggests,
        max_dl_workers=jobs,
    )
    sys.exit(rc)


# ── hpt install (alias for get) ──────────────────────────────────────────

@cli.command("install", hidden=True)
@click.argument("packages", nargs=-1, required=True)
@click.option("-y", "--yes",     is_flag=True)
@click.option("--simulate",      is_flag=True)
@click.option("--no-recommends", is_flag=True)
@click.option("--no-suggests",   is_flag=True)
@click.option("-j", "--jobs",    default=4)
@pass_ctx
def cmd_install(ctx, packages, yes, simulate, no_recommends, no_suggests, jobs):
    """Alias for 'hpt get'."""
    from hpt.installer import cmd_get as _get
    ctx.paths.ensure_dirs()
    sys.exit(_get(list(packages), ctx.paths,
                  simulate=simulate, yes=yes,
                  no_recommends=no_recommends, no_suggests=no_suggests,
                  max_dl_workers=jobs))


# ── hpt remove ───────────────────────────────────────────────────────────

@cli.command("remove")
@click.argument("packages", nargs=-1, required=True)
@click.option("-y", "--yes",   is_flag=True, help="Assume yes")
@click.option("--purge",       is_flag=True, help="Also remove config files")
@pass_ctx
def cmd_remove(ctx: HptContext, packages: tuple[str, ...], yes: bool, purge: bool) -> None:
    """Remove installed packages."""
    from hpt.installer import cmd_remove as _remove
    ctx.paths.ensure_dirs()
    sys.exit(_remove(list(packages), ctx.paths, yes=yes, purge=purge))


# ── hpt update ───────────────────────────────────────────────────────────

@cli.command("update")
@click.option("-j", "--jobs", default=4, show_default=True)
@pass_ctx
def cmd_update(ctx: HptContext, jobs: int) -> None:
    """Alias for 'hpt sync' — refresh repository indexes."""
    from hpt import repo
    ui.print_banner()
    ctx.paths.ensure_dirs()
    sources = load_sources(ctx.paths)
    if not sources:
        ui.die("No sources configured.")
    ui.rule("Updating Package Lists")
    total = repo.sync_all(sources, ctx.paths, parallel=jobs)
    ui.success(f"Update complete. {total} package(s) indexed.")


# ── hpt upgrade ──────────────────────────────────────────────────────────

@cli.command("upgrade")
@click.option("-y", "--yes",   is_flag=True, help="Assume yes")
@click.option("-j", "--jobs",  default=4, show_default=True)
@pass_ctx
def cmd_upgrade(ctx: HptContext, yes: bool, jobs: int) -> None:
    """Upgrade all installed packages to their latest available versions."""
    from hpt.installer import cmd_upgrade as _upgrade
    ctx.paths.ensure_dirs()
    sys.exit(_upgrade(ctx.paths, yes=yes, max_dl=jobs))


# ── hpt search ───────────────────────────────────────────────────────────

@cli.command("search")
@click.argument("term")
@click.option("--installed-only", is_flag=True, help="Search only installed packages")
@click.option("--sort",           type=click.Choice(["name", "size", "version"]), default="name", help="Sort results")
@click.option("--reverse",         is_flag=True, help="Reverse sort order")
@click.option("--section",        help="Filter by section")
@click.option("--arch",           help="Filter by architecture")
@click.option("--priority",       help="Filter by priority")
@click.option("--maintainer",     help="Filter by maintainer")
@pass_ctx
def cmd_search(ctx: HptContext, term: str, installed_only: bool, sort: str, reverse: bool, section: str, arch: str, priority: str, maintainer: str) -> None:
    """Search for packages by name or description."""
    from hpt import repo, hpkg
    ctx.paths.ensure_dirs()

    results: list[dict] = []
    installed_map = hpkg.get_installed_map(ctx.paths)

    if not installed_only:
        remote_index = repo.build_remote_index(ctx.paths)
        tl = term.lower()
        for name, pkg in remote_index.items():
            if section and pkg.section.lower() != section.lower():
                continue
            if arch and pkg.architecture.lower() != arch.lower():
                continue
            if priority and pkg.priority.lower() != priority.lower():
                continue
            if maintainer and maintainer.lower() not in pkg.maintainer.lower():
                continue

            if tl in name.lower() or tl in (pkg.description or "").lower():
                results.append({
                    "name":        pkg.name,
                    "version":     pkg.version,
                    "installed":   pkg.name in installed_map,
                    "size_str":    pkg.size_str,
                    "size":        pkg.size,
                    "description": pkg.description,
                })
    else:
        tl = term.lower()
        for name, meta in installed_map.items():
            if section and meta.get("section", "").lower() != section.lower():
                continue
            if arch and meta.get("architecture", "").lower() != arch.lower():
                continue
            if priority and meta.get("priority", "").lower() != priority.lower():
                continue
            if maintainer and maintainer.lower() not in meta.get("maintainer", "").lower():
                continue

            if tl in name.lower() or tl in meta.get("description", "").lower():
                results.append({
                    "name":        name,
                    "version":     meta.get("version", ""),
                    "installed":   True,
                    "size_str":    "",
                    "size":        0,
                    "description": meta.get("description", ""),
                })

    # Apply sorting
    if sort == "size":
        results.sort(key=lambda x: x["size"], reverse=not reverse)
    elif sort == "version":
        results.sort(key=lambda x: x["version"], reverse=not reverse)
    else:
        results.sort(key=lambda x: x["name"], reverse=reverse)

    ui.print_search_results(results)


# ── hpt info ─────────────────────────────────────────────────────────────

@cli.command("info")
@click.argument("package")
@pass_ctx
def cmd_info(ctx: HptContext, package: str) -> None:
    """Show detailed information about a package."""
    from hpt import repo, hpkg
    ctx.paths.ensure_dirs()

    installed_map = hpkg.get_installed_map(ctx.paths)
    remote_index  = repo.build_remote_index(ctx.paths)

    meta: dict = {}
    if package in installed_map:
        inst = hpkg.info(package, ctx.paths)
        if inst:
            meta = dict(inst)
        meta["installed"] = True
    elif package in remote_index:
        pkg = remote_index[package]
        meta = dict(pkg.meta)
        meta.update({"name": pkg.name, "version": pkg.version,
                     "description": pkg.description, "installed": False})
    else:
        ui.die(f"Package '{package}' not found in installed packages or remote index.")

    ui.print_package_info(meta)


# ── hpt list ─────────────────────────────────────────────────────────────

@cli.command("list")
@click.option("--installed", "mode", flag_value="installed", default=True, help="Show installed packages (default)")
@click.option("--available", "mode", flag_value="available", help="Show available packages from repos")
@click.option("--auto",      is_flag=True, help="Show only auto-installed packages")
@click.option("--manual",    is_flag=True, help="Show only manually installed packages")
@click.option("--held",      is_flag=True, help="Show only held packages")
@click.option("--sort",      type=click.Choice(["name", "size", "version"]), default="name", help="Sort results")
@click.option("--reverse",   is_flag=True, help="Reverse sort order")
@pass_ctx
def cmd_list(ctx: HptContext, mode: str, auto: bool, manual: bool, held: bool, sort: str, reverse: bool) -> None:
    """List packages (installed or available)."""
    from hpt import hpkg, db, repo
    from rich.table import Table
    from rich import box
    from rich.panel import Panel

    ctx.paths.ensure_dirs()
    installed   = hpkg.get_installed_map(ctx.paths)
    auto_set    = db.get_auto_installed(ctx.paths.hpt_db)
    held_set    = db.get_held(ctx.paths.hpt_db)

    results: list[dict] = []

    if mode == "installed":
        pkgs = list(installed.items())
        if auto:
            pkgs = [(n, m) for n, m in pkgs if n in auto_set]
        elif manual:
            pkgs = [(n, m) for n, m in pkgs if n not in auto_set]
        if held:
            pkgs = [(n, m) for n, m in pkgs if n in held_set]

        for name, meta in pkgs:
            results.append({
                "name":     name,
                "version":  meta.get("version", ""),
                "arch":     meta.get("architecture", ""),
                "size":     0, # installed size not easily available in meta
                "auto":     name in auto_set,
                "held":     name in held_set,
                "status":   "[hpt.new]installed[/hpt.new]",
            })
    else:
        remote_index = repo.build_remote_index(ctx.paths)
        for name, pkg in remote_index.items():
            results.append({
                "name":     pkg.name,
                "version":  pkg.version,
                "arch":     pkg.architecture,
                "size":     pkg.size,
                "auto":     False,
                "held":     False,
                "status":   "[hpt.dim]available[/hpt.dim]",
            })

    if not results:
        ui.info("No packages match the filter.")
        return

    # Apply sorting
    if sort == "size":
        results.sort(key=lambda x: x["size"], reverse=not reverse)
    elif sort == "version":
        results.sort(key=lambda x: x["version"], reverse=not reverse)
    else:
        results.sort(key=lambda x: x["name"], reverse=reverse)

    title = "Installed Packages" if mode == "installed" else "Available Packages"
    t = Table(box=box.SIMPLE_HEAVY, border_style="hpt.brand",
              header_style="bold hpt.accent", padding=(0, 1), expand=True)
    t.add_column("Package",     style="hpt.pkg",  min_width=22)
    t.add_column("Version",     style="hpt.ver",  min_width=14)
    t.add_column("Arch",        style="hpt.dim",  width=10)
    if mode == "installed":
        t.add_column("Auto",        width=6, justify="center")
        t.add_column("Held",        width=6, justify="center")
    else:
        t.add_column("Size",        style="hpt.info", width=10, justify="right")
    t.add_column("Status",      width=12, justify="right")

    for r in results:
        row = [r["name"], r["version"], r["arch"]]
        if mode == "installed":
            row.append("[hpt.dim]✔[/hpt.dim]" if r["auto"] else "")
            row.append("[hpt.warning]⊘[/hpt.warning]" if r["held"] else "")
        else:
            # format size
            kb = r["size"] / 1024
            sz_str = f"{kb:.0f}K" if kb < 1024 else f"{kb/1024:.1f}M"
            row.append(sz_str if r["size"] > 0 else "?")
        row.append(r["status"])
        t.add_row(*row)

    ui.console.print(
        Panel(t, title=f"[hpt.brand]{title} ({len(results)})[/hpt.brand]",
              border_style="hpt.brand")
    )


# ── hpt autoremove ───────────────────────────────────────────────────────

@cli.command("autoremove")
@click.option("-y", "--yes", is_flag=True)
@pass_ctx
def cmd_autoremove(ctx: HptContext, yes: bool) -> None:
    """Remove orphaned auto-installed packages and run store GC."""
    from hpt.autoremove import cmd_autoremove as _ar
    ctx.paths.ensure_dirs()
    sys.exit(_ar(ctx.paths, yes=yes))


# ── hpt clean ────────────────────────────────────────────────────────────

@cli.command("clean")
@click.option("-y", "--yes", is_flag=True)
@pass_ctx
def cmd_clean(ctx: HptContext, yes: bool) -> None:
    """Clean the downloaded package cache."""
    from hpt.autoremove import cmd_clean as _clean
    ctx.paths.ensure_dirs()
    sys.exit(_clean(ctx.paths, yes=yes))


# ── hpt snapshot ─────────────────────────────────────────────────────────

@cli.group("snapshot")
def snapshot_group() -> None:
    """Manage system snapshots (Time Machine for your packages)."""


@snapshot_group.command("save")
@click.argument("name")
@click.option("--note", default="", help="Optional note for this snapshot")
@pass_ctx
def snapshot_save(ctx: HptContext, name: str, note: str) -> None:
    """Save a snapshot of the current package state."""
    from hpt.snapshot import cmd_snapshot_save
    ctx.paths.ensure_dirs()
    sys.exit(cmd_snapshot_save(name, ctx.paths, note=note))


@snapshot_group.command("restore")
@click.argument("name")
@click.option("-y", "--yes", is_flag=True)
@pass_ctx
def snapshot_restore(ctx: HptContext, name: str, yes: bool) -> None:
    """Restore system to a previously saved snapshot."""
    from hpt.snapshot import cmd_snapshot_restore
    ctx.paths.ensure_dirs()
    sys.exit(cmd_snapshot_restore(name, ctx.paths, yes=yes))


@snapshot_group.command("list")
@pass_ctx
def snapshot_list(ctx: HptContext) -> None:
    """List all saved snapshots."""
    from hpt.snapshot import cmd_snapshot_list
    ctx.paths.ensure_dirs()
    sys.exit(cmd_snapshot_list(ctx.paths))


@snapshot_group.command("delete")
@click.argument("name")
@click.option("-y", "--yes", is_flag=True)
@pass_ctx
def snapshot_delete(ctx: HptContext, name: str, yes: bool) -> None:
    """Delete a saved snapshot."""
    from hpt.snapshot import cmd_snapshot_delete
    ctx.paths.ensure_dirs()
    sys.exit(cmd_snapshot_delete(name, ctx.paths, yes=yes))


# ── hpt rollback (interactive alias) ─────────────────────────────────────

@cli.command("rollback")
@click.option("-y", "--yes", is_flag=True)
@pass_ctx
def cmd_rollback(ctx: HptContext, yes: bool) -> None:
    """Interactively select and restore a previous system snapshot."""
    from hpt.snapshot import cmd_snapshot_list, cmd_snapshot_restore
    from hpt import db
    ctx.paths.ensure_dirs()

    snapshots = db.list_snapshots(ctx.paths.hpt_db)
    if not snapshots:
        ui.warn("No snapshots found. Use [bold]hpt snapshot save <name>[/bold] first.")
        sys.exit(1)

    ui.print_snapshots(snapshots)
    ui.console.print()

    names = [s["name"] for s in snapshots]
    chosen = ui.prompt_choice(
        "Which snapshot to restore? (name)", choices=names, default=names[0]
    )
    sys.exit(cmd_snapshot_restore(chosen, ctx.paths, yes=yes))


# ── hpt deploy ───────────────────────────────────────────────────────────

@cli.command("deploy")
@click.argument("manifest", default="/hpkg/system.txt")
@click.option("-y", "--yes",          is_flag=True)
@click.option("--keep-extra",         is_flag=True, help="Don't remove packages not in manifest")
@pass_ctx
def cmd_deploy(ctx: HptContext, manifest: str, yes: bool, keep_extra: bool) -> None:
    """Deploy a package manifest — make the system match it exactly."""
    from hpt.deploy import cmd_deploy as _deploy
    ctx.paths.ensure_dirs()
    sys.exit(_deploy(manifest, ctx.paths, yes=yes, remove_extra=not keep_extra))


# ── hpt history ──────────────────────────────────────────────────────────

@cli.command("history")
@click.option("-n", "--limit", default=20, show_default=True)
@pass_ctx
def cmd_history(ctx: HptContext, limit: int) -> None:
    """Show recent transaction history."""
    from hpt import db
    from rich.table import Table
    from rich import box
    from rich.panel import Panel
    import datetime

    ctx.paths.ensure_dirs()
    records = db.get_history(ctx.paths.hpt_db, limit=limit)

    if not records:
        ui.info("No transaction history yet.")
        return

    t = Table(box=box.SIMPLE_HEAVY, border_style="hpt.brand",
              header_style="hpt.header", padding=(0, 1), expand=True)
    t.add_column("#",       width=5,  justify="right")
    t.add_column("Date",    style="hpt.info",  min_width=20)
    t.add_column("Type",    style="hpt.accent", width=12)
    t.add_column("Summary", style="hpt.dim",    ratio=1)

    kind_colors = {
        "install":    "hpt.new",
        "remove":     "hpt.remove",
        "upgrade":    "hpt.upgrade",
        "autoremove": "hpt.remove",
        "rollback":   "hpt.warning",
        "deploy":     "hpt.info",
        "snapshot":   "hpt.accent",
    }

    for r in records:
        dt = datetime.datetime.fromtimestamp(r["ts"]).strftime("%Y-%m-%d %H:%M:%S")
        kind = r["kind"]
        color = kind_colors.get(kind, "hpt.dim")
        t.add_row(str(r["id"]), dt, f"[{color}]{kind}[/{color}]", r["summary"])

    ui.console.print(
        Panel(t, title="[hpt.brand]Transaction History[/hpt.brand]",
              border_style="hpt.brand")
    )


# ── hpt hold / unhold ────────────────────────────────────────────────────

@cli.command("hold")
@click.argument("packages", nargs=-1, required=True)
@pass_ctx
def cmd_hold(ctx: HptContext, packages: tuple[str, ...]) -> None:
    """Mark packages as held (prevent upgrade/remove)."""
    from hpt import db
    ctx.paths.ensure_dirs()
    for name in packages:
        db.add_hold(ctx.paths.hpt_db, name)
        ui.success(f"[hpt.pkg]{name}[/hpt.pkg] is now [hpt.warning]held[/hpt.warning].")


@cli.command("unhold")
@click.argument("packages", nargs=-1, required=True)
@pass_ctx
def cmd_unhold(ctx: HptContext, packages: tuple[str, ...]) -> None:
    """Remove hold on packages."""
    from hpt import db
    ctx.paths.ensure_dirs()
    for name in packages:
        db.remove_hold(ctx.paths.hpt_db, name)
        ui.success(f"[hpt.pkg]{name}[/hpt.pkg] hold removed.")


# ── hpt verify / audit ───────────────────────────────────────────────────

@cli.command("verify")
@click.argument("package")
@pass_ctx
def cmd_verify(ctx: HptContext, package: str) -> None:
    """Verify integrity of an installed package's files."""
    from hpt import hpkg
    ctx.paths.ensure_dirs()
    ui.info(f"Verifying [hpt.pkg]{package}[/hpt.pkg]…")
    ok = hpkg.verify(package, ctx.paths)
    if ok:
        ui.success(f"[hpt.pkg]{package}[/hpt.pkg] integrity OK.")
    else:
        ui.error(f"[hpt.pkg]{package}[/hpt.pkg] integrity check FAILED.")
        sys.exit(1)


@cli.command("audit")
@pass_ctx
def cmd_audit(ctx: HptContext) -> None:
    """Audit all installed packages for integrity."""
    from hpt import hpkg
    ctx.paths.ensure_dirs()
    ui.info("Running full system audit…")
    ok = hpkg.audit(ctx.paths)
    if ok:
        ui.success("All packages passed integrity check.")
    else:
        ui.error("Some packages failed integrity check.")
        sys.exit(1)


# ── hpt files / query ────────────────────────────────────────────────────

@cli.command("files")
@click.argument("package")
@pass_ctx
def cmd_files(ctx: HptContext, package: str) -> None:
    """List files owned by a package."""
    from hpt import hpkg
    ctx.paths.ensure_dirs()
    files = hpkg.list_files(package, ctx.paths)
    if not files:
        ui.warn(f"No files found for '{package}'.")
        return
    for f in files:
        ui.console.print(f"[hpt.path]{f}[/hpt.path]")


# ── hpt sources ──────────────────────────────────────────────────────────

@cli.command("sources")
@pass_ctx
def cmd_sources(ctx: HptContext) -> None:
    """List configured package sources."""
    from rich.table import Table
    from rich import box
    from rich.panel import Panel

    ctx.paths.ensure_dirs()
    sources = load_sources(ctx.paths)

    if not sources:
        ui.warn(
            f"No sources configured.\n"
            f"  Edit [hpt.path]{ctx.paths.sources_file}[/hpt.path] to add repositories."
        )
        return

    t = Table(box=box.ROUNDED, border_style="hpt.brand",
              header_style="bold hpt.accent", padding=(0, 1))
    t.add_column("#",     width=4, justify="right")
    t.add_column("Label", style="hpt.pkg",  min_width=20)
    t.add_column("URL",   style="hpt.path", ratio=1)

    for i, src in enumerate(sources, 1):
        t.add_row(str(i), src.label or "—", src.url)

    ui.console.print(
        Panel(t, title="[hpt.brand]Package Sources[/hpt.brand]",
              border_style="hpt.brand")
    )


# ── Entry point ───────────────────────────────────────────────────────────

def main() -> None:
    cli()


if __name__ == "__main__":
    main()
