# scan2ocr

Recognition of scanned documents (PDF) into `.docx` — formatted text, no
embedded images. The generated file opens in R7-Office and MS Word.

## Pipeline

1. `pdftoppm` (poppler-utils) renders each PDF page to a PNG raster, 300 DPI by default.
2. Deskew — OpenCV `findContours` + `minAreaRect` corrects page skew.
3. RapidOCR (rapidocr 3.x, ONNX Runtime) recognises text from the local `.onnx`
   models in `models/`: the language-independent PP-OCRv4 detector plus the
   Cyrillic recognizer. The orientation classifier is disabled
   (`Global.use_cls = False`), so no classifier model is shipped.
4. `img2table.detect_tables()` with the RapidOCR wrapper finds tables; each cell
   is cropped and OCR'd separately.
5. Layout analysis — headings, first-line indents, alignment, paragraphs.
6. HTML builder — HTML with inline styles, `rowspan`/`colspan` for merged cells.
7. `pandoc` converts the HTML to DOCX (WordprocessingML).

## Dependencies

System packages (available in Astra Linux 1.7/1.8 repositories, x86-64):
`poppler-utils`, `pandoc`, `libgl1`, `libglib2.0-0`. The GUI additionally needs
`python3-tk`.

Python packages, pinned in `requirements.txt` (Python >= 3.10):

- `rapidocr>=3.10.0,<4.0` — the 3.x API (`from rapidocr import RapidOCR`)
- `onnxruntime>=1.16.0`
- `img2table[rapidocr]>=1.0.11`
- `opencv-python-headless>=4.8`
- `numpy>=1.24`

Install them with `pip install -r requirements.txt` into whatever interpreter
runs the app (system `python3` or your own venv). The `.deb` does not create a
venv: it installs the sources into `/usr/share/scan2ocr/` and two launcher
scripts into `/usr/bin/`, which import the packages from the system `python3`.

## Models

Everything is loaded from `models/` (installed at `/usr/share/scan2ocr/models`,
overridable with `SCAN2OCR_MODEL_DIR`). A source checkout works without
installation: the application looks in the `models/` directory next to its own
sources first. No network access at runtime.

Shipped files:

| File | What it is |
| --- | --- |
| `ch_PP-OCRv4_det_infer.onnx` | PP-OCRv4 text detector, language-independent (4.75 MB), from RapidOCR's ModelScope repository at tag `v3.4.0` |
| `rec_ru.onnx` | Cyrillic recognizer, `inference.onnx` from the Hugging Face repository `metrika-labs/PP-OCRv6_medium_rec_cyrillic_onnx` (59.86 MB) |
| `rec_ru.yml` | the `inference.yml` of that repository |
| `rec_ru.txt` | its `character_dict`, exported as one key per line |

No `ch_ppocr_mobile_v2.0_cls_infer.onnx`: the orientation classifier is off, so
no classifier model is needed.

The `.onnx` weights are **not** stored in this repository. Install them with:

```bash
python scripts/fetch-models.py
```

The script downloads the sources below into `models/` under the names the
application expects, and verifies every file against a recorded SHA-256 before
installing it:

| File | Source | SHA-256 |
| --- | --- | --- |
| `ch_PP-OCRv4_det_infer.onnx` | `https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.4.0/onnx/PP-OCRv4/det/ch_PP-OCRv4_det_infer.onnx` | `d2a7720d45a54257208b1e13e36a8479894cb74155a5efe29462512d42f49da9` |
| `rec_ru.onnx` | `https://huggingface.co/metrika-labs/PP-OCRv6_medium_rec_cyrillic_onnx/resolve/main/inference.onnx` | `997e543cc73c2f99935fce99a79a74a5165602c816e15cf2b3e923e5a3420ac0` |

The detector URL needs the `v3.4.0` revision segment — the same path without a
tag returns 404. From rapidocr 3.8.0 that file was renamed to
`ch_PP-OCRv4_det_mobile.onnx` (identical bytes), so the pinned tag is what keeps
this reproducible. Add `--force` to overwrite files that already exist.

`ocr_engine.py` applies the recipe from the model card: the recognizer canvas
is set to `[3, 48, 640]` and the recognizer is then patched so that the canvas
never becomes narrower than `REC_IMG_WIDTH` while each text box keeps its own
aspect ratio. If the installed rapidocr exposes no `text_rec` recognizer, the
engine raises an English `RuntimeError` telling you to install
`rapidocr>=3.10.0,<4.0`.

## Environment variables

| Variable | Default | Meaning |
| --- | --- | --- |
| `SCAN2OCR_ROOT` | `/usr/share/scan2ocr` | application root, used as the model-directory fallback |
| `SCAN2OCR_MODEL_DIR` | `models/` next to the sources, else `$SCAN2OCR_ROOT/models` | where the `.onnx` files and the keys file live |
| `SCAN2OCR_REC_IMG_WIDTH` | `640` | recognition canvas width; lower it when swapping in a recognizer trained at another width |
| `SCAN2OCR_DPI` | `300` | default rendering resolution |
| `SCAN2OCR_PANDOC` | `pandoc` | path to the pandoc executable |
| `SCAN2OCR_DESKEW_MIN_DEGREES` | `0.5` | measured skew below this leaves the page untouched (no resampling) |
| `SCAN2OCR_DESKEW_MAX_DEGREES` | `5` | largest skew considered and the clamp for a correction |
| `SCAN2OCR_DESKEW_STEP_DEGREES` | `0.5` | step of the candidate-angle search |

## Usage

### CLI

```bash
scan2ocr scan.pdf -o result.docx
scan2ocr *.pdf -o ~/documents --dpi 300 --no-deskew --keep-temp
scan2ocr-gui   # Tkinter GUI
```

Options:

- `-o, --output OUTPUT` — a `.docx` path for a single input, or a directory for several
- `--dpi N` — raster resolution (default 300)
- `--no-deskew` — skip skew correction
- `--keep-temp` — keep the temporary PNG rasters after processing

Per input, the CLI prints a summary line: pages, blocks, tables, words.
Failures are reported on stderr and the exit code is 1.

### GUI

Tkinter interface: a file list, an output directory picker, a DPI entry, a
deskew checkbox, a progress bar and a log pane. Processing runs in a worker
thread, so the window stays responsive.

## Building the .deb

```bash
debuild -b -uc -us    # or ./scripts/build.sh (Docker, run inside WSL)
```

The artifact is `scan2ocr_0.2.0-1_all.deb` in the parent directory. `scripts/build.sh`
copies the sources into the container first, because files on a Windows-mounted
volume arrive with mode 777 and `dpkg-deb` refuses to build the package.

## Installing on Astra

```bash
sudo apt install ./scan2ocr_0.2.0-1_all.deb
# or
sudo dpkg -i scan2ocr_0.2.0-1_all.deb && sudo apt -f install
```

The package installs:

- `/usr/share/scan2ocr/scan2ocr/` — the Python sources
- `/usr/bin/scan2ocr`, `/usr/bin/scan2ocr-gui` — launcher scripts
- `/usr/share/applications/scan2ocr.desktop` — menu entry

Model files are not part of the `.deb`: run `scripts/fetch-models.py` and copy
the resulting `models/*.onnx` into `/opt/scan2ocr/models/`, or point
`SCAN2OCR_MODEL_DIR` at the directory holding them.

## Tests

```bash
python -m unittest discover -s tests -p 'test_units.py' -v
python -m unittest discover -s tests -p 'test_pipeline.py' -v
# or: python -m pytest tests/   # ./scripts/test.sh does this inside Docker
```

`tests/test_units.py` covers config, layout and html_builder without external
dependencies; `tests/test_pipeline.py` drives `convert_pdf()` with mocks, so
neither suite needs real models, pandoc or poppler.

## Project structure

```
src/scan2ocr/
├── __init__.py       # version 0.2.0
├── __main__.py       # python -m scan2ocr
├── cli.py            # argparse CLI
├── gui.py            # Tkinter GUI
├── config.py         # paths, DPI, model files, env overrides
├── pdf_utils.py      # pdftoppm + deskew (OpenCV)
├── ocr_engine.py     # RapidOCRWrapper (rapidocr 3.x, offline params)
├── table_extractor.py# img2table.detect_tables wrapper
├── layout.py         # headings, indents, alignment, paragraphs
├── html_builder.py   # HTML with inline styles -> pandoc
└── pipeline.py       # ScanError + convert_pdf() pipeline
tests/                # unit + mocked pipeline tests
debian/               # control, rules, changelog, launcher scripts, .desktop
scripts/              # build.sh, test.sh, verify.sh, probe_stack.sh
models/               # rec_ru.yml / rec_ru.txt; the .onnx weights come from scripts/fetch-models.py
samples/              # real scanned legal documents, not in the repository
docker/               # builder image for the .deb build
```

## Limitations

- The exact layout of the scan is not reproduced: headings, indents and
  alignment come from heuristics, not from the original typography.
- Italics are not detected (only bold, from ink density).
- On dense scans RapidOCR can merge words — `--dpi 300` or higher helps.
- The GUI (Tkinter) requires X11/Wayland.
- Models load exclusively from `models/` / `/opt/scan2ocr/models/`; there are no
  network requests, so a missing model file fails fast with
  `OCR models not found: ...`.
