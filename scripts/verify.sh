#!/usr/bin/env bash
# Tests, build, package installation and a run on real scans.
set -eu
REPO="$(cd "$(dirname "$0")/.." && pwd)"
PARENT="$(dirname "$REPO")"

bash "$REPO/scripts/test.sh" 2>&1 | tail -6
bash "$REPO/scripts/build.sh" 2>&1 | tail -3

docker run --rm -v "$PARENT":/work scan2ocr-builder bash -c '
  dpkg -i /work/scan2ocr_0.1.0-1_all.deb >/dev/null
  mkdir -p /work/out
  scan2ocr /work/scan2ocr/samples/*.pdf -o /work/out 2>/dev/null
  for f in /work/out/*.docx; do
    echo "=== $f ==="
    python3 /work/scan2ocr/scripts/dump_docx.py "$f" | head -45
  done
'
