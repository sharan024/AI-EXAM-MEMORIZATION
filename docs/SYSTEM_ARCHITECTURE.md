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
   non-whitespace selectable text receive `requires_ocr` and a warning.
4. A generated UUID identifies the document. The original PDF and a JSON record
   containing metadata, page text, statuses, warnings, and outline are stored
   under that ID in the configured local directory. Temporary files are
   written before being moved into place.
5. The frontend requests metadata, pages, and outline separately. It renders
   extracted text as text (not HTML) and makes page and OCR-required states
   visible.

### Outline provenance

An embedded PDF table of contents is returned as `embedded_pdf_outline`.
Otherwise, a conservative typographic/title-case heuristic may identify
likely headings. Heuristic results are labeled
`typographic_heuristic` and are explicitly not confirmed document structure.
If neither source produces headings, the outline method is `none`.

### OCR extension point

`services/pdf_processing/ocr.py` defines an `OCRProvider` protocol for a future
adapter. No OCR engine, OCR call, or OCR-derived text is included in this
phase. A page with no selectable text may be scanned or simply blank; the
current extractor cannot distinguish those cases.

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

The local JSON record stores page-indexed extracted source text and document
metadata independently from generated study aids. No generated study content
is produced by this phase. PyMuPDF's content order is retained without visual
re-sorting; multi-column, positioned, or scanned layouts may not reflect a
reader's intended visual order. Extracted text is a parser result, not a
guarantee of exact visual fidelity to every PDF glyph or layout.

## Storage and external services

The initial version has no database. Original PDFs and extracted JSON records
are stored under `backend/data/documents` by default (`DOCUMENT_STORAGE_DIR`
can override this); generated UUIDs, not filenames, determine storage paths.
Files are git-ignored. This local development store is unencrypted and has no
authentication, deletion/retention workflow, backup, or multi-instance
coordination. Production storage requires an explicit privacy and access-control
design. Supabase/PostgreSQL can be evaluated when ownership, persistence, or
multi-device sync is required.

Gemini and text-to-speech remain planned provider integrations. OCR should be
selected per deployment needs rather than installing a large local OCR stack by
default.
