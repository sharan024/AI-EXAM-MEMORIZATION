from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

DocumentProcessingStatus = Literal["completed", "completed_with_warnings"]
PageExtractionStatus = Literal["extracted", "requires_ocr", "extraction_error"]
PageOCRStatus = Literal[
    "not_needed", "disabled", "completed", "requires_review", "failed"
]
OutlineDetectionMethod = Literal[
    "embedded_pdf_outline", "typographic_heuristic", "none"
]
ReadingOrderMethod = Literal[
    "source_order",
    "single_column_geometry",
    "multi_column_geometry",
    "uncertain_source_order",
]
ReadingOrderConfidence = Literal["reliable", "uncertain", "not_applicable"]
RegionOCRStatus = Literal["completed", "requires_review"]


class BoundingBox(BaseModel):
    x0: float
    y0: float
    x1: float
    y1: float


class ExtractionWarning(BaseModel):
    code: str
    message: str
    page_number: int | None = None


class TextSpan(BaseModel):
    text: str
    bbox: BoundingBox
    font_name: str | None = None
    font_size: float | None = None
    font_flags: int | None = None
    color: int | None = None


class TextBlock(BaseModel):
    block_index: int
    reading_order_index: int
    column_index: int | None = None
    text: str
    bbox: BoundingBox
    spans: list[TextSpan] = Field(default_factory=list)


class ImageRegion(BaseModel):
    region_id: str
    bbox: BoundingBox
    pixel_width: int
    pixel_height: int
    xref: int | None = None
    effective_dpi_x: float | None = None
    effective_dpi_y: float | None = None
    area_ratio: float = Field(ge=0, le=1)
    candidate_for_review: bool
    possible_duplicate_text: bool
    caption: str | None = None


class TableRegion(BaseModel):
    bbox: BoundingBox
    row_count: int
    column_count: int
    detection_method: Literal["pymupdf_heuristic"] = "pymupdf_heuristic"
    caption: str | None = None


class VectorGraphicRegion(BaseModel):
    region_id: str
    bbox: BoundingBox
    drawing_count: int
    caption: str | None = None


class PageLayout(BaseModel):
    page_width: float
    page_height: float
    reading_order_method: ReadingOrderMethod
    reading_order_confidence: ReadingOrderConfidence
    text_blocks: list[TextBlock] = Field(default_factory=list)
    image_regions: list[ImageRegion] = Field(default_factory=list)
    table_regions: list[TableRegion] = Field(default_factory=list)
    vector_graphic_regions: list[VectorGraphicRegion] = Field(default_factory=list)


class NormalizedRegion(BaseModel):
    x0: float = Field(ge=0, le=1)
    y0: float = Field(ge=0, le=1)
    x1: float = Field(ge=0, le=1)
    y1: float = Field(ge=0, le=1)

    @model_validator(mode="after")
    def validate_area(self) -> "NormalizedRegion":
        if self.x1 <= self.x0 or self.y1 <= self.y0:
            raise ValueError("The selected region must have positive width and height.")
        return self


class RegionOCRRequest(BaseModel):
    region: NormalizedRegion


class RegionOCRResult(BaseModel):
    region_id: str
    region: NormalizedRegion
    provider: str
    status: RegionOCRStatus
    text: str
    confidence: float | None = Field(default=None, ge=0, le=100)
    word_count: int = Field(default=0, ge=0)
    low_confidence_word_count: int = Field(default=0, ge=0)
    warnings: list[ExtractionWarning] = Field(default_factory=list)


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


class DocumentDeletionResponse(BaseModel):
    document_id: str
    deleted: bool
    deleted_files: int
    deleted_at: datetime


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
    layout: PageLayout | None = None
    region_ocr_results: list[RegionOCRResult] = Field(default_factory=list)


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
