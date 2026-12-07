"""PyInstaller entry point for the scan2ocr console executable.

Kept separate from the installed-tree launchers (scan2ocr.launch_cli) so the
frozen bundle boots straight into the CLI, without the sys.path juggling the
Debian wrappers need.
"""
import sys

from scan2ocr.cli import main

if __name__ == "__main__":
    sys.exit(main())