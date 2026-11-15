from fastapi import APIRouter, File, HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool

from app.core.config import settings
from app.schemas.documents import (
    DocumentMetadata,
    DocumentOutline,
    DocumentRecord,
    PageResponse,
    UploadResponse,
)
from app.services.pdf_processing.processor import PDFInputError, process_pdf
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


@router.post("", response_model=UploadResponse, status_code=201)
async def upload_document(file: UploadFile = File(...)) -> UploadResponse:
    content = await file.read(settings.max_upload_size_bytes + 1)
    try:
        record = await run_in_threadpool(process_pdf, file.filename or "", content)
        _store().save(record, content)
    except PDFInputError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    except DocumentStoreError as exc:
        raise HTTPException(
            status_code=500, detail="The processed document could not be stored."
        ) from exc

    return UploadResponse(**record.metadata.model_dump())


@router.get("/{document_id}", response_model=DocumentMetadata)
def get_document(document_id: str) -> DocumentMetadata:
    return _get_document(document_id).metadata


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
