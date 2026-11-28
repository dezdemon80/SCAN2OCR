#!/usr/bin/env python3
"""Check imports and the offline model configuration of scan2ocr."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import rapidocr
print(f"rapidocr: OK ({getattr(rapidocr, '__version__', 'unknown')})")

import img2table
print("img2table: OK")

import cv2
print(f"OpenCV: {cv2.__version__}")

from scan2ocr.config import model_paths, DET_MODEL, REC_MODEL, REC_KEYS, REC_IMG_WIDTH, MODEL_DIR

print(f"Det model: {DET_MODEL}")
print(f"Rec model: {REC_MODEL}")
print(f"Rec keys:  {REC_KEYS}")
print(f"Rec image width: {REC_IMG_WIDTH}")

mp = model_paths()
for k, v in mp.items():
    print(f"  {k}: {v}")

# List the shipped model files (the directory comes from config).
if not os.path.isdir(MODEL_DIR):
    print(f"\n[WARN] Models dir {MODEL_DIR} does not exist")
else:
    for name in sorted(os.listdir(MODEL_DIR)):
        size = os.path.getsize(os.path.join(MODEL_DIR, name))
        print(f"  {name}: {size/1024:.1f} KB")

print("\n[OK] All imports successful")
