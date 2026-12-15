import io
import os
import tempfile
import unittest
from unittest.mock import patch

import pymupdf
import pytesseract
from PIL import Image, ImageDraw, ImageFont
from rag.chunker import chunk_documents
from rag.load_document import DocumentExtractionError, load_files

class DocumentIngestionTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)

    def _create_pdf(self, filename, text=""):
        path = os.path.join(self.temp_dir.name, filename)
        document = pymupdf.open()
        page = document.new_page()
        if text:
            page.insert_text((72, 72), text)
        document.save(path)
        document.close()
        return path

    def _insert_blank_scan(self, document):
        page = document.new_page()
        image_buffer = io.BytesIO()
        Image.new("RGB", (100, 100), "white").save(image_buffer, format="PNG")
        page.insert_image(page.rect, stream=image_buffer.getvalue())

    def _insert_stamp_page(self, document):
        page = document.new_page()
        image_buffer = io.BytesIO()
        stamp = Image.new("RGB", (200, 80), "white")
        stamp_draw = ImageDraw.Draw(stamp)
        stamp_draw.rectangle((10, 10, 190, 70), outline="black", width=3)
        stamp_draw.text((42, 28), "APPROVED", fill="black")
        stamp.save(image_buffer, format="PNG")
        page.insert_image(pymupdf.Rect(72, 72, 272, 152), stream=image_buffer.getvalue())

    def test_extracts_clean_pdf_text_and_chunks_without_losing_content(self):
        path = self._create_pdf(
            "clean.pdf",
            "Platinum account minimum balance is ten thousand dollars.",
        )

        documents = load_files(path)
        chunks = chunk_documents(documents)

        self.assertIn("Platinum account", chunks[0].page_content)
        self.assertEqual(chunks[0].metadata["extraction_method"], "pdf_text")

    def test_extracts_table_rows_into_chunkable_text(self):
        path = os.path.join(self.temp_dir.name, "table.pdf")
        document = pymupdf.open()
        page = document.new_page()
        x_positions = (72, 190, 300)
        y_positions = (72, 102, 132)
        rows = (("Account", "Balance"), ("Platinum", "10000"))
        for row_index, row in enumerate(rows):
            for column_index, value in enumerate(row):
                rect = pymupdf.Rect(
                    x_positions[column_index],
                    y_positions[row_index],
                    x_positions[column_index + 1],
                    y_positions[row_index + 1],
                )
                page.draw_rect(rect, width=0.8)
                page.insert_text(
                    (rect.x0 + 5, rect.y0 + 19),
                    value,
                )
        document.save(path)
        document.close()

        documents = load_files(path)

        chunks = chunk_documents(documents)
        combined = "\n".join(chunk.page_content for chunk in chunks)
        self.assertIn("Platinum | 10000", combined)

    def test_uses_local_ocr_for_scanned_pages_and_reports_empty_scans(self):
        path = os.path.join(self.temp_dir.name, "scan.pdf")
        document = pymupdf.open()
        self._insert_blank_scan(document)
        document.save(path)
        document.close()

        with patch(
            "rag.load_document._ocr_page",
            return_value="Scanned invoice total 123",
        ):
            documents = load_files(path)

        self.assertEqual(documents[0].page_content, "Scanned invoice total 123")
        self.assertEqual(documents[0].metadata["extraction_method"], "tesseract_ocr")

        with patch("rag.load_document._ocr_page", return_value=""):
            with self.assertRaisesRegex(DocumentExtractionError, "no extractable text"):
                load_files(path)

    def test_skips_structurally_blank_pages_and_logs_a_warning(self):
        path = os.path.join(self.temp_dir.name, "partial.pdf")
        document = pymupdf.open()
        first_page = document.new_page()
        first_page.insert_text((72, 72), "Readable page")
        document.new_page()
        document.save(path)
        document.close()

        with patch("rag.load_document._ocr_page", return_value=""):
            with self.assertLogs("rag.load_document", level="WARNING") as captured:
                documents = load_files(path)

        self.assertEqual(len(documents), 1)
        self.assertEqual(documents[0].metadata["page"], 1)
        self.assertTrue(
            any(
                "status=blank_skipped page=2 char_count=0" in message
                for message in captured.output
            )
        )

    def test_blank_stamp_and_normal_pages_are_classified_independently(self):
        path = os.path.join(self.temp_dir.name, "three_page_classification.pdf")
        document = pymupdf.open()

        normal_page = document.new_page()
        normal_page.insert_text((72, 72), "Normal text page")

        self._insert_stamp_page(document)
        document.new_page()

        document.save(path)
        document.close()

        with patch(
            "rag.load_document._ocr_page",
            side_effect=["APPROVED", ""],
        ):
            documents = load_files(path)

        self.assertEqual(len(documents), 2)
        self.assertEqual(documents[0].page_content, "Normal text page")
        self.assertIn("APPROVED", documents[1].page_content)
        self.assertEqual(documents[0].metadata["document_page_count"], 3)
        self.assertEqual(documents[0].metadata["blank_skipped_count"], 1)
        self.assertEqual(documents[1].metadata["blank_skipped_count"], 1)

    def test_rejects_pdf_when_all_pages_are_structurally_blank(self):
        path = self._create_pdf("blank.pdf")

        with patch("rag.load_document._ocr_page", return_value=""):
            with self.assertRaisesRegex(
                DocumentExtractionError,
                "PDF contains no extractable text",
            ):
                load_files(path)

    def test_rejects_pages_with_content_if_ocr_returns_no_text(self):
        path = os.path.join(self.temp_dir.name, "partial.pdf")
        document = pymupdf.open()
        first_page = document.new_page()
        first_page.insert_text((72, 72), "Readable page")
        self._insert_blank_scan(document)
        document.save(path)
        document.close()

        with patch("rag.load_document._ocr_page", return_value=""):
            with self.assertLogs("rag.load_document", level="INFO") as captured:
                with self.assertRaisesRegex(
                    DocumentExtractionError,
                    "PDF page 2 has no extractable text",
                ):
                    load_files(path)

        self.assertTrue(
            any(
                "status=extracted page=1 char_count=13" in message
                for message in captured.output
            )
        )
        self.assertTrue(
            any(
                "status=empty page=2 char_count=0" in message
                for message in captured.output
            )
        )

    def test_tesseract_extracts_a_scanned_page_when_installed(self):
        try:
            pytesseract.get_tesseract_version()
        except pytesseract.TesseractNotFoundError:
            self.skipTest("Tesseract is not installed in this environment.")

        image = Image.new("RGB", (1200, 360), "white")
        draw = ImageDraw.Draw(image)
        draw.text(
            (60, 100),
            "INVOICE TOTAL 12345",
            fill="black",
            font=ImageFont.load_default(size=64),
        )
        image_buffer = io.BytesIO()
        image.save(image_buffer, format="PNG")

        path = os.path.join(self.temp_dir.name, "scanned.pdf")
        document = pymupdf.open()
        page = document.new_page()
        page.insert_image(page.rect, stream=image_buffer.getvalue())
        document.save(path)
        document.close()

        extracted = load_files(path)[0].page_content.upper()
        self.assertIn("INVOICE", extracted)
        self.assertIn("12345", extracted)

    def test_rejects_empty_chunk_input(self):
        with self.assertRaises(DocumentExtractionError):
            chunk_documents([])


if __name__ == "__main__":
    unittest.main()
