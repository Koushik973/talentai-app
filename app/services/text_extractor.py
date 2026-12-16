from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import PurePath

import sentry_sdk
from docx import Document
from PyPDF2 import PdfReader


SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt"}


class ResumeExtractionError(ValueError):
    """A supported file could not be safely read or did not contain text."""


@dataclass(frozen=True, slots=True)
class ExtractedResume:
    text: str
    file_type: str
    page_count: int | None = None


def extract_resume(data: bytes, filename: str, max_bytes: int = 20 * 1024 * 1024) -> ExtractedResume:
    if not data:
        raise ResumeExtractionError("The uploaded file is empty")
    if len(data) > max_bytes:
        raise ResumeExtractionError(f"File exceeds the {max_bytes}-byte upload limit")
    extension = PurePath(filename).suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        raise ResumeExtractionError("Only PDF, DOCX, and TXT files are supported")
    try:
        if extension == ".pdf":
            return _extract_pdf(data)
        if extension == ".docx":
            return _extract_docx(data)
        return _extract_txt(data)
    except ResumeExtractionError:
        raise
    except Exception as exc:
        sentry_sdk.capture_exception(exc)
        raise ResumeExtractionError(f"Could not parse {extension[1:].upper()} resume") from exc


def _extract_pdf(data: bytes) -> ExtractedResume:
    reader = PdfReader(io.BytesIO(data), strict=False)
    if reader.is_encrypted:
        try:
            if reader.decrypt("") == 0:
                raise ResumeExtractionError("Password-protected PDFs are not supported")
        except ResumeExtractionError:
            raise
        except Exception as exc:
            raise ResumeExtractionError("Password-protected PDFs are not supported") from exc
    page_text: list[str] = []
    for page in reader.pages:
        text = ""
        try:
            text = page.extract_text(extraction_mode="layout") or ""
        except (TypeError, ValueError):
            text = ""
        if not text.strip():
            text = page.extract_text() or ""
        page_text.append(text)
    text = "\n\n".join(part for part in page_text if part.strip()).strip()
    if not text:
        raise ResumeExtractionError("No extractable PDF text found; scanned PDFs require OCR")
    return ExtractedResume(text=text, file_type="pdf", page_count=len(reader.pages))


def _extract_docx(data: bytes) -> ExtractedResume:
    document = Document(io.BytesIO(data))
    parts = [paragraph.text.strip() for paragraph in document.paragraphs if paragraph.text.strip()]
    for table in document.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
            if cells:
                parts.append(" | ".join(cells))
    text = "\n".join(parts)
    if not text.strip():
        raise ResumeExtractionError("No text found in DOCX resume")
    return ExtractedResume(text=text, file_type="docx")


def _extract_txt(data: bytes) -> ExtractedResume:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = data.decode("utf-16")
        except UnicodeDecodeError as exc:
            raise ResumeExtractionError("TXT resume must be UTF-8 or UTF-16 encoded") from exc
    text = text.strip()
    if not text:
        raise ResumeExtractionError("No text found in TXT resume")
    return ExtractedResume(text=text, file_type="txt")
