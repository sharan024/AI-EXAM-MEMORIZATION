from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

DocumentProcessingStatus = Literal["completed", "completed_with_warnings"]
PageExtractionStatus = Literal["extracted", "requires_ocr", "extraction_error"]
OutlineDetectionMethod = Literal[
    "embedded_pdf_outline", "typographic_heuristic", "none"
]


class ExtractionWarning(BaseModel):
    code: str
    message: str
    page_number: int | None = None


class PDFMetadata(BaseModel):
    title: str | None = None
    author: str | None = None
    subject: str | None = None
    creator: str | None = None
    producer: str | None = None
    creation_date: str | None = None
    modification_date: str | None = None


class PageSummary(BaseModel):
    total_pages: int
    pages_with_text: int
    pages_requiring_ocr: int
    pages_with_errors: int


class DocumentMetadata(BaseModel):
    document_id: str
    original_filename: str
    file_size_bytes: int
    total_pages: int
    processing_status: DocumentProcessingStatus
    uploaded_at: datetime
    pdf_metadata: PDFMetadata
    page_summary: PageSummary
    warnings: list[ExtractionWarning] = Field(default_factory=list)


class UploadResponse(DocumentMetadata):
    pass


class PageExtractionResult(BaseModel):
    page_number: int
    extracted_text: str
    status: PageExtractionStatus
    has_extractable_text: bool
    warnings: list[ExtractionWarning] = Field(default_factory=list)


class PageResponse(PageExtractionResult):
    document_id: str
    original_filename: str
    total_pages: int


class DetectedHeading(BaseModel):
    text: str
    page_number: int
    level: int


class DocumentOutline(BaseModel):
    document_id: str
    detection_method: OutlineDetectionMethod
    is_confirmed_document_structure: bool
    headings: list[DetectedHeading] = Field(default_factory=list)


class DocumentRecord(BaseModel):
    metadata: DocumentMetadata
    pages: list[PageExtractionResult]
    outline: DocumentOutline
