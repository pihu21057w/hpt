# HPT Advanced Features

HyperOS Packaging Tool (HPT) is designed for power users and system administrators. Beyond simple package installation, it offers advanced features for system management.

## 1. System Snapshots (Time Machine)
HPT can capture the exact state of all installed packages and restore them later. This is perfect before making risky changes or testing new software.

- `hpt snapshot save <name>`: Save current state.
- `hpt snapshot list`: List all snapshots.
- `hpt snapshot restore <name>`: Revert system to that state.
- `hpt rollback`: Interactive restoration.

## 2. Manifest Deployment
Define your entire system's desired package set in a text file (manifest) and deploy it. HPT will calculate the diff and perform all necessary installs/removals to match the manifest.

- `hpt deploy /path/to/manifest.txt`: Sync system to manifest.
- `--keep-extra`: Keep packages not mentioned in the manifest.

## 3. Package Pinning (Hold)
Prevent specific packages from being upgraded or removed during bulk operations like `upgrade` or `autoremove`.

- `hpt hold <package>`: Lock a package version.
- `hpt unhold <package>`: Unlock it.

## 4. Advanced Listing and Searching
HPT provides powerful tools to find and organize packages.

- `hpt list --installed`: List what's on your system.
- `hpt list --available`: See what's in the repos.
- `hpt list --manual`: List only packages you explicitly installed.
- `hpt list --auto`: List dependencies installed automatically.
- `hpt search <term> --sort size --reverse`: Find largest packages.
- `hpt search <term> --section editors`: Filter by section.

## 5. System Auditing
Verify the integrity of every file on your system against the package database.

- `hpt verify <package>`: Check one package.
- `hpt audit`: Full system integrity check.

## 6. Smart Garbage Collection
HPT tracks which packages were installed as dependencies and can automatically remove them when they are no longer needed.

- `hpt autoremove`: Clean up unused dependencies.
- `hpt clean`: Clear the download cache to save space.

## 7. OS Version Targeting
HPT reads `/etc/os-version` and can filter packages that are compatible with your specific system version, ensuring stability during upgrades.
