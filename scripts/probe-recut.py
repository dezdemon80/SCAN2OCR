#!/usr/bin/env python3
"""Diagnose the box re-cut on page 1 of a sample: for every detector record print
its geometry, the gutter threshold, the offsets the whitespace profile found, and
whether _split_record replaced it. Prints numbers only: the recognised text is
Cyrillic and does not survive PowerShell -> WSL -> bash quoting.
"""
import os
from scan2ocr.pdf_utils import pdf_to_images, deskew
from scan2ocr.ocr_engine import RapidOCRWrapper, find_column_split_offsets

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    samples = sorted(n for n in os.listdir(os.path.join(ROOT, "samples"))
                     if n.lower().endswith(".pdf"))
    name = min(samples, key=lambda n: os.path.getsize(os.path.join(ROOT, "samples", n)))
    pdf = os.path.join(ROOT, "samples", name)
    print("sample=%s" % name)

    image_paths, _tmp = pdf_to_images(pdf, dpi=300)
    img = deskew(image_paths[0])
    engine = RapidOCRWrapper()
    records = engine.detect(img)
    print("records=%d" % len(records))

    for i, rec in enumerate(records):
        pts = rec["box"]
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        x1, x2 = int(min(xs)), int(max(xs))
        y1, y2 = int(min(ys)), int(max(ys))
        w, h = x2 - x1, y2 - y1
        min_gap = max(30, h)
        pad_y = max(2, int(round(0.10 * h)))
        cy1 = max(0, y1 - pad_y)
        cy2 = min(int(img.shape[0]), y2 + pad_y)
        crop = img[cy1:cy2, x1:x2]
        offs = find_column_split_offsets(crop, min_gap)
        subs = engine._split_record(rec, img)
        print("rec %02d x=%d..%d w=%d h=%d gap=%d offs=%s subs=%d"
              % (i, x1, x2, w, h, min_gap, offs, len(subs)))


if __name__ == "__main__":
    main()
