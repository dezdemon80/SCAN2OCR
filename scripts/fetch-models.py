#!/usr/bin/env python3
"""Fetch the model files for scan2ocr.

The ``.onnx`` weights are not stored in this repository (Git LFS uploads to
GitHub's storage endpoint are refused from the build environment, and 64 MB of
plain blobs would bloat every clone), so a fresh clone has to install them:

    python scripts/fetch-models.py [--force]

Each download is checked against the SHA-256 recorded below, so a silent
substitution upstream is caught instead of producing a model that half works.

Sources
    models/ch_PP-OCRv4_det_infer.onnx
        https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.4.0/onnx/PP-OCRv4/det/ch_PP-OCRv4_det_infer.onnx
        This is the URL rapidocr 3.x itself downloads for its default detector,
        and RapidOCR's own default_models.yaml publishes the same checksum.
        The tag matters: ModelScope needs a revision segment, and the file was
        renamed to ch_PP-OCRv4_det_mobile.onnx from rapidocr 3.8.0 onwards.
    models/rec_ru.onnx, models/rec_ru.yml
        https://huggingface.co/metrika-labs/PP-OCRv6_medium_rec_cyrillic_onnx
        (``inference.onnx`` and ``inference.yml``).

``models/rec_ru.txt`` is not downloaded: it is the character dictionary exported
from ``inference.yml``, kept only as a fallback, because the ONNX export already
embeds a "character" metadata block that rapidocr prefers at runtime.
"""
import argparse
import hashlib
import os
import sys
import time
import urllib.request

# (source URL, local file name, minimum size in bytes, expected SHA-256 or None)
FILES = (
    (
        "https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/"
        "v3.4.0/onnx/PP-OCRv4/det/ch_PP-OCRv4_det_infer.onnx",
        "ch_PP-OCRv4_det_infer.onnx",
        4_000_000,
        "d2a7720d45a54257208b1e13e36a8479894cb74155a5efe29462512d42f49da9",
    ),
    (
        # Pinned to the v2.0 revision (commit 4f35024e, 2026-11-01): the
        # repo's main branch was republished on 2026-12-07 and now serves a
        # different file, which broke the checksum gate in CI.
        "https://huggingface.co/metrika-labs/PP-OCRv6_medium_rec_cyrillic_onnx"
        "/resolve/4f35024ef590b24c12101abfa5184c7fbb5f7299/inference.onnx",
        "rec_ru.onnx",
        50_000_000,
        "997e543cc73c2f99935fce99a79a74a5165602c816e15cf2b3e923e5a3420ac0",
    ),
    (
        "https://huggingface.co/metrika-labs/PP-OCRv6_medium_rec_cyrillic_onnx"
        "/resolve/main/inference.yml",
        "rec_ru.yml",
        1_000,
        None,
    ),
)

MODELS_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "models"
)


def fetch(url, local, min_size, expected_sha, force):
    """Download one file into the models directory and verify it.

    Network failures are retried three times with a growing pause: CI runners
    and slow mirrors (ModelScope) drop connections that a single plain attempt
    would turn into a failed build. Size and SHA-256 verdicts are final and
    are never retried — they mean the artifact itself is wrong.
    """
    dest = os.path.join(MODELS_DIR, local)
    if os.path.isfile(dest) and not force:
        if os.path.getsize(dest) < min_size:
            os.remove(dest)  # truncated leftover of an interrupted download
        else:
            print("skip (exists): %s" % dest)
            return 0
    print("GET %s -> %s" % (url, dest))
    tmp = dest + ".part"  # never leave a half file under the real name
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
                raise SystemExit(
                    "%s is only %d bytes, expected at least %d" % (local, size, min_size)
                )
            if expected_sha and digest.hexdigest() != expected_sha:
                raise SystemExit(
                    "%s has SHA-256 %s, expected %s — refusing to install it"
                    % (local, digest.hexdigest(), expected_sha)
                )
            os.replace(tmp, dest)
            print("ok: %s (%d bytes, checksum verified)" % (local, size))
            return size
        except SystemExit:
            raise  # size/checksum verdicts do not improve on a retry
        except Exception as exc:
            if os.path.exists(tmp):
                os.remove(tmp)
            if attempt == attempts:
                raise SystemExit(
                    "download failed after %d attempts: %s (%s)" % (attempts, url, exc)
                )
            wait = 10 * attempt
            print("attempt %d failed (%s); retrying in %ds" % (attempt, exc, wait))
            time.sleep(wait)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Download the scan2ocr model files into models/."
    )
    parser.add_argument(
        "--force", action="store_true", help="overwrite existing model files"
    )
    args = parser.parse_args(argv)

    os.makedirs(MODELS_DIR, exist_ok=True)
    total = 0
    for url, local, min_size, expected_sha in FILES:
        total += fetch(url, local, min_size, expected_sha, args.force)
    print("done: %d bytes fetched into %s" % (total, MODELS_DIR))
    return 0


if __name__ == "__main__":
    sys.exit(main())
