#!/usr/bin/env python3
"""Check whether table cells leak into the body text: for every page of a sample
print the detected table bboxes and how many OCR line groups fall inside them,
before and after layout.filter_lines_in_tables. Numbers only, because the
recognised text is Cyrillic and does not survive PowerShell -> WSL -> bash.
"""
import os

from scan2ocr.pdf_utils import pdf_to_images, deskew, save_deskewed
from scan2ocr.ocr_engine import RapidOCRWrapper
from scan2ocr.table_extractor import Img2TableExtractor
from scan2ocr.layout import filter_lines_in_tables

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def inside(lines, bboxes):
    count = 0
    for ln in lines:
        cx = (ln["x1"] + ln["x2"]) / 2.0
        cy = (ln["y1"] + ln.get("y2", ln["y1"])) / 2.0
        for b in bboxes:
            if b["x1"] <= cx <= b["x2"] and b["y1"] <= cy <= b["y2"]:
                count += 1
                break
    return count


def main():
    samples = sorted(n for n in os.listdir(os.path.join(ROOT, "samples"))
                     if n.lower().endswith(".pdf"))
    name = min(samples, key=lambda n: os.path.getsize(os.path.join(ROOT, "samples", n)))
    pdf = os.path.join(ROOT, "samples", name)
    print("sample=%s" % name)

    image_paths, _tmp = pdf_to_images(pdf, dpi=300)
    engine = RapidOCRWrapper()
    extractor = Img2TableExtractor(ocr_engine=engine)

    for page_idx, path in enumerate(image_paths):
        img = deskew(path)
        page_png = save_deskewed(img, os.path.join(ROOT, "out", "_probe_page.png"))
        lines = engine.detect_lines(img)
        tables = extractor.detect_tables(page_png)
        bboxes = [t["bbox"] for t in tables if t.get("bbox")]
        kept = filter_lines_in_tables(lines, bboxes)
        print("page %d lines=%d tables=%d inside=%d kept=%d dropped=%d"
              % (page_idx + 1, len(lines), len(tables), inside(lines, bboxes),
                 len(kept), len(lines) - len(kept)))
        for b in bboxes:
            print("   bbox x=%d..%d y=%d..%d" % (b["x1"], b["x2"], b["y1"], b["y2"]))


if __name__ == "__main__":
    main()
