from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

DocumentProcessingStatus = Literal["completed", "completed_with_warnings"]
PageExtractionStatus = Literal["extracted", "requires_ocr", "extraction_error"]
PageOCRStatus = Literal[
    "not_needed", "disabled", "completed", "requires_review", "failed"
]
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
    pages_ocr_processed: int = 0
    pages_ocr_requiring_review: int = 0
    pages_ocr_failed: int = 0
    pages_ocr_disabled: int = 0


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
    ocr_status: PageOCRStatus = "not_needed"
    ocr_text: str | None = None
    ocr_provider: str | None = None
    ocr_confidence: float | None = Field(default=None, ge=0, le=100)
    ocr_word_count: int = Field(default=0, ge=0)
    ocr_low_confidence_word_count: int = Field(default=0, ge=0)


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
