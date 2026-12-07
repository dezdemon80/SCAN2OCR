#!/usr/bin/env python3
"""Build the portable Windows 10 x64 bundle of scan2ocr.

Runs the PyInstaller build defined in windows/scan2ocr.spec (two exes —
scan2ocr.exe console CLI and scan2ocr-gui.exe windowed GUI — sharing one
_internal/ with the models and the bundled poppler/pandoc helpers) and packs
the result into release_check/scan2ocr-<version>-windows-x64.zip plus a
.sha256 file.

Run from the repository root with the build venv (Python 3.11):

    .venv-win/Scripts/python.exe scripts/build_windows.py

Prerequisites:
    python scripts/fetch-models.py      (models/)
    python scripts/fetch-win-tools.py   (win-tools/)
"""
import hashlib
import os
import re
import shutil
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read_version():
    init = os.path.join(REPO, "src", "scan2ocr", "__init__.py")
    with open(init, encoding="utf-8") as f:
        m = re.search(r'__version__\s*=\s*"([^"]+)"', f.read())
    if not m:
        raise SystemExit("cannot read __version__ from %s" % init)
    return m.group(1)


def main():
    v = read_version()
    dist = os.path.join(REPO, "dist-win")
    app_dir = os.path.join(dist, "scan2ocr")

    # The spec re-checks these too, but failing here gives a clearer message.
    for rel in (os.path.join("models", "rec_ru.onnx"),
                os.path.join("win-tools", "poppler", "Library", "bin", "pdftoppm.exe"),
                os.path.join("win-tools", "pandoc", "pandoc.exe")):
        p = os.path.join(REPO, rel)
        if not os.path.isfile(p):
            raise SystemExit("missing %s — run scripts/fetch-models.py / "
                             "scripts/fetch-win-tools.py first" % rel)

    cmd = [sys.executable, "-m", "PyInstaller",
           os.path.join(REPO, "windows", "scan2ocr.spec"),
           "--noconfirm", "--distpath", dist,
           "--workpath", os.path.join(REPO, "build-win")]
    print("running: %s" % " ".join(cmd))
    rc = subprocess.call(cmd, cwd=REPO)
    if rc != 0:
        raise SystemExit("PyInstaller failed with exit code %d" % rc)

    for exe in ("scan2ocr.exe", "scan2ocr-gui.exe"):
        if not os.path.isfile(os.path.join(app_dir, exe)):
            raise SystemExit("build incomplete: %s is missing" % exe)

    # Ship the third-party license notice inside the bundle.
    notice = os.path.join(REPO, "windows", "NOTICE.txt")
    if os.path.isfile(notice):
        shutil.copyfile(notice, os.path.join(app_dir, "NOTICE.txt"))

    zip_base = os.path.join(REPO, "release_check",
                            "scan2ocr-%s-windows-x64" % v)
    os.makedirs(os.path.dirname(zip_base), exist_ok=True)
    zip_path = shutil.make_archive(zip_base, "zip", root_dir=dist,
                                   base_dir="scan2ocr")

    digest = hashlib.sha256()
    with open(zip_path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    with open(zip_path + ".sha256", "w", encoding="utf-8") as f:
        f.write("%s  %s\n" % (digest.hexdigest(), os.path.basename(zip_path)))

    print("zip:    %s (%.1f MB)" % (zip_path,
                                    os.path.getsize(zip_path) / 1048576.0))
    print("sha256: %s" % digest.hexdigest())
    return 0


if __name__ == "__main__":
    sys.exit(main())