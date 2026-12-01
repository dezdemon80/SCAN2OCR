#!/usr/bin/env python3
"""Unpack wheels/*.whl into vendor/ for offline import by python3.11.

A .whl is a plain zip file; unpacking it produces exactly what pip would
place on sys.path (package directories + *.dist-info). The .deb ships
vendor/ under /usr/share/scan2ocr/ and launch_cli.py / launch_gui.py put
it first on sys.path, so the installed application imports rapidocr,
onnxruntime, img2table, cv2, numpy ... with no pip and no network.

Run after scripts/fetch-wheels.py, before building the package.
"""
import argparse
import os
import shutil
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(HERE)
WHEELS_DIR = os.path.join(PROJECT_ROOT, "wheels")
VENDOR_DIR = os.path.join(PROJECT_ROOT, "vendor")


def unpack_one(wheel_path):
    name = os.path.basename(wheel_path)
    with zipfile.ZipFile(wheel_path) as zf:
        for member in zf.namelist():
            if member.endswith("/"):
                continue
            # Reject zip members that could escape vendor/ (malformed wheel).
            norm = os.path.normpath(member)
            if norm.startswith("..") or os.path.isabs(norm):
                sys.exit("%s: refusing unsafe member %r" % (name, member))
            # Wheel .data sections: purelib belongs on the path root,
            # scripts/headers are not needed by this application.
            parts = norm.split(os.sep)
            if len(parts) >= 2 and parts[0].endswith(".data"):
                section = parts[1]
                if section == "purelib":
                    rel = os.path.join(*parts[2:])
                elif section in ("scripts", "headers", "purelib",
                                 "platlib", "data"):
                    continue
                else:
                    rel = norm  # unknown section: keep as-is
            else:
                rel = norm
            target = os.path.join(VENDOR_DIR, rel)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with zf.open(member) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)
    print("unpacked %s" % name)


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--force", action="store_true",
                   help="delete vendor/ and re-unpack everything")
    args = p.parse_args()

    if not os.path.isdir(WHEELS_DIR):
        sys.exit("wheels/ missing: run scripts/fetch-wheels.py first")
    if args.force and os.path.isdir(VENDOR_DIR):
        shutil.rmtree(VENDOR_DIR)
    os.makedirs(VENDOR_DIR, exist_ok=True)

    wheels = sorted(n for n in os.listdir(WHEELS_DIR) if n.endswith(".whl"))
    if not wheels:
        sys.exit("no .whl files in wheels/: run scripts/fetch-wheels.py first")

    # Exactly one cv2 in vendor/. img2table declares opencv-python-headless,
    # but rapidocr needs cv2.ximgproc, which only opencv-contrib-python ships
    # (measured: of 63 cv2 attributes used by rapidocr+img2table, ximgproc is
    # the only one headless lacks). Contrib is a superset of headless, so
    # keep contrib and drop the headless wheel here; requirements.txt pins
    # contrib for the same reason.
    if any(n.startswith("opencv_contrib_python") for n in wheels):
        kept = [n for n in wheels
                if not n.startswith("opencv_python_headless")]
        if len(kept) != len(wheels):
            print("skipping opencv-python-headless wheel: cv2 is provided "
                  "by opencv-contrib-python (needed for cv2.ximgproc)")
        wheels = kept

    # Two wheels that provide the same top-level package (e.g. opencv-python
    # and opencv-contrib-python both providing cv2) would silently merge
    # into one broken directory. requirements.txt pins exactly one provider;
    # this guard fails the build if that ever stops being true.
    provided = {}
    for wheel in wheels:
        with zipfile.ZipFile(os.path.join(WHEELS_DIR, wheel)) as zf:
            tops = {n.split("/", 1)[0] for n in zf.namelist()
                    if "/" in n and not n.startswith((".", "_"))
                    and not n.endswith(".dist-info/") }
            for top in {t for t in tops
                        if not t.endswith(".dist-info")}:
                if top in provided and top not in ("..",):
                    if provided[top] != wheel:
                        sys.exit("collision: %r provided by both %s and %s "
                                 "— pin one provider in requirements.txt"
                                 % (top, provided[top], wheel))
                provided[top] = wheel

    for wheel in wheels:
        unpack_one(os.path.join(WHEELS_DIR, wheel))
    print("vendor/: %d top-level entries in %s"
          % (len(os.listdir(VENDOR_DIR)), VENDOR_DIR))


if __name__ == "__main__":
    main()
