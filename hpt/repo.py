"""
HPT Remote Repository Manager.
Handles fetching info.txt, list-N.txt index files, and .hpkg files
from remote HTTP/S servers.
"""
from __future__ import annotations

import gzip
import hashlib
import re
import shutil
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from hpt.config import Paths, SourceEntry
from hpt import ui


# ── Remote package index entry ─────────────────────────────────────────────

@dataclass
class RemotePackage:
    name:        str
    version:     str = ""
    architecture:str = "any"
    description: str = ""
    section:     str = ""
    priority:    str = ""
    size:        int = 0
    sha256:      str = ""          # for download integrity
    filename:    str = ""          # relative path from list file directory
    repo_url:    str = ""          # base URL of the repo
    repo_label:  str = ""
    maintainer:  str = ""
    os_version:  str = ""
    category:    str = ""
    provides:    str = ""
    conflicts:   str = ""
    replaces:    str = ""
    homepage:    str = ""
    license:     str = ""
    # full metadata fields
    meta:        dict = field(default_factory=dict)

    @property
    def size_str(self) -> str:
        if self.size == 0:
            return "?"
        kb = self.size / 1024
        if kb < 1024:
            return f"{kb:.0f} KB"
        return f"{kb/1024:.1f} MB"

    @property 
    def download_url(self) -> str:
        if not self.filename:
            return ""
        if self.filename.startswith("http"):
            return self.filename
        # filename is relative to the directory containing the list file
        # e.g. list-1.txt lives at <repo_url>/list-1.txt
        # package path is relative to that directory
        return urllib.parse.urljoin(self.repo_url + "/", self.filename)


# ── HTTP helpers ───────────────────────────────────────────────────────────

_TIMEOUT = 30


def _http_get(url: str, timeout: int = _TIMEOUT) -> bytes:
    """Download URL, raise on error."""
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "HPT/1.0 HyperOS-PackagingTool"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except urllib.error.HTTPError as e:
        raise ConnectionError(f"HTTP {e.code} fetching {url}") from e
    except urllib.error.URLError as e:
        raise ConnectionError(f"Network error fetching {url}: {e.reason}") from e


def _http_get_text(url: str) -> str:
    raw = _http_get(url)
    # try gzip decompression
    try:
        return gzip.decompress(raw).decode(errors="replace")
    except Exception:
        return raw.decode(errors="replace")


def _download_file(
    url: str,
    dest: Path,
    progress_callback: Callable[[int], None] | None = None,
) -> Path:
    """Stream-download url → dest, calling progress_callback(bytes_read) periodically."""
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "HPT/1.0 HyperOS-PackagingTool"},
    )
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    try:
        with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp, \
             open(tmp, "wb") as fh:
            chunk_size = 65536
            while True:
                chunk = resp.read(chunk_size)
                if not chunk:
                    break
                fh.write(chunk)
                if progress_callback:
                    progress_callback(len(chunk))
        tmp.rename(dest)
    except Exception:
        if tmp.exists():
            tmp.unlink()
        raise
    return dest


# ── Repo index parsing ─────────────────────────────────────────────────────

def _parse_repo_info(text: str) -> dict[str, str]:
    """Parse info.txt key: value pairs."""
    info: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if ":" in line:
            k, _, v = line.partition(":")
            info[k.strip().lower()] = v.strip()
    return info


def _parse_list_file(text: str, repo_url: str, repo_label: str) -> list[RemotePackage]:
    """
    Parse a list-N.txt file.

    Format (one package per line or block):
        <name> - <relative_path_to_hpkg>

    OR extended block format (blank-line separated):
        name: vim
        version: 9.1
        architecture: x86_64
        description: Vi IMproved
        size: 3145728
        filename: packages-1/vim-9.1-x86_64.hpkg
        ...
    """
    pkgs: list[RemotePackage] = []

    # Detect block vs simple format
    if re.search(r"^name\s*:", text, re.MULTILINE | re.IGNORECASE):
        # Block format
        blocks = re.split(r"\n\s*\n", text.strip())
        for block in blocks:
            if not block.strip():
                continue
            meta: dict[str, str] = {}
            for line in block.splitlines():
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if ":" in line:
                    k, _, v = line.partition(":")
                    meta[k.strip().lower()] = v.strip()
            if "name" not in meta:
                continue
            try:
                size = int(meta.get("size", "0"))
            except ValueError:
                size = 0
            pkgs.append(RemotePackage(
                name=meta["name"],
                version=meta.get("version", ""),
                architecture=meta.get("architecture", "any"),
                description=meta.get("description", ""),
                section=meta.get("section", ""),
                priority=meta.get("priority", ""),
                size=size,
                sha256=meta.get("sha256", ""),
                filename=meta.get("filename", ""),
                repo_url=repo_url,
                repo_label=repo_label,
                maintainer=meta.get("maintainer", ""),
                os_version=meta.get("os_version", ""),
                category=meta.get("category", ""),
                provides=meta.get("provides", ""),
                conflicts=meta.get("conflicts", ""),
                replaces=meta.get("replaces", ""),
                homepage=meta.get("homepage", ""),
                license=meta.get("license", ""),
                meta=meta,
            ))
    else:
        # Simple format: "pkgname - packages-1/pkgname-version.hpkg"
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if " - " in line:
                name_part, _, path_part = line.partition(" - ")
                name = name_part.strip()
                rel  = path_part.strip()
                # try to extract version from filename
                fn   = Path(rel).stem  # e.g. vim-9.1-x86_64
                parts = fn.split("-")
                version = parts[1] if len(parts) >= 2 else ""
                pkgs.append(RemotePackage(
                    name=name,
                    version=version,
                    filename=rel,
                    repo_url=repo_url,
                    repo_label=repo_label,
                ))
    return pkgs


# ── Index cache ────────────────────────────────────────────────────────────

def _list_cache_path(paths: Paths, source: SourceEntry, list_name: str) -> Path:
    safe_url = re.sub(r"[^\w]", "_", source.url)
    return paths.hpt_lists / safe_url / list_name


def _info_cache_path(paths: Paths, source: SourceEntry) -> Path:
    safe_url = re.sub(r"[^\w]", "_", source.url)
    return paths.hpt_lists / safe_url / "info.txt"


# ── Public sync API ────────────────────────────────────────────────────────

def sync_source(source: SourceEntry, paths: Paths) -> list[RemotePackage]:
    """
    Sync a single source: fetch info.txt, discover list files, parse packages.
    Returns all discovered RemotePackage objects.
    """
    packages: list[RemotePackage] = []

    # 1. Fetch info.txt
    info_url = source.url + "/info.txt"
    try:
        info_text = _http_get_text(info_url)
        _info_cache_path(paths, source).parent.mkdir(parents=True, exist_ok=True)
        _info_cache_path(paths, source).write_text(info_text)
        repo_info = _parse_repo_info(info_text)
        label = repo_info.get("name", source.label or source.url)
    except ConnectionError as e:
        ui.warn(f"  Could not fetch info.txt from {source.url}: {e}")
        label = source.label or source.url
        repo_info = {}

    ui.info(f"  Syncing [hpt.pkg]{label}[/hpt.pkg] ({source.url})")

    # 2. Discover list files: try list-1.txt, list-2.txt … until 404
    idx = 1
    while True:
        list_name = f"list-{idx}.txt"
        list_url  = source.url + "/" + list_name
        try:
            list_text = _http_get_text(list_url)
            cache_p = _list_cache_path(paths, source, list_name)
            cache_p.parent.mkdir(parents=True, exist_ok=True)
            cache_p.write_text(list_text)
            new_pkgs = _parse_list_file(list_text, source.url, label)
            packages.extend(new_pkgs)
            ui.info(f"    [hpt.dim]list-{idx}.txt[/hpt.dim] → "
                    f"[hpt.ver]{len(new_pkgs)}[/hpt.ver] packages")
            idx += 1
        except ConnectionError:
            # No more list files
            break

    return packages


def sync_all(sources: list[SourceEntry], paths: Paths, parallel: int = 4) -> int:
    """
    Sync all sources in parallel. Returns total number of packages indexed.
    """
    total = 0
    paths.hpt_lists.mkdir(parents=True, exist_ok=True)

    with ThreadPoolExecutor(max_workers=min(parallel, len(sources) or 1)) as exe:
        futures = {exe.submit(sync_source, src, paths): src for src in sources}
        for fut in as_completed(futures):
            src = futures[fut]
            try:
                pkgs = fut.result()
                total += len(pkgs)
            except Exception as e:
                ui.warn(f"Failed syncing {src.url}: {e}")
    return total


# ── Local index reading ────────────────────────────────────────────────────

def load_local_index(paths: Paths) -> list[RemotePackage]:
    """Load all cached list files from disk into a flat list of RemotePackage."""
    all_pkgs: list[RemotePackage] = []

    if not paths.hpt_lists.exists():
        return all_pkgs

    for source_dir in paths.hpt_lists.iterdir():
        if not source_dir.is_dir():
            continue
        # Reconstruct repo_url from info.txt if available
        info_p = source_dir / "info.txt"
        label = source_dir.name
        repo_url = ""
        if info_p.exists():
            repo_info = _parse_repo_info(info_p.read_text())
            label = repo_info.get("name", label)
            repo_url = repo_info.get("url", "")

        for list_f in sorted(source_dir.glob("list-*.txt")):
            text = list_f.read_text(errors="replace")
            # Restore repo_url from filename if not in info
            if not repo_url:
                # Try to reconstruct URL from safe-encoded dir name
                repo_url = source_dir.name.replace("_", "/", 1).replace("_", ".", 1)
            pkgs = _parse_list_file(text, repo_url, label)
            all_pkgs.extend(pkgs)

    return all_pkgs


def build_remote_index(paths: Paths) -> dict[str, RemotePackage]:
    """
    Build a {name -> RemotePackage} map from the local cache.
    Filters out packages incompatible with current architecture or OS version.
    """
    index: dict[str, RemotePackage] = {}
    for pkg in load_local_index(paths):
        # 1. Architecture check
        if pkg.architecture not in ("any", "all", paths.arch):
            continue

        # 2. OS Version check (very basic prefix match or version comparison)
        if pkg.os_version and paths.os_version:
            # If package specifies a version, check if it's compatible
            # This is a simple implementation: package version must be <= system version
            # For a real system, you'd use a proper version comparison library.
            if pkg.os_version > paths.os_version:
                 continue

        # Earlier sources have priority (assuming load_local_index follows source order)
        if pkg.name not in index:
            index[pkg.name] = pkg
    return index


# ── Download a single .hpkg ───────────────────────────────────────────────

def download_package(
    pkg: RemotePackage,
    paths: Paths,
    progress_callback: Callable[[int], None] | None = None,
) -> Path:
    """
    Download pkg.hpkg to the cache dir and return the local path.
    Skips download if file already cached.
    """
    filename = Path(pkg.filename).name or f"{pkg.name}-{pkg.version}.hpkg"
    dest = paths.hpt_cache / filename
    if dest.exists() and dest.stat().st_size > 0:
        return dest  # already cached
    url = pkg.download_url
    if not url:
        raise ValueError(f"No download URL for package {pkg.name}")
    _download_file(url, dest, progress_callback=progress_callback)

    # Verify SHA256 if provided by repo
    if pkg.sha256:
        h = hashlib.sha256()
        with open(dest, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        actual = h.hexdigest()
        if actual != pkg.sha256:
            dest.unlink()
            raise ValueError(f"Integrity check failed for {pkg.name}! Expected {pkg.sha256}, got {actual}")

    return dest


def download_packages_parallel(
    pkgs: list[RemotePackage],
    paths: Paths,
    max_workers: int = 4,
    progress: "ui.Progress | None" = None,  # type: ignore[name-defined]
) -> dict[str, Path]:
    """
    Download multiple packages in parallel.
    Returns {name -> local_path}.
    """
    from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, DownloadColumn, TransferSpeedColumn, TimeRemainingColumn

    results: dict[str, Path] = {}
    errors:  dict[str, str]  = {}

    with ui.make_download_progress() as prog:
        tasks = {}
        for pkg in pkgs:
            total = pkg.size or None
            tid = prog.add_task("", name=pkg.name, total=total)
            tasks[pkg.name] = tid

        def _dl(pkg: RemotePackage) -> tuple[str, Path | None, str]:
            tid = tasks[pkg.name]
            def cb(n: int) -> None:
                prog.advance(tid, n)
            try:
                dest = download_package(pkg, paths, progress_callback=cb)
                prog.update(tid, completed=pkg.size or prog.tasks[tid].completed)
                return pkg.name, dest, ""
            except Exception as e:
                return pkg.name, None, str(e)

        with ThreadPoolExecutor(max_workers=max_workers) as exe:
            for name, dest, err in exe.map(_dl, pkgs):
                if dest:
                    results[name] = dest
                else:
                    errors[name] = err

    for name, err in errors.items():
        ui.warn(f"  Download failed for [hpt.pkg]{name}[/hpt.pkg]: {err}")

    return results
