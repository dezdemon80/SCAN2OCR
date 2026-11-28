#!/bin/bash
set -e
rm -rf /tmp/scan2ocr-build
cp -a /mnt/c/tmp/scan2ocr /tmp/scan2ocr-build
find /tmp/scan2ocr-build -name '__pycache__' -type d -exec rm -rf {} + 2>/dev/null || true
cd /tmp/scan2ocr-build && dpkg-buildpackage -us -uc -b 2>&1 | tail -5
DEB=$(find /tmp/scan2ocr-build -name '*.deb' -type f)
cp "$DEB" /mnt/c/tmp/scan2ocr/
echo "=== DEB COPIED ==="
ls -lh "$DEB"
