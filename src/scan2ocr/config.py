"""Paths and parameters of the application.

All RapidOCR model files are loaded from the project's ``models/`` directory
(installed at ``/opt/scan2ocr/models``). The runtime is offline-only: every
ONNX path, the recognition character dictionary and the recognition image shape
are passed explicitly to the rapidocr 3.x ``params`` mapping, so nothing is
ever downloaded.
"""
import os

APP_NAME = "scan2ocr"
APP_ROOT = os.environ.get("SCAN2OCR_ROOT", "/opt/" + APP_NAME)

DPI = int(os.environ.get("SCAN2OCR_DPI", "300"))
PANDOC = os.environ.get("SCAN2OCR_PANDOC", "pandoc")

# Directory with the model files. Override with SCAN2OCR_MODEL_DIR (used by tests).
MODEL_DIR = os.environ.get("SCAN2OCR_MODEL_DIR", os.path.join(APP_ROOT, "models"))

# Language-independent text detector. The orientation classifier is not
# shipped: the engine always runs with Global.use_cls set to False, so no
# Cls model file is needed.
DET_MODEL = os.path.join(MODEL_DIR, "ch_PP-OCRv4_det_infer.onnx")

# Cyrillic recognizer from the HuggingFace repository
# metrika-labs/PP-OCRv6_medium_rec_cyrillic_onnx: its ``inference.onnx`` is
# shipped as rec_ru.onnx, and the ``character_dict`` of its ``inference.yml``
# is exported as a plain one-entry-per-line keys file (rec_ru.txt).
REC_MODEL = os.path.join(MODEL_DIR, "rec_ru.onnx")
REC_KEYS = os.path.join(MODEL_DIR, "rec_ru.txt")

# Width in pixels of the recognition canvas. The shipped model was trained with
# a width of 640; rapidocr's default of 320 measurably degrades this model.
# Override with SCAN2OCR_REC_IMG_WIDTH when swapping the recognizer.
REC_IMG_WIDTH = int(os.environ.get("SCAN2OCR_REC_IMG_WIDTH", "640"))

# Phrase prefixing the missing-models error; tests/test_units.py asserts it.
_MISSING_MODELS_PHRASE = "OCR models not found"


def model_paths():
    """Return the rapidocr 3.x ``params`` mapping for offline model loading.

    The dotted keys follow the upstream configuration schema
    (``python/rapidocr/config.yaml`` of RapidAI/RapidOCR):
    ``Det.model_path``, ``Rec.model_path``,
    ``Rec.rec_keys_path`` and ``Rec.rec_img_shape``.
    ``Global.use_cls`` stays False everywhere, so no ``Cls.model_path`` is
    supplied.

    Returns:
        dict — parameters ready to be handed to ``RapidOCR(params=...)``.

    Raises:
        FileNotFoundError: if one of the required ONNX files is missing.
    """
    required = (DET_MODEL, REC_MODEL)
    missing = [path for path in required if not os.path.isfile(path)]
    if missing:
        raise FileNotFoundError(
            "%s: %s — expected them in %s"
            % (_MISSING_MODELS_PHRASE, ", ".join(missing), MODEL_DIR)
        )

    params = {
        "Det.model_path": DET_MODEL,
        "Rec.model_path": REC_MODEL,
        # The model card asks for a 640 px recognition canvas. ocr_engine.py
        # narrows this shape afterwards so that the canvas stays at least
        # REC_IMG_WIDTH wide while each box keeps its own aspect ratio.
        "Rec.rec_img_shape": [3, 48, REC_IMG_WIDTH],
    }
    if os.path.isfile(REC_KEYS):
        # This ONNX export embeds a "character" metadata block, so rapidocr
        # takes the dictionary from the model itself and ignores this key. It
        # is pinned anyway: should the metadata ever be absent, the fallback
        # would be a dictionary download, which is not allowed offline.
        params["Rec.rec_keys_path"] = REC_KEYS
    return params
