"""Table extraction through img2table 2.x + RapidOCR."""


def _ocr_data_class():
    """Return the OCRData class of the installed img2table.

    Returns:
        type — img2table OCRData dataclass.
    """
    try:
        from img2table.ocr import OCRData
    except ImportError:
        # img2table 2.0 keeps OCRData in a private module and does not
        # re-export it from img2table.ocr.
        from img2table.ocr._types import OCRData
    return OCRData


def _bbox_dict(table):
    """Return the bounding box of an ExtractedTable as plain integers.

    img2table 2.x stores the table borders on ``ExtractedTable.bbox``
    (a ``BBox`` dataclass with the fields x1, y1, x2, y2 in page pixels).

    Args:
        table: img2table ExtractedTable.

    Returns:
        dict | None — {"x1": int, "y1": int, "x2": int, "y2": int}, or None
        when the table object carries no bounding box.
    """
    bbox = getattr(table, "bbox", None)
    if bbox is None:
        return None
    return {
        "x1": int(bbox.x1),
        "y1": int(bbox.y1),
        "x2": int(bbox.x2),
        "y2": int(bbox.y2),
    }


class Img2TableExtractor:
    """Wrapper around img2table for table detection and extraction.

    Works like this:
      1. RapidOCR recognizes the whole page once, through
         ``ocr_engine.detect_as_img2table()``.
      2. The word records are handed to img2table as ``ocr_data``, so img2table
         never runs (and never downloads) its own OCR engine.
      3. ``Image.extract_tables()`` finds the table borders and maps the
         records onto the cells; the text is read straight from the
         ``ExtractedTable.content`` structure.
    """

    def __init__(self, ocr_engine=None, min_confidence=50):
        self.ocr_engine = ocr_engine
        self.min_confidence = min_confidence

    def _build_ocr_data(self, image_path):
        """Recognize a page with our own OCR and wrap it as img2table OCRData.

        Args:
            image_path: path to the page image.

        Returns:
            OCRData | None — None when no OCR engine is configured or when
            the page contains no recognized words.
        """
        if self.ocr_engine is None:
            return None

        records = self.ocr_engine.detect_as_img2table(image_path)
        if not records:
            return None

        return _ocr_data_class()(records=records)

    def detect_tables(self, image_path):
        """Detect tables on an image.

        Args:
            image_path: path to a PNG file (after deskew).

        Returns:
            list[dict] — one entry per table:
                {
                    "image": img2table Image object,
                    "table": ExtractedTable,
                    "bbox": {"x1": int, "y1": int, "x2": int, "y2": int},
                    "rows": int,
                    "cols": int,
                }
            ``bbox`` holds the table borders in page pixels (from
            ``ExtractedTable.bbox``), so body text can be filtered against it.
        """
        from img2table.document import Image as Img2Image

        ocr_data = self._build_ocr_data(image_path)

        img = Img2Image(image_path, detect_rotation=False, ocr_data=ocr_data)

        # ocr=None keeps img2table from instantiating its own OCR engine,
        # which would try to fetch a model from the network.
        tables = img.extract_tables(
            ocr=None,
            implicit_rows=False,     # conservative: only explicit borders
            implicit_columns=False,  # conservative: only explicit borders
            borderless_tables=False,
            min_confidence=self.min_confidence,  # 0-99 scale, our OCR confidence
            max_workers=1,
        )

        results = []
        for table in tables:
            content = table.content or {}
            results.append({
                "image": img,
                "table": table,
                "bbox": _bbox_dict(table),
                "rows": len(content),
                "cols": max((len(cells) for cells in content.values()), default=0),
            })

        return results

    def extract_table_text(self, table_info):
        """Extract the text of a detected table.

        The text was already produced by our RapidOCR run and mapped onto the
        cells by img2table, so nothing is recognized again here.

        Args:
            table_info: dict from detect_tables().

        Returns:
            list[list[str|None]] — two-dimensional array (rows x columns).
            None means an empty cell. Multi-line cells keep their line breaks.
        """
        if self.ocr_engine is None:
            raise ValueError("ocr_engine (RapidOCR) is required")

        table = table_info["table"]
        content = table.content or {}

        grid = []
        for cells in content.values():
            row_text = []
            for cell in cells:
                value = getattr(cell, "value", None)
                row_text.append(value.strip() if isinstance(value, str) and value.strip() else None)
            grid.append(row_text)

        return grid
