"""Unit tests: config, layout, html_builder. No external dependencies."""

import os
import sys
import tempfile
import unittest
from unittest.mock import patch, MagicMock

# Add the path to the sources
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from scan2ocr.config import model_paths, DPI, DET_MODEL, REC_MODEL, MODEL_DIR
from scan2ocr.layout import analyze_layout, group_into_paragraphs
from scan2ocr.html_builder import build_html, _escape_html, _detect_merged_cells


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
        self.assertIn("\n", paras[0]["text"])
        self.assertEqual(paras[0]["text"].count("\n"), 2)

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


if __name__ == "__main__":
    unittest.main()
