import io
import logging
import os

import pymupdf
import pytesseract
from docx2txt import process
from langchain_community.document_loaders import TextLoader
from langchain_core.documents import Document
from PIL import Image

logger = logging.getLogger(__name__)


class DocumentExtractionError(ValueError):
    """Raised when a supported file has no reliably extracted text."""


def _ocr_page(page, page_number: int) -> str:
    try:
        tesseract_cmd = os.getenv("TESSERACT_CMD")
        if tesseract_cmd:
            pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
        image_bytes = page.get_pixmap(
            matrix=pymupdf.Matrix(2, 2),
            alpha=False,
        ).tobytes("png")
        with Image.open(io.BytesIO(image_bytes)) as image:
            return pytesseract.image_to_string(
                image,
                lang=os.getenv("TESSERACT_LANG", "eng"),
                config="--psm 6",
            ).strip()
    except Exception as exc:
        raise DocumentExtractionError(
            f"OCR failed on PDF page {page_number}; verify Tesseract and its language data are installed."
        ) from exc


def _table_text(page) -> str:
    table_finder = page.find_tables()
    rendered_tables = []
    for table in table_finder.tables:
        rows = table.extract()
        if not rows:
            continue
        rendered_tables.append(
            "\n".join(
                " | ".join(str(cell or "").strip() for cell in row)
                for row in rows
            )
        )
    return "\n\n".join(rendered_tables)


def _is_structurally_blank(page) -> bool:
    has_page_objects = bool(
        page.get_images(full=True)
        or page.get_drawings()
        or list(page.annots() or ())
        or list(page.widgets() or ())
        or page.get_links()
    )
    ink_ratio, image_ratio = _get_page_visual_coverage(page)
    return not has_page_objects and ink_ratio == 0.0 and image_ratio == 0.0


def _get_page_visual_coverage(page) -> tuple[float, float]:
    """Return ink and embedded-image coverage ratios for a PDF page."""
    try:
        pixmap = page.get_pixmap(
            matrix=pymupdf.Matrix(1, 1),
            alpha=False,
        )
        image = Image.frombytes(
            "RGB",
            (pixmap.width, pixmap.height),
            pixmap.samples,
        )
        grayscale = image.convert("L")
        sample = grayscale.resize(
            (max(1, image.width // 4), max(1, image.height // 4))
        )
        histogram = sample.histogram()
        sample_pixels = sum(histogram)
        if sample_pixels == 0:
            ink_ratio = 0.0
        else:
            ink_pixels = sum(histogram[:245])
            ink_ratio = ink_pixels / sample_pixels
    except Exception:
        ink_ratio = 0.0

    try:
        page_area = float(page.rect.width * page.rect.height)
        if page_area <= 0:
            image_ratio = 0.0
        else:
            covered_area = 0.0
            for image_info in page.get_images(full=True):
                xref = image_info[0]
                for rect in page.get_image_rects(xref):
                    intersection = page.rect & rect
                    if intersection:
                        covered_area += float(intersection.width * intersection.height)
            image_ratio = min(1.0, covered_area / page_area)
    except Exception:
        image_ratio = 0.0

    return ink_ratio, image_ratio


def _load_pdf(filepath: str) -> list[Document]:
    documents = []
    blank_skipped_count = 0
    page_count = 0
    try:
        with pymupdf.open(filepath) as pdf:
            page_count = pdf.page_count
            for index in range(pdf.page_count):
                page_number = index + 1
                try:
                    page = pdf.load_page(index)
                    extracted_text = page.get_text("text", sort=True)
                except Exception as exc:
                    logger.exception(
                        "PDF page extraction status=failed page=%d char_count=0",
                        page_number,
                    )
                    raise DocumentExtractionError(
                        f"Could not extract PDF page {page_number}: {exc}"
                    ) from exc

                text = extracted_text.strip() if isinstance(extracted_text, str) else ""
                try:
                    table_content = _table_text(page)
                except Exception as exc:
                    logger.exception(
                        "PDF page extraction status=table_failed page=%d char_count=%d",
                        page_number,
                        len(text),
                    )
                    raise DocumentExtractionError(
                        f"Could not extract tables from PDF page {page_number}: {exc}"
                    ) from exc

                if table_content and table_content not in text:
                    table_section = f"Extracted table:\n{table_content}"
                    text = "\n\n".join(part for part in (text, table_section) if part)

                extraction_method = "pdf_text"
                if len(text) < 4:
                    try:
                        ocr_text = _ocr_page(page, page_number).strip()
                    except DocumentExtractionError:
                        logger.exception(
                            "PDF page extraction status=ocr_failed page=%d char_count=%d",
                            page_number,
                            len(text),
                        )
                        raise
                    if ocr_text:
                        text = ocr_text
                        if table_content and table_content not in text:
                            text = f"{text}\n\nExtracted table:\n{table_content}"
                        extraction_method = "tesseract_ocr"

                if not text:
                    if _is_structurally_blank(page):
                        blank_skipped_count += 1
                        ink_ratio, image_ratio = _get_page_visual_coverage(page)
                        logger.warning(
                            "PDF page extraction status=blank_skipped "
                            "page=%d char_count=0 method=%s "
                            "ink_coverage=%.4f image_coverage=%.4f",
                            page_number,
                            extraction_method,
                            ink_ratio,
                            image_ratio,
                        )
                        continue

                    logger.warning(
                        "PDF page extraction status=empty page=%d char_count=0 method=%s",
                        page_number,
                        extraction_method,
                    )
                    raise DocumentExtractionError(
                        f"PDF page {page_number} has no extractable text. "
                        "Refusing to index a partially extracted document."
                    )

                logger.info(
                    "PDF page extraction status=extracted page=%d char_count=%d method=%s",
                    page_number,
                    len(text),
                    extraction_method,
                )
                documents.append(
                    Document(
                        page_content=text,
                        metadata={
                            "source": filepath,
                            "page": page_number,
                            "extraction_method": extraction_method,
                        },
                    )
                )
    except DocumentExtractionError:
        raise
    except Exception as exc:
        raise DocumentExtractionError(f"Could not extract PDF text: {exc}") from exc

    if not documents:
        raise DocumentExtractionError(
            "PDF contains no extractable text. Verify the scan is legible and OCR is configured."
        )
    for document in documents:
        document.metadata["blank_skipped_count"] = blank_skipped_count
        document.metadata["document_page_count"] = page_count
    logger.info(
        "document extraction status=complete "
        "source=%s page_count=%d extracted_page_count=%d blank_skipped_count=%d",
        filepath,
        page_count,
        len(documents),
        blank_skipped_count,
    )
    return documents


def _load_text(filepath: str) -> list[Document]:
    """Load a UTF-8 text file, raising DocumentExtractionError when it cannot be read."""
    try:
        return TextLoader(filepath, encoding="utf-8").load()
    except Exception as exc:
        if isinstance(exc.__cause__, UnicodeDecodeError):
            raise DocumentExtractionError(
                "TXT file is not UTF-8 encoded. Save the file as UTF-8 and upload it again."
            ) from exc
        raise DocumentExtractionError(
            "Could not read the TXT file; check that it is a plain text file."
        ) from exc


def _load_docx(filepath: str) -> list[Document]:
    """Load a Word document, raising DocumentExtractionError when it cannot be read."""
    try:
        text = process(filepath)
    except Exception as exc:
        raise DocumentExtractionError(
            "Could not read the DOCX file. It may be corrupt or password protected; "
            "re-save it as .docx and upload it again."
        ) from exc
    return [Document(page_content=text or "", metadata={"source": filepath})]


def load_files(filepath: str) -> list[Document]:
    """Load a supported file into documents for chunking."""
    ext = os.path.splitext(filepath)[-1].lower()

    if ext == ".txt":
        documents = _load_text(filepath)
    elif ext == ".pdf":
        return _load_pdf(filepath)
    elif ext == ".doc":
        raise DocumentExtractionError(
            "Legacy .doc files are not supported. Save the file as .docx and upload it again."
        )
    elif ext == ".docx":
        documents = _load_docx(filepath)
    else:
        raise ValueError(
            f"Unsupported file type: {ext}. Only TXT, PDF, and DOCX are supported."
        )

    if not any(document.page_content.strip() for document in documents):
        raise DocumentExtractionError(
            f"{ext.upper()} file contains no extractable text."
        )
    return documents
