#!/usr/bin/env python3
"""Report how many paragraphs in each out/*.txt are bare markers (a digit, a
numbered marker or a couple of characters), which usually means a list marker
got separated from its text. Prints counts and line numbers only.
"""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "out")

MARKER = re.compile(r"^[0-9]{1,4}[.)]?$|^[0-9]{1,2}(\.[0-9]{1,2}){1,3}[.)]?$")

for name in sorted(os.listdir(OUT)):
    if not name.endswith(".txt"):
        continue
    path = os.path.join(OUT, name)
    with open(path, encoding="utf-8") as handle:
        lines = handle.read().split("\n")

    markers = [i + 1 for i, line in enumerate(lines) if MARKER.match(line.strip())]
    short = [i + 1 for i, line in enumerate(lines) if len(line.strip()) <= 3]
    print("%s lines=%d marker_only=%d short=%d"
          % (name, len(lines), len(markers), len(short)))
    if markers:
        print("  marker line numbers: %s" % markers[:20])
