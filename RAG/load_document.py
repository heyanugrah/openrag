import io
import os

import pymupdf
import pytesseract
from docx2txt import process
from langchain_community.document_loaders import TextLoader
from langchain_core.documents import Document
from PIL import Image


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


def _load_pdf(filepath: str) -> list[Document]:
    documents = []
    try:
        with pymupdf.open(filepath) as pdf:
            for index in range(pdf.page_count):
                page = pdf.load_page(index)
                page_number = index + 1
                extracted_text = page.get_text("text", sort=True)
                text = extracted_text.strip() if isinstance(extracted_text, str) else ""
                extraction_method = "pdf_text"
                if len(text) < 4:
                    text = _ocr_page(page, page_number)
                    extraction_method = "tesseract_ocr"

                if not text:
                    continue

                table_content = _table_text(page)
                if table_content and table_content not in text:
                    text = f"{text}\n\nExtracted table:\n{table_content}"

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
    return documents


def load_files(filepath: str) -> list[Document]:
    ext = os.path.splitext(filepath)[-1].lower()

    if ext == ".txt":
        documents = TextLoader(filepath).load()
    elif ext == ".pdf":
        return _load_pdf(filepath)
    elif ext in [".doc", ".docx"]:
        text = process(filepath)
        documents = [
            Document(page_content=text, metadata={"source": filepath})
        ]
    else:
        raise ValueError(
            f"Unsupported file type: {ext}. Only TXT, PDF, and DOCX are supported."
        )

    if not any(document.page_content.strip() for document in documents):
        raise DocumentExtractionError(
            f"{ext.upper()} file contains no extractable text."
        )
    return documents
