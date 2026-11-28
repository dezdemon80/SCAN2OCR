#!/usr/bin/env bash
# Building the .deb package in Docker (run this inside WSL).
# Sources are copied into the container, because files mounted from C:\ get
# 777, and dpkg-deb refuses to build the package.
set -eu
REPO="$(cd "$(dirname "$0")/.." && pwd)"
PARENT="$(dirname "$REPO")"
NAME="$(basename "$REPO")"

docker build -t scan2ocr-builder "$REPO/docker"
docker run --rm -v "$PARENT":/work scan2ocr-builder bash -c \
  "cp -a /work/$NAME /build-src && cd /build-src && dpkg-buildpackage -us -uc -b && cp /*.deb /*.changes /work/ 2>/dev/null || true"

echo "Built artifacts:"
ls -1 "$PARENT"/scan2ocr_* 2>/dev/null || echo "none found"
