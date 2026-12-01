#!/usr/bin/env python3
"""Installed-tree entry point for the command line tool.

Run by /usr/bin/scan2ocr (an sh wrapper) with the interpreter from Astra's
own repository (python3.11 via idle-python3.11). This script owns the
import path: the vendored third-party wheels live in ``<app>/vendor``,
unpacked by scripts/vendor-wheels.py at package build time.
"""
import os
import sys

PKG_DIR = os.path.dirname(os.path.abspath(__file__))   # <app>/scan2ocr
APP_DIR = os.path.dirname(PKG_DIR)                     # /usr/share/scan2ocr
VENDOR_DIR = os.path.join(APP_DIR, "vendor")

sys.path.insert(0, PKG_DIR)
sys.path.insert(0, APP_DIR)
if os.path.isdir(VENDOR_DIR):
    sys.path.insert(0, VENDOR_DIR)

from scan2ocr.cli import main  # noqa: E402

sys.exit(main())
