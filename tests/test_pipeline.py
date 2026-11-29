"""Integration test: convert_pdf() with mocked dependencies."""

import os
import sys
import tempfile
import unittest
from unittest.mock import patch, MagicMock, call

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from scan2ocr.pipeline import convert_pdf, ScanError


class PipelineTests(unittest.TestCase):
    """Tests for pipeline.convert_pdf() with mocked external dependencies."""

    def _mock_pipeline(self, tmpdir, pages=1, words_per_page=5, tables_count=0,
                       deskew_enabled=True, raise_table_error=False):
        """Set up all the mocks for convert_pdf and create a fake PDF."""
        # Create a minimal PDF (1 page, empty)
        pdf_path = os.path.join(tmpdir, "test.pdf")
        with open(pdf_path, "wb") as f:
            f.write(b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj"
                    b"\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj"
                    b"\n3 0 obj<</Type/Page/MediaBox[0 0 612 792]/Parent 2 0 R>>endobj"
                    b"\nxref\n0 4\ntrailer<</Size 4/Root 1 0 R>>\nstartxref\n0\n%%EOF")

        # Mock pdf_to_images  -  return fake PNG paths
        fake_images = [os.path.join(tmpdir, f"page-{i}.png") for i in range(pages)]
        for img_path in fake_images:
            with open(img_path, "wb") as f:
                # Minimal PNG (1x1 pixel)
                f.write(bytes([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A,
                              0x00, 0x00, 0x00, 0x0D, 0x49, 0x48, 0x44, 0x52,
                              0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x01,
                              0x08, 0x02, 0x00, 0x00, 0x00, 0x90, 0x77, 0x53,
                              0xDE, 0x00, 0x00, 0x00, 0x0C, 0x49, 0x44, 0x41,
                              0x54, 0x08, 0xD7, 0x63, 0xF8, 0xCF, 0xC0, 0x00,
                              0x00, 0x03, 0x01, 0x01, 0x00, 0x18, 0xDD, 0x8D,
                              0xB4, 0x00, 0x00, 0x00, 0x00, 0x49, 0x45, 0x4E,
                              0x44, 0xAE, 0x42, 0x60, 0x82]))

        # convert_pdf deletes the temporary directory it is handed, so the
        # raster directory must be separate from the directory the test writes
        # its output into; otherwise the finished .docx is removed before it
        # can be asserted on.
        work_dir = os.path.join(tmpdir, "pdftoppm")
        os.makedirs(work_dir, exist_ok=True)

        # Mock the OCR  -  return lines
        fake_lines = []
        for i in range(words_per_page):
            fake_lines.append({
                "line": f"Строка {i}",
                "y1": 200 + i * 40,
                "x1": 200,
                "x2": 800,
                "confidence": 95.0,
                "words": [(f"Слово{i}", 0.95)],
            })

        mock_ocr = MagicMock()
        mock_ocr.detect_lines.return_value = fake_lines
        mock_ocr.detect.return_value = []

        # Mock deskew  -  return a numpy-like array
        mock_cv2 = MagicMock()
        mock_img = MagicMock()
        mock_img.shape = (1000, 800, 3)
        mock_cv2.imread.return_value = mock_img
        mock_cv2.imwrite.return_value = True

        # Mock img2table
        mock_table_extractor = MagicMock()
        if tables_count > 0:
            mock_table_info = {
                "image": MagicMock(src=os.path.join(tmpdir, "page-0.png")),
                "table": MagicMock(rows=[MagicMock(cells=[MagicMock(x1=100, y1=200, x2=300, y2=250),
                                                          MagicMock(x1=350, y1=200, x2=550, y2=250)])]),
                "rows": 1,
                "cols": 2,
            }
            mock_table_results = [mock_table_info]
            mock_table_extractor.detect_tables.return_value = mock_table_results
            mock_table_extractor.extract_table_text.return_value = [["№", "Имя"]]
        else:
            mock_table_extractor.detect_tables.return_value = []
            mock_table_extractor.extract_table_text.return_value = []

        # Mock pandoc  -  just create the file
        def mock_html_to_docx(html_content, output_path):
            with open(output_path, "wb") as f:
                f.write(b"PK\x03\x04")  # fake ZIP header for a DOCX

        return {
            "pdf_path": pdf_path,
            "ocr": mock_ocr,
            "cv2": mock_cv2,
            "table_extractor": mock_table_extractor,
            "html_to_docx": mock_html_to_docx,
            "tmpdir": tmpdir,
            "work_dir": work_dir,
        }

    def test_convert_pdf_creates_output(self):
        """convert_pdf creates the output .docx file."""
        with tempfile.TemporaryDirectory() as tmpdir:
            mocks = self._mock_pipeline(tmpdir, pages=1, words_per_page=3)

            with patch("scan2ocr.pipeline.config.model_paths", return_value={}), \
                 patch("scan2ocr.pipeline.RapidOCRWrapper", return_value=mocks["ocr"]), \
                 patch("scan2ocr.pipeline.Img2TableExtractor", return_value=mocks["table_extractor"]), \
                 patch("scan2ocr.pipeline.pdf_to_images", return_value=(
                     [os.path.join(tmpdir, "page-0.png"), os.path.join(tmpdir, "page-1.png")],
                     mocks["work_dir"]
                 )), \
                 patch("scan2ocr.pipeline.deskew", side_effect=lambda p: mocks["cv2"].imread(p, 0)), \
                 patch("scan2ocr.pipeline.save_deskewed", side_effect=lambda p: p), \
                 patch("scan2ocr.pipeline.html_to_docx", mocks["html_to_docx"]):

                stats = convert_pdf(mocks["pdf_path"], os.path.join(tmpdir, "out.docx"))

            self.assertIn("pages", stats)
            self.assertGreaterEqual(stats["pages"], 1)
            self.assertIn("words", stats)
            self.assertGreater(stats["words"], 0)
            self.assertTrue(os.path.isfile(os.path.join(tmpdir, "out.docx")))

    def test_convert_pdf_multiple_pages(self):
        """A PDF with several pages is processed correctly."""
        with tempfile.TemporaryDirectory() as tmpdir:
            mocks = self._mock_pipeline(tmpdir, pages=3, words_per_page=2)

            with patch("scan2ocr.pipeline.config.model_paths", return_value={}), \
                 patch("scan2ocr.pipeline.RapidOCRWrapper", return_value=mocks["ocr"]), \
                 patch("scan2ocr.pipeline.Img2TableExtractor", return_value=mocks["table_extractor"]), \
                 patch("scan2ocr.pipeline.pdf_to_images", return_value=(
                     [os.path.join(tmpdir, f"page-{i}.png") for i in range(3)],
                     mocks["work_dir"]
                 )), \
                 patch("scan2ocr.pipeline.deskew", side_effect=lambda p: mocks["cv2"].imread(p, 0)), \
                 patch("scan2ocr.pipeline.save_deskewed", side_effect=lambda p: p), \
                 patch("scan2ocr.pipeline.html_to_docx", mocks["html_to_docx"]):

                stats = convert_pdf(mocks["pdf_path"], os.path.join(tmpdir, "multi.docx"))

            self.assertEqual(stats["pages"], 3)
            self.assertGreaterEqual(stats["words"], 6)

    def test_convert_pdf_with_tables(self):
        """A PDF with tables  -  tables are counted in stats."""
        with tempfile.TemporaryDirectory() as tmpdir:
            mocks = self._mock_pipeline(tmpdir, pages=1, words_per_page=3, tables_count=1)

            with patch("scan2ocr.pipeline.config.model_paths", return_value={}), \
                 patch("scan2ocr.pipeline.RapidOCRWrapper", return_value=mocks["ocr"]), \
                 patch("scan2ocr.pipeline.Img2TableExtractor", return_value=mocks["table_extractor"]), \
                 patch("scan2ocr.pipeline.pdf_to_images", return_value=(
                     [os.path.join(tmpdir, "page-0.png")],
                     mocks["work_dir"]
                 )), \
                 patch("scan2ocr.pipeline.deskew", side_effect=lambda p: mocks["cv2"].imread(p, 0)), \
                 patch("scan2ocr.pipeline.save_deskewed", side_effect=lambda p: p), \
                 patch("scan2ocr.pipeline.html_to_docx", mocks["html_to_docx"]):

                stats = convert_pdf(mocks["pdf_path"], os.path.join(tmpdir, "with_tbl.docx"))

            self.assertGreaterEqual(stats["tables"], 1)
            self.assertTrue(os.path.isfile(os.path.join(tmpdir, "with_tbl.docx")))

    def test_convert_pdf_missing_pdf_raises(self):
        """A missing PDF raises ScanError."""
        with tempfile.TemporaryDirectory() as tmpdir:
            with self.assertRaises(ScanError) as ctx:
                convert_pdf("/nonexistent/path/file.pdf", os.path.join(tmpdir, "out.docx"))
            self.assertIn("PDF not found", str(ctx.exception))

    def test_convert_pdf_missing_models_raises(self):
        """Missing models raise ScanError."""
        with tempfile.TemporaryDirectory() as tmpdir:
            # Create a fake PDF
            pdf_path = os.path.join(tmpdir, "test.pdf")
            with open(pdf_path, "wb") as f:
                f.write(b"%PDF-1.4 fake")

            def raise_missing(*a, **k):
                raise FileNotFoundError("OCR models not found")

            with patch("scan2ocr.pipeline.config.model_paths", side_effect=raise_missing):
                with self.assertRaises(ScanError) as ctx:
                    convert_pdf(pdf_path, os.path.join(tmpdir, "out.docx"))
                self.assertIn("OCR models not found", str(ctx.exception))

    def test_convert_pdf_no_deskew(self):
        """Deskew disabled  -  the conversion still runs."""
        with tempfile.TemporaryDirectory() as tmpdir:
            mocks = self._mock_pipeline(tmpdir, pages=1, words_per_page=2)

            with patch("scan2ocr.pipeline.config.model_paths", return_value={}), \
                 patch("scan2ocr.pipeline.RapidOCRWrapper", return_value=mocks["ocr"]), \
                 patch("scan2ocr.pipeline.Img2TableExtractor", return_value=mocks["table_extractor"]), \
                 patch("scan2ocr.pipeline.pdf_to_images", return_value=(
                     [os.path.join(tmpdir, "page-0.png")],
                     mocks["work_dir"]
                 )), \
                 patch("scan2ocr.pipeline.html_to_docx", mocks["html_to_docx"]):

                stats = convert_pdf(mocks["pdf_path"], os.path.join(tmpdir, "no_deskew.docx"),
                                    deskew_enabled=False)

            self.assertGreaterEqual(stats["pages"], 1)
            self.assertTrue(os.path.isfile(os.path.join(tmpdir, "no_deskew.docx")))

    def test_convert_pdf_progress_callback(self):
        """The progress callback is invoked."""
        with tempfile.TemporaryDirectory() as tmpdir:
            mocks = self._mock_pipeline(tmpdir, pages=2, words_per_page=3)
            progress_calls = []

            def record_progress(stage, done, total):
                progress_calls.append((stage, done, total))

            with patch("scan2ocr.pipeline.config.model_paths", return_value={}), \
                 patch("scan2ocr.pipeline.RapidOCRWrapper", return_value=mocks["ocr"]), \
                 patch("scan2ocr.pipeline.Img2TableExtractor", return_value=mocks["table_extractor"]), \
                 patch("scan2ocr.pipeline.pdf_to_images", return_value=(
                     [os.path.join(tmpdir, f"page-{i}.png") for i in range(2)],
                     mocks["work_dir"]
                 )), \
                 patch("scan2ocr.pipeline.deskew", side_effect=lambda p: mocks["cv2"].imread(p, 0)), \
                 patch("scan2ocr.pipeline.save_deskewed", side_effect=lambda p: p), \
                 patch("scan2ocr.pipeline.html_to_docx", mocks["html_to_docx"]):

                convert_pdf(mocks["pdf_path"], os.path.join(tmpdir, "progress.docx"),
                            progress=record_progress)

            self.assertGreater(len(progress_calls), 0)
            # Check that the first call is the PDF conversion
            self.assertIn("Converting PDF", progress_calls[0][0])

    def test_convert_pdf_auto_output_path(self):
        """output_path=None  -  the output path comes from the PDF name."""
        with tempfile.TemporaryDirectory() as tmpdir:
            pdf_path = os.path.join(tmpdir, "report.pdf")
            with open(pdf_path, "wb") as f:
                f.write(b"%PDF-1.4 fake")

            mocks = self._mock_pipeline(tmpdir, pages=1, words_per_page=2)

            with patch("scan2ocr.pipeline.config.model_paths", return_value={}), \
                 patch("scan2ocr.pipeline.RapidOCRWrapper", return_value=mocks["ocr"]), \
                 patch("scan2ocr.pipeline.Img2TableExtractor", return_value=mocks["table_extractor"]), \
                 patch("scan2ocr.pipeline.pdf_to_images", return_value=(
                     [os.path.join(tmpdir, "page-0.png")],
                     mocks["work_dir"]
                 )), \
                 patch("scan2ocr.pipeline.deskew", side_effect=lambda p: mocks["cv2"].imread(p, 0)), \
                 patch("scan2ocr.pipeline.save_deskewed", side_effect=lambda p: p), \
                 patch("scan2ocr.pipeline.html_to_docx", mocks["html_to_docx"]):

                stats = convert_pdf(pdf_path)

            expected_out = os.path.join(tmpdir, "report.docx")
            self.assertTrue(os.path.isfile(expected_out))

    def test_convert_pdf_stats_fields(self):
        """stats contains all the expected fields."""
        with tempfile.TemporaryDirectory() as tmpdir:
            mocks = self._mock_pipeline(tmpdir, pages=1, words_per_page=4, tables_count=1)

            with patch("scan2ocr.pipeline.config.model_paths", return_value={}), \
                 patch("scan2ocr.pipeline.RapidOCRWrapper", return_value=mocks["ocr"]), \
                 patch("scan2ocr.pipeline.Img2TableExtractor", return_value=mocks["table_extractor"]), \
                 patch("scan2ocr.pipeline.pdf_to_images", return_value=(
                     [os.path.join(tmpdir, "page-0.png")],
                     mocks["work_dir"]
                 )), \
                 patch("scan2ocr.pipeline.deskew", side_effect=lambda p: mocks["cv2"].imread(p, 0)), \
                 patch("scan2ocr.pipeline.save_deskewed", side_effect=lambda p: p), \
                 patch("scan2ocr.pipeline.html_to_docx", mocks["html_to_docx"]):

                stats = convert_pdf(mocks["pdf_path"], os.path.join(tmpdir, "stats.docx"))

            self.assertIn("pages", stats)
            self.assertIn("blocks", stats)
            self.assertIn("tables", stats)
            self.assertIn("words", stats)
            self.assertEqual(stats["pages"], 1)
            self.assertGreaterEqual(stats["words"], 4)


if __name__ == "__main__":
    unittest.main()
