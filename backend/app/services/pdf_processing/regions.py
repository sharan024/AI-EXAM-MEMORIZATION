import math
from uuid import uuid4

import pymupdf

from app.core.config import Settings
from app.schemas.documents import (
    ExtractionWarning,
    NormalizedRegion,
    RegionOCRResult,
)
from app.services.pdf_processing.ocr import OCRProcessingError, OCRProvider


class PDFRegionError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _open_pdf(content: bytes) -> pymupdf.Document:
    try:
        return pymupdf.open(stream=content, filetype="pdf")
    except (pymupdf.FileDataError, RuntimeError) as exc:
        raise PDFRegionError(422, "The stored PDF page could not be rendered.") from exc


def _page(document: pymupdf.Document, page_number: int) -> pymupdf.Page:
    if page_number < 1 or page_number > document.page_count:
        raise PDFRegionError(404, "Page not found.")
    return document.load_page(page_number - 1)


def _pixel_estimate(width: float, height: float, dpi: int) -> int:
    scale = dpi / 72
    return math.ceil(width * scale) * math.ceil(height * scale)


def render_page_preview(
    content: bytes,
    page_number: int,
    settings: Settings,
) -> bytes:
    document = _open_pdf(content)
    try:
        page = _page(document, page_number)
        if (
            _pixel_estimate(
                page.rect.width,
                page.rect.height,
                settings.page_preview_dpi,
            )
            > settings.max_page_preview_pixels
        ):
            raise PDFRegionError(
                413,
                "The page exceeds the configured preview pixel limit.",
            )
        try:
            return page.get_pixmap(
                dpi=settings.page_preview_dpi,
                alpha=False,
            ).tobytes("png")
        except (RuntimeError, pymupdf.FileDataError) as exc:
            raise PDFRegionError(422, "The stored PDF page could not be rendered.") from exc
    finally:
        document.close()


def _page_clip(page: pymupdf.Page, region: NormalizedRegion) -> pymupdf.Rect:
    visual_rect = pymupdf.Rect(
        page.rect.x0 + region.x0 * page.rect.width,
        page.rect.y0 + region.y0 * page.rect.height,
        page.rect.x0 + region.x1 * page.rect.width,
        page.rect.y0 + region.y1 * page.rect.height,
    )
    points = [
        pymupdf.Point(x, y) * page.derotation_matrix
        for x, y in (
            (visual_rect.x0, visual_rect.y0),
            (visual_rect.x1, visual_rect.y0),
            (visual_rect.x1, visual_rect.y1),
            (visual_rect.x0, visual_rect.y1),
        )
    ]
    return pymupdf.Rect(
        min(point.x for point in points),
        min(point.y for point in points),
        max(point.x for point in points),
        max(point.y for point in points),
    )


def process_selected_region_ocr(
    content: bytes,
    page_number: int,
    region: NormalizedRegion,
    provider: OCRProvider,
    settings: Settings,
) -> RegionOCRResult:
    document = _open_pdf(content)
    try:
        page = _page(document, page_number)
        selected_width = (region.x1 - region.x0) * page.rect.width
        selected_height = (region.y1 - region.y0) * page.rect.height
        if (
            _pixel_estimate(
                selected_width,
                selected_height,
                settings.ocr_render_dpi,
            )
            > settings.ocr_max_page_pixels
        ):
            raise PDFRegionError(
                413,
                "The selected region exceeds the configured OCR pixel limit.",
            )
        try:
            image = page.get_pixmap(
                dpi=settings.ocr_render_dpi,
                clip=_page_clip(page, region),
                alpha=False,
            ).tobytes("png")
        except (RuntimeError, pymupdf.FileDataError) as exc:
            raise PDFRegionError(422, "The selected PDF region could not be rendered.") from exc
        result = provider.extract_text(image)
    finally:
        document.close()

    confidence = (
        round(result.average_confidence, 2)
        if result.average_confidence is not None
        else None
    )
    warnings: list[ExtractionWarning] = []
    if not result.text.strip():
        status = "requires_review"
        warnings.append(
            ExtractionWarning(
                code="region_ocr_no_text",
                message="OCR did not recognize text in the selected region; review the PDF crop.",
                page_number=page_number,
            )
        )
    elif confidence is None:
        status = "requires_review"
        warnings.append(
            ExtractionWarning(
                code="region_ocr_confidence_unavailable",
                message="OCR returned text without confidence data; review the result against the PDF.",
                page_number=page_number,
            )
        )
    elif (
        confidence < settings.ocr_min_confidence
        or result.low_confidence_word_count > 0
    ):
        status = "requires_review"
        warnings.append(
            ExtractionWarning(
                code="region_ocr_low_confidence",
                message="OCR confidence is low for the selected region; review the result against the PDF.",
                page_number=page_number,
            )
        )
    else:
        status = "completed"

    return RegionOCRResult(
        region_id=uuid4().hex,
        region=region,
        provider=provider.name,
        status=status,
        text=result.text,
        confidence=confidence,
        word_count=result.word_count,
        low_confidence_word_count=result.low_confidence_word_count,
        warnings=warnings,
    )
