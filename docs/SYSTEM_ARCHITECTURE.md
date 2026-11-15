# System architecture

## Current architecture

```text
React + TypeScript + Vite
        │  /api (Vite development proxy)
        ▼
FastAPI ── health and documents routes
        │
        ├── PDF processing service ── PyMuPDF
        │
        └── local document store ── original PDF + extraction JSON
```

The browser UI is a single-page application. FastAPI owns server-side
processing and exposes a configurable API prefix (`/api` by default). The Vite
development proxy forwards `/api` requests to the local backend.

## PDF ingestion flow

1. The upload route reads at most the configured byte limit plus one byte,
   validates the `.pdf` extension, PDF signature, file readability, password
   state, page count, and configured size/page limits.
2. The PDF-processing service uses PyMuPDF to read document metadata, embedded
   outlines, and each page's text in PyMuPDF content order (`sort=False`).
   Extracted page text is stored as returned; whitespace and wording are not
   normalized or rewritten.
3. Each page is assigned a one-based page number and status. Pages without
   non-whitespace selectable text are rendered at the configured DPI and
   passed to the OCR provider. OCR failures and uncertain results are warnings.
4. A generated UUID identifies the document. The original PDF and a JSON record
   containing metadata, original extracted text, separate OCR text/status,
   warnings, and outline are stored under that ID in the configured local
   directory. Temporary files are written before being moved into place.
5. The frontend requests metadata, pages, and outline separately. It renders
   original extracted text and OCR output in separate text-only panels, with
   page references and uncertainty states.

### Outline provenance

An embedded PDF table of contents is returned as `embedded_pdf_outline`.
Otherwise, a conservative typographic/title-case heuristic may identify
likely headings. Heuristic results are labeled
`typographic_heuristic` and are explicitly not confirmed document structure.
If neither source produces headings, the outline method is `none`.

### OCR provider and provenance

`services/pdf_processing/ocr.py` defines a structured `OCRProvider` protocol
and a Tesseract adapter. PyMuPDF renders only pages without selectable text;
Tesseract is invoked through its command-line interface using TSV output.
Provider output, mean word confidence, recognized word counts, provider name,
and per-page OCR state are stored separately from `extracted_text`. The OCR
text is never merged into, used to replace, or automatically corrected as
source text.

OCR status is `not_needed`, `disabled`, `completed`, `requires_review`, or
`failed`. A page requires review when OCR recognizes no text, confidence is
unavailable, the mean confidence is below the configured threshold, or any
recognized word falls below that threshold. Tesseract confidence is a
recognizer score, not a probability that the text is correct. The page's
extraction `status` remains `requires_ocr` when the PDF provided no selectable
text, even when separate OCR output is available.

The local Tesseract executable, language data, render DPI, maximum page pixels,
per-page timeout, and confidence threshold are controlled by environment
settings. The default uses English and 300 DPI; orientation detection also
needs Tesseract's `osd` data. A page exceeding `OCR_MAX_PAGE_PIXELS` is marked
failed before rasterization to bound per-page image memory. OCR is CPU-only and
requires no GPU or additional Python OCR package. A missing or failing engine
does not discard the upload: the page is returned with an explicit failure
status and warning.

OCR is page-granular: a page with some selectable text is not sent to OCR, so
raster images embedded alongside selectable text may be missed. Text ordering
and recognition can be imperfect, particularly for formulas, tables,
multi-column layouts, superscripts, and diagram labels. OCR remains synchronous
within the upload operation, although processing runs outside the async event
loop and each Tesseract page has a timeout.

## Planned backend boundaries

- `api/routes/`: HTTP transport and request/response orchestration.
- `schemas/`: validated API contracts.
- `models/`: domain and persistence models when required.
- `services/pdf_processing/`: PDF extraction and OCR provider boundary.
- `services/ai/`: Gemini client and prompt templates, isolated from routes.
- `services/audio/`: replaceable text-to-speech provider boundary.
- `services/memory/`, `diagrams/`, `formulas/`: study workflows.
- `core/`: application configuration and cross-cutting setup.

AI prompts belong in dedicated files or modules, not inline in routes. API
credentials must be read from environment configuration and must never be
committed.

## Source-preserving document model

The local JSON record stores page-indexed extracted source text and OCR text
independently from generated study aids. No generated study content is
produced by this phase. PyMuPDF's content order is retained without visual
re-sorting; multi-column, positioned, or scanned layouts may not reflect a
reader's intended visual order. Extracted and OCR text are parser results, not
a guarantee of exact visual fidelity to every PDF glyph or layout.

## Storage and external services

The initial version has no database. Original PDFs and extracted JSON records
are stored under `backend/data/documents` by default (`DOCUMENT_STORAGE_DIR`
can override this); generated UUIDs, not filenames, determine storage paths.
Files are git-ignored. This local development store is unencrypted and has no
authentication, deletion/retention workflow, backup, or multi-instance
coordination. Production storage requires an explicit privacy and access-control
design. Supabase/PostgreSQL can be evaluated when ownership, persistence, or
multi-device sync is required.

Gemini and text-to-speech remain planned provider integrations. Tesseract is
the current OCR provider; the protocol allows a different engine to be added
without changing the original-text field or API provenance model.
