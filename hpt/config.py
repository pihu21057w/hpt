"""
HPT Configuration — paths, constants, and config file parser.
"""
from __future__ import annotations

import configparser
import os
from pathlib import Path

import platform
import re

# ── Runtime root (can be overridden via --root) ────────────────────────────

def resolve_root(override: str | None = None) -> Path:
    if override:
        return Path(override)
    env = os.environ.get("HPT_ROOT")
    if env:
        return Path(env)
    return Path("/")


def get_os_version(root: Path = Path("/")) -> str:
    """Read OS version from /etc/os-version."""
    v_path = root / "etc" / "os-version"
    if v_path.exists():
        try:
            return v_path.read_text().strip()
        except Exception:
            pass
    return "0.0.0"


def get_architecture() -> str:
    """Detect current system architecture."""
    arch = platform.machine().lower()
    if arch in ("x86_64", "amd64"):
        return "x86_64"
    if arch in ("arm64", "aarch64"):
        return "arm64"
    return arch


# ── Well-known paths (all relative to root) ────────────────────────────────

class Paths:
    def __init__(self, root: Path = Path("/"), profile: str = "default"):
        self.root    = root
        self.profile = profile
        self.os_version = get_os_version(root)
        self.arch       = get_architecture()

    # hpkg native paths
    @property
    def hpkg_db(self)        -> Path: return self.root / "hpkg" / "db" / "hpkg.db"
    @property
    def hpkg_store(self)     -> Path: return self.root / "hpkg" / "store"
    @property
    def hpkg_profiles(self)  -> Path: return self.root / "hpkg" / "profiles"
    @property
    def hpkg_system_txt(self)-> Path: return self.root / "hpkg" / "system.txt"

    # hpt own paths
    @property
    def hpt_state(self)      -> Path: return self.root / "var" / "lib" / "hpt"
    @property
    def hpt_cache(self)      -> Path: return self.root / "var" / "cache" / "hpt" / "archives"
    @property
    def hpt_lists(self)      -> Path: return self.root / "var" / "lib" / "hpt" / "lists"
    @property
    def hpt_db(self)         -> Path: return self.root / "var" / "lib" / "hpt" / "hpt.db"
    @property
    def hpt_snapshots(self)  -> Path: return self.root / "var" / "lib" / "hpt" / "snapshots"
    @property
    def hpt_history(self)    -> Path: return self.root / "var" / "lib" / "hpt" / "history.json"
    @property
    def sources_dir(self)    -> Path: return self.root / "etc" / "hpt" / "sources.d"
    @property
    def sources_file(self)   -> Path: return self.root / "etc" / "hpt" / "sources.list"

    def ensure_dirs(self) -> None:
        for d in (
            self.hpt_state,
            self.hpt_cache,
            self.hpt_lists,
            self.hpt_snapshots,
            self.sources_dir,
        ):
            d.mkdir(parents=True, exist_ok=True)


# ── Source entry ───────────────────────────────────────────────────────────

class SourceEntry:
    """Represents one line in a .list file: <type> <url> [label]"""

    def __init__(self, url: str, label: str = "", enabled: bool = True):
        self.url     = url.rstrip("/")
        self.label   = label or url
        self.enabled = enabled

    def __repr__(self) -> str:
        return f"SourceEntry(url={self.url!r}, label={self.label!r})"


def load_sources(paths: Paths) -> list[SourceEntry]:
    """Load all enabled source entries from sources.list + sources.d/"""
    entries: list[SourceEntry] = []

    files: list[Path] = []
    if paths.sources_file.exists():
        files.append(paths.sources_file)
    if paths.sources_dir.exists():
        files += sorted(paths.sources_dir.glob("*.list"))
        files += sorted(paths.sources_dir.glob("*.sources"))

    for f in files:
        for raw_line in f.read_text(errors="replace").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split()
            if not parts:
                continue
            # Format:  [deb] <url> [label]   or just  <url> [label]
            if parts[0].lower() in ("deb", "hpt"):
                parts = parts[1:]
            if not parts:
                continue
            url   = parts[0]
            label = parts[1] if len(parts) > 1 else ""
            entries.append(SourceEntry(url=url, label=label))

    return entries


# ── HPT config file (/etc/hpt/hpt.conf) ───────────────────────────────────

DEFAULTS = {
    "max_parallel_downloads": "4",
    "cache_size_mb":          "2048",
    "auto_clean_cache":       "false",
    "color":                  "true",
    "confirm_installs":       "true",
}


def load_hpt_conf(root: Path = Path("/")) -> dict[str, str]:
    conf_path = root / "etc" / "hpt" / "hpt.conf"
    cfg = configparser.ConfigParser(defaults=DEFAULTS)
    cfg.read(str(conf_path))
    section = "hpt"
    if not cfg.has_section(section):
        return dict(DEFAULTS)
    return dict(cfg[section])
