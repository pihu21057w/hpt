
# hpkg Commands

## Global options

- `--root <path>`: Use an alternate root directory for all operations (default: `/`).
- `--profile <name>`: Select the environment profile (default: `default`). Used to separate package sets for different build stages or environments.
- `--force`: Force potentially unsafe operations. Applies to all commands.
- When present, hpkg prints a red danger warning because forced execution can break system consistency.

## Core commands

- `help` or `-h`: Show help and usage information.
- `version` or `-v`: Print the current version of hpkg.
- `init`: Initialize the package database in the selected root.
- `guide`: Launch an interactive setup and health check guide.
- `install <pkg.hpkg>` or `-i <pkg.hpkg>`: Install a package archive into the current root/profile.
- `upgrade <pkg.hpkg>` or `-u <pkg.hpkg>`: Upgrade an installed package to a new version.
- `switch <name> <version>`: Repoint an installed package projection to a different version already present in store.
- `compress <pkg.hpkg> [--verify] [--sign]`: Build a package archive from the current directory.
	- `--verify`: Validate the generated archive structure and metadata immediately. If `checksum_sha256` is present, it is verified against the payload checksum.
	- `--sign`: Create a detached signature file `<pkg.hpkg>.sig` using `gpg`.
	- Note: `compress` injects `checksum_sha256` based on the payload checksum of `data/`.
- `remove <name>` or `-r <name>`: Remove an installed package by name.

## Query and inspection

- `list` or `-l`: List all installed packages.
- `search <term>` or `-s <term>`: Search installed packages by name or description.
- `info <name>` or `-I <name>`: Show detailed metadata for a package.
- `files <name>` or `-f <name>`: List all files installed by a package.
- `inspect <pkg.hpkg>` or `-p <pkg.hpkg>`: Show the contents of a package archive without installing.
- `query <path>` or `-q <path>`: Find which package owns a given file path.
- `rdepends <name>` or `-R <name>`: List reverse dependencies (packages that depend on the given package).

## Verification and maintenance

- `verify <name>` or `-V <name>`: Validate all tracked file checksums for a package.
- `audit` or `-A`: Run verification across all installed packages.
- `gc` or `-g`: Remove orphaned package store entries not referenced by DB-tracked files.
- `db <path|status|vacuum>`: Database operations:
	- `path`: Print the path to the current database.
	- `status`: Show package/file/dependency counts.
	- `vacuum`: Run SQLite VACUUM to optimize the database.
- `doctor` or `-d`: Run health checks for the hpkg environment.
- `configure <name>` or `-c <name>`: Run the configure maintainer script for a package.
- `reconfigure <name>` or `-C <name>`: Re-run the configure script for a package.
- `run <name> <script>`: Run a stored maintainer script for a package.
- `completion <shell>`: Print shell completion script for bash, zsh, or fish.

## Package source helpers

- `package init [name]`: Scaffold a new package source tree in the current directory or in `[name]/`. Creates `data/` and a template `metadata.txt`.
- `package verify <archive>`: Verify the archive layout and metadata, and check `checksum_sha256` if present.

## Examples

```bash
# Initialize a new database for a build root and profile
sudo ./hpkg --root /mnt/lfs --profile stage1 init

# Install a package
sudo ./hpkg --root /mnt/lfs --profile stage1 -i gcc-runtime.hpkg

# Query which package owns a file
./hpkg --root /mnt/lfs -q /usr/lib/libgcc_s.so.1

# Search for a package
./hpkg --root /mnt/lfs -s gcc

# Show database status
./hpkg --root /mnt/lfs db status

# Switch to another stored version
sudo ./build/hpkg --root /mnt/lfs switch gcc-runtime 14.2.0

# Verify a package's files
./hpkg --root /mnt/lfs -V gcc-runtime

# Audit all packages
./hpkg --root /mnt/lfs -A

# Run health checks
./hpkg --root /mnt/lfs -d

# Interactive guide
./hpkg --root /mnt/lfs guide

# Garbage collect orphaned store entries
./hpkg --root /mnt/lfs -g

# Build a package archive, verify and sign
./hpkg compress ../pkg-1.0-amd64.hpkg --verify --sign

# Scaffold a new package source tree
./hpkg package init mypkg
```

## Notes

- Active runtime paths are projected using double links (`system -> profile -> store`).
- Profile root is `/hpkg/profiles/<profile>`.
- Baseline system manifest path is `/hpkg/system.txt` and entries should be lowercase.
