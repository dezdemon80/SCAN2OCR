# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the portable Windows 10 x64 build of scan2ocr.

Two executables share one onedir bundle:

    scan2ocr.exe        console CLI   (windows/entry_cli.py)
    scan2ocr-gui.exe    windowed GUI  (windows/entry_gui.py)

Both live in dist-win/scan2ocr/ next to a single _internal/ that carries the
Python runtime, the app package, the OCR models and the bundled poppler and
pandoc helpers, so the whole folder runs fully offline on any Windows 10 x64
machine without installing anything.

Prerequisites (from the repository root):
    python scripts/fetch-models.py        (OCR models    -> models/)
    python scripts/fetch-win-tools.py     (pdftoppm, pandoc -> win-tools/)

Build (from the repository root, with .venv-win active):
    .venv-win/Scripts/python.exe -m PyInstaller windows/scan2ocr.spec \
        --noconfirm --distpath dist-win --workpath build-win
"""
import os

from PyInstaller.utils.hooks import collect_all

REPO = os.path.dirname(SPECPATH)  # the spec lives in windows/
SRC = os.path.join(REPO, "src")
MODELS = os.path.join(REPO, "models")
WIN_TOOLS = os.path.join(REPO, "win-tools")

# Build inputs must be present — fail early with instructions instead of
# producing a bundle that cannot find its models or tools at run time.
required = [
    os.path.join(MODELS, "ch_PP-OCRv4_det_infer.onnx"),
    os.path.join(MODELS, "rec_ru.onnx"),
    os.path.join(WIN_TOOLS, "poppler", "Library", "bin", "pdftoppm.exe"),
    os.path.join(WIN_TOOLS, "pandoc", "pandoc.exe"),
]
missing = [p for p in required if not os.path.isfile(p)]
if missing:
    raise SystemExit(
        "missing build inputs:\n  " + "\n  ".join(missing) +
        "\nrun scripts/fetch-models.py and scripts/fetch-win-tools.py first")

datas = [
    # OCR models (RapidOCR + the Cyrillic recognition model)
    (MODELS, "models"),
    # poppler: pdftoppm.exe + its DLLs, kept together so the subprocess
    # resolves them from its own directory
    (os.path.join(WIN_TOOLS, "poppler", "Library", "bin"),
     os.path.join("tools", "poppler", "bin")),
    # pandoc single exe
    (os.path.join(WIN_TOOLS, "pandoc", "pandoc.exe"),
     os.path.join("tools", "pandoc")),
]

binaries = []
hiddenimports = []
# Packages that load data files / extensions dynamically at run time.
for pkg in ("rapidocr", "img2table"):
    pkg_datas, pkg_binaries, pkg_hidden = collect_all(pkg)
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hidden


def make_analysis(script):
    return Analysis(
        [script],
        pathex=[SRC],
        binaries=binaries,
        datas=datas,
        hiddenimports=hiddenimports,
        hookspath=[],
        hooksconfig={},
        runtime_hooks=[],
        excludes=[],
        noarchive=False,
        optimize=0,
    )


a_cli = make_analysis(os.path.join(REPO, "windows", "entry_cli.py"))
a_gui = make_analysis(os.path.join(REPO, "windows", "entry_gui.py"))

pyz_cli = PYZ(a_cli.pure, a_cli.zipped_data)
pyz_gui = PYZ(a_gui.pure, a_gui.zipped_data)

exe_cli = EXE(
    pyz_cli,
    a_cli.scripts,
    [],
    exclude_binaries=True,
    name="scan2ocr",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,  # CLI: keep the console window for progress output
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

exe_gui = EXE(
    pyz_gui,
    a_gui.scripts,
    [],
    exclude_binaries=True,
    name="scan2ocr-gui",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,  # GUI: no console window
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

# One shared _internal/: the GUI's dependency set is the CLI's plus tkinter,
# so the GUI's binaries/datas are the superset; both lists are passed to be
# safe (duplicate destinations simply overwrite).
coll = COLLECT(
    exe_cli,
    exe_gui,
    a_cli.binaries,
    a_gui.binaries,
    a_cli.datas,
    a_gui.datas,
    strip=False,
    upx=False,
    name="scan2ocr",
)