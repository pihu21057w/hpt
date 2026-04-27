# HPT Documentation

Welcome to the documentation for the HyperOS Packaging Tool (HPT).

## Navigation

- [User Guide (README.md)](../README.md): General usage and CLI overview.
- [Advanced Features](FEATURES.md): Detailed look at snapshots, deployment, and auditing.
- [Repository Setup Guide](../REPO_SETUP.md): How to host your own package repository.
- [Command Reference](../commands.md): Full list of available commands.

## Architecture

HPT is a Python-based frontend that interacts with the `hpkg` core system. It manages:
- Remote repository synchronization (HTTP/S).
- Dependency resolution (Topological sorting).
- Local state database (SQLite).
- Transaction history and snapshots.
- UI rendering (Rich-based terminal interface).

## Configuration

Main configuration file: `/etc/hpt/hpt.conf`
Repository sources: `/etc/hpt/sources.list` and `/etc/hpt/sources.d/*.list`
Local state: `/var/lib/hpt/`
Package cache: `/var/cache/hpt/archives/`
