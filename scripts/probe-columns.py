#!/usr/bin/env python3
"""Probe the real word geometry of page 1 of a sample: line groups, horizontal
gaps, and the column thresholds. Prints numbers only, because the recognised
text is Cyrillic and does not survive PowerShell -> WSL -> bash quoting.
"""
import os
import sys
from statistics import median

from scan2ocr.pdf_utils import pdf_to_images, deskew, save_deskewed
from scan2ocr.ocr_engine import RapidOCRWrapper, column_gap_threshold
from scan2ocr.table_extractor import Img2TableExtractor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    samples = [n for n in os.listdir(os.path.join(ROOT, "samples"))
               if n.lower().endswith(".pdf")]
    # pick the smaller file: the short presentment document
    name = min(samples, key=lambda n: os.path.getsize(
        os.path.join(ROOT, "samples", n)))
    pdf = os.path.join(ROOT, "samples", name)
    print("sample=%s" % name)

    image_paths, _tmpdir = pdf_to_images(pdf, dpi=300)
    img = deskew(image_paths[0])
    print("page1 size=%dx%d" % (img.shape[1], img.shape[0]))

    page_png = save_deskewed(img, os.path.join(ROOT, "out", "_probe_page1.png"))
    words = RapidOCRWrapper().detect(img)
    print("words=%d" % len(words))

    tables = Img2TableExtractor().detect_tables(page_png)
    print("tables=%d" % len(tables))
    for t in tables:
        b = t["bbox"]
        print("  table bbox x1=%d y1=%d x2=%d y2=%d" % (b["x1"], b["y1"], b["x2"], b["y2"]))

    page_thr = column_gap_threshold(words)
    print("page_threshold=%.1f" % page_thr)

    groups = []
    cur = []
    cur_y = None
    for w in sorted(words, key=lambda w: w["box"][0][1]):
        y = int(w["box"][0][1])
        if cur_y is None:
            cur_y, cur = y, [w]
        elif abs(y - cur_y) <= 10:
            cur.append(w)
        else:
            groups.append(cur)
            cur, cur_y = [w], y
    if cur:
        groups.append(cur)

    print("line_groups=%d" % len(groups))
    for i, g in enumerate(groups):
        ordered = sorted(g, key=lambda w: w["box"][0][0])
        gaps = [int(ordered[k]["box"][0][0]) - int(ordered[k - 1]["box"][2][0])
                for k in range(1, len(ordered))]
        top = sorted(gaps, reverse=True)[:3]
        y = int(ordered[0]["box"][0][1])
        print("  line %02d y=%d n=%d x=%d..%d line_thr=%.1f max_gaps=%s"
              % (i, y, len(ordered),
                 int(ordered[0]["box"][0][0]),
                 int(ordered[-1]["box"][2][0]),
                 column_gap_threshold(g), top))


if __name__ == "__main__":
    sys.exit(main())
