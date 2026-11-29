#!/usr/bin/env python3
"""Attribute missing spaces in a generated .docx to OCR or to layout.

Reads the dump produced by dump-docx.py, where " <BR> " marks a soft line break.

- across_break: a segment ends with a letter and the next starts with a letter,
  so the space was lost at a line break -> layout / reflow problem.
- inside_line: a lowercase letter is followed directly by an uppercase letter
  inside one visual line -> the OCR line itself is joined -> OCR segmentation.
"""
import re
import sys

path = sys.argv[1]
with open(path, encoding="utf-8") as handle:
    paragraphs = handle.read().split("\n")

letter = r"[A-Za-zА-Яа-я]"
across = 0
inside = 0
across_examples = []
inside_examples = []

for para in paragraphs:
    segments = para.split(" <BR> ")
    for a, b in zip(segments, segments[1:]):
        if re.search(letter + r"$", a) and re.match(letter, b):
            across += 1
            if len(across_examples) < 3:
                across_examples.append((a[-40:], b[:40]))
    for seg in segments:
        hits = re.findall(r"[a-zа-я][А-Я][a-zа-я]{2,}", seg)
        if hits:
            inside += len(hits)
            if len(inside_examples) < 5:
                inside_examples.append(hits[:3])

print("paragraphs=%d" % len(paragraphs))
print("soft_breaks=%d" % sum(p.count(" <BR> ") for p in paragraphs))
print("missing_space_across_break=%d" % across)
print("joined_words_inside_line=%d" % inside)
for tail, head in across_examples:
    print("ACROSS:", tail, "||", head)
for ex in inside_examples:
    print("INSIDE:", ex)
