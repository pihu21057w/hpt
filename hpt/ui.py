"""
HPT Terminal UI - Beautiful output formatting using Rich.
"""
from __future__ import annotations

import sys
from typing import Any, Optional

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.progress import (
    Progress, SpinnerColumn, TextColumn, BarColumn,
    DownloadColumn, TransferSpeedColumn, TimeRemainingColumn, TaskProgressColumn
)
from rich.text import Text
from rich.prompt import Confirm, Prompt
from rich.markup import escape
from rich import box
from rich.rule import Rule
from rich.columns import Columns
from rich.align import Align
from rich.style import Style
from rich.theme import Theme

# ── Theme ────────────────────────────────────────────────────────────────────

HPT_THEME = Theme({
    "hpt.brand":     "bold #7C3AED",          # purple brand
    "hpt.accent":    "#A78BFA",               # soft violet
    "hpt.header":    "bold #A78BFA",          # bold violet for headers
    "hpt.success":   "bold #10B981",          # emerald
    "hpt.warning":   "bold #F59E0B",          # amber
    "hpt.error":     "bold #EF4444",          # red
    "hpt.info":      "#60A5FA",               # sky blue
    "hpt.dim":       "dim #9CA3AF",           # cool gray
    "hpt.pkg":       "bold #F9FAFB",          # near-white for package names
    "hpt.ver":       "#34D399",               # mint green for versions
    "hpt.path":      "italic #93C5FD",        # light blue for paths
    "hpt.new":       "bold #10B981",
    "hpt.remove":    "bold #EF4444",
    "hpt.upgrade":   "bold #F59E0B",
    "hpt.hold":      "bold #6B7280",
})

console = Console(theme=HPT_THEME, highlight=False)
err_console = Console(stderr=True, theme=HPT_THEME, highlight=False)


# ── Brand header ─────────────────────────────────────────────────────────────

BANNER = """\
[hpt.brand] ██╗  ██╗██████╗ ████████╗[/hpt.brand]
[hpt.brand] ██║  ██║██╔══██╗╚══██╔══╝[/hpt.brand]
[hpt.brand] ███████║██████╔╝   ██║   [/hpt.brand]
[hpt.brand] ██╔══██║██╔═══╝    ██║   [/hpt.brand]
[hpt.brand] ██║  ██║██║        ██║   [/hpt.brand]
[hpt.brand] ╚═╝  ╚═╝╚═╝        ╚═╝   [/hpt.brand]  [hpt.accent]HyperOS Packaging Tool[/hpt.accent]"""


def print_banner() -> None:
    console.print(BANNER)
    console.print(
        f"[hpt.dim]  Version 1.0.0  ·  For use with hpkg on HyperOS[/hpt.dim]\n"
    )


def rule(title: str = "") -> None:
    console.print(Rule(f"[hpt.accent]{title}[/hpt.accent]", style="hpt.brand"))


# ── Status messages ───────────────────────────────────────────────────────────

def info(msg: str) -> None:
    console.print(f"[hpt.info]ℹ[/hpt.info]  {msg}")


def success(msg: str) -> None:
    console.print(f"[hpt.success]✔[/hpt.success]  {msg}")


def warn(msg: str) -> None:
    console.print(f"[hpt.warning]⚠[/hpt.warning]  {msg}")


def error(msg: str) -> None:
    err_console.print(f"[hpt.error]✘[/hpt.error]  {msg}")


def die(msg: str, code: int = 1) -> None:
    error(msg)
    sys.exit(code)


def step(n: int, total: int, msg: str) -> None:
    console.print(f"[hpt.dim][{n}/{total}][/hpt.dim] {msg}")


# ── Package list display ──────────────────────────────────────────────────────

def _pkg_badge(action: str) -> str:
    mapping = {
        "install":   "[hpt.new]NEW[/hpt.new]",
        "upgrade":   "[hpt.upgrade]UPG[/hpt.upgrade]",
        "remove":    "[hpt.remove]REM[/hpt.remove]",
        "autoremove":"[hpt.remove]AUT[/hpt.remove]",
        "hold":      "[hpt.hold]HLD[/hpt.hold]",
    }
    return mapping.get(action, f"[hpt.dim]{action.upper()[:3]}[/hpt.dim]")


def print_package_plan(
    to_install: list[dict],
    to_upgrade: list[dict],
    to_remove:  list[dict],
    suggested:  list[dict] | None = None,
) -> None:
    """Pretty-print the full transaction plan before confirmation."""

    def _table(title: str, pkgs: list[dict], action: str) -> Table:
        t = Table(
            box=box.ROUNDED,
            border_style="hpt.brand",
            show_header=True,
            header_style="hpt.header",
            padding=(0, 1),
            expand=False,
        )
        t.add_column("", width=5)
        t.add_column("Package",     style="hpt.pkg",  min_width=20)
        t.add_column("Version",     style="hpt.ver",  min_width=14)
        t.add_column("New Version", style="hpt.ver",  min_width=14)
        t.add_column("Size",        style="hpt.info",  justify="right")
        t.add_column("Repo",        style="hpt.dim")

        for p in pkgs:
            badge    = _pkg_badge(action)
            old_ver  = p.get("old_version", "—")
            new_ver  = p.get("version", "—")
            size     = p.get("size_str", "?")
            repo     = p.get("repo", "local")
            name     = p.get("name", "?")
            t.add_row(badge, name, old_ver, new_ver, size, repo)
        return t

    sections: list[Any] = []

    if to_install:
        sections.append(
            Panel(_table("install", to_install, "install"),
                  title="[hpt.new]● Packages to install[/hpt.new]",
                  border_style="hpt.new", padding=(0, 1))
        )
    if to_upgrade:
        sections.append(
            Panel(_table("upgrade", to_upgrade, "upgrade"),
                  title="[hpt.upgrade]● Packages to upgrade[/hpt.upgrade]",
                  border_style="hpt.upgrade", padding=(0, 1))
        )
    if to_remove:
        sections.append(
            Panel(_table("remove", to_remove, "remove"),
                  title="[hpt.remove]● Packages to remove[/hpt.remove]",
                  border_style="hpt.remove", padding=(0, 1))
        )
    if suggested:
        sections.append(
            Panel(_table("suggest", suggested, "install"),
                  title="[hpt.info]● Suggested packages (optional)[/hpt.info]",
                  border_style="hpt.info", padding=(0, 1))
        )

    for s in sections:
        console.print(s)

    # summary line
    summary_parts: list[str] = []
    if to_install:
        summary_parts.append(f"[hpt.new]{len(to_install)} to install[/hpt.new]")
    if to_upgrade:
        summary_parts.append(f"[hpt.upgrade]{len(to_upgrade)} to upgrade[/hpt.upgrade]")
    if to_remove:
        summary_parts.append(f"[hpt.remove]{len(to_remove)} to remove[/hpt.remove]")

    console.print(
        Panel(
            "  ".join(summary_parts) or "[hpt.dim]Nothing to do.[/hpt.dim]",
            title="[bold]Transaction Summary[/bold]",
            border_style="hpt.brand",
            padding=(0, 2),
        )
    )


# ── Simulate output ───────────────────────────────────────────────────────────

def print_simulate_plan(operations: list[dict]) -> None:
    """Print a dry-run simulation of symlink operations."""
    t = Table(
        box=box.SIMPLE_HEAVY,
        border_style="hpt.brand",
        show_header=True,
        header_style="bold hpt.accent",
        padding=(0, 1),
        expand=True,
    )
    t.add_column("Op",     width=8)
    t.add_column("System path",   style="hpt.path",  ratio=2)
    t.add_column("→ Store target", style="hpt.dim",   ratio=3)
    t.add_column("Note",          style="hpt.warning")

    for op in operations:
        kind   = op.get("kind", "link")
        symlnk = op.get("symlink", "")
        target = op.get("target", "")
        note   = op.get("note", "")
        badge  = {
            "link":    "[hpt.new]CREATE[/hpt.new]",
            "replace": "[hpt.upgrade]REPLACE[/hpt.upgrade]",
            "skip":    "[hpt.dim]EXISTS[/hpt.dim]",
            "shadow":  "[hpt.warning]SHADOW[/hpt.warning]",
        }.get(kind, kind.upper())
        t.add_row(badge, escape(symlnk), escape(target), escape(note))

    console.print(
        Panel(t, title="[hpt.warning]● Dry-Run Simulation (no changes made)[/hpt.warning]",
              border_style="hpt.warning")
    )


# ── Progress bars ─────────────────────────────────────────────────────────────

def make_download_progress() -> Progress:
    return Progress(
        SpinnerColumn(spinner_name="dots", style="hpt.brand"),
        TextColumn("[hpt.pkg]{task.fields[name]}[/hpt.pkg]", justify="left"),
        BarColumn(bar_width=30, style="hpt.brand", complete_style="hpt.success"),
        TaskProgressColumn(),
        DownloadColumn(),
        TransferSpeedColumn(),
        TimeRemainingColumn(),
        console=console,
        transient=False,
    )


def make_spinner_progress(description: str = "Working…") -> Progress:
    return Progress(
        SpinnerColumn(spinner_name="dots12", style="hpt.brand"),
        TextColumn(f"[hpt.info]{description}[/hpt.info]"),
        console=console,
        transient=True,
    )


# ── Snapshot table ────────────────────────────────────────────────────────────

def print_snapshots(snapshots: list[dict]) -> None:
    if not snapshots:
        warn("No snapshots found.")
        return
    t = Table(box=box.ROUNDED, border_style="hpt.brand",
              show_header=True, header_style="bold hpt.accent", padding=(0, 1))
    t.add_column("#",        width=4,  justify="right")
    t.add_column("Name",     style="hpt.pkg",  min_width=20)
    t.add_column("Date",     style="hpt.info", min_width=20)
    t.add_column("Packages", style="hpt.ver",  justify="right")
    t.add_column("Note",     style="hpt.dim")

    for i, s in enumerate(snapshots, 1):
        t.add_row(
            str(i),
            s.get("name", ""),
            s.get("created", ""),
            str(s.get("count", 0)),
            s.get("note", ""),
        )
    console.print(Panel(t, title="[hpt.brand]● System Snapshots[/hpt.brand]",
                        border_style="hpt.brand"))


# ── Search results ────────────────────────────────────────────────────────────

def print_search_results(results: list[dict]) -> None:
    if not results:
        warn("No packages found matching your query.")
        return

    t = Table(box=box.SIMPLE_HEAVY, border_style="hpt.brand",
              show_header=True, header_style="bold hpt.accent",
              padding=(0, 1), expand=True)
    t.add_column("Package",     style="hpt.pkg",  min_width=22)
    t.add_column("Version",     style="hpt.ver",  min_width=12)
    t.add_column("Installed",   width=10, justify="center")
    t.add_column("Size",        style="hpt.info",  justify="right", min_width=8)
    t.add_column("Description", style="hpt.dim",   ratio=1)

    for r in results:
        installed = "[hpt.success]✔[/hpt.success]" if r.get("installed") else ""
        t.add_row(
            r.get("name", ""),
            r.get("version", ""),
            installed,
            r.get("size_str", ""),
            r.get("description", ""),
        )
    console.print(Panel(t, title="[hpt.brand]● Search Results[/hpt.brand]",
                        border_style="hpt.brand"))


# ── Package info ──────────────────────────────────────────────────────────────

def print_package_info(meta: dict) -> None:
    installed = meta.get("installed", False)
    status_str = "[hpt.success]Installed[/hpt.success]" if installed \
                 else "[hpt.dim]Not installed[/hpt.dim]"

    lines: list[str] = [
        f"[bold hpt.pkg]{meta.get('friendly_name', meta.get('name', ''))}[/bold hpt.pkg]"
        f"  [hpt.ver]v{meta.get('version', '?')}[/hpt.ver]"
        f"  {status_str}",
        "",
        f"[hpt.dim]Name:[/hpt.dim]          [hpt.pkg]{meta.get('name', '')}[/hpt.pkg]",
        f"[hpt.dim]Architecture:[/hpt.dim]  {meta.get('architecture', 'any')}",
        f"[hpt.dim]Section:[/hpt.dim]       {meta.get('section', '')}",
        f"[hpt.dim]Priority:[/hpt.dim]      {meta.get('priority', '')}",
        f"[hpt.dim]Maintainer:[/hpt.dim]    {meta.get('maintainer', '')}",
        f"[hpt.dim]Homepage:[/hpt.dim]      [link]{meta.get('homepage', '')}[/link]",
        f"[hpt.dim]License:[/hpt.dim]       {meta.get('license', '')}",
        "",
    ]

    def dep_line(label: str, key: str) -> str:
        val = meta.get(key, "")
        if val:
            return f"[hpt.dim]{label}:[/hpt.dim]  [hpt.accent]{val}[/hpt.accent]"
        return ""

    for lbl, key in [
        ("Pre-Depends", "pre_depends"),
        ("Required",    "required"),
        ("Recommends",  "recommends"),
        ("Suggests",    "suggests"),
        ("Conflicts",   "conflicts"),
        ("Replaces",    "replaces"),
        ("Provides",    "provides"),
    ]:
        line = dep_line(lbl, key)
        if line:
            lines.append(line)

    lines += [
        "",
        f"[hpt.dim]Description:[/hpt.dim]",
        f"  {meta.get('description', '')}",
    ]

    console.print(
        Panel("\n".join(lines), title=f"[hpt.brand]Package: {meta.get('name','')}[/hpt.brand]",
              border_style="hpt.brand", padding=(1, 2))
    )


# ── Confirm prompt ────────────────────────────────────────────────────────────

    console.print(
        f"[hpt.dim]  Version 1.0.0  ·  For use with hpkg on HyperOS[/hpt.dim]\n"
    )

def confirm(question: str, default: bool = True) -> bool:
    return Confirm.ask(f"[hpt.accent]{question}[/hpt.accent]", default=default,
                       console=console)


def prompt_choice(question: str, choices: list[str], default: str = "") -> str:
    return Prompt.ask(f"[hpt.accent]{question}[/hpt.accent]",
                      choices=choices, default=default, console=console)
