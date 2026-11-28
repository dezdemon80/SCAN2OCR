"""Smoke test: run the shipped Cyrillic recognizer through the rapidocr 3.x API.

Run from the project root:  python scripts/dev/_test_rapidocr.py
"""
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "src"))

from rapidocr import RapidOCR

from scan2ocr.config import model_paths

# Build a test image with sample text (Latin here; the recognizer also covers Cyrillic).
img_pil = Image.new("RGB", (400, 100), "white")
draw = ImageDraw.Draw(img_pil)
try:
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 24)
except OSError:
    font = ImageFont.load_default()
draw.text((10, 30), "Hello there 123", fill="black", font=font)
img_np = np.array(img_pil)

# The offline params come from the project configuration; the orientation
# classifier stays disabled.
params = model_paths()
params["Global.use_cls"] = False
print(f"Rec model: {params.get('Rec.model_path')}")
print(f"Rec image shape: {params.get('Rec.rec_img_shape')}")

print("\n=== Testing with Rec.model_path=custom ===")
try:
    engine = RapidOCR(params=params)
    result = engine(img_np)
    boxes = result.boxes if result.boxes is not None else []
    print(f"boxes count: {len(boxes)}")
    print(f"txts: {result.txts}")
    print(f"scores: {result.scores}")
except Exception:
    import traceback
    traceback.print_exc()
