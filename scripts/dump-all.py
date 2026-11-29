#!/usr/bin/env python3
"""Dump the text of every .docx in out/ to a sibling .txt, marking soft breaks.

Iterates the directory instead of taking a path argument, because the sample
file names contain Cyrillic characters that do not survive PowerShell -> WSL
-> bash quoting.
"""
import os
import re
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "out")

for name in sorted(os.listdir(OUT)):
    if not name.lower().endswith(".docx"):
        continue
    src = os.path.join(OUT, name)
    dst = src.rsplit(".", 1)[0] + ".txt"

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

    print("%s paragraphs=%d chars=%d tables=%d -> %s"
          % (name, len(lines), len(text), xml.count("<w:tbl>"), dst))
