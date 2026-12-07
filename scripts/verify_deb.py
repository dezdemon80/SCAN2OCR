#!/usr/bin/env python3
"""Structurally verify a built scan2ocr .deb without dpkg tooling.

Pure stdlib. Checks:

1. ar archive: magic ``!<arch>\\n``, the three expected entries
   (debian-binary, control.tar.gz, data.tar.gz), and a header walk that
   consumes the file exactly;
2. debian-binary is exactly ``2.0\\n``;
3. control: required fields present, no unresolved ``${...}`` debhelper
   placeholders, Version matches the first debian/changelog entry,
   Package/Architecture are as expected;
4. md5sums: every well-formed line, every data.tar.gz member's md5 equals
   its md5sums entry, and no md5sums entry lacks a member (nothing missing
   on either side);
5. ownership: every member is uid/gid 0 (root), no links;
6. payload: the CLI/GUI wrappers, the .desktop file, the model weights and
   the vendor tree are present, and the wrappers start with a clean
   ``#!/bin/sh`` shebang (the CRLF trap that broke Astra 1.7 installs);
7. tar headers: neither member archive carries PAX ``'x'``/``'g'`` extended
   headers — dpkg-deb on the target (Astra SE 1.8) rejects them with
   "unsupported PAX tar header type 'x'", and tarfile's reader would
   otherwise consume them silently.

Usage: python3 scripts/verify_deb.py path/to/scan2ocr_<version>_all.deb
Exit code 0 = OK, 1 = a problem was found.
"""
import gzip
import hashlib
import io
import os
import re
import sys
import tarfile

REQUIRED_CONTROL_FIELDS = (
    "Package", "Version", "Architecture", "Depends", "Maintainer", "Description",
)

REQUIRED_PAYLOAD = (
    "usr/bin/scan2ocr",
    "usr/bin/scan2ocr-gui",
    "usr/share/applications/scan2ocr.desktop",
    "usr/share/scan2ocr/scan2ocr/cli.py",
    "usr/share/scan2ocr/scan2ocr/launch_cli.py",
    "usr/share/scan2ocr/scan2ocr/launch_gui.py",
    "usr/share/scan2ocr/models/ch_PP-OCRv4_det_infer.onnx",
    "usr/share/scan2ocr/models/rec_ru.onnx",
    "usr/share/scan2ocr/models/rec_ru.yml",
    "usr/share/scan2ocr/models/rec_ru.txt",
)


def fail(msg):
    print("FAIL: %s" % msg)
    sys.exit(1)


def parse_ar(raw):
    """Walk the ar archive; return {entry name: body bytes}."""
    if raw[:8] != b"!<arch>\n":
        fail("not an ar archive (bad magic: %r)" % raw[:8])
    off = 8
    entries = []
    while off < len(raw):
        if off + 60 > len(raw):
            fail("truncated ar header at offset %d" % off)
        header = raw[off:off + 60]
        name = header[0:16].decode("ascii").rstrip().rstrip("/")
        try:
            size = int(header[48:58])
        except ValueError:
            fail("unparsable size field at offset %d: %r" % (off, header[48:58]))
        body = raw[off + 60:off + 60 + size]
        if len(body) != size:
            fail("truncated body of ar entry %s" % name)
        entries.append((name, body))
        off += 60 + size + (size % 2)
    if off != len(raw):
        fail("ar walk consumed %d of %d bytes" % (off, len(raw)))
    names = [name for name, _ in entries]
    if len(set(names)) != len(names):
        fail("duplicate ar entries")
    return dict(entries)


def control_fields(text):
    """Top-level 'Key: value' fields; continuation lines are skipped."""
    fields = {}
    for line in text.splitlines():
        if line[:1] in (" ", "\t"):
            continue
        if ":" in line:
            key, _, value = line.partition(":")
            fields[key.strip()] = value.strip()
    return fields


def main():
    if len(sys.argv) != 2:
        fail("usage: verify_deb.py <path.deb>")
    path = sys.argv[1]
    if not os.path.isfile(path):
        fail("no such file: %s" % path)
    with open(path, "rb") as f:
        raw = f.read()

    entries = parse_ar(raw)
    for name in ("debian-binary", "control.tar.gz", "data.tar.gz"):
        if name not in entries:
            fail("missing ar entry %s" % name)
    if entries["debian-binary"] != b"2.0\n":
        fail("debian-binary is %r, expected b'2.0\\n'" % entries["debian-binary"])

    for member_name in ("control.tar.gz", "data.tar.gz"):
        raw = gzip.decompress(entries[member_name])
        off = 0
        while off + 512 <= len(raw):
            block = raw[off:off + 512]
            if block == b"\0" * 512:
                break
            typeflag = block[156:157]
            if typeflag in (b"x", b"g"):
                fail("%s carries a PAX %r header at offset %d — dpkg-deb on "
                     "the target rejects it; build with tarfile.GNU_FORMAT"
                     % (member_name, typeflag.decode(), off))
            size_field = block[124:136].strip(b"\0 ").replace(b" ", b"")
            size = int(size_field, 8) if size_field else 0
            off += 512 + ((size + 511) // 512) * 512

    ctrl = tarfile.open(fileobj=io.BytesIO(entries["control.tar.gz"]), mode="r:gz")
    ctrl_names = ctrl.getnames()
    if "control" not in ctrl_names:
        fail("control.tar.gz has no control file")
    if "md5sums" not in ctrl_names:
        fail("control.tar.gz has no md5sums file")
    control_text = ctrl.extractfile("control").read().decode("utf-8")
    md5_text = ctrl.extractfile("md5sums").read().decode("utf-8")

    fields = control_fields(control_text)
    for req in REQUIRED_CONTROL_FIELDS:
        if req not in fields:
            fail("control has no %s field" % req)
    if fields["Package"] != "scan2ocr":
        fail("control Package is %r, expected 'scan2ocr'" % fields["Package"])
    if fields["Architecture"] != "all":
        fail("control Architecture is %r, expected 'all'" % fields["Architecture"])
    if "${" in control_text:
        idx = control_text.index("${")
        fail("unresolved debhelper placeholder in control near %r"
             % control_text[idx:idx + 24])

    repo = os.path.abspath(
        os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir)
    )
    with open(os.path.join(repo, "debian", "changelog"), encoding="utf-8") as f:
        first = f.readline()
    m = re.match(r"\S+\s+\(([^)]+)\)", first)
    if not m:
        fail("cannot parse debian/changelog: %r" % first)
    if fields["Version"] != m.group(1):
        fail("control Version %r != changelog version %r"
             % (fields["Version"], m.group(1)))

    md5map = {}
    for line in md5_text.splitlines():
        m2 = re.match(r"^([0-9a-f]{32})  (.+)$", line)
        if not m2:
            fail("bad md5sums line: %r" % line)
        if m2.group(2) in md5map:
            fail("duplicate md5sums entry for %s" % m2.group(2))
        md5map[m2.group(2)] = m2.group(1)

    data = tarfile.open(fileobj=io.BytesIO(entries["data.tar.gz"]), mode="r:gz")
    seen = set()
    nfiles = 0
    total_bytes = 0
    for member in data:
        if member.name in seen:
            fail("duplicate data.tar.gz member %s" % member.name)
        seen.add(member.name)
        if member.issym() or member.islnk():
            fail("unexpected link member %s" % member.name)
        if member.uid != 0 or member.gid != 0:
            fail("member %s is not root-owned (uid=%d gid=%d)"
                 % (member.name, member.uid, member.gid))
        if member.isdir():
            continue
        if not member.isfile():
            fail("unexpected member type for %s" % member.name)
        handle = data.extractfile(member)
        digest = hashlib.md5()
        while True:
            chunk = handle.read(1 << 20)
            if not chunk:
                break
            digest.update(chunk)
            total_bytes += len(chunk)
        nfiles += 1
        expected = md5map.pop(member.name, None)
        if expected is None:
            fail("data member %s has no md5sums entry" % member.name)
        if digest.hexdigest() != expected:
            fail("md5 mismatch for %s: %s != %s"
                 % (member.name, digest.hexdigest(), expected))
    if md5map:
        fail("md5sums entries without a data member: %s"
             % ", ".join(sorted(md5map)[:5]))

    for p in REQUIRED_PAYLOAD:
        if p not in seen:
            fail("required payload file missing: %s" % p)
    if not any(n.startswith("usr/share/scan2ocr/vendor/rapidocr/") for n in seen):
        fail("vendor tree has no rapidocr package")
    if not any(n.startswith("usr/share/scan2ocr/vendor/cv2/") for n in seen):
        fail("vendor tree has no cv2 package")
    for wrapper in ("usr/bin/scan2ocr", "usr/bin/scan2ocr-gui"):
        body = data.extractfile(wrapper).read()
        if not body.startswith(b"#!/bin/sh\n"):
            first_line = body.split(b"\n", 1)[0]
            fail("%s does not start with a clean '#!/bin/sh' shebang: %r"
                 % (wrapper, first_line))

    print("OK: %s" % path)
    print("  control: %s %s" % (fields["Package"], fields["Version"]))
    print("  Depends: %s" % fields["Depends"])
    print("  data: %d files, %.1f MB uncompressed, all root-owned"
          % (nfiles, total_bytes / 1e6))
    print("  md5sums: %d entries, all verified" % nfiles)
    return 0


if __name__ == "__main__":
    sys.exit(main())