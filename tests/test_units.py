"""Unit tests: config, layout, html_builder, deskew, column splitting, table filtering.

The deskew tests build their pages with numpy/cv2 instead of reading a sample
PDF, so this module needs numpy and opencv; no other test relies on them.
"""

import os
import sys
import tempfile
import unittest
from unittest.mock import patch, MagicMock

import numpy as np
import cv2

# Add the path to the sources
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from scan2ocr.config import (
    model_paths, DPI, DET_MODEL, REC_MODEL, MODEL_DIR,
    DESKEW_MIN_DEGREES, DESKEW_MAX_DEGREES, DESKEW_STEP_DEGREES,
)
from scan2ocr.layout import analyze_layout, filter_lines_in_tables, group_into_paragraphs
from scan2ocr.html_builder import build_html, _escape_html, _detect_merged_cells
from scan2ocr.pdf_utils import deskew, estimate_skew_angle
from scan2ocr.ocr_engine import split_line_into_columns, column_gap_threshold
from scan2ocr.table_extractor import _bbox_dict


class ConfigTests(unittest.TestCase):
    """Tests for the config module."""

    def test_model_paths_all_found(self):
        """All required model files exist — returns the params dict."""
        with tempfile.TemporaryDirectory() as tmpdir:
            # Create fake model files: detector plus the Cyrillic recognizer only
            for name in ("ch_PP-OCRv4_det_infer.onnx", "rec_ru.onnx"):
                open(os.path.join(tmpdir, name), "w").close()

            with patch("scan2ocr.config.DET_MODEL", os.path.join(tmpdir, "ch_PP-OCRv4_det_infer.onnx")), \
                 patch("scan2ocr.config.REC_MODEL", os.path.join(tmpdir, "rec_ru.onnx")):
                result = model_paths()
                self.assertIn("Det.model_path", result)
                self.assertIn("Rec.model_path", result)
                # The orientation classifier is off: no Cls entry is expected.
                self.assertNotIn("Cls.model_path", result)

    def test_model_paths_missing_raises(self):
        """At least one model file missing — FileNotFoundError."""
        with patch("scan2ocr.config.DET_MODEL", "/no/such/file/ch_PP-OCRv4_det_infer.onnx"), \
             patch("scan2ocr.config.REC_MODEL", "/no/such/file/rec_ru.onnx"):
            with self.assertRaises(FileNotFoundError) as ctx:
                model_paths()
            self.assertIn("OCR models not found", str(ctx.exception))

    def test_model_paths_partial_missing(self):
        """Detector present, recognizer missing — FileNotFoundError."""
        with tempfile.TemporaryDirectory() as tmpdir:
            det_path = os.path.join(tmpdir, "ch_PP-OCRv4_det_infer.onnx")
            open(det_path, "w").close()

            with patch("scan2ocr.config.DET_MODEL", det_path), \
                 patch("scan2ocr.config.REC_MODEL", "/no/such/file/rec_ru.onnx"):
                with self.assertRaises(FileNotFoundError):
                    model_paths()

    def test_dpi_default(self):
        """DPI default is 300."""
        self.assertEqual(DPI, 300)

    def test_deskew_knob_defaults(self):
        """Deskew knobs default to 0.5 / 5 / 0.5 degrees."""
        self.assertEqual(DESKEW_MIN_DEGREES, 0.5)
        self.assertEqual(DESKEW_MAX_DEGREES, 5.0)
        self.assertEqual(DESKEW_STEP_DEGREES, 0.5)


class LayoutTests(unittest.TestCase):
    """Tests for the layout module."""

    def _make_lines(self, lines_data):
        """Build a list of lines for analyze_layout from tuples of (text, y1, x1, x2, confidence)."""
        return [
            {"line": t, "y1": y1, "x1": x1, "x2": x2, "confidence": c}
            for t, y1, x1, x2, c in lines_data
        ]

    def test_analyze_layout_empty(self):
        """Empty list of lines  -  empty result."""
        self.assertEqual(analyze_layout([]), [])

    def test_analyze_layout_heading_detection(self):
        """Short line with high confidence is detected as a heading."""
        lines = self._make_lines([
            ("Заголовок отчёта", 100, 200, 600, 95),
        ])
        results = analyze_layout(lines, page_width=2480)
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]["is_heading"])
        self.assertEqual(results[0]["block_type"], "heading")

    def test_analyze_layout_paragraph(self):
        """Long line  -  a regular paragraph."""
        lines = self._make_lines([
            ("Это длинная текстовая строка которая точно не является заголовком документа", 200, 200, 2300, 90),
        ])
        results = analyze_layout(lines, page_width=2480)
        self.assertFalse(results[0]["is_heading"])
        self.assertEqual(results[0]["block_type"], "paragraph")

    def test_analyze_layout_indent(self):
        """First-line indent: x1 more than 20px past the previous line."""
        lines = self._make_lines([
            ("Первая строка", 200, 200, 1800, 90),
            ("Вторая строка с красной строкой", 250, 300, 2100, 90),
        ])
        results = analyze_layout(lines, page_width=2480)
        self.assertFalse(results[0]["is_indent"])
        self.assertTrue(results[1]["is_indent"])

    def test_analyze_layout_center_alignment(self):
        """Centered line: left and right margins roughly equal."""
        lines = self._make_lines([
            ("Центрированный текст", 200, 940, 1540, 90),
        ])
        results = analyze_layout(lines, page_width=2480)
        self.assertEqual(results[0]["alignment"], "center")

    def test_analyze_layout_left_alignment(self):
        """Line aligned to the left."""
        lines = self._make_lines([
            ("Левый текст", 200, 200, 600, 90),
        ])
        results = analyze_layout(lines, page_width=2480)
        self.assertEqual(results[0]["alignment"], "left")

    def test_analyze_layout_skip_page_number(self):
        """A bare page number is not treated as a heading."""
        lines = self._make_lines([
            ("1", 3400, 1200, 1250, 99),
        ])
        results = analyze_layout(lines, page_width=2480)
        self.assertFalse(results[0]["is_heading"])

    def test_group_into_paragraphs_empty(self):
        """Empty list of blocks  -  empty result."""
        self.assertEqual(group_into_paragraphs([]), [])

    def test_group_into_paragraphs_single(self):
        """One block  -  one paragraph."""
        blocks = [
            {"text": "Текст", "y1": 200, "x1": 200, "x2": 600, "is_heading": False, "alignment": "left"},
        ]
        paras = group_into_paragraphs(blocks)
        self.assertEqual(len(paras), 1)
        self.assertEqual(paras[0]["text"], "Текст")

    def test_group_into_paragraphs_multiple(self):
        """Several lines with a small gap  -  one paragraph."""
        blocks = [
            {"text": "Первая строка", "y1": 200, "x1": 200, "x2": 800, "is_heading": False, "alignment": "left"},
            {"text": "Вторая строка", "y1": 240, "x1": 200, "x2": 900, "is_heading": False, "alignment": "left"},
            {"text": "Третья строка", "y1": 280, "x1": 200, "x2": 700, "is_heading": False, "alignment": "left"},
        ]
        paras = group_into_paragraphs(blocks)
        self.assertEqual(len(paras), 1)
        self.assertNotIn("\n", paras[0]["text"])
        self.assertEqual(paras[0]["text"].count(" "), 5)

    def test_group_into_paragraphs_break(self):
        """Large vertical gap  -  two paragraphs."""
        blocks = [
            {"text": "Абзац первая", "y1": 200, "x1": 200, "x2": 800, "is_heading": False, "alignment": "left"},
            {"text": "Абзац вторая", "y1": 500, "x1": 200, "x2": 900, "is_heading": False, "alignment": "left"},
        ]
        paras = group_into_paragraphs(blocks)
        self.assertEqual(len(paras), 2)
        self.assertEqual(paras[0]["text"], "Абзац первая")
        self.assertEqual(paras[1]["text"], "Абзац вторая")

    def test_group_into_paragraphs_heading_break(self):
        """Transition to a heading  -  a new paragraph."""
        blocks = [
            {"text": "Обычный текст", "y1": 200, "x1": 200, "x2": 800, "is_heading": False, "alignment": "left"},
            {"text": "Заголовок", "y1": 250, "x1": 200, "x2": 600, "is_heading": True, "alignment": "center"},
        ]
        paras = group_into_paragraphs(blocks)
        self.assertEqual(len(paras), 2)
        self.assertFalse(paras[0]["is_heading"])
        self.assertTrue(paras[1]["is_heading"])

    def test_group_into_paragraphs_alignment_majority(self):
        """Paragraph alignment follows the majority of the lines."""
        blocks = [
            {"text": "Левая", "y1": 200, "x1": 200, "x2": 400, "alignment": "left"},
            {"text": "Центр", "y1": 240, "x1": 900, "x2": 1100, "alignment": "center"},
            {"text": "Левая 2", "y1": 280, "x1": 200, "x2": 500, "alignment": "left"},
        ]
        paras = group_into_paragraphs(blocks)
        self.assertEqual(paras[0]["alignment"], "left")


class ColumnSplitTests(unittest.TestCase):
    """Tests for the two-column line splitting in ocr_engine.

    The helpers take plain RapidOCR-style word records, so no OCR engine,
    image or model is involved.
    """

    def _word(self, text, x1, x2, y1=100, height=20):
        """Build one word record: box corners, text and confidence."""
        return {
            "box": [[x1, y1], [x2, y1], [x2, y1 + height], [x1, y1 + height]],
            "text": text,
            "confidence": 0.9,
        }

    def test_split_two_columns(self):
        """A wide gap in one baseline yields two runs, left column first."""
        words = [
            self._word("right2", 670, 730),
            self._word("left1", 100, 160),
            self._word("left2", 170, 230),
            self._word("right1", 600, 660),
        ]
        runs = split_line_into_columns(words, 90)
        self.assertEqual(len(runs), 2)
        self.assertEqual([w["text"] for w in runs[0]], ["left1", "left2"])
        self.assertEqual([w["text"] for w in runs[1]], ["right1", "right2"])

    def test_split_single_run_without_gap(self):
        """Ordinary word spacing keeps the line in one run."""
        words = [
            self._word("alpha", 100, 160),
            self._word("beta", 175, 235),
            self._word("gamma", 250, 310),
        ]
        runs = split_line_into_columns(words, 90)
        self.assertEqual(len(runs), 1)
        self.assertEqual([w["text"] for w in runs[0]], ["alpha", "beta", "gamma"])

    def test_split_gap_exactly_at_threshold(self):
        """A gap equal to the threshold does not start a new run."""
        words = [self._word("a", 100, 160), self._word("b", 250, 310)]
        self.assertEqual(len(split_line_into_columns(words, 90)), 1)

    def test_split_empty_words(self):
        """No words  -  no runs."""
        self.assertEqual(split_line_into_columns([], 90), [])

    def test_column_gap_threshold_from_median_height(self):
        """The threshold is twice the median box height, not a function of width."""
        words = [
            self._word("a", 0, 60),
            self._word("b", 0, 60),
            self._word("c", 0, 200),
        ]
        self.assertEqual(column_gap_threshold(words), 40.0)

    def test_column_gap_threshold_floor(self):
        """Short boxes never drop the threshold below 30 pixels."""
        words = [self._word("a", 0, 10, height=10), self._word("b", 0, 12, height=10)]
        self.assertEqual(column_gap_threshold(words), 30.0)

    def test_column_gap_threshold_no_words(self):
        """Without words the threshold falls back to 30 pixels."""
        self.assertEqual(column_gap_threshold([]), 30.0)

    def test_split_real_scale_column_gap(self):
        """A 300 dpi header line (box height 50, gap 308) splits into two runs.

        Guards the measured defect: with the old width-based rule the same
        geometry produced a 1152 pixel threshold and never split.
        """
        words = [
            self._word("left", 410, 900, height=50),
            self._word("right", 1208, 2118, height=50),
        ]
        threshold = column_gap_threshold(words)
        self.assertEqual(threshold, 100.0)
        self.assertEqual(len(split_line_into_columns(words, threshold)), 2)


class TableFilterTests(unittest.TestCase):
    """Tests for dropping body lines that fall inside a detected table."""

    TABLES = [{"x1": 100, "y1": 200, "x2": 900, "y2": 600}]

    def _line(self, text, y1, x1, x2, y2=None):
        """Build a line dict as detect_lines() returns it."""
        line = {"line": text, "y1": y1, "x1": x1, "x2": x2, "confidence": 0.9}
        if y2 is not None:
            line["y2"] = y2
        return line

    def test_filter_drops_line_inside_table(self):
        """A line whose center is inside the table box leaves the body."""
        lines = [self._line("in table", 300, 200, 700, y2=330)]
        self.assertEqual(filter_lines_in_tables(lines, self.TABLES), [])

    def test_filter_keeps_line_above_table(self):
        """A line above the table box stays in the body."""
        lines = [self._line("above", 100, 200, 700, y2=130)]
        self.assertEqual(len(filter_lines_in_tables(lines, self.TABLES)), 1)

    def test_filter_needs_both_centers_inside(self):
        """Horizontal center inside but vertical center outside  -  kept."""
        lines = [self._line("left of column", 700, 500, 600, y2=730)]
        self.assertEqual(len(filter_lines_in_tables(lines, self.TABLES)), 1)

    def test_filter_margin(self):
        """A center a few pixels past the border is still treated as inside."""
        inside = self._line("edge", 300, 90, 104, y2=330)   # center x = 97
        outside = self._line("past", 300, 70, 90, y2=330)   # center x = 80
        self.assertEqual(filter_lines_in_tables([inside], self.TABLES), [])
        self.assertEqual(len(filter_lines_in_tables([outside], self.TABLES)), 1)

    def test_filter_line_without_y2(self):
        """A line without a bottom boundary is judged by its top coordinate."""
        lines = [self._line("no y2", 300, 200, 700)]
        self.assertEqual(filter_lines_in_tables(lines, self.TABLES), [])

    def test_filter_without_tables_keeps_everything(self):
        """No table boxes  -  the lines are returned unchanged."""
        lines = [self._line("one", 100, 200, 700), self._line("two", 300, 200, 700)]
        self.assertEqual(len(filter_lines_in_tables(lines, [])), 2)
        self.assertEqual(len(filter_lines_in_tables(lines, [None])), 2)

    def test_filter_multiple_tables(self):
        """Each table box filters its own region only."""
        tables = [
            {"x1": 100, "y1": 200, "x2": 400, "y2": 400},
            {"x1": 600, "y1": 200, "x2": 900, "y2": 400},
        ]
        lines = [
            self._line("left table", 300, 200, 300, y2=330),
            self._line("right table", 300, 700, 800, y2=330),
            self._line("body text", 500, 200, 800, y2=530),
        ]
        kept = filter_lines_in_tables(lines, tables)
        self.assertEqual([l["line"] for l in kept], ["body text"])


class TableBBoxTests(unittest.TestCase):
    """Tests for the bbox entry added to detect_tables() results."""

    def test_bbox_dict_reads_table_bbox(self):
        """The img2table BBox fields are copied into a plain int dict."""
        class FakeTable:
            bbox = type("BBox", (), {"x1": 12.7, "y1": 30.0, "x2": 980.2, "y2": 640.0})()

        self.assertEqual(
            _bbox_dict(FakeTable()),
            {"x1": 12, "y1": 30, "x2": 980, "y2": 640},
        )

    def test_bbox_dict_without_bbox(self):
        """A table object without a bbox yields None instead of an error."""
        self.assertIsNone(_bbox_dict(object()))


class HtmlBuilderTests(unittest.TestCase):
    """Tests for the html_builder module."""

    def test_escape_html_ampersand(self):
        self.assertEqual(_escape_html("a & b"), "a &amp; b")

    def test_escape_html_brackets(self):
        self.assertEqual(_escape_html("<div>"), "&lt;div&gt;")

    def test_escape_html_quotes(self):
        self.assertEqual(_escape_html('say "hi"'), 'say &quot;hi&quot;')

    def test_escape_html_combined(self):
        self.assertEqual(_escape_html("a & <b> \"c\""), "a &amp; &lt;b&gt; &quot;c&quot;")

    def test_escape_html_none(self):
        self.assertIsNone(_escape_html(None))

    def test_build_html_minimal(self):
        """Minimal HTML from one paragraph."""
        paragraphs = [
            {"text": "Привет мир", "is_heading": False, "alignment": "left"},
        ]
        html = build_html(paragraphs)
        self.assertIn("<!DOCTYPE html>", html)
        self.assertIn("<p", html)
        self.assertIn("Привет мир", html)
        self.assertIn("</html>", html)

    def test_build_html_heading(self):
        """Heading renders as <h3>."""
        paragraphs = [
            {"text": "Заголовок", "is_heading": True, "alignment": "center"},
        ]
        html = build_html(paragraphs)
        self.assertIn("<h3", html)
        self.assertIn("font-weight: bold", html)
        self.assertIn("text-align: center", html)

    def test_build_html_table(self):
        """Table renders with <table> and <td>."""
        paragraphs = []
        tables = [
            {
                "page": 0,
                "text": [["№", "Имя"], ["1", "Алексей"]],
                "rows": 2,
                "cols": 2,
            },
        ]
        html = build_html(paragraphs, tables=tables)
        self.assertIn("<table", html)
        self.assertIn("<td", html)
        self.assertIn("№", html)
        self.assertIn("Алексей", html)

    def test_build_html_empty(self):
        """Empty lists  -  only the HTML skeleton."""
        html = build_html([])
        self.assertIn("<body>", html)
        self.assertNotIn("<p", html)

    def test_build_html_escaped_content(self):
        """Special characters in the text are escaped."""
        paragraphs = [
            {"text": "100% & <test>", "is_heading": False, "alignment": "left"},
        ]
        html = build_html(paragraphs)
        self.assertIn("&amp;", html)
        self.assertIn("&lt;test&gt;", html)

    def test_detect_merged_cells_simple(self):
        """Empty cells to the right of filled ones  -  colspan."""
        grid = [["A", "", ""], ["B", "C", "D"]]
        rs, cs = _detect_merged_cells(grid)
        self.assertEqual(cs.get((0, 0)), 3)  # A spans 3 columns

    def test_detect_merged_cells_rowspan(self):
        """Empty cells below filled ones  -  rowspan."""
        grid = [["A", "B"], ["", "C"]]
        rs, cs = _detect_merged_cells(grid)
        self.assertEqual(rs.get((0, 0)), 2)  # A spans 2 rows

    def test_detect_merged_cells_empty_grid(self):
        """Empty grid  -  no merged cells."""
        rs, cs = _detect_merged_cells([])
        self.assertEqual(rs, {})
        self.assertEqual(cs, {})


class DeskewTests(unittest.TestCase):
    """Tests for the deskew layer, on synthetic numpy/cv2 pages."""

    def _text_page(self):
        """Build a straight synthetic page: horizontal text lines on white.

        Returns:
            numpy array — a 1200x1600 grayscale page with ragged-right lines.
        """
        page = np.full((1600, 1200), 255, dtype=np.uint8)
        word_widths = (150, 90, 210, 60, 130, 180)
        y = 140
        line = 0
        while y < 1450:
            x = 110
            for k in range((line % 3) + 4):
                width = word_widths[(line + k) % len(word_widths)]
                page[y:y + 17, x:x + width] = 20
                x += width + 28
            y += 40
            line += 1
        return page

    def _write_page(self, tmpdir, page):
        """Write a page as PNG and return its path."""
        path = os.path.join(tmpdir, "page.png")
        self.assertTrue(cv2.imwrite(path, page))
        return path

    def _tilt(self, page, degrees):
        """Rotate a page by ``degrees`` counter-clockwise on the same canvas."""
        h, w = page.shape
        matrix = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), degrees, 1.0)
        return cv2.warpAffine(page, matrix, (w, h), flags=cv2.INTER_CUBIC,
                              borderMode=cv2.BORDER_CONSTANT, borderValue=255)

    def test_deskew_straight_page_unchanged(self):
        """A straight page is returned as the very same array: no resampling.

        This is the regression that protects bordered table detection: any
        rotation, however small, resamples the thin table borders away.
        """
        page = self._text_page()
        with tempfile.TemporaryDirectory() as tmpdir:
            result = deskew(self._write_page(tmpdir, page))
        self.assertEqual(result.ndim, 2)
        self.assertEqual(result.shape, page.shape)
        self.assertTrue(np.array_equal(result, page))

    def test_deskew_recovers_tilted_page(self):
        """A page tilted by 2 degrees is rotated back within 0.5 degrees."""
        page = self._text_page()
        tilted = self._tilt(page, 2.0)
        with tempfile.TemporaryDirectory() as tmpdir:
            result = deskew(self._write_page(tmpdir, tilted))
        self.assertEqual(result.shape, tilted.shape)
        self.assertFalse(np.array_equal(result, tilted))
        # Whatever is left of the skew must be below the no-rotate threshold.
        residual = estimate_skew_angle(result)
        if residual is not None:
            self.assertLessEqual(abs(residual), 0.5)

    def test_deskew_blank_page_unchanged(self):
        """A page without ink is inconclusive and comes back untouched."""
        page = np.full((1600, 1200), 255, dtype=np.uint8)
        with tempfile.TemporaryDirectory() as tmpdir:
            result = deskew(self._write_page(tmpdir, page))
        self.assertTrue(np.array_equal(result, page))

    def test_estimate_skew_angle_blank_is_none(self):
        """The estimator reports no measurement for an empty page."""
        page = np.full((1600, 1200), 255, dtype=np.uint8)
        self.assertIsNone(estimate_skew_angle(page))

    def test_estimate_skew_angle_straight_is_zero(self):
        """A straight page measures 0 degrees, so deskew never rotates it."""
        self.assertEqual(estimate_skew_angle(self._text_page()), 0.0)

    def test_estimate_skew_angle_tilted_sign(self):
        """A counter-clockwise tilt is corrected in the opposite direction."""
        tilted = self._tilt(self._text_page(), 2.0)
        angle = estimate_skew_angle(tilted)
        self.assertIsNotNone(angle)
        self.assertLess(angle, 0.0)
        self.assertGreaterEqual(angle, -2.5)

    def test_deskew_clamps_to_max_degrees(self):
        """A 9 degree tilt is corrected by at most DESKEW_MAX_DEGREES."""
        page = self._text_page()
        tilted = self._tilt(page, 9.0)
        with tempfile.TemporaryDirectory() as tmpdir:
            result = deskew(self._write_page(tmpdir, tilted))
        # The canvas size is preserved and the correction never exceeds the cap:
        # the residual skew stays at least 4 degrees away from the tilt.
        self.assertEqual(result.shape, tilted.shape)
        self.assertFalse(np.array_equal(result, tilted))
        residual = estimate_skew_angle(result)
        if residual is not None:
            self.assertGreaterEqual(abs(residual), 3.0)


if __name__ == "__main__":
    unittest.main()
