# API design

## Conventions

- Base path: `/api` (configurable via `API_PREFIX`).
- JSON responses use explicit Pydantic schemas.
- Errors should be meaningful and must not silently return success-shaped data.
- Future document endpoints must retain page references and expose uncertain
  extraction separately from source text.

## Implemented

### Database foundation (not an API)

Supabase Auth manages identity and credentials. Alembic manages application
schema migrations. The private schema contains `app.user_profiles`, linked to
`auth.users(id)`, and `app.app_sessions`, whose opaque-session and
encrypted-refresh-token fields are schema foundations only. Neither table is
exposed through the Supabase Data API or used by these routes. Authentication
endpoints and session handling/resolution are not implemented. A standalone
cryptographic foundation provides AES-256-GCM and separate HMAC-SHA-256
services with DPAPI-protected local keys, but it is not connected to session
storage. Refresh-token workflows, managed production key integration,
document ownership, and RLS are not implemented.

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

### `DELETE /api/documents/{document_id}`

Permanently deletes the document's original PDF, extraction/OCR JSON, and
ID-scoped associated files. The response is `200 OK`:

```json
{
  "document_id": "4b9d1c9b256a4c35920daf7f72175b06",
  "deleted": true,
  "deleted_files": 2,
  "deleted_at": "2026-11-15T10:00:00Z"
}
```

`deleted_files` counts removed files, including files nested under a
document-scoped asset directory; directories and the internal deletion marker
are not counted. Unknown or invalid IDs return `404`. A deletion marker is
created before removing data. If a failure interrupts deletion, the marker
keeps the document unavailable and a repeated `DELETE` or explicit lifecycle
cleanup can resume deletion. A symlink or path escaping the configured storage
root causes a generic `500` and is not followed.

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
  "ocr_low_confidence_word_count": 0,
  "layout": {
    "page_width": 612.0,
    "page_height": 792.0,
    "reading_order_method": "single_column_geometry",
    "reading_order_confidence": "reliable",
    "text_blocks": [
      {
        "block_index": 0,
        "reading_order_index": 0,
        "column_index": null,
        "text": "Chapter One\nOriginal source text",
        "bbox": {"x0": 72.0, "y0": 60.0, "x1": 250.0, "y1": 100.0},
        "spans": [
          {
            "text": "Chapter One",
            "bbox": {"x0": 72.0, "y0": 60.0, "x1": 160.0, "y1": 75.0},
            "font_name": "Helvetica",
            "font_size": 11.0,
            "font_flags": 0,
            "color": 0
          }
        ]
      }
    ],
    "image_regions": [],
    "table_regions": [],
    "vector_graphic_regions": []
  },
  "region_ocr_results": []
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

The response also contains `layout`, which records page dimensions, text
blocks/spans, bounding boxes, available font metadata, and detected
image/table/vector-graphic regions. `reading_order_method` and
`reading_order_confidence` describe a separate heuristic block order; the
original `extracted_text` string remains unchanged. Image candidates are not
automatically sent to OCR. Tables and vector graphics are only marked as
regions; cells are not reconstructed and diagrams are not interpreted.

### `GET /api/documents/{document_id}/pages/{page_number}/preview`

Returns a PNG preview of the requested original PDF page. The preview is used
by the frontend's selected-region OCR interaction; it is not OCR output.
`PAGE_PREVIEW_DPI` defaults to 120 and `MAX_PAGE_PREVIEW_PIXELS` defaults to
8,000,000. Pages exceeding the configured pixel limit return `413`; missing
documents/pages return `404`.

### `POST /api/documents/{document_id}/pages/{page_number}/ocr-regions`

Runs OCR only on a user-selected rectangle from the page preview and returns
`201 Created`. Coordinates are normalized to the displayed page (each value is
between 0 and 1); the backend maps them through page rotation and renders only
that crop.

Example request:

```json
{
  "region": {
    "x0": 0.1,
    "y0": 0.2,
    "x1": 0.8,
    "y1": 0.6
  }
}
```

The response includes a generated region ID, normalized coordinates, OCR
provider, recognized text, confidence and word counts, status, and warnings.
The result is persisted in that page's `region_ocr_results`, separate from
`extracted_text` and page-granular `ocr_text`. Low confidence, missing
confidence, or no recognized text marks it `requires_review`. OCR disabled or
an engine failure returns `503`; malformed/empty coordinates return `422`;
regions exceeding `OCR_MAX_PAGE_PIXELS` return `413`.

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
are no database-backed document records, authentication, ownership
enforcement, or multi-instance coordination. The profile and session tables
are the only application tables at this stage. Files persist until deleted
through the API or explicit local cleanup. Pages without selectable
text are rendered at `OCR_RENDER_DPI` (default 300) and processed with a local
Tesseract executable when `OCR_ENABLED=true` (default). `TESSERACT_CMD` selects
the executable, `OCR_LANGUAGE` selects trained data (default `eng`),
`OCR_MAX_PAGE_PIXELS` bounds rendered page size (default 40,000,000 pixels),
`OCR_PAGE_TIMEOUT_SECONDS` sets the per-page timeout (default 30), and
`OCR_MIN_CONFIDENCE` sets the review threshold (default 60). Orientation
detection uses Tesseract `osd` data. OCR requires no GPU or additional Python
OCR package. If the executable is unavailable or fails, the upload is retained
and the page receives an explicit OCR failure status and warning.

Storage security controls and limitations:

- The configured root is rejected if it is in the frontend tree or in an
  unignored repository directory. Repository-local storage is limited to the
  git-ignored `backend/data` and `uploads` directories.
- Generated ID paths are resolved and checked beneath the storage root;
  document-file symlinks are rejected. The companion JSON, IDs, page numbering
  and count, and source-PDF byte size are checked before source access.
- Temporary write files are cleaned up on success and failure. POSIX storage
  uses directory mode `0700` and file mode `0600`. On Windows, standard-library
  permission bits do not set private NTFS ACLs, so files inherit the storage
  directory ACL; operators must verify it.
- The store is unencrypted at the application layer. Use BitLocker for local
  development and managed encrypted storage/KMS-based envelope encryption in
  deployment. Keys must not be stored in source control or an ordinary `.env`.
- There is no session authentication or document ownership enforcement. A
  document ID is a locator, not authorization: any client that can reach the
  API and obtain an ID can retrieve that document. The API remains suitable
  only for controlled local development until authentication and ownership
  checks are implemented.
- `DOCUMENT_RETENTION_DAYS` defaults to 90; `0` disables expiration. Retention
  uses upload timestamps and deletes only records with valid metadata and
  matching PDFs. Cleanup is never run at startup.
- Run `python -m app.services.pdf_processing.lifecycle` from `backend` for a
  dry-run report. Add `--execute` to delete expired documents, resume
  tombstoned deletions, and remove only generated regular temporary files older
  than the 24-hour default grace period. Missing/corrupt document pairs,
  symlinks, and unrecognized entries are reported but not automatically
  removed. Configure a deployment scheduler to invoke the command explicitly.
- Deletion is a logical unlink, not guaranteed secure media erasure. Files may
  remain in filesystem snapshots or backups; the local store has no backup or
  recovery workflow.
- Page previews and OCR crops are kept in memory and sent to Tesseract via
  stdin; uploads are explicitly closed after processing.

Only pages with no selectable text are sent to OCR automatically. Embedded
image metadata and candidate flags help the user inspect them; the frontend
provides an explicit region-selection flow for text in such images. Tesseract
may misread formulas, tables, multi-column layouts, superscripts, and diagram
labels; compare OCR output with the PDF.

The layout heuristic can order straightforward one-, two-, and three-column
blocks but does not guarantee visual order for complex sidebars, floating
figures, or overlapping layouts. Uncertain pages retain PyMuPDF block order
and include warnings. Table detection, image candidates, and vector-graphic
regions are heuristic metadata, not reconstructions or interpretations.

Upload processing is synchronous from the client perspective, although CPU
work runs in a worker thread. Per-page OCR timeouts and separate OCR/preview
pixel limits bound rendering. There is no background job system. Storage
failures return a generic `500` response without exposing filesystem paths.

## Final audit status

Synthetic regression tests verify exact extracted text and one-based page
references for their generated text fixtures, plus expected reading order for
simple two- and three-column layouts. OCR remains best-effort: a local
Tesseract 5.5.3 audit misread the same synthetic formula in high-resolution,
low-resolution, and rotated scans, and each required review. Neither OCR
confidence nor the tested fixture results are accuracy guarantees for other
documents.

Local upload timing for small text-only 1-, 25-, and 100-page synthetic files
was 0.044 s, 0.069 s, and 0.217 s respectively. These measurements do not
include OCR and are not production capacity targets. The current synchronous
request flow is intended for controlled local development; large and
OCR-heavy documents may require background processing.
A selectable-text 500-page synthetic PDF (187,049 bytes) uploaded
successfully in 3.892 s with a 4,938,119-byte Python `tracemalloc` peak.
Native library memory is not included; this test does not model scanned pages
or concurrent uploads.
