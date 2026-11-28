#!/usr/bin/env bash
# Tests in Docker: unit + integration with Tesseract (rus).
set -eu
REPO="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO"

docker build -t scan2ocr-builder docker
docker run --rm -v "$REPO":/build scan2ocr-builder bash -c \
  "PYTHONPATH=/build/src python3 -m unittest discover -s /build/tests -p 'test_units.py' -v && \
   PYTHONPATH=/build/src python3 -m unittest discover -s /build/tests -p 'test_pipeline.py' -v"
