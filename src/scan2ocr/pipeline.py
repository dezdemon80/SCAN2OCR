"""Main pipeline: PDF → PNG → deskew → OCR → tables → HTML → DOCX."""
import os
import shutil

from . import config
from .pdf_utils import pdf_to_images, deskew, save_deskewed
from .ocr_engine import RapidOCRWrapper
from .table_extractor import Img2TableExtractor
from .layout import analyze_layout, filter_lines_in_tables, group_into_paragraphs
from .html_builder import build_html
from .docx_converter import html_to_docx


class ScanError(Exception):
    """Pipeline error."""
    pass


def convert_pdf(pdf_path, output_path=None, dpi=None, deskew_enabled=True,
                progress=None, keep_temp=False):
    """Convert a PDF scan into a .docx.

    Args:
        pdf_path: path to the input PDF.
        output_path: path of the output .docx (derived from the PDF name if None).
        dpi: raster resolution (defaults to config.DPI).
        deskew_enabled: whether to apply skew correction.
        progress: callback(stage, done, total) to report progress.
        keep_temp: keep the temporary files.

    Returns:
        dict — summary: {"pages": int, "blocks": int, "tables": int, "words": int}

    Raises:
        ScanError: if the pipeline cannot complete.
    """
    if not os.path.isfile(pdf_path):
        raise ScanError(f"PDF not found: {pdf_path}")

    # Determine the output path
    if output_path is None:
        base = os.path.splitext(os.path.basename(pdf_path))[0]
        output_path = os.path.join(os.path.dirname(pdf_path) or ".", base + ".docx")

    if dpi is None:
        dpi = config.DPI

    # Check the models
    try:
        config.model_paths()
    except FileNotFoundError as exc:
        raise ScanError(str(exc)) from exc

    # Initialize the components
    ocr_engine = RapidOCRWrapper()
    table_extractor = Img2TableExtractor(ocr_engine=ocr_engine)

    tmpdir = None
    stats = {"pages": 0, "blocks": 0, "tables": 0, "words": 0}

    try:
        # Step 1: PDF → PNG
        if progress:
            progress("Converting PDF to raster", 0, 1)

        images, tmpdir = pdf_to_images(pdf_path, dpi=dpi)
        total_pages = len(images)

        if total_pages == 0:
            raise ScanError("PDF has no pages or pdftoppm failed")

        # Steps 2-6: process each page
        all_paragraphs = []
        all_tables = []

        for page_idx, img_path in enumerate(images):
            if progress:
                progress(f"Processing page {page_idx + 1}/{total_pages}",
                         page_idx, total_pages)

            # Step 2: deskew
            if deskew_enabled:
                try:
                    deskewed = deskew(img_path)
                    deskewed_path = img_path.replace(".png", "_deskewed.png")
                    save_deskewed(deskewed, deskewed_path)
                    current_img = deskewed_path
                    page_width = deskewed.shape[1] if deskewed.ndim == 2 else deskewed.shape[1]
                except Exception:
                    current_img = img_path
                    # Try to get the width from the file
                    import cv2
                    tmp = cv2.imread(img_path, cv2.IMREAD_GRAYSCALE)
                    page_width = tmp.shape[1] if tmp is not None else 0
            else:
                current_img = img_path
                import cv2
                tmp = cv2.imread(img_path, cv2.IMREAD_GRAYSCALE)
                page_width = tmp.shape[1] if tmp is not None else 0

            # Step 3: OCR — extract lines
            lines = ocr_engine.detect_lines(current_img)
            stats["words"] += sum(len(l.get("words", [])) for l in lines)

            # Step 4: table detection, before the layout analysis, so that the
            # words inside the table borders can be removed from the body text
            # instead of reaching the document twice.
            table_bboxes = []
            try:
                table_results = table_extractor.detect_tables(current_img)
                for tinfo in table_results:
                    text_grid = table_extractor.extract_table_text(tinfo)
                    all_tables.append({
                        "page": page_idx,
                        "pdf_path": pdf_path,
                        "table": tinfo["table"],
                        "text": text_grid,
                        "rows": tinfo["rows"],
                        "cols": tinfo["cols"],
                    })
                    stats["tables"] += 1
                    if tinfo.get("bbox"):
                        table_bboxes.append(tinfo["bbox"])
            except Exception as exc:
                if progress:
                    progress(f"Table detection failed on page {page_idx + 1}",
                             page_idx, total_pages)

            # Step 5: layout analysis of the body lines only
            body_lines = filter_lines_in_tables(lines, table_bboxes)
            blocks = analyze_layout(body_lines, page_width=page_width)
            paragraphs = group_into_paragraphs(blocks)
            all_paragraphs.extend(paragraphs)
            stats["blocks"] += len(paragraphs)

        # Step 6: HTML generation
        if progress:
            progress("HTML generation", total_pages, total_pages + 1)

        html_content = build_html(all_paragraphs, tables=all_tables)

        # Step 7: DOCX conversion
        if progress:
            progress("DOCX conversion", total_pages + 1, total_pages + 2)

        html_to_docx(html_content, output_path)

        stats["pages"] = total_pages

        return stats

    except Exception as exc:
        if isinstance(exc, ScanError):
            raise
        raise ScanError(f"Pipeline error: {exc}") from exc
    finally:
        if not keep_temp and tmpdir is not None:
            shutil.rmtree(tmpdir, ignore_errors=True)
