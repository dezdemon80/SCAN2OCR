#!/usr/bin/env python3
"""Download every Python dependency as a prebuilt cp311 Linux wheel.

Astra Linux SE 1.8 is Debian bookworm and its system python3 is 3.11;
on Astra 1.7 SE (Debian buster, python3 3.7.3) its own repository provides
Python 3.11 (idle-python3.11 / libpython3.11, x86-64). Either way the
interpreter matches these cp311 wheels. The .deb embeds their unpacked
contents under /usr/share/scan2ocr/vendor and the launchers put that
directory on sys.path, so the installed application needs no pip and no
network access at all.

Run on any machine with network access, BEFORE building the package:

    python3 scripts/fetch-models.py
    python3 scripts/fetch-wheels.py        # this script
    python3 scripts/vendor-wheels.py       # unpack wheels/ -> vendor/

Buster's glibc is 2.28 and bookworm's 2.36, so manylinux_2_17
(== manylinux2014) and manylinux_2_28 wheels load on both; cp311 matches
the Astra 3.11 runtime.
"""
import argparse
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(HERE)
WHEELS_DIR = os.path.join(PROJECT_ROOT, "wheels")

# Wheels must match the *target* interpreter, not the build host's:
# CPython 3.11 ABI, Linux x86-64, glibc >= 2.17 (buster has 2.28).
BASE_ARGS = [
    "--only-binary=:all:",
    "--python-version", "3.11",
    "--implementation", "cp",
    "--abi", "cp311",
]
PLATFORM_TAGS = ["manylinux_2_17_x86_64", "manylinux_2_28_x86_64"]


def download(platform_tags):
    cmd = [sys.executable, "-m", "pip", "download",
           "-r", os.path.join(PROJECT_ROOT, "requirements.txt"),
           "-d", WHEELS_DIR] + BASE_ARGS
    for tag in platform_tags:
        cmd += ["--platform", tag]
    print(" ".join(cmd))
    return subprocess.call(cmd)


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--force", action="store_true",
                   help="delete wheels/ and re-download everything")
    args = p.parse_args()

    if args.force and os.path.isdir(WHEELS_DIR):
        import shutil
        shutil.rmtree(WHEELS_DIR)
    os.makedirs(WHEELS_DIR, exist_ok=True)

    # pip accepts repeated --platform flags (pip >= 23); fall back to one
    # tag at a time on older pip, where the flag may only take the last value.
    if download(PLATFORM_TAGS) != 0:
        ok = True
        for tag in PLATFORM_TAGS:
            if download([tag]) != 0:
                ok = False
        if not ok:
            sys.exit("download failed: check network access and pins")

    count = len([n for n in os.listdir(WHEELS_DIR) if n.endswith(".whl")])
    print("wheels/: %d .whl files in %s" % (count, WHEELS_DIR))
    print("next step: python3 scripts/vendor-wheels.py")


if __name__ == "__main__":
    main()
