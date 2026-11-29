"""Wrapper around the rapidocr 3.x API (ONNX Runtime engine).

The recognition stage uses a Cyrillic model shipped in the project's ``models/``
directory (installed at ``/opt/scan2ocr/models``); the text detector is the
language-independent stock model. The orientation classifier is disabled
(``Global.use_cls`` is False) and no classifier model file is shipped. Nothing
is downloaded at runtime.
"""
import os
from statistics import median

import cv2
import numpy as np

from . import config


def split_line_into_columns(words, threshold):
    """Split one text line into horizontal runs (page columns).

    A line grouped by Y coordinate may still mix the columns of a two-column
    page: the words of the left column and the words of the right column share
    one baseline. Sorting the words by their left edge and cutting where the
    horizontal gap between neighbours is clearly larger than the words themselves
    separates those columns again.

    Args:
        words: list[dict] — RapidOCR records with ``box`` (four corners),
            ``text`` and ``confidence``.
        threshold: minimum horizontal gap in pixels that starts a new run.

    Returns:
        list[list[dict]] — the words grouped into horizontal runs, left to right;
        every word keeps its original order inside a run (sorted by ``box[0][0]``).
    """
    ordered = sorted(words, key=lambda w: int(w["box"][0][0]))

    runs = []
    current = []
    prev = None
    for word in ordered:
        x1 = int(word["box"][0][0])
        if prev is not None and x1 - int(prev["box"][2][0]) > threshold:
            runs.append(current)
            current = []
        current.append(word)
        prev = word

    if current:
        runs.append(current)
    return runs


def column_gap_threshold(words):
    """Derive the column gap threshold from the line's own box heights.

    RapidOCR's detector returns line-level boxes, not words: on the sample
    presentment page 1 gives 52 boxes with a median width of 768 px, so a
    width-based threshold (1152 px) exceeds the real 308 px column gap and
    never fires. Box height is the scale-free proxy for text size, so the
    threshold tracks the actual line height instead.

    Args:
        words: list[dict] — RapidOCR records of one line group with ``box``
        (four corners).

    Returns:
        float — ``max(30, 2.0 * median_box_height)`` in pixels; 30.0 for an
        empty word list.
    """
    heights = [int(w["box"][2][1]) - int(w["box"][0][1]) for w in words]
    if not heights:
        return 30.0
    return max(30.0, 2.0 * median(heights))


def find_column_split_offsets(crop, min_gap):
    """Locate the vertical whitespace gutters inside one detector box.

    RapidOCR's detector returns line-level boxes, and on a two-column page one
    box can straddle the blank gutter between the columns. Before the text
    is ever grouped by Y coordinate, the recognizer has already read both
    columns as one string and interleaved them, so the cut has to be found in
    the pixels of the box itself. This helper works on the crop alone: it
    binarizes it, counts the ink in every column and reports the centre of each
    blank run that is at least ``min_gap`` columns wide.

    Args:
        crop: numpy array — a grayscale, BGR or binary crop of one detector box.
        min_gap: int — minimum width in pixels of a blank run that counts as a
            column gutter. Ordinary inter-word gaps at 300 dpi are 15-25 px,
            so the caller passes a threshold well above them.

    Returns:
        list[int] — the centre x of every qualifying blank run, in crop
        coordinates, left to right. An empty list when the crop carries no ink,
        when every column carries ink, or when no blank run is wide enough.
        Blank margins to the left of the first and to the right of the last
        inked column are never reported: they are page margin, not a gutter.
    """
    if crop is None or getattr(crop, "size", 0) == 0 or min_gap < 1:
        return []

    gray = crop if crop.ndim == 2 else cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)

    # Otsu keeps the helper usable for both a grayscale scan crop and a hand-made
    # 0/255 binary array; THRESH_BINARY_INV puts the ink on white.
    _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

    # One stray pixel in a column (resampling noise) still belongs to a gutter,
    # so "ink" means more than one dark pixel in the column.
    ink_per_column = np.count_nonzero(binary, axis=0)
    ink = ink_per_column > 1
    if not ink.any():
        # A crop without real ink has no columns to separate.
        return []

    # The blank margins left and right of the ink are not gutters: cutting at
    # their centre would produce an empty sliver and veto the whole cut, which
    # is exactly what a detector box with a blank left margin looks like. Only
    # blank runs strictly between the first and the last inked column count.
    first = int(np.flatnonzero(ink)[0])
    last = int(np.flatnonzero(ink)[-1])

    offsets = []
    run_start = None
    for x in range(first, last + 1):
        if not bool(ink[x]):
            if run_start is None:
                run_start = x
        elif run_start is not None:
            if x - run_start >= min_gap:
                offsets.append((run_start + x) // 2)
            run_start = None
    return offsets


class RapidOCRWrapper:
    """Wrapper around RapidOCR, used by img2table and by the layout analysis.

    Two modes are supported:
      - detect / detect_lines: records with box, text and confidence
      - detect_as_img2table: OCRData-style records for img2table.extract_tables
    """

    def __init__(self, model_dir=None, use_det=True, use_cls=False, use_rec=True):
        self.model_dir = model_dir or config.MODEL_DIR
        self.use_det = use_det
        self.use_cls = use_cls
        self.use_rec = use_rec

        # rapidocr 3.x parameter keys, verified against python/rapidocr/config.yaml
        # upstream: Det.model_path, Rec.model_path, Rec.rec_keys_path (the
        # character dictionary of the Cyrillic model) and Rec.rec_img_shape.
        # No Cls.model_path: the orientation classifier is switched off below.
        # Rec.engine_type already defaults to "onnxruntime", so neither EngineType
        # nor ModelType has to be imported. Pinning the model files and the
        # dictionary keeps the whole run offline.
        params = config.model_paths()
        if model_dir and os.path.abspath(model_dir) != os.path.abspath(config.MODEL_DIR):
            params = self._repoint(params, model_dir)

        params["Global.use_det"] = self.use_det
        params["Global.use_cls"] = self.use_cls
        params["Global.use_rec"] = self.use_rec
        self.params = params

        self._engine = None
        # Lazily built recognition-only engine, used to re-read the sub-crops
        # of an over-wide detector box (see _split_record). Built once per
        # wrapper instance because loading the recognizer is the expensive part.
        self._rec_engine = None

    @staticmethod
    def _repoint(params, model_dir):
        """Point every model entry of params at an explicitly given directory."""
        repointed = {}
        for key, value in params.items():
            if key.endswith(".model_path") or key == "Rec.rec_keys_path":
                path = os.path.join(model_dir, os.path.basename(value))
                if not os.path.isfile(path):
                    raise FileNotFoundError("Model file not found: %s" % path)
                repointed[key] = path
            else:
                repointed[key] = value
        return repointed

    def _get_engine(self):
        """Lazily build the RapidOCR engine from the local model files."""
        if self._engine is None:
            from rapidocr import RapidOCR

            engine = RapidOCR(params=self.params)
            self._widen_recognizer(engine)
            self._engine = engine
        return self._engine

    def _widen_recognizer(self, engine):
        """Reshape the recognizer to the canvas width the model expects.

        The shipped Cyrillic model was trained with a recognition width of
        ``config.REC_IMG_WIDTH`` (640) pixels, while rapidocr defaults to 320,
        which degrades it. The recipe from the model card is applied: the
        configured shape gives the model its canvas, then the recognizer is
        patched so that the canvas never falls below that width while each
        text box keeps its own aspect ratio.
        """
        if not self.use_rec:
            return

        # rapidocr 3.x builds the recognizer lazily: engine.text_rec is None
        # until the first run, so ask the engine to build it instead of waiting
        # for a call to happen. _load_rec_model() is exactly what the call path
        # invokes, so the recognizer ends up configured identically.
        rec = None
        loader = getattr(engine, "_load_rec_model", None)
        if callable(loader):
            rec = loader()
        else:
            rec = getattr(engine, "text_rec", None)

        if rec is None or not hasattr(rec, "resize_norm_img"):
            raise RuntimeError(
                "The installed rapidocr build exposes no 'text_rec' recognizer, "
                "so the recognition canvas cannot be widened to %d px as this "
                "model requires. Install rapidocr>=3.10.0,<4.0."
                % config.REC_IMG_WIDTH
            )

        height = rec.rec_image_shape[1]
        original_resize = rec.resize_norm_img
        # A square base shape keeps the per-box ratio under the wrapper's control.
        rec.rec_image_shape = [rec.rec_image_shape[0], height, height]
        rec.resize_norm_img = lambda img, ratio: original_resize(
            img, max(config.REC_IMG_WIDTH / float(height), 1.5 * ratio)
        )

    def _get_rec_engine(self):
        """Return the cached recognition-only engine used for re-cut crops.

        ``RapidOCRWrapper(use_det=False)`` runs the recognizer on the whole
        image it is given, which is exactly what a crop of one detector box
        needs; its ``_get_engine`` applies the same ``_widen_recognizer`` patch,
        so the re-read uses the identical Cyrillic model and canvas width.
        """
        if self._rec_engine is None:
            self._rec_engine = RapidOCRWrapper(model_dir=self.model_dir, use_det=False)
        return self._rec_engine

    def _split_record(self, record, img):
        """Re-cut one over-wide detector box into per-column sub-records.

        Returns:
            list[dict] — the sub-records with boxes remapped to page
            coordinates, or an empty list when the box must be kept as it is
            (too narrow to hold two columns, no qualifying gutter, a sub-crop
            too narrow to be a text column, or a re-recognition that produced
            no usable text).

        Args:
            record: dict — one record as produced by ``detect``.
            img: numpy array — the page image the record belongs to.
        """
        if img is None or getattr(img, "ndim", 0) < 2:
            return []

        pts = np.asarray(record["box"], dtype=np.float32)
        x1 = max(0, int(np.floor(pts[:, 0].min())))
        x2 = min(int(img.shape[1]), int(np.ceil(pts[:, 0].max())))
        y1 = max(0, int(np.floor(pts[:, 1].min())))
        y2 = min(int(img.shape[0]), int(np.ceil(pts[:, 1].max())))
        width = x2 - x1
        height = y2 - y1
        if width < 4 or height < 4:
            return []

        # The gutter threshold tracks the line's own height, and it has to be
        # twice the height, not one: measured over both samples, a threshold of
        # ``max(30, height)`` fires on 12 records whose "gutters" are 41-82 px
        # wide inter-word gaps in justified body text and in table cells, and
        # the re-read then interleaves the fragments (the Scan sample gained 13
        # duplicated words). The real column gutter of the presentment header
        # is 308 px on a 55 px line, so 2.0 * height separates the two cases
        # with a wide margin, and it matches ``column_gap_threshold`` in
        # layout.py, which the paragraph layer already cut these columns by.
        min_gap = max(30, 2 * height)
        if width < 2 * min_gap:
            # Too narrow to contain a gutter plus two columns of text.
            return []

        # Vertical padding keeps ascenders and descenders inside the crop; the
        # detector box is usually tight against the glyphs.
        pad_y = max(2, int(round(0.10 * height)))
        crop_y1 = max(0, y1 - pad_y)
        crop_y2 = min(int(img.shape[0]), y2 + pad_y)
        crop = img[crop_y1:crop_y2, x1:x2]

        offsets = find_column_split_offsets(crop, min_gap)
        if not offsets:
            return []

        # A column narrower than one average glyph (about half the line height)
        # is a sliver, not a text column: refuse the whole cut rather than drop
        # part of the line.
        min_sub_width = max(10, int(round(0.5 * height)))
        bounds = [0] + offsets + [width]
        if any(b - a < min_sub_width for a, b in zip(bounds, bounds[1:])):
            return []

        rec_engine = self._get_rec_engine()
        sub_records = []
        for a, b in zip(bounds, bounds[1:]):
            sub_x1 = x1 + a
            sub_x2 = x1 + b
            sub_crop = img[crop_y1:crop_y2, sub_x1:sub_x2]
            found = rec_engine.detect(sub_crop)
            usable = [item for item in found if str(item["text"]).strip()]
            if not usable:
                # One column came back empty: keeping the original record is
                # safer than publishing half of the line.
                return []
            for item in usable:
                sub_box = [[int(px) + sub_x1, int(py) + crop_y1]
                           for px, py in item["box"]]
                sub_records.append({
                    "box": sub_box,
                    "text": item["text"],
                    "confidence": item["confidence"],
                })

        return sub_records

    def detect(self, image):
        """Recognize text on an image.

        Args:
            image: numpy array (BGR) or a file path.

        Returns:
            list[dict] — each element:
                {
                    "box": [[x1,y1], [x2,y2], [x3,y3], [x4,y4]],
                    "text": str,
                    "confidence": float,
                }
        """
        if isinstance(image, str):
            img = cv2.imread(image, cv2.IMREAD_COLOR)
        else:
            img = image

        engine = self._get_engine()
        result = engine(img)  # RapidOCROutput with .boxes/.txts/.scores, or TextRecOutput

        if result.txts is None or len(result.txts) == 0:
            return []

        # TextRecOutput (use_det=False) has no ``boxes`` field at all, so the
        # attribute must be read defensively rather than assumed present.
        boxes = getattr(result, "boxes", None)
        if boxes is None or len(boxes) == 0:
            # Recognition-only mode returns .txts and .scores but no boxes: the
            # recognizer saw exactly one image, the one handed over, so its box
            # is the whole image. Synthesizing it keeps the documented record
            # shape and lets the caller remap coordinates into page space.
            height, width = img.shape[0], img.shape[1]
            boxes = [[[0, 0], [width, 0], [width, height], [0, height]]]

        records = []
        for i in range(len(boxes)):
            box = boxes[i]
            text = result.txts[i]
            confidence = result.scores[i]

            if isinstance(box, list):
                box_list = box
            else:
                box_list = box.tolist()

            records.append({
                "box": box_list,
                "text": str(text),
                "confidence": float(confidence),
            })

        # The detector-box re-cut only makes sense for a detection pass: with
        # use_det=False the single box already is the crop that was handed over,
        # so re-splitting it would cut a deliberately supplied text line.
        if self.use_det:
            records = self._resplit_wide_records(records, img)
        return records

    def _resplit_wide_records(self, records, img):
        """Replace every detector box that straddles a column gutter.

        A line-level box that spans the blank gutter of a two-column page is
        recognized as one string with the two columns interleaved, and no
        later Y-grouping or horizontal-run splitting can undo that damage
        because the text is already mixed. Cutting the box in the pixel domain
        and re-recognizing the halves keeps the two columns apart from the
        start.

        Args:
            records: list[dict] — records as produced by ``detect``.
            img: numpy array — the page image the records belong to.

        Returns:
            list[dict] — the same records, with some of them replaced by the
            sub-records of their crop; order is preserved.
        """
        result = []
        for record in records:
            sub_records = self._split_record(record, img)
            if sub_records:
                result.extend(sub_records)
            else:
                result.append(record)
        return result

    def detect_as_img2table(self, image):
        """Recognize and return results in the format OCRData for img2table.

        Words that belong to the same text line share a ``parent`` id. img2table
        groups records by ``parent`` and joins the groups with newlines, so a
        stable line id is what keeps multi-line cells readable instead of
        collapsing every word of a cell onto one line.

        Note: this path deliberately does NOT get the detector-box re-cut that
        ``detect`` performs. Table cells are single-column by construction, so
        the two-column defect stage 8 targets is out of scope here and img2table
        keeps seeing the raw detector records.

        Args:
            image: numpy array (BGR) or a file path.

        Returns:
            dict[int, list[dict]] — {page_number: [records]}
            Each record: {id, parent, value, confidence, x1, y1, x2, y2}
            ``parent`` is a stable line id (int), ``confidence`` is 0-100.
        """
        if isinstance(image, str):
            img = cv2.imread(image, cv2.IMREAD_COLOR)
        else:
            # Assume this is a numpy array
            img = image

        engine = self._get_engine()
        result = engine(img)

        if result.boxes is None or len(result.boxes) == 0:
            return {}

        boxes = []
        for idx in range(len(result.boxes)):
            pts = np.array(result.boxes[idx]).astype(np.float32)
            boxes.append({
                "x1": int(min(pts[:, 0])),
                "y1": int(min(pts[:, 1])),
                "x2": int(max(pts[:, 0])),
                "y2": int(max(pts[:, 1])),
            })

        # Group the boxes into text lines: same baseline within a tolerance
        # derived from the median word height, so the grouping survives both
        # dense and sparse layouts.
        heights = sorted(box["y2"] - box["y1"] for box in boxes)
        tolerance = max(8, int(0.6 * heights[len(heights) // 2]))

        line_ids = [None] * len(boxes)
        order = sorted(range(len(boxes)), key=lambda i: (boxes[i]["y1"], boxes[i]["x1"]))
        line_id = -1
        current_y = None
        for i in order:
            y = boxes[i]["y1"]
            if current_y is None or y - current_y > tolerance:
                line_id += 1
                current_y = y
            line_ids[i] = line_id

        records = []
        for idx in range(len(result.boxes)):
            box = boxes[idx]
            records.append({
                "id": idx,
                "parent": line_ids[idx],  # stable line id, keeps line breaks
                "value": str(result.txts[idx]),
                "confidence": float(result.scores[idx]) * 100,  # img2table expects 0-100
                "x1": box["x1"],
                "y1": box["y1"],
                "x2": box["x2"],
                "y2": box["y2"],
            })

        return {0: records}  # one page (page 0)

    def detect_lines(self, image):
        """Group words into lines by Y coordinate, then by horizontal run.

        Words sharing a baseline are one line; a line is split again wherever
        the horizontal gap between neighbouring words is clearly larger than
        the words themselves, so the columns of a two-column page never merge.

        Args:
            image: numpy array or a file path.

        Returns:
            list[dict] — each entry:
                {
                    "line": str,
                    "y1": int,  # top boundary of the line
                    "y2": int,  # bottom boundary of the line
                    "x1": int,  # left boundary of the first character
                    "x2": int,  # right boundary of the last character
                    "confidence": float,
                    "words": [(text, confidence), ...],
                }
        """
        words = self.detect(image)
        if not words:
            return []

        # Group by Y with tolerance
        tolerance = 10  # pixels
        lines = []
        current_line = []
        current_y = None

        for word in sorted(words, key=lambda w: w["box"][0][1]):  # sorted by Y
            y = int(word["box"][0][1])
            if current_y is None:
                current_y = y
                current_line.append(word)
            elif abs(y - current_y) <= tolerance:
                current_line.append(word)
            else:
                lines.extend(self._build_line(run) for run in
                             split_line_into_columns(current_line,
                                                      column_gap_threshold(current_line)))
                current_line = [word]
                current_y = y

        if current_line:
            lines.extend(self._build_line(run) for run in
                         split_line_into_columns(current_line,
                                                  column_gap_threshold(current_line)))

        return lines

    def _build_line(self, words):
        """Combine words into a single line."""
        text = " ".join(w["text"] for w in sorted(words, key=lambda w: w["box"][0][0]))
        y1 = int(min(w["box"][0][1] for w in words))
        y2 = int(max(w["box"][2][1] for w in words))
        x1 = int(min(w["box"][0][0] for w in words))
        x2 = int(max(w["box"][2][0] for w in words))
        avg_conf = sum(w["confidence"] for w in words) / len(words)

        return {
            "line": text,
            "y1": y1,
            "y2": y2,
            "x1": x1,
            "x2": x2,
            "confidence": avg_conf,
            "words": [(w["text"], w["confidence"]) for w in sorted(words, key=lambda w: w["box"][0][0])],
        }
