#!/usr/bin/env python3
"""Installed-tree entry point for the Tkinter GUI.

Same path bootstrap as launch_cli.py; run by /usr/bin/scan2ocr-gui.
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

from scan2ocr.gui import main  # noqa: E402

main()
