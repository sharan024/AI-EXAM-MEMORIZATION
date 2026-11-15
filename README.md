# AI Exam Memorization Assistant

An academic study workspace for engineering students. The long-term goal is to
help students understand, listen to, memorize, revise, and reproduce material
from their own course PDFs while keeping the source material distinct from
AI-generated study aids.

## Project status

### Implemented

- FastAPI application configuration, local-development CORS, and
  `GET /api/health`.
- PDF upload validation and page-wise text extraction with PyMuPDF.
- Local storage of the uploaded PDF and source-preserving extraction metadata.
- Tesseract OCR for pages without selectable text, with OCR output kept separate
  from source extraction and confidence-based review warnings.
- Document metadata, page, and outline endpoints.
- A React PDF upload and reader with document summary, page navigation,
  OCR/extraction status, and detected headings.
- Responsive dashboard, backend connection state, and Vite `/api` proxy.

### Verified

- Synthetic-PDF backend tests cover upload validation, text/page extraction,
  persistence, OCR status and failure paths, mixed documents, and page/outline
  retrieval. Tesseract integration tests use synthetic scans, including a
  rotated page and technical text in a table.
- Browser upload was verified end-to-end using a synthetic two-page PDF,
  including page navigation and the embedded outline.
- Backend tests and `npm run build` pass; `pip check` reports no broken
  requirements.

Backend tests emit a non-blocking Starlette deprecation warning about its
`TestClient` integration with `httpx`.

### Planned, not implemented

Gemini explanations, audio, memorization tools, and exam practice remain future
work. OCR is limited to pages with no selectable text and does not guarantee
correct recognition. See the [development roadmap](docs/DEVELOPMENT_ROADMAP.md).

### Outstanding

- Local document storage has no authentication, retention policy, or delete
  endpoint; documents remain on disk until manually removed.
- PyMuPDF preserves extraction/content order, which may not match visual
  reading order for complex multi-column or scanned layouts.
- The test client emits the deprecation warning noted above.

## Requirements

- Python 3.13 or a compatible Python 3.11+ interpreter
- Node.js 20.19+ (or 22.12+) and npm
- Git

The UI uses a local Vite development server. No database, AI key, or GPU is
needed. OCR requires the Tesseract 5 command-line engine and appropriate
language data to be installed separately.

## PDF ingestion limits and storage

The defaults are **20 MB per upload** and **500 pages per PDF**. Configure
`MAX_UPLOAD_SIZE_MB` and `MAX_PDF_PAGES` in `backend\.env`. The upload endpoint
checks the extension, the PDF signature, the actual bytes read, and whether
PyMuPDF can open the file; it does not trust the browser's content-type header.
Password-protected and zero-page PDFs are rejected.

Uploaded originals and page-wise extraction JSON are stored under
`backend\data\documents` by default, using generated IDs rather than user
filenames. The JSON keeps original `extracted_text` separate from
Tesseract-generated `ocr_text`. Override the location with
`DOCUMENT_STORAGE_DIR`. The folder is git-ignored. Storage is local and
unencrypted for development; it has no authentication, retention/deletion
workflow, multi-instance sharing, or automatic backup. Do not use it as a
production document store.

Pages with no selectable text are rendered at 300 DPI and sent to Tesseract
when OCR is enabled. Install Tesseract 5 with the `eng` and `osd` trained data
for the default English and orientation-detection configuration; see the
[Tesseract installation guide](https://tesseract-ocr.github.io/tessdoc/Installation.html).
No Python OCR package or model is required. Set `TESSERACT_CMD` if the
executable is not on `PATH`; use `OCR_ENABLED=false` to disable OCR.
`OCR_LANGUAGE`, `OCR_RENDER_DPI`, `OCR_MAX_PAGE_PIXELS`,
`OCR_PAGE_TIMEOUT_SECONDS`, and `OCR_MIN_CONFIDENCE` are also configurable in
`backend\.env`. Oversized page renders fail with a visible page warning instead
of being rasterized without a pixel limit. OCR confidence is Tesseract's mean
word-confidence score (0-100), not a guarantee of correctness.
No recognized text, missing confidence, a score below the configured threshold,
or any below-threshold word marks the page for review. OCR does not silently
correct recognized text.

OCR runs page-by-page during upload. Pages containing any selectable text are
not OCR'd, so rasterized labels embedded within an otherwise text-bearing page
may be missed. Tables, multi-column layout, formulas, superscripts, and diagram
labels may be misread; compare OCR output with the original PDF. Blank pages
cannot always be distinguished from scans that Tesseract could not read.

## Run locally

### Backend

From the repository root, create and activate a virtual environment:

```powershell
py -3.13 -m venv backend\.venv
backend\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r backend\requirements-dev.txt
Copy-Item backend\.env.example backend\.env
python -m uvicorn app.main:app --app-dir backend --env-file backend\.env --reload
```

The API is available at `http://127.0.0.1:8000`; its health endpoint is
`http://127.0.0.1:8000/api/health`. Interactive API documentation is at
`http://127.0.0.1:8000/docs`. PDF upload and document retrieval endpoints are
listed there as well. If Tesseract is not installed or cannot process a page,
the PDF is still stored and that page reports an OCR failure for review.

### Frontend

In a second terminal:

```powershell
cd frontend
npm install
Copy-Item .env.example .env
npm run dev
```

Open the local URL printed by Vite. The frontend calls the backend health
and document endpoints through the Vite development proxy. Select a PDF and
choose **Upload and extract** to view its page-wise text.

## Run checks

```powershell
python -m pytest backend\tests
cd frontend
npm run build
```

## Accuracy and privacy principles

- Treat extracted PDF text as source content; do not silently rewrite it.
- Retain page references and PyMuPDF extraction order.
- Keep generated explanations and memory aids separate from source material.
- Make uncertain extraction visible for review.
- Do not commit uploaded course documents, local environment files, or API
  credentials.
- Any future AI output should be traceable to source passages and should not
  invent formulas or diagram labels.

See [docs/PROJECT_OVERVIEW.md](docs/PROJECT_OVERVIEW.md),
[docs/SYSTEM_ARCHITECTURE.md](docs/SYSTEM_ARCHITECTURE.md),
[docs/API_DESIGN.md](docs/API_DESIGN.md), and
[docs/DEVELOPMENT_ROADMAP.md](docs/DEVELOPMENT_ROADMAP.md).
