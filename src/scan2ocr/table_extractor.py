"""Table extraction through img2table + RapidOCR."""
import os

from . import config


class Img2TableExtractor:
    """Wrapper around img2table for table detection and extraction.

    Works like this:
      1. img2table.detect_tables() finds the table borders (without OCR).
      2. RapidOCR recognizes the text in each cell.
      3. The merged-cell structure (rowspan/colspan) is preserved.
    """

    def __init__(self, ocr_engine=None):
        self.ocr_engine = ocr_engine
        self._imported = False

    def _ensure_imported(self):
        if not self._imported:
            import img2table  # noqa: F401
            self._imported = True

    def detect_tables(self, image_path):
        """Detect tables on an image.

        Args:
            image_path: path to a PNG file (after deskew).

        Returns:
            list[dict] — one entry per table:
                {
                    "image": img2table Image object,
                    "table": Table object,
                    "rows": int,
                    "cols": int,
                }
        """
        self._ensure_imported()

        from img2table.document import Image as Img2Image

        img = Img2Image(image_path, detect_rotation=False)
        tables = img.detect_tables(
            tables_threshold=0.5,  # minimum threshold for detection
        )

        results = []
        for table in tables:
            results.append({
                "image": img,
                "table": table,
                "rows": len(table.rows),
                "cols": max(len(row.cells) for row in table.rows) if table.rows else 0,
            })

        return results

    def extract_table_text(self, table_info):
        """Extract the text of a detected table with RapidOCR.

        Args:
            table_info: dict from detect_tables().

        Returns:
            list[list[str|None]] — two-dimensional array (rows x columns).
            None means an empty cell.
        """
        img = table_info["image"]
        table = table_info["table"]

        if self.ocr_engine is None:
            raise ValueError("ocr_engine (RapidOCR) is required")

        # Run RapidOCR on every cell
        img_array = self._image_to_array(img)

        for row_idx, row in enumerate(table.rows):
            for col_idx, cell in enumerate(row.cells):
                # Get the cell coordinates
                x1, y1, x2, y2 = cell.x1, cell.y1, cell.x2, cell.y2

                # Crop the cell region
                cell_img = img_array[y1:y2, x1:x2]

                if cell_img.size == 0:
                    cell.content = None
                    continue

                # Recognize the text in the cell
                words = self.ocr_engine.detect(cell_img)
                if words:
                    # Sort by X and join
                    text = " ".join(
                        w["text"] for w in sorted(words, key=lambda w: w["box"][0][0])
                    )
                    cell.content = text.strip() or None
                else:
                    cell.content = None

        return [[cell.content for cell in row.cells] for row in table.rows]

    def _image_to_array(self, img):
        """Convert an Image object to a numpy array."""
        import cv2
        return cv2.imread(img.src, cv2.IMREAD_COLOR)

    def extract_tables_from_pdf(self, pdf_path, pages=None):
        """Extract tables from a PDF (all pages).

        Args:
            pdf_path: path to the PDF.
            pages: list of page numbers (None = all).

        Returns:
            list[dict] — one dict per detected table:
                {
                    "page": int,          # page number
                    "pdf_path": str,
                    "table": Table,
                    "text": list[list[str]],
                }
        """
        self._ensure_imported()

        from img2table.document import PDF as Img2PDF

        pdf = Img2PDF(
            pdf_path,
            pages=pages,
            detect_rotation=False,
            pdf_text_extraction=False,  # use OCR
        )

        results = []
        for page_num in range(len(pdf.pages)):
            page_img = pdf.pages[page_num]
            tables = page_img.detect_tables(
                tables_threshold=0.5,
            )

            for table in tables:
                # Extract the text with RapidOCR
                img_array = self._image_to_array(page_img)

                text_grid = []
                for row in table.rows:
                    row_text = []
                    for cell in row.cells:
                        x1, y1, x2, y2 = cell.x1, cell.y1, cell.x2, cell.y2
                        cell_img = img_array[y1:y2, x1:x2]

                        if cell_img.size == 0:
                            row_text.append(None)
                            continue

                        words = self.ocr_engine.detect(cell_img)
                        if words:
                            text = " ".join(
                                w["text"] for w in sorted(words, key=lambda w: w["box"][0][0])
                            )
                            row_text.append(text.strip() or None)
                        else:
                            row_text.append(None)

                    text_grid.append(row_text)

                results.append({
                    "page": page_num,
                    "pdf_path": pdf_path,
                    "table": table,
                    "text": text_grid,
                    "rows": len(table.rows),
                    "cols": max(len(row.cells) for row in table.rows) if table.rows else 0,
                })

        return results
