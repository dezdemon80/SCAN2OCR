#!/usr/bin/env python3
"""Debug the scan2ocr pipeline scan2ocr."""
import sys
sys.path.insert(0, '/usr/share/scan2ocr')

from scan2ocr.pipeline import run_pipeline

input_file = '/mnt/c/tmp/scan2ocr/samples/Scan_20261124_151629.pdf'
output_file = '/tmp/test_output.docx'

try:
    run_pipeline(input_file, output_file, dpi=300, deskew=True)
    print(f'[OK] Output written to {output_file}')
except Exception as e:
    import traceback
    traceback.print_exc()
