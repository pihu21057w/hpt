# HyperOS Repository Setup Guide

Hosting an HPT repository is simple and only requires a standard web server (Nginx, Apache, etc.).

## 1. Directory Structure

Your repository should follow this structure on your server:

```text
/repo-root/
├── info.txt           # Repo metadata
├── list-1.txt         # Package index (mandatory)
├── list-2.txt         # Optional additional indexes
└── packages-1/        # Folder containing .hpkg files
    ├── vim-9.1-x86_64.hpkg
    └── nano-7.2-x86_64.hpkg
```

---

## 2. The `info.txt` File

This file identifies your repository to users.

```text
name: HyperOS Official Stable
version: 1.0
release: stable
url: https://mirrors.hyperos.org/repo/stable
maintainer: HyperOS Core Team <dev@hyperos.org>
description: Official stable packages for HyperOS.
```

---

## 3. The `list-N.txt` Files (The Index)

HPT supports two formats for index files.

### A. Simple Format (Quickest)
Just `PackageName - Path`. HPT will try to guess the version from the filename.

```text
vim - packages-1/vim-9.1-x86_64.hpkg
nano - packages-1/nano-7.2-x86_64.hpkg
```

### B. Block Format (Recommended)
Provides full metadata including **SHA256 for security**, size, and descriptions. Blocks are separated by empty lines.

```text
name: vim
version: 9.1
architecture: x86_64
description: Vi IMproved text editor
section: editors
category: Utilities
size: 3145728
sha256: 3af9... (full hash)
filename: packages-1/vim-9.1-x86_64.hpkg
maintainer: HyperOS Devs
os_version: 1.0.0
homepage: https://www.vim.org
license: Vim
provides: editor
conflicts: vim-tiny
replaces: vi
required: libncurses, zlib

name: nano
version: 7.2
...
```

---

## 4. Security: Checksums

When using the **Block Format**, always include `sha256`. HPT will automatically:
1. Download the file.
2. Calculate its SHA256 hash.
3. Compare it to the one in the index.
4. Abort if they don't match, preventing corrupted or malicious downloads.

---

## 5. Deployment

1. Place your `.hpkg` files in a folder (e.g., `packages-1/`).
2. Generate your `list-1.txt` using a script or manually.
3. Upload everything to your web server.
4. Users add your URL to `/etc/hpt/sources.d/myrepo.list`:
   ```text
   https://mirrors.hyperos.org/repo/stable MyRepo
   ```
5. Users run `hpt sync` to start using your repository.

---

## 6. Automation Tip (Server Side)

You can use this simple Python snippet to generate a `list-1.txt` from a directory of `.hpkg` files:

```python
import hashlib
import os

repo_path = "./packages-1"
with open("list-1.txt", "w") as f:
    for filename in os.listdir(repo_path):
        if filename.endswith(".hpkg"):
            name = filename.split("-")[0]
            # In a real scenario, you'd extract metadata.txt from inside the .hpkg
            # Here we just generate the SHA256 and path:
            path = f"packages-1/{filename}"
            with open(os.path.join(repo_path, filename), "rb") as pkg:
                sha = hashlib.sha256(pkg.read()).hexdigest()
            
            f.write(f"name: {name}\n")
            f.write(f"filename: {path}\n")
            f.write(f"sha256: {sha}\n\n")
```
