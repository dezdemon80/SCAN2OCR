"""Command line: scan2ocr scan.pdf -o result.docx"""

import argparse
import os
import sys

from .pipeline import convert_pdf, ScanError


def build_parser():
    p = argparse.ArgumentParser(prog="scan2ocr",
                                description="Recognize scanned documents into .docx")
    p.add_argument("inputs", nargs="+", help="PDF scans")
    p.add_argument("-o", "--output", help=".docx file (for a single input) or a directory for several")
    p.add_argument("--dpi", type=int, default=300, help="raster resolution, default 300")
    p.add_argument("--no-deskew", action="store_true", help="do not correct page skew")
    p.add_argument("--keep-temp", action="store_true", help="keep the temporary rasters")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    inputs = args.inputs
    output = args.output

    if len(inputs) == 1 and output and not os.path.isdir(output):
        out_path = output if output.endswith(".docx") else output + ".docx"
        outs = [out_path]
    else:
        out_dir = output or os.getcwd()
        os.makedirs(out_dir, exist_ok=True)
        outs = [os.path.join(out_dir, os.path.splitext(os.path.basename(p))[0] + ".docx") for p in inputs]

    failed = 0
    for pdf_path, out_path in zip(inputs, outs):
        try:
            summary = convert_pdf(
                pdf_path, out_path, dpi=args.dpi,
                deskew_enabled=not args.no_deskew,
                keep_temp=args.keep_temp,
                progress=lambda stage, done, total: sys.stderr.write(
                    "%s: %d/%d\n" % (stage, done, total)),
            )
            print("%s -> %s (pages %d, blocks %d, tables %d, words %d)"
                  % (pdf_path, out_path, summary["pages"], summary["blocks"],
                     summary["tables"], summary["words"]))
        except ScanError as exc:
            print("error %s: %s" % (pdf_path, exc), file=sys.stderr)
            failed += 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
