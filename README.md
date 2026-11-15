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
- PDF layout metadata for text blocks/spans, page coordinates, conservative
  reading order, embedded images, table candidates, and vector-graphic
  candidates. The original PyMuPDF `extracted_text` remains unchanged.
- A page preview with interactive, user-selected region OCR. Region results and
  confidence warnings are stored separately from source text and full-page OCR.
- Document metadata, page, and outline endpoints.
- Permanent document deletion with tombstone-based interruption handling.
- Configurable retention and storage diagnostics through an explicit,
  dry-run-by-default cleanup command.
- Private PostgreSQL `app.user_profiles` and `app.app_sessions` tables,
  created and versioned by Alembic. Supabase Auth remains responsible for
  identity and credentials; the session schema is designed for opaque browser
  sessions and encrypted refresh-token storage.
- A React PDF upload and reader with document summary, page navigation,
  OCR/extraction status, detected headings, layout details, region selection,
  and confirmed deletion of the active document.
- Responsive dashboard, backend connection state, and Vite `/api` proxy.

### Verified

- Synthetic-PDF backend tests cover upload validation, source-preserving
  extraction, single/two-column reading order, uncertain and overlapping
  layouts, image/table/diagram metadata, region preview/OCR, persistence, OCR
  status and failure paths, mixed documents, and page/outline retrieval.
  Tesseract integration tests use high- and low-resolution scans, a rotated
  page, selected regions, and technical text in a table.
- Browser upload was verified end-to-end using a synthetic two-page PDF,
  including page navigation and the embedded outline.
- Synthetic text-only uploads with 1, 25, and 100 pages matched expected page
  text and numbering. Two- and three-column fixtures produced the expected
  analyzed block order, separate from the original extraction.
- In a local Tesseract 5.5.3 audit, 300-DPI, 40-DPI, and rotated formula scans
  all required review and misread `V = I x R`. Even a non-low mean confidence
  score did not verify the formula.
- Text-only upload endpoint times were 0.044 s (1 page, 818 bytes), 0.069 s
  (25 pages, 9,368 bytes), and 0.217 s (100 pages, 36,557 bytes). A
  100-page processor-only `tracemalloc` sample peaked at 708,663
  Python-allocated bytes; this excludes native PyMuPDF allocations and child
  process memory. These small synthetic runs are not production performance
  guarantees.
- A text-only 500-page upload at the configured page limit succeeded in
  3.892 s (187,049-byte PDF); its Python `tracemalloc` peak was 4,938,119
  bytes. OCR was not needed for these selectable-text pages, and the memory
  figure excludes native allocations. This does not model a 500-page scanned
  document or concurrent uploads.
- Backend tests pass (**75 passed, 5 skipped** on Windows), `pip check` reports
  no broken requirements, and
  `npm run build` passes TypeScript and the production Vite build. The
  frontend has no configured test runner. Pylance reports no errors; remaining
  warnings are platform-specific branches and unused test parameters.

Backend tests emit a non-blocking Starlette deprecation warning about its
`TestClient` integration with `httpx`.

### Cryptographic foundation (Phase 1.6 Step C4)

The backend provides standalone AES-256-GCM encryption and HMAC-SHA-256
signing with versioned, purpose-separated keys. To explicitly provision local
keys, run from `backend\`:

```powershell
.\.venv\Scripts\python.exe -m app.core.key_setup
```

Windows DPAPI `CurrentUser` protects key files under
`%LOCALAPPDATA%\Studywell\keys` by default. The files contain protected key
material rather than plaintext keys and inherit the profile directory's ACLs;
review those ACLs on the development machine. AES-GCM payloads use
`SWAE1.<key-version>.<nonce-base64url>.<ciphertext-and-tag-base64url>`, a
fresh 12-byte nonce, and AAD binding format version, purpose, canonical
session UUID, user UUID, and key version. HMAC uses a separate key and
constant-time comparison.

Changing the active version affects new payloads; keep previous keys available
until all data and backups using them are retired. Loss of a DPAPI key makes
its payloads unrecoverable; copying protected key files to another Windows
user or machine is not a recovery strategy. Production refuses DPAPI; managed
KMS integration is not implemented.

The internal `app.services.session_refresh_tokens` service stores Supabase
refresh tokens only as AES-GCM ciphertext, nonce, and key version in the
existing `app.app_sessions` columns. AAD binds encrypted values to the
`supabase-refresh-token` purpose, session UUID, user UUID, and key version.
Reads require an active session and fail closed for missing fields, invalid
authentication tags, or unavailable key versions. The service encrypts before
opening write transactions and closes read sessions before key lookup and
decryption. It does not expose an API or implement authentication, token
rotation, cookies, or HTTP CSRF handling.

### Planned, not implemented

Authentication endpoints and actual session handling have not been
implemented; the profile and session tables are not exposed through the API.
The session resolver, Supabase Auth integration, refresh-token rotation,
document ownership enforcement, and RLS remain future work. Gemini
explanations, audio, memorization tools, and exam practice also remain future
work. Automatic full-page OCR is limited to pages with no selectable text;
selected-region OCR is available separately. Neither guarantees correct
recognition. See the [development roadmap](docs/DEVELOPMENT_ROADMAP.md).

### Outstanding

- Local document storage has no authentication or ownership enforcement. A
  document ID is not authorization: any client that can reach the API and
  obtain an ID can access that document.
- Layout, table, image, and diagram detection is heuristic. Complex columns,
  sidebars, overlapping content, formulas, and scan regions can still require
  manual review; no table reconstruction or diagram interpretation is claimed.
- Synthetic fixtures do not establish extraction accuracy for arbitrary
  academic PDFs. The formula errors above are a concrete OCR limitation.
- Processing remains synchronous from the upload client's perspective. Large
  PDFs can take time even though CPU-bound work runs outside the async event
  loop.
- The test client emits the deprecation warning noted above.

## Requirements

- Python 3.13 or a compatible Python 3.11+ interpreter
- Node.js 20.19+ (or 22.12+) and npm
- Git

The UI uses a local Vite development server. The health and PDF document
endpoints do not yet query the database; PostgreSQL and Alembic are required to
apply or inspect the profile-schema migration. No AI key or GPU is needed. OCR
requires the Tesseract 5 command-line engine and appropriate language data to
be installed separately.

The VS Code workspace defaults to
`backend\.venv\Scripts\python.exe` through `python.defaultInterpreterPath`.
If VS Code already saved a different interpreter for this workspace, run
**Python: Select Interpreter** and choose the existing backend environment.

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
`DOCUMENT_STORAGE_DIR`; the configured directory must be outside the frontend
tree and, if inside the repository, must be under the git-ignored
`backend\data` or `uploads` directory. The store resolves and checks each
ID-derived path, rejects symlinked document files, and checks stored document
IDs, page references, and source-file size before returning data. Writes use
temporary files and atomic replacement with cleanup on failure.

On POSIX systems the store restricts its directory to mode `0700` and files to
`0600`. On Windows, Python's standard-library permission bits do not establish
private NTFS ACLs; files inherit ACLs from the storage directory. Keep the
directory under a private user profile and verify its Windows ACLs. Temporary
PDF/JSON write files are cleaned up after success and failure. Page previews
and OCR crops are rendered in memory and passed to Tesseract over stdin; they
are not retained as image files. The upload is explicitly closed after
processing.

Storage remains local and unencrypted at the application layer, with no
authentication, ownership enforcement, multi-instance coordination, or
automatic backup. Deletion is a logical filesystem unlink, not guaranteed
secure media erasure; snapshots and backups may retain copies. Document IDs
are locators, not access controls. This API is suitable only for controlled
local development until authentication and ownership checks are implemented.
Use BitLocker for a Windows development device and encrypted storage with
managed key management in deployment; do not put encryption keys in Git or
ordinary `.env` files. Do not use this local store as a production document
store.

### Document deletion and retention

The document reader's **Delete document** action requires confirmation and
removes the original PDF, extraction/OCR JSON, and ID-scoped associated files.
The API uses a deletion marker so retrieval stops immediately if a deletion is
interrupted; a later delete or explicit cleanup run can resume it. Deletion
cannot be restored from the application.

`DOCUMENT_RETENTION_DAYS` defaults to **90**; `0` disables expiration cleanup.
Retention uses the document's upload timestamp and only deletes records with
valid metadata and a matching original PDF. No cleanup runs at application
startup. The explicit command is dry-run by default:

```powershell
cd backend
.\.venv\Scripts\python.exe -m app.services.pdf_processing.lifecycle
.\.venv\Scripts\python.exe -m app.services.pdf_processing.lifecycle --execute
```

`--execute` deletes expired documents, resumes tombstoned deletions, and
removes only generated regular temporary files older than 24 hours. Adjust the
temporary-file threshold with `--orphan-grace-hours`; use
`--retention-days 0` to disable expiration for a run. The command reports
missing PDFs/metadata, corrupt records, symlinks, pending deletions, and
unrecognized entries. Uncertain orphans are report-only and must be reviewed
manually. CLI configuration comes from the process environment; set
`DOCUMENT_STORAGE_DIR` there if it differs from the default or the API's
environment.

For deployment, schedule this command under a dedicated service account and
review dry-run output before enabling `--execute`. Configure the retention
period explicitly and use a private storage directory with appropriate ACLs.
Authentication and ownership checks remain prerequisites before serving
multiple users.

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
not automatically OCR'd. Embedded image regions are measured and flagged for
review, but diagrams, charts, and photographs are not sent to OCR automatically.
Use the page preview to select a region explicitly; its OCR output, provider,
confidence, and review status are stored separately. Compare the result with
the source image: formula, superscript, table, and diagram-label recognition is
not guaranteed.

The page preview defaults to **120 DPI** and **8,000,000 pixels maximum**.
Configure `PAGE_PREVIEW_DPI` and `MAX_PAGE_PREVIEW_PIXELS` in `backend\.env`.
Region OCR uses `OCR_RENDER_DPI` and `OCR_MAX_PAGE_PIXELS`; its selection is
specified relative to the displayed page and mapped through page rotation
before rendering.

Layout analysis records text blocks and spans with coordinates and available
font metadata. A conservative geometric heuristic can order straightforward
one-, two-, and three-column pages; when overlap or an ambiguous layout is
detected, it preserves PyMuPDF content order and marks the result for review.
`extracted_text` is never replaced by this analysis. Table and vector regions
are candidates only; table cells are not reconstructed and vector drawings
are not interpreted.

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
