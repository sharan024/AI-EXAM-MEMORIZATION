from datetime import datetime, timezone

from fastapi import APIRouter, File, HTTPException, Response, UploadFile
from starlette.concurrency import run_in_threadpool

from app.core.config import settings
from app.schemas.documents import (
    DocumentDeletionResponse,
    DocumentMetadata,
    DocumentOutline,
    DocumentRecord,
    PageResponse,
    RegionOCRRequest,
    RegionOCRResult,
    UploadResponse,
)
from app.services.pdf_processing.processor import PDFInputError, process_pdf
from app.services.pdf_processing import processor
from app.services.pdf_processing.ocr import OCRProcessingError
from app.services.pdf_processing.regions import (
    PDFRegionError,
    process_selected_region_ocr,
    render_page_preview,
)
from app.services.pdf_processing.storage import (
    DocumentStoreError,
    LocalDocumentStore,
)

router = APIRouter(prefix="/documents", tags=["documents"])


def _store() -> LocalDocumentStore:
    return LocalDocumentStore(settings.document_storage_dir)


def _get_document(document_id: str) -> DocumentRecord:
    try:
        record = _store().get(document_id)
    except DocumentStoreError as exc:
        raise HTTPException(
            status_code=500, detail="Stored document data could not be read."
        ) from exc
    if record is None:
        raise HTTPException(status_code=404, detail="Document not found.")
    return record


def _get_source_pdf(document_id: str) -> bytes:
    try:
        content = _store().get_source_pdf(document_id)
    except DocumentStoreError as exc:
        raise HTTPException(
            status_code=500, detail="Stored source PDF could not be read."
        ) from exc
    if content is None:
        raise HTTPException(status_code=404, detail="Document source PDF not found.")
    return content


@router.post("", response_model=UploadResponse, status_code=201)
async def upload_document(file: UploadFile = File(...)) -> UploadResponse:
    try:
        content = await file.read(settings.max_upload_size_bytes + 1)
        record = await run_in_threadpool(process_pdf, file.filename or "", content)
        _store().save(record, content)
    except PDFInputError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    except DocumentStoreError as exc:
        raise HTTPException(
            status_code=500, detail="The processed document could not be stored."
        ) from exc
    finally:
        await file.close()

    return UploadResponse(**record.metadata.model_dump())


@router.get("/{document_id}", response_model=DocumentMetadata)
def get_document(document_id: str) -> DocumentMetadata:
    return _get_document(document_id).metadata


@router.delete(
    "/{document_id}",
    response_model=DocumentDeletionResponse,
)
def delete_document(document_id: str) -> DocumentDeletionResponse:
    try:
        deleted_files = _store().delete(document_id)
    except DocumentStoreError as exc:
        raise HTTPException(
            status_code=500,
            detail="The document could not be deleted safely.",
        ) from exc
    if deleted_files is None:
        raise HTTPException(status_code=404, detail="Document not found.")
    return DocumentDeletionResponse(
        document_id=document_id,
        deleted=True,
        deleted_files=deleted_files,
        deleted_at=datetime.now(timezone.utc),
    )


@router.get(
    "/{document_id}/pages/{page_number}",
    response_model=PageResponse,
)
def get_document_page(document_id: str, page_number: int) -> PageResponse:
    record = _get_document(document_id)
    if page_number < 1 or page_number > record.metadata.total_pages:
        raise HTTPException(status_code=404, detail="Page not found.")

    page = record.pages[page_number - 1]
    return PageResponse(
        **page.model_dump(),
        document_id=document_id,
        original_filename=record.metadata.original_filename,
        total_pages=record.metadata.total_pages,
    )


@router.get("/{document_id}/outline", response_model=DocumentOutline)
def get_document_outline(document_id: str) -> DocumentOutline:
    return _get_document(document_id).outline


@router.get("/{document_id}/pages/{page_number}/preview")
def get_document_page_preview(document_id: str, page_number: int) -> Response:
    record = _get_document(document_id)
    if page_number < 1 or page_number > record.metadata.total_pages:
        raise HTTPException(status_code=404, detail="Page not found.")
    content = _get_source_pdf(document_id)
    try:
        preview = render_page_preview(content, page_number, settings)
    except PDFRegionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    return Response(
        content=preview,
        media_type="image/png",
        headers={"Cache-Control": "no-store"},
    )


@router.post(
    "/{document_id}/pages/{page_number}/ocr-regions",
    response_model=RegionOCRResult,
    status_code=201,
)
def ocr_document_page_region(
    document_id: str,
    page_number: int,
    request: RegionOCRRequest,
) -> RegionOCRResult:
    record = _get_document(document_id)
    if page_number < 1 or page_number > record.metadata.total_pages:
        raise HTTPException(status_code=404, detail="Page not found.")
    provider = processor._create_ocr_provider()
    if provider is None:
        raise HTTPException(status_code=503, detail="OCR is disabled.")

    content = _get_source_pdf(document_id)
    try:
        result = process_selected_region_ocr(
            content,
            page_number,
            request.region,
            provider,
            settings,
        )
    except PDFRegionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    except OCRProcessingError as exc:
        raise HTTPException(
            status_code=503,
            detail="OCR could not process the selected PDF region.",
        ) from exc

    try:
        updated_record = _store().append_region_ocr_result(
            document_id,
            page_number,
            result,
        )
    except DocumentStoreError as exc:
        raise HTTPException(
            status_code=500,
            detail="The selected-region OCR result could not be stored.",
        ) from exc
    if updated_record is None:
        raise HTTPException(status_code=404, detail="Document not found.")
    return result
