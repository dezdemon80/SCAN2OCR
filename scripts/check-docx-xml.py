#!/usr/bin/env python3
"""Check whether raw OOXML markup leaked into text nodes of a generated .docx."""
import re
import sys
import zipfile

src = sys.argv[1]
with zipfile.ZipFile(src) as archive:
    xml = archive.read("word/document.xml").decode("utf-8")

nodes = re.findall(r"<w:t(?:\s[^>]*)?>(.*?)</w:t>", xml, re.S)
leaked = [n for n in nodes if "<w:" in n or "tblPr" in n]
print("text_nodes=%d leaked=%d" % (len(nodes), len(leaked)))
for n in leaked[:3]:
    print("LEAK:", n[:180].replace("\n", " "))

print("raw_tblPr_occurrences_in_xml=%d" % xml.count("<w:tblPr>"))
print("escaped_marker=%d" % xml.count("&lt;w:tblPr"))
