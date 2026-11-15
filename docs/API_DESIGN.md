# API design

## Conventions

- Base path: `/api` (configurable via `API_PREFIX`).
- JSON responses use explicit Pydantic schemas.
- Errors should be meaningful and must not silently return success-shaped data.
- Future document endpoints must retain page references and expose uncertain
  extraction separately from source text.

## Implemented

### `GET /api/health`

Returns `200 OK` when the API process is responsive:

```json
{
  "status": "ok"
}
```

This is a process health check, not a readiness check for future external
services.

### `POST /api/documents`

Accepts `multipart/form-data` with a `file` field. The upload response is
`201 Created` and contains document metadata and a per-page summary; page text
is fetched separately.

Example request:

```powershell
curl.exe -F "file=@course-notes.pdf" http://127.0.0.1:8000/api/documents
```

Example response:

```json
{
  "document_id": "4b9d1c9b256a4c35920daf7f72175b06",
  "original_filename": "course-notes.pdf",
  "file_size_bytes": 48321,
  "total_pages": 2,
  "processing_status": "completed_with_warnings",
  "uploaded_at": "2026-11-15T10:00:00Z",
  "pdf_metadata": {
    "title": null,
    "author": null,
    "subject": null,
    "creator": null,
    "producer": null,
    "creation_date": null,
    "modification_date": null
  },
  "page_summary": {
    "total_pages": 2,
    "pages_with_text": 1,
    "pages_requiring_ocr": 1,
    "pages_with_errors": 0,
    "pages_ocr_processed": 0,
    "pages_ocr_requiring_review": 1,
    "pages_ocr_failed": 0,
    "pages_ocr_disabled": 0
  },
  "warnings": [
    {
      "code": "ocr_low_confidence",
      "message": "OCR confidence is low for one or more words; review the result against the PDF.",
      "page_number": 2
    }
  ]
}
```

The example ID, date, and metadata values are illustrative. `processing_status`
is `completed` or `completed_with_warnings`. The upload endpoint enforces
`MAX_UPLOAD_SIZE_MB` (default 20 MB) and `MAX_PDF_PAGES` (default 500).
Validation checks the extension, actual uploaded bytes, a `%PDF-` signature
within the first 1024 bytes, PyMuPDF readability, password protection, and
page count. The content-type header is not treated as proof of file type.

Typical errors: `400` empty, malformed, or invalid-signature content; `413`
upload/page limit exceeded; `415` unsupported filename extension; `422`
password-protected or zero-page PDF.

### `GET /api/documents/{document_id}`

Returns stored document metadata and processing status, without page text.
Unknown IDs return `404`.

### `GET /api/documents/{document_id}/pages/{page_number}`

Returns one-based page number, original extracted text, extraction status,
whether selectable text was found, separate OCR output and status, confidence
summary, and page warnings.

Example response:

```json
{
  "document_id": "4b9d1c9b256a4c35920daf7f72175b06",
  "original_filename": "course-notes.pdf",
  "total_pages": 2,
  "page_number": 1,
  "extracted_text": "Chapter One\nOriginal source text\n",
  "status": "extracted",
  "has_extractable_text": true,
  "warnings": [],
  "ocr_status": "not_needed",
  "ocr_text": null,
  "ocr_provider": null,
  "ocr_confidence": null,
  "ocr_word_count": 0,
  "ocr_low_confidence_word_count": 0
}
```

Page `status` is `extracted`, `requires_ocr`, or `extraction_error`. An
out-of-range page or unknown document returns `404`. `requires_ocr` means the
PDF had no selectable source text on that page; it remains that status even
when separate OCR text is present. `ocr_status` is `not_needed`, `disabled`,
`completed`, `requires_review`, or `failed`. OCR confidence is Tesseract's
mean recognized-word confidence from 0 to 100, with word counts included; it
is not an accuracy guarantee. `ocr_text` is never substituted for
`extracted_text`.

### `GET /api/documents/{document_id}/outline`

Returns detected headings with one-based page references and
`detection_method`: `embedded_pdf_outline`, `typographic_heuristic`, or `none`.
The response's `is_confirmed_document_structure` is true only when headings
come from an embedded PDF outline. Each heading includes its title, one-based
page number, and outline level. Heuristic headings use level 1 and are
explicitly unconfirmed.

Example response:

```json
{
  "document_id": "4b9d1c9b256a4c35920daf7f72175b06",
  "detection_method": "embedded_pdf_outline",
  "is_confirmed_document_structure": true,
  "headings": [
    {
      "text": "Chapter One",
      "page_number": 1,
      "level": 1
    },
    {
      "text": "Introduction",
      "page_number": 1,
      "level": 2
    }
  ]
}
```

## Planned endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/study/explanations` | Request source-grounded explanation with cited passages. |

## Local storage and limitations

The API stores the original PDF and extracted document JSON in
`backend/data/documents` by default; `DOCUMENT_STORAGE_DIR` can override it.
Storage filenames use generated IDs, and this directory is git-ignored. There
is no database, authentication, delete/retention endpoint, or multi-instance
coordination. Files persist until manually removed. Pages without selectable
text are rendered at `OCR_RENDER_DPI` (default 300) and processed with a local
Tesseract executable when `OCR_ENABLED=true` (default). `TESSERACT_CMD` selects
the executable, `OCR_LANGUAGE` selects trained data (default `eng`),
`OCR_MAX_PAGE_PIXELS` bounds rendered page size (default 40,000,000 pixels),
`OCR_PAGE_TIMEOUT_SECONDS` sets the per-page timeout (default 30), and
`OCR_MIN_CONFIDENCE` sets the review threshold (default 60). Orientation
detection uses Tesseract `osd` data. OCR requires no GPU or additional Python
OCR package. If the executable is unavailable or fails, the upload is retained
and the page receives an explicit OCR failure status and warning.

Only pages with no selectable text are sent to OCR. Raster diagrams or labels
on otherwise text-bearing pages may be missed. Tesseract may misread formulas,
tables, multi-column layouts, superscripts, and diagram labels; compare OCR
output with the PDF. Extracted text follows PyMuPDF's content order and may not
match visual order in complex layouts. Storage failures return a generic `500`
response without exposing filesystem paths.
