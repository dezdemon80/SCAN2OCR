#!/usr/bin/env bash
# Probe the stack and the img2table / rapidocr 3.x API inside a local venv.
set -e
VENV="${VENV:-/opt/s2o}"
python3 -m venv "$VENV" 2>/dev/null || true
"$VENV/bin/pip" install -q img2table pdf2image opencv-python-headless "rapidocr>=3.10.0,<4.0" 2>&1 | tail -3
"$VENV/bin/python" - <<'PY'
import inspect, os
import img2table, rapidocr
print("img2table", img2table.__version__)
print("rapidocr", getattr(rapidocr, "__version__", "unknown"))
from img2table.ocr import RapidOCROcr
print("RapidOCROcr:", inspect.signature(RapidOCROcr.__init__))
from img2table.document import Image
print("Image:", inspect.signature(Image.__init__))
from img2table.table import Table
print("Table attrs:", [a for a in dir(Table) if not a.startswith("_")])
# rapidocr 3.x is configured through the params mapping, not through imports.
from rapidocr import RapidOCR
print("RapidOCR.__init__:", inspect.signature(RapidOCR.__init__))
p = os.path.dirname(rapidocr.__file__)
for root, dirs, files in os.walk(os.path.join(p, "models")):
    print(root, files)
PY
