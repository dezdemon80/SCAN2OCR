#!/usr/bin/env python3
"""Dump the full result format of the rapidocr 3.x engine used by scan2ocr."""
import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from rapidocr import RapidOCR

from scan2ocr.config import model_paths

img = np.ones((200, 600, 3), dtype=np.uint8) * 255
cv2.putText(img, "Hello World Test OCR", (50, 100), cv2.FONT_HERSHEY_SIMPLEX, 2, (0, 0, 0), 3)

params = model_paths()
print("params keys:", sorted(params))

engine = RapidOCR(params=params)
output = engine(img)  # RapidOCROutput with .boxes, .txts, .scores
print(f"Output type: {type(output)}")

boxes = output.boxes if output.boxes is not None else []
print(f"len(boxes): {len(boxes)}")
print(f"txts: {output.txts}")
print(f"scores: {output.scores}")

for i, box in enumerate(boxes):
    box_list = box.tolist() if hasattr(box, "tolist") else box
    print(f"  [{i}] box={box_list}")
    print(f"      text={output.txts[i]!r} score={output.scores[i]}")
