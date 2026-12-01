#!/bin/sh
# Install SCAN2OCR on Astra Linux 1.7 SE without any dpkg tooling: copies the
# prepared tree (with models/ and vendor/ already filled) exactly where the
# .deb would put it. Run as root from the source tree:
#   sudo sh scripts/install-astra.sh
set -e

APP=/usr/share/scan2ocr

[ "$(id -u)" = 0 ] || { echo "run as root: sudo sh scripts/install-astra.sh"; exit 1; }

command -v python3.11 >/dev/null 2>&1 || {
    echo "python3.11 not found. On Astra 1.7 SE enable the additional packages"
    echo "repository (Astra wiki) then: sudo apt install python3.11"
    exit 1
}
command -v pdftoppm >/dev/null 2>&1 || echo "warning: pdftoppm missing (apt install poppler-utils)"
command -v pandoc   >/dev/null 2>&1 || echo "warning: pandoc missing (apt install pandoc)"

cd "$(dirname "$0")/.."

for f in models/ch_PP-OCRv4_det_infer.onnx models/rec_ru.onnx; do
    test -f "$f" || {
        echo "$f missing: run 'python3 scripts/fetch-models.py' first"
        echo "  (stdlib-only script, any python3 works; if this host is offline,"
        echo "  copy models/*.onnx from a machine that already has them"
        echo "  and verify with: sha256sum models/*.onnx)"
        exit 1
    }
done
test -d vendor || {
    echo "vendor/ missing: run 'python3 scripts/fetch-wheels.py && python3 scripts/vendor-wheels.py' first"
    exit 1
}

rm -rf "$APP"
mkdir -p "$APP"
cp -R src/scan2ocr "$APP/scan2ocr"
cp -R models "$APP/models"
cp -R vendor "$APP/vendor"
find "$APP" -name "__pycache__" -type d -exec rm -rf {} + 2>/dev/null || true

# Strip CR before installing: files edited on a Windows working tree
# (core.autocrlf) may still carry \r, and `/bin/sh\r` in a shebang makes
# the kernel reject the interpreter ("bad interpreter: No such file").
strip_cr() {
    sed 's/\r$//' "$1" > "$2.tmp" && install -m "$3" "$2.tmp" "$2" && rm -f "$2.tmp"
}
strip_cr debian/scan2ocr-cli /usr/bin/scan2ocr 755
strip_cr debian/scan2ocr-gui /usr/bin/scan2ocr-gui 755
strip_cr debian/scan2ocr.desktop /usr/share/applications/scan2ocr.desktop 644

echo "installed -> $APP; try: scan2ocr --help"
