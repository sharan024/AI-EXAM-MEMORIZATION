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
- Document metadata, page, and outline endpoints.
- A React PDF upload and reader with document summary, page navigation,
  extraction warnings, and detected headings.
- Responsive dashboard, backend connection state, and Vite `/api` proxy.

### Verified

- Synthetic-PDF backend tests cover upload validation, text/page extraction,
  persistence, page and outline retrieval, OCR-required pages, and failure
  cases.
- Browser upload was verified end-to-end using a synthetic two-page PDF,
  including page navigation and the embedded outline.
- Backend tests and `npm run build` pass; `pip check` reports no broken
  requirements.

Backend tests emit a non-blocking Starlette deprecation warning about its
`TestClient` integration with `httpx`.

### Planned, not implemented

OCR processing, Gemini explanations, audio, memorization tools, and exam
practice remain future work. Scanned/blank pages are flagged, not OCR'd. See
the [development roadmap](docs/DEVELOPMENT_ROADMAP.md).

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

The UI uses a local Vite development server; no database, AI key, or GPU is
needed for PDF ingestion.

## PDF ingestion limits and storage

The defaults are **20 MB per upload** and **500 pages per PDF**. Configure
`MAX_UPLOAD_SIZE_MB` and `MAX_PDF_PAGES` in `backend\.env`. The upload endpoint
checks the extension, the PDF signature, the actual bytes read, and whether
PyMuPDF can open the file; it does not trust the browser's content-type header.
Password-protected and zero-page PDFs are rejected.

Uploaded originals and page-wise extraction JSON are stored under
`backend\data\documents` by default, using generated IDs rather than user
filenames. Override the location with `DOCUMENT_STORAGE_DIR`. The folder is
git-ignored. Storage is local and unencrypted for development; it has no
authentication, retention/deletion workflow, multi-instance sharing, or
automatic backup. Do not use it as a production document store.

Pages with no selectable text are marked as requiring OCR. No OCR engine is
installed or invoked, and empty pages cannot yet be distinguished reliably
from scanned pages.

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
listed there as well.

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
