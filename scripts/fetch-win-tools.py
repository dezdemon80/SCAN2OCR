#!/usr/bin/env python3
"""Fetch the Windows helper binaries that the portable build bundles.

The Windows version must stay fully offline and must not require anything to
be installed on the target machine, so the two external tools the pipeline
shells out to are shipped inside the bundle:

    win-tools/poppler/Library/bin/pdftoppm.exe   (+ its DLLs, PDF -> PNG)
    win-tools/pandoc/pandoc.exe                  (HTML -> DOCX)

Sources are pinned by SHA-256, exactly like scripts/fetch-models.py: a silent
upstream change fails the fetch instead of shipping a different binary.
Downloaded zips are kept under win-tools/cache/ (gitignored), so re-runs are
free. Extraction uses the stdlib zipfile only and works on any OS.

Usage:  python scripts/fetch-win-tools.py [--force]
"""
import argparse
import hashlib
import os
import shutil
import sys
import time
import urllib.request
import zipfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WIN_TOOLS = os.path.join(REPO, "win-tools")
CACHE = os.path.join(WIN_TOOLS, "cache")

# Pinned releases (SHA-256 as published by the project's own release API):
#   poppler-windows v26.09.0-0  (MSYS2 build of poppler, pdftoppm + DLLs)
#   pandoc 3.14                 (official Windows x86_64 build)
POPPLER = {
    "url": "https://github.com/oschwartz10612/poppler-windows/releases/"
           "download/v26.09.0-0/Release-26.09.0-0.zip",
    "sha256": "7a6f256a0ddf7536182246a5733331bf4677cbcc34f4663774947ad34556c8d0",
    "min_size": 40_000_000,
}
PANDOC = {
    "url": "https://github.com/jgm/pandoc/releases/download/3.14/"
           "pandoc-3.14-windows-x86_64.zip",
    "sha256": "0144b96e8c7b023fd382ec5ef5bdc475e873f1019d6fa72502492df2c9a94a3b",
    "min_size": 40_000_000,
}


def download(url, dest, min_size, expected_sha, force):
    """Download one zip into the cache and verify size + SHA-256."""
    if os.path.isfile(dest) and not force:
        print("skip (exists): %s" % dest)
        return
    print("GET %s -> %s" % (url, dest))
    tmp = dest + ".part"
    attempts = 3
    for attempt in range(1, attempts + 1):
        digest = hashlib.sha256()
        try:
            with urllib.request.urlopen(url, timeout=120) as response, \
                    open(tmp, "wb") as handle:
                while True:
                    chunk = response.read(1 << 20)
                    if not chunk:
                        break
                    handle.write(chunk)
                    digest.update(chunk)
            size = os.path.getsize(tmp)
            if size < min_size:
                raise SystemExit("%s is only %d bytes" % (dest, size))
            if digest.hexdigest() != expected_sha:
                raise SystemExit(
                    "%s has SHA-256 %s, expected %s — refusing to install it"
                    % (dest, digest.hexdigest(), expected_sha))
            os.replace(tmp, dest)
            print("ok: %s (%d bytes, checksum verified)" % (dest, size))
            return
        except SystemExit:
            raise  # size/checksum verdicts do not improve on a retry
        except Exception as exc:
            if os.path.exists(tmp):
                os.remove(tmp)
            if attempt == attempts:
                raise SystemExit("download failed after %d attempts: %s" % (attempts, exc))
            wait = 10 * attempt
            print("attempt %d failed (%s); retrying in %ds" % (attempt, exc, wait))
            time.sleep(wait)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Download poppler (pdftoppm) and pandoc into win-tools/."
    )
    parser.add_argument("--force", action="store_true",
                        help="re-download even if the tools are already present")
    args = parser.parse_args(argv)

    os.makedirs(CACHE, exist_ok=True)
    poppler_bin = os.path.join(WIN_TOOLS, "poppler", "Library", "bin")
    pandoc_dir = os.path.join(WIN_TOOLS, "pandoc")

    have_poppler = os.path.isfile(os.path.join(poppler_bin, "pdftoppm.exe"))
    have_pandoc = os.path.isfile(os.path.join(pandoc_dir, "pandoc.exe"))
    if have_poppler and have_pandoc and not args.force:
        print("already present: %s" % WIN_TOOLS)
        return 0

    # --- poppler: keep only Library/bin (the exes + their DLLs)
    poppler_zip = os.path.join(CACHE, "Release-26.09.0-0.zip")
    download(POPPLER["url"], poppler_zip, POPPLER["min_size"],
             POPPLER["sha256"], args.force)
    os.makedirs(poppler_bin, exist_ok=True)
    with zipfile.ZipFile(poppler_zip) as zf:
        count = 0
        for member in zf.namelist():
            marker = "Library/bin/"
            if member.endswith("/") or marker not in member:
                continue
            rel = member.split(marker, 1)[1]
            if not rel:
                continue
            dest = os.path.join(poppler_bin, rel)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with zf.open(member) as src, open(dest, "wb") as dst:
                shutil.copyfileobj(src, dst)
            count += 1
    print("poppler: %d files -> %s" % (count, poppler_bin))

    # --- pandoc: the single exe (+ any licence text shipped next to it)
    pandoc_zip = os.path.join(CACHE, "pandoc-3.14-windows-x86_64.zip")
    download(PANDOC["url"], pandoc_zip, PANDOC["min_size"],
             PANDOC["sha256"], args.force)
    os.makedirs(pandoc_dir, exist_ok=True)
    with zipfile.ZipFile(pandoc_zip) as zf:
        for member in zf.namelist():
            base = os.path.basename(member)
            if member.endswith("/"):
                continue
            if base == "pandoc.exe" or (
                    "/" not in member
                    and base.upper().startswith(("LICENSE", "COPYING", "README"))):
                dest = os.path.join(pandoc_dir, base)
                with zf.open(member) as src, open(dest, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                print("pandoc: %s" % base)

    if not os.path.isfile(os.path.join(poppler_bin, "pdftoppm.exe")) \
            or not os.path.isfile(os.path.join(pandoc_dir, "pandoc.exe")):
        raise SystemExit("missing after extraction: pdftoppm.exe or pandoc.exe")
    print("done: %s" % WIN_TOOLS)
    return 0


if __name__ == "__main__":
    sys.exit(main())