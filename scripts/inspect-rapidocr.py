#!/usr/bin/env python3
"""Report where rapidocr lives and what its no-detection output object holds.

Prints attribute names only, so nothing Cyrillic ever reaches the command line.
"""
import inspect
import os

import rapidocr
from rapidocr.main import RapidOCR

print("rapidocr package:", os.path.dirname(inspect.getfile(rapidocr)))
print("rapidocr version:", getattr(rapidocr, "__version__", "?"))

main_src = inspect.getsource(RapidOCR.__call__)
for line in main_src.splitlines():
    if "Output" in line or "return" in line:
        print("main:", line.strip())

try:
    from rapidocr.output import TextRecOutput
    print("TextRecOutput fields:", [f for f in TextRecOutput.__dataclass_fields__])
except Exception as exc:
    print("TextRecOutput import failed:", exc)
