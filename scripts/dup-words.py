#!/usr/bin/env python3
"""Find lines where the same word repeats, which signals merged page columns.

Two-column page blocks (for example the two parties' contact details in a
contract) end up on one OCR line when detect_lines() does not separate columns.
A repeated word inside one line is the fingerprint of that merge.
"""
import re
import sys

path = sys.argv[1]
with open(path, encoding="utf-8") as handle:
    lines = handle.read().split("\n")

word = re.compile(r"\w{4,}")
hits = 0
for number, line in enumerate(lines, 1):
    words = word.findall(line)
    seen = {}
    for w in words:
        seen[w] = seen.get(w, 0) + 1
    dupes = [w for w, n in seen.items() if n >= 2]
    if dupes:
        hits += 1
        print("line %d: repeated=%d" % (number, len(dupes)))
        print("   len=%d" % len(line))

print("lines=%d merged_suspects=%d" % (len(lines), hits))
