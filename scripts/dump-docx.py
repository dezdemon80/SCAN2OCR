#!/usr/bin/env python3
"""Dump the text of a generated .docx, marking soft line breaks.

A soft break (<w:br/>) becomes " <BR> ", so a missing space inside one visual
line is an OCR problem, while a missing space across <BR> is a layout problem.
"""
import re
import sys
import zipfile

src = sys.argv[1]
dst = sys.argv[2] if len(sys.argv) > 2 else sys.argv[1].rsplit(".", 1)[0] + ".txt"

with zipfile.ZipFile(src) as archive:
    xml = archive.read("word/document.xml").decode("utf-8")

lines = []
for block in re.findall(r"<w:p[ >].*?</w:p>|<w:p/>", xml, re.S):
    parts = []
    for piece in re.split(r"(<w:br\s*/?>)", block):
        if re.match(r"<w:br\s*/?>", piece):
            parts.append(" <BR> ")
            continue
        parts.extend(re.findall(r"<w:t(?:\s[^>]*)?>(.*?)</w:t>", piece, re.S))
    lines.append("".join(parts))

text = "\n".join(lines)
with open(dst, "w", encoding="utf-8") as handle:
    handle.write(text)

print("paragraphs=%d chars=%d -> %s" % (len(lines), len(text), dst))
