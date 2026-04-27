#!/usr/bin/env python3
"""
hpt — HyperOS Packaging Tool
Launcher script. Install this to /usr/local/bin/hpt or run directly.
"""
import sys
import os

# Allow running from source tree without installing
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from hpt.cli import main

if __name__ == "__main__":
    main()
