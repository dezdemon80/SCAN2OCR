"""Assemble the scan2ocr .deb without dpkg tooling (pure stdlib).

Produces the same layout debian/rules installs and the same file format dpkg-deb
uses: an ar archive with debian-binary, control.tar.gz and data.tar.gz, all tar
members owned by uid/gid 0. Run from any Python 3.8+ on the machine holding the
prepared checkout (models/ and vendor/ must already be filled):

    python3 scripts/build_deb_manual.py [output.deb]

The version comes from the first debian/changelog entry, so bumping the
package means editing debian/changelog only. ${misc:Depends} from
debian/control is stripped: it is a debhelper build-time placeholder and must
not appear in a finished binary control file.
"""
import hashlib
import os
import re
import sys
import tarfile
import io

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir))


def changelog_version():
    """Version of the first debian/changelog entry (single source of truth)."""
    with open(os.path.join(REPO, "debian", "changelog"), encoding="utf-8") as f:
        first = f.readline()
    m = re.match(r"\S+\s+\(([^)]+)\)", first)
    if not m:
        sys.exit("cannot parse the version from debian/changelog: %r" % first)
    return m.group(1)


VERSION = changelog_version()
SKIP_DIRS = {"__pycache__"}


def load_control():
    text = open(os.path.join(REPO, "debian", "control"), encoding="utf-8").read()
    stanzas = text.split("\n\n")
    binary = next(s for s in stanzas if s.startswith("Package:"))
    fields, key = {}, None
    for line in binary.splitlines():
        if line.startswith((" ", "\t")) or line == ".":
            fields[key] += "\n" + line
        elif ":" in line:
            key, _, val = line.partition(":")
            key, fields[key] = key.strip(), val.strip()
    return fields


def root_info(name, arc_type, mode, size=0):
    ti = tarfile.TarInfo(name)
    ti.type = arc_type
    ti.size = size
    ti.mode = mode
    ti.uid = ti.gid = 0
    ti.uname = ti.gname = "root"
    ti.mtime = 0
    return ti


def norm_text(body):
    """Ship LF endings: a Windows working tree (core.autocrlf) gives
    text files CRLF, and `/bin/sh\\r` in a wrapper shebang makes the
    kernel reject the interpreter on Linux."""
    return body.replace(b"\r\n", b"\n")


def add_tree(tar, src_root, arc_prefix, arc_files):
    for dirpath, dirnames, filenames in os.walk(src_root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        rel = os.path.relpath(dirpath, src_root).replace("\\", "/")
        arc_dir = arc_prefix if rel == "." else arc_prefix + "/" + rel
        tar.addfile(root_info(arc_dir + "/", tarfile.DIRTYPE, 0o755))
        for fn in sorted(filenames):
            full = os.path.join(dirpath, fn)
            st = os.stat(full)
            mode = st.st_mode & 0o777
            if mode in (0o666, 0o777):
                mode = 0o644
            with open(full, "rb") as f:
                body = f.read()
            if fn.endswith((".py", ".sh")):
                body = norm_text(body)
            tar.addfile(root_info(arc_dir + "/" + fn, tarfile.REGTYPE, mode, len(body)),
                        io.BytesIO(body))
            arc_files[arc_dir + "/" + fn] = hashlib.md5(body).hexdigest()
            arc_files["_size"] = arc_files.get("_size", 0) + len(body)


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
        os.getcwd(), f"scan2ocr_{VERSION}_all.deb")
    fields = load_control()
    assert fields["Package"] == "scan2ocr", sorted(fields)

    data_tmp, ctrl_tmp = out + ".data.gz.tmp", out + ".control.gz.tmp"
    arc_files = {}
    # GNU_FORMAT is mandatory here: Python's tarfile defaults to PAX_FORMAT,
    # whose 'x'/'g' extended headers dpkg-deb on the target rejects with
    # "unsupported PAX tar header type 'x'" (Astra SE 1.8, 2026-12-07).
    # GNU format is what dpkg-deb itself writes; its 'L' longname entries
    # cover the deep vendor/ paths.
    with tarfile.open(data_tmp, "w:gz", compresslevel=6,
                      format=tarfile.GNU_FORMAT) as tar:
        add_tree(tar, os.path.join(REPO, "src", "scan2ocr"),
                 "usr/share/scan2ocr/scan2ocr", arc_files)
        add_tree(tar, os.path.join(REPO, "models"), "usr/share/scan2ocr/models", arc_files)
        add_tree(tar, os.path.join(REPO, "vendor"), "usr/share/scan2ocr/vendor", arc_files)
        singles = {
            "usr/bin/scan2ocr": ("debian/scan2ocr-cli", 0o755),
            "usr/bin/scan2ocr-gui": ("debian/scan2ocr-gui", 0o755),
            "usr/share/applications/scan2ocr.desktop": ("debian/scan2ocr.desktop", 0o644),
        }
        parents = set()
        for arc, (rel, mode) in sorted(singles.items()):
            with open(os.path.join(REPO, rel.replace("/", os.sep)), "rb") as f:
                body = norm_text(f.read())
            parts = arc.split("/")[:-1]
            for i in range(1, len(parts) + 1):
                p = "/".join(parts[:i])
                if p not in parents and not any(
                        a == p or a.startswith(p + "/") for a in arc_files):
                    tar.addfile(root_info(p + "/", tarfile.DIRTYPE, 0o755))
                    parents.add(p)
            tar.addfile(root_info(arc, tarfile.REGTYPE, mode, len(body)), io.BytesIO(body))
            arc_files[arc] = hashlib.md5(body).hexdigest()
            arc_files["_size"] = arc_files.get("_size", 0) + len(body)

    inst_kb = (arc_files["_size"] + 1023) // 1024
    deps = fields["Depends"].replace("${misc:Depends},", "").lstrip(", ")
    control_text = "\n".join([
        f"Package: {fields['Package']}",
        f"Version: {VERSION}",
        "Architecture: all",
        "Section: utilities",
        "Priority: optional",
        f"Installed-Size: {inst_kb}",
        f"Depends: {deps}",
        "Maintainer: dezdemon80 <dezdemon80@users.noreply.github.com>",
        f"Description: {fields['Description']}",
    ]) + "\n"
    md5_lines = "\n".join(f"{h}  {p}" for p, h in sorted(arc_files.items())
                          if not p.startswith("_")) + "\n"

    with tarfile.open(ctrl_tmp, "w:gz", compresslevel=9,
                      format=tarfile.GNU_FORMAT) as ctf:
        for name, text in (("control", control_text), ("md5sums", md5_lines)):
            b = text.encode("utf-8")
            ctf.addfile(root_info(name, tarfile.REGTYPE, 0o644, len(b)), io.BytesIO(b))

    parts = [("debian-binary", b"2.0\n")]
    for name, path in (("control.tar.gz", ctrl_tmp), ("data.tar.gz", data_tmp)):
        with open(path, "rb") as f:
            parts.append((name, f.read()))
    with open(out, "wb") as out_f:
        out_f.write(b"!<arch>\n")
        for name, body in parts:
            hdr = ("%-16s" % name + "%-12d" % 0 + "%-6d" % 0 + "%-6d" % 0
                   + "%-8o" % 0o100644 + "%-10d" % len(body) + "`\n")
            assert len(hdr) == 60
            out_f.write(hdr.encode("ascii"))
            out_f.write(body)
            if len(body) % 2:
                out_f.write(b"\n")
    for tmp in (data_tmp, ctrl_tmp):
        os.remove(tmp)
    print(f"wrote {out}: {os.path.getsize(out)} bytes, "
          f"{len([k for k in arc_files if not k.startswith('_')])} files")


if __name__ == "__main__":
    main()
