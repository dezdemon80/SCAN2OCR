#!/usr/bin/env python3
"""Convert every PDF in samples/ to .docx in out/ and print per-file stats.

Driven from a file rather than the command line because the sample names
contain Cyrillic characters, which do not survive PowerShell -> WSL -> bash
quoting.
"""
import os
import sys

from scan2ocr.pipeline import convert_pdf, ScanError

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLES = os.path.join(ROOT, "samples")
OUT = os.path.join(ROOT, "out")


def main():
    os.makedirs(OUT, exist_ok=True)
    pdfs = sorted(
        os.path.join(SAMPLES, name)
        for name in os.listdir(SAMPLES)
        if name.lower().endswith(".pdf")
    )
    print("found %d pdf file(s)" % len(pdfs))

    failed = 0
    for pdf_path in pdfs:
        base = os.path.splitext(os.path.basename(pdf_path))[0]
        out_path = os.path.join(OUT, base + ".docx")
        try:
            summary = convert_pdf(
                pdf_path, out_path, dpi=300, deskew_enabled=True, keep_temp=False,
                progress=None,
            )
            print("OK  %s -> %s (pages %d, blocks %d, tables %d, words %d)"
                  % (base, out_path, summary["pages"], summary["blocks"],
                     summary["tables"], summary["words"]))
        except ScanError as exc:
            failed += 1
            print("FAIL %s: %s" % (base, exc))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
