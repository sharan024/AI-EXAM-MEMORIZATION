import re
import statistics
from datetime import datetime, timezone
from pathlib import PurePosixPath
from uuid import uuid4

import pymupdf

from app.core.config import settings
from app.schemas.documents import (
    DetectedHeading,
    DocumentMetadata,
    DocumentOutline,
    DocumentRecord,
    ExtractionWarning,
    PageExtractionResult,
    PageSummary,
    PDFMetadata,
)

PDF_SIGNATURE = b"%PDF-"
SIGNATURE_SCAN_BYTES = 1024
MAX_HEADING_LENGTH = 120
_SECTION_PREFIX = re.compile(r"^\d+(?:\.\d+)*\.?\s+")
_WORD = re.compile(r"[A-Za-z][A-Za-z0-9'-]*")
_HEADING_STOP_WORDS = {
    "a",
    "an",
    "and",
    "by",
    "for",
    "in",
    "of",
    "on",
    "the",
    "to",
    "with",
}
_FORMULA_SYMBOLS = re.compile(r"[=+*<>^_∑√∫]")


class PDFInputError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _is_heading_like(text: str) -> bool:
    words = _WORD.findall(text)
    if not words:
        return False
    if text.rstrip().endswith((".", "!", "?", ";", ",")):
        return False
    if _FORMULA_SYMBOLS.search(text):
        return False

    title_case_words = sum(
        word[0].isupper() or word.lower() in _HEADING_STOP_WORDS for word in words
    )
    has_section_prefix = bool(_SECTION_PREFIX.match(text))
    return has_section_prefix or title_case_words / len(words) >= 0.75


def _typographic_headings(page: pymupdf.Page, page_number: int) -> list[DetectedHeading]:
    page_dict = page.get_text("dict", sort=False)
    lines: list[tuple[str, list[dict[str, object]]]] = []
    font_sizes: list[float] = []

    for block in page_dict.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            spans = line.get("spans", [])
            if not spans:
                continue
            text = "".join(str(span.get("text", "")) for span in spans).strip()
            if not text:
                continue
            lines.append((text, spans))
            font_sizes.extend(
                float(span["size"])
                for span in spans
                if span.get("text", "").strip() and span.get("size") is not None
            )

    if not font_sizes:
        return []

    median_font_size = statistics.median(font_sizes)
    headings: list[DetectedHeading] = []
    for text, spans in lines:
        if len(text) > MAX_HEADING_LENGTH or not _is_heading_like(text):
            continue

        largest_font_size = max(float(span.get("size", 0)) for span in spans)
        is_bold = any(int(span.get("flags", 0)) & 16 for span in spans)
        has_typographic_emphasis = largest_font_size >= median_font_size * 1.2 or (
            is_bold and largest_font_size >= median_font_size * 1.05
        )
        if has_typographic_emphasis:
            headings.append(
                DetectedHeading(text=text, page_number=page_number, level=1)
            )

    return headings


def _embedded_outline(document: pymupdf.Document) -> list[DetectedHeading]:
    headings: list[DetectedHeading] = []
    for item in document.get_toc(simple=True):
        if len(item) != 3:
            continue
        level, text, page_number = item
        if (
            isinstance(level, int)
            and level > 0
            and isinstance(text, str)
            and isinstance(page_number, int)
        ):
            if 1 <= page_number <= document.page_count:
                headings.append(
                    DetectedHeading(
                        text=text,
                        page_number=page_number,
                        level=level,
                    )
                )
    return headings


def _pdf_metadata(document: pymupdf.Document) -> PDFMetadata:
    metadata = document.metadata or {}
    return PDFMetadata(
        title=metadata.get("title"),
        author=metadata.get("author"),
        subject=metadata.get("subject"),
        creator=metadata.get("creator"),
        producer=metadata.get("producer"),
        creation_date=metadata.get("creationDate"),
        modification_date=metadata.get("modDate"),
    )


def process_pdf(filename: str, content: bytes) -> DocumentRecord:
    if (
        not filename
        or PurePosixPath(filename.replace("\\", "/")).suffix.lower() != ".pdf"
    ):
        raise PDFInputError(415, "Only files with a .pdf extension are supported.")
    if len(content) > settings.max_upload_size_bytes:
        raise PDFInputError(
            413,
            f"PDF exceeds the configured {settings.max_upload_size_mb} MB upload limit.",
        )
    if not content:
        raise PDFInputError(400, "The uploaded file is empty.")
    if PDF_SIGNATURE not in content[:SIGNATURE_SCAN_BYTES]:
        raise PDFInputError(400, "The uploaded file does not have a valid PDF signature.")

    try:
        document = pymupdf.open(stream=content, filetype="pdf")
    except pymupdf.FileDataError as exc:
        raise PDFInputError(400, "The uploaded PDF is corrupted or unreadable.") from exc

    try:
        if document.needs_pass:
            raise PDFInputError(422, "Password-protected PDFs are not supported.")
        if document.page_count == 0:
            raise PDFInputError(422, "The PDF contains no pages.")
        if document.page_count > settings.max_pdf_pages:
            raise PDFInputError(
                413,
                f"PDF exceeds the configured {settings.max_pdf_pages} page limit.",
            )

        pages: list[PageExtractionResult] = []
        heuristic_headings: list[DetectedHeading] = []
        document_warnings: list[ExtractionWarning] = []

        for index in range(document.page_count):
            page_number = index + 1
            page = document.load_page(index)
            try:
                extracted_text = page.get_text("text", sort=False)
            except RuntimeError:
                warning = ExtractionWarning(
                    code="page_extraction_error",
                    message="Text extraction failed for this page.",
                    page_number=page_number,
                )
                document_warnings.append(warning)
                pages.append(
                    PageExtractionResult(
                        page_number=page_number,
                        extracted_text="",
                        status="extraction_error",
                        has_extractable_text=False,
                        warnings=[warning],
                    )
                )
                continue

            try:
                heuristic_headings.extend(
                    _typographic_headings(page, page_number)
                )
            except RuntimeError:
                document_warnings.append(
                    ExtractionWarning(
                        code="heading_detection_error",
                        message="Heading detection failed for this page; extracted text is unchanged.",
                        page_number=page_number,
                    )
                )

            if extracted_text.strip():
                pages.append(
                    PageExtractionResult(
                        page_number=page_number,
                        extracted_text=extracted_text,
                        status="extracted",
                        has_extractable_text=True,
                    )
                )
            else:
                warning = ExtractionWarning(
                    code="no_extractable_text",
                    message="No selectable text was found. OCR is not configured for this page.",
                    page_number=page_number,
                )
                document_warnings.append(warning)
                pages.append(
                    PageExtractionResult(
                        page_number=page_number,
                        extracted_text=extracted_text,
                        status="requires_ocr",
                        has_extractable_text=False,
                        warnings=[warning],
                    )
                )

        embedded_headings = _embedded_outline(document)
        if embedded_headings:
            headings = embedded_headings
            detection_method = "embedded_pdf_outline"
            is_confirmed_structure = True
        elif heuristic_headings:
            headings = heuristic_headings
            detection_method = "typographic_heuristic"
            is_confirmed_structure = False
        else:
            headings = []
            detection_method = "none"
            is_confirmed_structure = False

        summary = PageSummary(
            total_pages=document.page_count,
            pages_with_text=sum(page.has_extractable_text for page in pages),
            pages_requiring_ocr=sum(page.status == "requires_ocr" for page in pages),
            pages_with_errors=sum(page.status == "extraction_error" for page in pages),
        )
        processing_status = (
            "completed"
            if not document_warnings
            else "completed_with_warnings"
        )
        document_id = uuid4().hex
        metadata = DocumentMetadata(
            document_id=document_id,
            original_filename=filename.replace("\\", "/").rsplit("/", 1)[-1],
            file_size_bytes=len(content),
            total_pages=document.page_count,
            processing_status=processing_status,
            uploaded_at=datetime.now(timezone.utc),
            pdf_metadata=_pdf_metadata(document),
            page_summary=summary,
            warnings=document_warnings,
        )
        outline = DocumentOutline(
            document_id=document_id,
            detection_method=detection_method,
            is_confirmed_document_structure=is_confirmed_structure,
            headings=headings,
        )
        return DocumentRecord(metadata=metadata, pages=pages, outline=outline)
    finally:
        document.close()
