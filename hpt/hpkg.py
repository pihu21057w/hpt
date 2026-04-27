"""
HPT ↔ hpkg bridge — thin subprocess wrapper with structured output parsing.
All calls to the real hpkg binary go through here.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Optional

from hpt.config import Paths


class HpkgError(RuntimeError):
    pass


class HpkgNotFoundError(HpkgError):
    pass


def _find_hpkg() -> str:
    binary = shutil.which("hpkg")
    if binary is None:
        raise HpkgNotFoundError(
            "hpkg binary not found in PATH. "
            "Please install hpkg before using hpt."
        )
    return binary


def _run(
    args: list[str],
    paths: Paths,
    capture: bool = True,
    check: bool = True,
    stdin_text: str | None = None,
) -> subprocess.CompletedProcess:
    binary = _find_hpkg()
    cmd = [binary, "--root", str(paths.root), "--profile", paths.profile] + args
    try:
        result = subprocess.run(
            cmd,
            capture_output=capture,
            text=True,
            input=stdin_text,
            check=False,  # we handle errors ourselves
        )
        if check and result.returncode != 0:
            raise HpkgError(
                f"hpkg exited with code {result.returncode}:\n"
                + (result.stderr or result.stdout or "").strip()
            )
        return result
    except FileNotFoundError as exc:
        raise HpkgNotFoundError("hpkg not found.") from exc


# ── Package info structures ────────────────────────────────────────────────

class PackageMeta(dict):
    """A dict subclass that also exposes keys as attributes."""

    def __getattr__(self, name: str):
        try:
            return self[name]
        except KeyError:
            raise AttributeError(name)


def _parse_metadata_block(text: str) -> PackageMeta:
    """Parse 'key: value' metadata lines (hpkg metadata.txt format)."""
    meta = PackageMeta()
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if ":" in line:
            key, _, val = line.partition(":")
            meta[key.strip().lower()] = val.strip()
    return meta


def _parse_deps(csv_str: str) -> list[str]:
    """Split a comma-separated dependency string."""
    if not csv_str:
        return []
    return [p.strip() for p in csv_str.split(",") if p.strip()]


# ── Public API ─────────────────────────────────────────────────────────────

def list_installed(paths: Paths) -> list[PackageMeta]:
    """Return list of all installed packages."""
    result = _run(["list"], paths, capture=True, check=False)
    pkgs: list[PackageMeta] = []
    if result.returncode != 0:
        return pkgs
    for line in result.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        # hpkg list format: "name version arch"  (space-separated)
        parts = line.split()
        if len(parts) >= 2:
            m = PackageMeta(name=parts[0], version=parts[1],
                            architecture=parts[2] if len(parts) > 2 else "any")
            pkgs.append(m)
    return pkgs


def get_installed_map(paths: Paths) -> dict[str, PackageMeta]:
    """Return {name -> PackageMeta} for all installed packages."""
    return {p["name"]: p for p in list_installed(paths)}


def info(name: str, paths: Paths) -> PackageMeta | None:
    """Return metadata dict for an installed package, or None."""
    result = _run(["info", name], paths, capture=True, check=False)
    if result.returncode != 0:
        return None
    return _parse_metadata_block(result.stdout)


def inspect(hpkg_path: Path, paths: Paths) -> PackageMeta | None:
    """Return metadata from an uninstalled .hpkg archive."""
    result = _run(["inspect", str(hpkg_path)], paths, capture=True, check=False)
    if result.returncode != 0:
        return None
    return _parse_metadata_block(result.stdout)


def install(hpkg_path: Path, paths: Paths, force: bool = False) -> None:
    """Install a .hpkg file via hpkg -i."""
    args = ["-i", str(hpkg_path)]
    if force:
        args.insert(0, "--force")
    _run(args, paths, capture=False, check=True)


def upgrade_pkg(hpkg_path: Path, paths: Paths) -> None:
    """Upgrade an installed package via hpkg upgrade."""
    _run(["upgrade", str(hpkg_path)], paths, capture=False, check=True)


def remove(name: str, paths: Paths) -> None:
    """Remove a package by name."""
    _run(["remove", name], paths, capture=False, check=True)


def switch(name: str, version: str, paths: Paths) -> None:
    """Switch projection to another store version."""
    _run(["switch", name, version], paths, capture=False, check=True)


def gc(paths: Paths) -> None:
    """Run garbage collection."""
    _run(["gc"], paths, capture=False, check=True)


def list_files(name: str, paths: Paths) -> list[str]:
    """Return list of files owned by a package."""
    result = _run(["files", name], paths, capture=True, check=False)
    if result.returncode != 0:
        return []
    return [l.strip() for l in result.stdout.splitlines() if l.strip()]


def search_installed(term: str, paths: Paths) -> list[PackageMeta]:
    """Search installed packages."""
    result = _run(["search", term], paths, capture=True, check=False)
    pkgs: list[PackageMeta] = []
    if result.returncode != 0:
        return pkgs
    for line in result.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) >= 2:
            pkgs.append(PackageMeta(name=parts[0], version=parts[1]))
    return pkgs


def rdepends(name: str, paths: Paths) -> list[str]:
    """Return reverse dependencies."""
    result = _run(["rdepends", name], paths, capture=True, check=False)
    if result.returncode != 0:
        return []
    return [l.strip() for l in result.stdout.splitlines() if l.strip()]


def verify(name: str, paths: Paths) -> bool:
    """Verify a package's file checksums. Returns True if clean."""
    result = _run(["verify", name], paths, capture=True, check=False)
    return result.returncode == 0


def audit(paths: Paths) -> bool:
    """Audit all packages. Returns True if all clean."""
    result = _run(["audit"], paths, capture=False, check=False)
    return result.returncode == 0


def extract_metadata_from_archive(hpkg_path: Path) -> PackageMeta | None:
    """
    Extract metadata.txt from an .hpkg archive directly (without hpkg binary),
    using tarfile. Used when hpkg binary is unavailable for inspection.
    """
    import tarfile
    import io
    try:
        with tarfile.open(str(hpkg_path), "r:*") as tar:
            try:
                member = tar.getmember("metadata.txt")
                f = tar.extractfile(member)
                if f:
                    text = f.read().decode(errors="replace")
                    return _parse_metadata_block(text)
            except KeyError:
                pass
    except Exception:
        pass
    return None


def simulate_install(hpkg_path: Path, paths: Paths) -> list[dict]:
    """
    Simulate what symlinks would be created by installing hpkg_path.
    Returns a list of operation dicts: {kind, symlink, target, note}
    """
    meta = extract_metadata_from_archive(hpkg_path)
    if not meta:
        return []

    name    = meta.get("name", "unknown")
    version = meta.get("version", "0")
    store   = paths.hpkg_store / name / version

    # runtime paths that use double-link projection
    RUNTIME_PREFIXES = {
        "bin", "sbin", "usr/bin", "usr/sbin",
        "lib", "usr/lib", "lib64", "usr/lib64",
    }

    operations: list[dict] = []

    # We read the archive to enumerate files
    import tarfile
    try:
        with tarfile.open(str(hpkg_path), "r:*") as tar:
            for member in tar.getmembers():
                rel = member.name
                if not rel.startswith("data/"):
                    continue
                rel = rel[len("data/"):]
                if not rel:
                    continue

                store_abs = store / rel
                is_runtime = any(
                    rel == pfx or rel.startswith(pfx + "/")
                    for pfx in RUNTIME_PREFIXES
                )

                if is_runtime:
                    profile_abs = paths.hpkg_profiles / paths.profile / rel
                    sys_abs     = paths.root / rel

                    note = ""
                    kind = "link"
                    if sys_abs.exists() and not sys_abs.is_symlink():
                        kind = "shadow"
                        note = "⚠ real file exists at system path"
                    elif sys_abs.is_symlink():
                        kind = "replace"
                        note = f"was → {sys_abs.readlink()}"

                    operations.append({
                        "kind":    kind,
                        "symlink": str(sys_abs),
                        "target":  str(store_abs),
                        "note":    note,
                    })
                else:
                    sys_abs = paths.root / rel
                    kind    = "link"
                    note    = ""
                    if sys_abs.exists() and not sys_abs.is_symlink():
                        kind = "shadow"
                        note = "⚠ real file exists"
                    elif sys_abs.is_symlink():
                        kind = "replace"
                    operations.append({
                        "kind":    kind,
                        "symlink": str(sys_abs),
                        "target":  str(store_abs),
                        "note":    note,
                    })
    except Exception:
        pass

    return operations
