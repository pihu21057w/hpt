"""
HPT Dependency Resolver.

Implements a recursive topological dependency resolver that:
  1. Reads metadata fields: pre_depends, required, recommends, suggests, conflicts, breaks, replaces
  2. Checks what is already installed (via hpkg list)
  3. Builds an ordered install plan (topological sort, pre_depends first)
  4. Detects conflicts and version constraints
  5. Separates optional suggests from mandatory deps
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from hpt.repo import RemotePackage
from hpt.hpkg import PackageMeta


# ── Version constraint parsing ─────────────────────────────────────────────

_CONSTRAINT_RE = re.compile(
    r"^(?P<name>[a-zA-Z0-9_+\-.]+)"
    r"(?:\s*\((?P<op>[><=!]+)\s*(?P<ver>[^\)]+)\))?$"
)


@dataclass
class PkgRef:
    """A package reference, optionally with a version constraint."""
    name: str
    op:   str = ""      # ">=", "<=", "=", ">", "<", "!="
    ver:  str = ""      # required version string

    @classmethod
    def parse(cls, spec: str) -> "PkgRef":
        spec = spec.strip()
        m = _CONSTRAINT_RE.match(spec)
        if not m:
            return cls(name=spec)
        return cls(
            name=m.group("name"),
            op=m.group("op") or "",
            ver=m.group("ver") or "",
        )

    def satisfied_by(self, installed_version: str) -> bool:
        """Check if installed_version satisfies this constraint."""
        if not self.op or not self.ver:
            return True
        try:
            from packaging.version import Version
            iv = Version(installed_version)
            rv = Version(self.ver)
        except Exception:
            # Fallback: string comparison
            iv = installed_version   # type: ignore[assignment]
            rv = self.ver            # type: ignore[assignment]
        mapping = {
            ">=": iv >= rv,
            "<=": iv <= rv,
            ">":  iv > rv,
            "<":  iv < rv,
            "=":  iv == rv,
            "==": iv == rv,
            "!=": iv != rv,
        }
        return mapping.get(self.op, True)


def _split_deps(csv: str) -> list[PkgRef]:
    if not csv:
        return []
    refs: list[PkgRef] = []
    for part in csv.split(","):
        part = part.strip()
        # Handle OR deps (pkg-a | pkg-b) — take first alternative
        alternatives = [p.strip() for p in part.split("|")]
        refs.append(PkgRef.parse(alternatives[0]))
    return refs


# ── Resolution result ──────────────────────────────────────────────────────

@dataclass
class ResolvedPlan:
    # Ordered list of packages to install (pre_depends first, topological)
    to_install:   list[RemotePackage]  = field(default_factory=list)
    # Packages that are already installed but need upgrade
    to_upgrade:   list[dict]           = field(default_factory=list)
    # Explicitly removed to resolve conflicts
    to_remove:    list[str]            = field(default_factory=list)
    # Suggested (optional) packages
    suggested:    list[RemotePackage]  = field(default_factory=list)
    # Recommended packages (installed by default, user can skip)
    recommended:  list[RemotePackage]  = field(default_factory=list)
    # Conflict errors (package name → reason)
    conflicts:    dict[str, str]       = field(default_factory=dict)
    # Already satisfied (installed + version ok)
    satisfied:    list[str]            = field(default_factory=list)


# ── Resolver ───────────────────────────────────────────────────────────────

class DependencyResolver:
    """
    Recursive dependency resolver.

    Parameters
    ----------
    remote_index:    {name -> RemotePackage}  from repo.build_remote_index()
    installed:       {name -> PackageMeta}    from hpkg.get_installed_map()
    held:            set of package names that must not be changed
    """

    def __init__(
        self,
        remote_index: dict[str, RemotePackage],
        installed:    dict[str, PackageMeta],
        held:         set[str] | None = None,
    ):
        self._remote   = remote_index
        self._inst     = installed
        self._held     = held or set()

        # Working state during resolution
        self._visiting:  set[str] = set()   # cycle detection
        self._queued:    set[str] = set()   # already decided to install

        self._plan = ResolvedPlan()

    def resolve(self, names: list[str]) -> ResolvedPlan:
        """
        Resolve a list of top-level package names into a full install plan.
        """
        for name_spec in names:
            ref = PkgRef.parse(name_spec)
            self._resolve_one(ref, is_top_level=True)
        return self._plan

    def _resolve_one(
        self,
        ref:          PkgRef,
        is_top_level: bool = False,
        from_pre:     bool = False,
    ) -> None:
        name = ref.name

        # Already visited this name in this pass → cycle guard
        if name in self._visiting:
            return
        self._visiting.add(name)

        try:
            # Check if already installed
            if name in self._inst:
                inst_ver = self._inst[name].get("version", "")
                if ref.satisfied_by(inst_ver):
                    if name not in self._plan.satisfied:
                        self._plan.satisfied.append(name)
                    return
                # Installed but wrong version → need upgrade
                remote = self._remote.get(name)
                if remote:
                    self._plan.to_upgrade.append({
                        "name":        name,
                        "old_version": inst_ver,
                        "version":     remote.version,
                        "size_str":    remote.size_str,
                        "repo":        remote.repo_label,
                    })
                    self._queued.add(name)
                return

            # Already queued for install
            if name in self._queued:
                return

            # Look up in remote index
            remote = self._remote.get(name)
            if remote is None:
                if is_top_level:
                    raise ResolutionError(
                        f"Package [hpt.pkg]{name}[/hpt.pkg] not found in any repository."
                    )
                self._plan.conflicts[name] = f"Dependency '{name}' not found in repositories"
                return

            # Check conflicts declared by the remote package
            self._check_conflicts(remote)
            if name in self._plan.conflicts:
                return

            # Check version constraint
            if not ref.satisfied_by(remote.version):
                self._plan.conflicts[name] = (
                    f"Available version {remote.version} does not satisfy "
                    f"{ref.op} {ref.ver}"
                )
                return

            # Hold check
            if name in self._held:
                self._plan.conflicts[name] = f"Package '{name}' is held"
                return

            self._queued.add(name)

            # ── Recurse into pre_depends first ────────────────────────────
            meta = remote.meta
            for dep in _split_deps(meta.get("pre_depends", "") or meta.get("pre-depends", "")):
                self._resolve_one(dep, from_pre=True)

            # ── Then required / depends ───────────────────────────────────
            for dep in _split_deps(meta.get("required", "") or meta.get("depends", "")):
                self._resolve_one(dep)

            # ── Recommends (queued separately, included by default) ───────
            for dep in _split_deps(meta.get("recommends", "")):
                if dep.name not in self._inst and dep.name not in self._queued:
                    rec_remote = self._remote.get(dep.name)
                    if rec_remote and rec_remote not in self._plan.recommended:
                        self._plan.recommended.append(rec_remote)

            # ── Suggests (optional, not auto-installed) ───────────────────
            for dep in _split_deps(meta.get("suggests", "")):
                if dep.name not in self._inst and dep.name not in self._queued:
                    sug_remote = self._remote.get(dep.name)
                    if sug_remote and sug_remote not in self._plan.suggested:
                        self._plan.suggested.append(sug_remote)

            # ── Add this package to install list ──────────────────────────
            # Insert BEFORE its dependents (pre_depends are already inserted)
            if remote not in self._plan.to_install:
                self._plan.to_install.append(remote)

        finally:
            self._visiting.discard(name)

    def _check_conflicts(self, remote: RemotePackage) -> None:
        """Check if remote package conflicts with already-installed packages."""
        meta = remote.meta
        for dep in _split_deps(meta.get("conflicts", "")):
            if dep.name in self._inst:
                self._plan.conflicts[remote.name] = (
                    f"Conflicts with installed package '{dep.name}' "
                    f"{self._inst[dep.name].get('version','')}"
                )
        for dep in _split_deps(meta.get("breaks", "")):
            if dep.name in self._inst:
                inst_ver = self._inst[dep.name].get("version", "")
                if dep.satisfied_by(inst_ver):
                    self._plan.conflicts[remote.name] = (
                        f"Would break installed package '{dep.name}' {inst_ver}"
                    )


class ResolutionError(Exception):
    pass


# ── Topological sort helper ────────────────────────────────────────────────

def topological_sort(
    packages:     list[RemotePackage],
    remote_index: dict[str, RemotePackage],
) -> list[RemotePackage]:
    """
    Given a flat list of packages to install, return them in dependency-first order.
    pre_depends → required → package itself.
    Uses DFS with cycle detection.
    """
    order:    list[RemotePackage] = []
    visited:  set[str]            = set()
    in_stack: set[str]            = set()
    name_map: dict[str, RemotePackage] = {p.name: p for p in packages}

    def visit(pkg: RemotePackage) -> None:
        if pkg.name in in_stack:
            return  # cycle — skip
        if pkg.name in visited:
            return
        in_stack.add(pkg.name)
        # visit all deps first
        meta = pkg.meta
        for dep_str in (
            _split_deps(meta.get("pre_depends","") or meta.get("pre-depends","")) +
            _split_deps(meta.get("required","") or meta.get("depends",""))
        ):
            dep_pkg = name_map.get(dep_str.name)
            if dep_pkg:
                visit(dep_pkg)
        in_stack.discard(pkg.name)
        visited.add(pkg.name)
        order.append(pkg)

    for pkg in packages:
        visit(pkg)

    return order


# ── Auto-remove helper ─────────────────────────────────────────────────────

def find_orphaned(
    installed:    dict[str, PackageMeta],
    auto_installed: set[str],
    remote_index: dict[str, RemotePackage],
) -> list[str]:
    """
    Identify auto-installed packages that are no longer required by any
    manually-installed package.

    Returns list of orphaned package names.
    """
    # Build set of all packages that are required (transitively) by manual installs
    manual = {n for n in installed if n not in auto_installed}
    needed: set[str] = set()

    def collect_deps(name: str) -> None:
        if name in needed:
            return
        needed.add(name)
        # Check remote index for dep info (more complete than installed metadata)
        meta_src = remote_index.get(name)
        meta: dict = meta_src.meta if meta_src else {}
        if not meta:
            # Fallback to installed metadata
            inst = installed.get(name)
            if inst:
                meta = dict(inst)
        for dep in (
            _split_deps(meta.get("pre_depends","") or meta.get("pre-depends","")) +
            _split_deps(meta.get("required","") or meta.get("depends",""))
        ):
            if dep.name in installed:
                collect_deps(dep.name)

    for pkg_name in manual:
        collect_deps(pkg_name)

    orphans = [
        name for name in auto_installed
        if name in installed and name not in needed
    ]
    return orphans
