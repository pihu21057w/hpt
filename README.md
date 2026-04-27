# HPT — HyperOS Packaging Tool

**hpt** is a modern, production-grade high-level frontend for the `hpkg` package manager.  
It brings `apt`-style workflows to HyperOS with beautiful terminal output, parallel downloads, dependency resolution, atomic snapshots, and manifest-based deployments.

---

## Quick Start

```bash
# Run directly from source (no install needed)
./hpt.py --help

# Or install globally
python3 -m pip install -e .
hpt --help
```

---

## Command Reference

| Command | apt equivalent | Description |
|---|---|---|
| `hpt sync` | `apt update` | Download repository indexes from all configured sources |
| `hpt update` | `apt update` | Alias for `sync` |
| `hpt get <pkg>` | `apt install` | Resolve, download, and install packages |
| `hpt install <pkg>` | `apt install` | Alias for `get` |
| `hpt remove <pkg>` | `apt remove` | Remove installed packages |
| `hpt upgrade` | `apt upgrade` | Upgrade all installed packages |
| `hpt search <term>` | `apt search` | Search local index by name or description |
| `hpt info <pkg>` | `apt show` | Show full package metadata |
| `hpt list` | `apt list` | List installed packages |
| `hpt autoremove` | `apt autoremove` | Remove orphaned dependency packages + store GC |
| `hpt clean` | `apt clean` | Clear download cache |
| `hpt hold <pkg>` | `apt-mark hold` | Prevent package from being upgraded/removed |
| `hpt unhold <pkg>` | `apt-mark unhold` | Remove hold |
| `hpt verify <pkg>` | — | Verify file checksums for a package |
| `hpt audit` | — | Verify all installed packages |
| `hpt files <pkg>` | `dpkg -L` | List files owned by a package |
| `hpt sources` | — | List configured package sources |
| `hpt history` | — | Show transaction history |
| `hpt snapshot save <name>` | — | Save a system snapshot |
| `hpt snapshot restore <name>` | — | Restore to a snapshot |
| `hpt snapshot list` | — | List all snapshots |
| `hpt snapshot delete <name>` | — | Delete a snapshot |
| `hpt rollback` | — | Interactively choose & restore a snapshot |
| `hpt deploy [manifest]` | — | Make system match a manifest file exactly |

---

## Repository Configuration

Add sources to `/etc/hpt/sources.d/*.list`:

```
https://packages.hyperos.example.com/stable  HyperOS-Stable
https://packages.hyperos.example.com/testing HyperOS-Testing
```

### Remote Repository Structure

```
<repo-root>/
├── info.txt           # Repository metadata (name, version, etc.)
├── list-1.txt         # Package index (block or simple format)
├── list-2.txt         # Additional index shard
└── packages-1/        # .hpkg archives
    ├── vim-9.1-x86_64.hpkg
    └── ...
```

**`info.txt` format:**
```
name: HyperOS Main
version: 1.0
release: stable
url: https://packages.hyperos.example.com/stable
```

**`list-N.txt` simple format:**
```
vim - packages-1/vim-9.1-x86_64.hpkg
nano - packages-1/nano-7.2-x86_64.hpkg
```

**`list-N.txt` block format** (richer metadata):
```
name: vim
version: 9.1
architecture: x86_64
description: Vi IMproved, a highly configurable text editor
size: 3145728
filename: packages-1/vim-9.1-x86_64.hpkg
required: libncurses
suggests: ctags,vim-doc

name: nano
version: 7.2
...
```

---

## Unique Features

### Atomic System Snapshots
```bash
hpt snapshot save before-big-upgrade
# ... do stuff ...
hpt snapshot restore before-big-upgrade
```

Snapshots record the exact `{name → version}` of every installed package.  
Restoring runs `hpkg switch` for each package — no re-downloads needed if versions are still in the store.

### Dry-Run Simulation
```bash
hpt get vim --simulate
```
Shows exactly which symlinks would be created/replaced in `/usr/bin`, without touching the system.

### Parallel Downloads
HPT uses a thread pool (default: 4 workers) to download `.hpkg` files simultaneously with a live progress bar — unlike traditional apt's serial downloads.

### Manifest Deploy
```bash
hpt deploy /hpkg/system.txt
```
Reads a manifest of `pkgname` or `pkgname=version` entries and ensures the system matches exactly — installs missing, removes extras, switches versions.

### Transaction History
```bash
hpt history
```
Full audit log of every install, remove, upgrade, rollback and deploy operation.

---

## Global Options

```
--root <path>     Alternate filesystem root (for chroots, LFS builds, etc.)
--profile <name>  hpkg profile name (default: "default")
-y / --yes        Skip all confirmation prompts
```

---

## Files & Paths

| Path | Purpose |
|---|---|
| `/etc/hpt/sources.list` | Primary sources file |
| `/etc/hpt/sources.d/*.list` | Additional source files |
| `/etc/hpt/hpt.conf` | HPT configuration |
| `/var/cache/hpt/archives/` | Downloaded .hpkg cache |
| `/var/lib/hpt/hpt.db` | HPT state database (SQLite) |
| `/var/lib/hpt/lists/` | Cached remote index files |
| `/var/lib/hpt/snapshots/` | (Reserved; snapshots stored in DB) |

---

## Dependency Resolution

HPT implements a recursive topological dependency resolver:

1. Reads `pre_depends` → resolved first (strict ordering)
2. Reads `required` / `depends` → resolved depth-first
3. Reads `recommends` → installed by default (user can skip)
4. Reads `suggests` → presented as optional (user confirms)
5. Detects `conflicts` / `breaks` → aborts with clear error
6. Detects version constraint satisfaction `(>= 1.2)`, `(= 3.0)`, etc.
7. Topological sort ensures dependencies install before dependents

---

## Development

```bash
# Run from source
python3 hpt.py <command>

# Or via module
python3 -m hpt.cli <command>
```
