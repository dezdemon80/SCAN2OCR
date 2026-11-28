#!/usr/bin/env python3
"""Fetch the recognition model files for scan2ocr.

The ONNX weights are tracked with Git LFS, so a normal clone plus ``git lfs pull``
already provides them. This script exists for environments without Git LFS: it
downloads the same artifacts from Hugging Face and installs them under the
project's ``models/`` directory using the names the application expects.

Source repository: metrika-labs/PP-OCRv6_medium_rec_cyrillic_onnx
  inference.onnx -> models/rec_ru.onnx
  inference.yml  -> models/rec_ru.yml

``models/rec_ru.txt`` is not downloaded: it is the character dictionary exported
from ``inference.yml``, and the ONNX export already embeds a "character" metadata
block that rapidocr prefers at runtime.

Usage:
    python scripts/fetch-models.py [--force]
"""
import argparse
import os
import sys
import urllib.request

REPO_ID = "metrika-labs/PP-OCRv6_medium_rec_cyrillic_onnx"
BASE_URL = "https://huggingface.co/" + REPO_ID + "/resolve/main/"

# (remote file, local file name, expected minimum size in bytes)
FILES = (
    ("inference.onnx", "rec_ru.onnx", 50_000_000),
    ("inference.yml", "rec_ru.yml", 1_000),
)

MODELS_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "models"
)


def fetch(remote, local, min_size, force):
    """Download one file from Hugging Face into the models directory."""
    dest = os.path.join(MODELS_DIR, local)
    if os.path.isfile(dest) and not force:
        print("skip (exists): %s" % dest)
        return 0
    url = BASE_URL + remote
    print("GET %s -> %s" % (url, dest))
    with urllib.request.urlopen(url) as response, open(dest, "wb") as handle:
        while True:
            chunk = response.read(1 << 20)
            if not chunk:
                break
            handle.write(chunk)
    size = os.path.getsize(dest)
    if size < min_size:
        raise SystemExit(
            "downloaded %s is only %d bytes, expected at least %d"
            % (local, size, min_size)
        )
    print("ok: %s (%d bytes)" % (local, size))
    return size


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--force", action="store_true", help="overwrite existing model files"
    )
    args = parser.parse_args(argv)

    os.makedirs(MODELS_DIR, exist_ok=True)
    total = 0
    for remote, local, min_size in FILES:
        total += fetch(remote, local, min_size, args.force)
    print("done: %d bytes in %s" % (total, MODELS_DIR))
    return 0


if __name__ == "__main__":
    sys.exit(main())
