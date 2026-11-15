# System architecture

## Current architecture

```text
React + TypeScript + Vite
        │  /api (Vite development proxy)
        ▼
FastAPI ── health and documents routes
        │
        ├── PDF processing ── PyMuPDF text, layout, image, and table analysis
        ├── OCR provider ── Tesseract for eligible pages or selected regions
        └── local document store ── original PDF + extraction JSON

Supabase Auth ── identity and credentials
        │
        └── local Supabase PostgreSQL
              └── Alembic-managed private app schema
                    ├── user_profiles
                    └── app_sessions

FastAPI cryptographic primitives
        ├── AES-256-GCM ── purpose/session/user-bound payloads
        ├── HMAC-SHA-256 ── separate CSRF signing keys
        └── local versioned keys ── Windows DPAPI CurrentUser
```

The browser UI is a single-page application. FastAPI owns server-side
processing and exposes a configurable API prefix (`/api` by default). The Vite
development proxy forwards `/api` requests to the local backend. The reader
requests a bounded PNG preview only for the currently displayed page.

### Database profile and session schema (Phase 1.6 Steps C1-C2)

Supabase Auth owns user identity and credentials. Alembic manages the private
application schema; `app.user_profiles` stores application profile data and
references `auth.users(id)`. `app.app_sessions` defines storage for opaque
browser-session metadata and encrypted refresh-token fields. The schema is not
exposed through the Supabase Data API. An internal service uses the session
table for encrypted refresh-token storage; authentication endpoints and
session resolution are not implemented. Document ownership and RLS remain
future work.

### Cryptographic foundation (Phase 1.6 Step C4)

`app.core.key_provider` defines the key-provider contract and a Windows
DPAPI `CurrentUser` implementation. It stores only DPAPI-protected key blobs
outside the project directory, under `%LOCALAPPDATA%\Studywell\keys` by
default. Keys are not automatically regenerated: explicit provisioning is
available through `python -m app.core.key_setup`. The provider uses
create-only atomic file moves; existing key files are never overwritten.
Directory and file ACLs inherit from the current user's local application-data
directory and should be reviewed on the development machine.

`app.core.crypto` provides versioned AES-256-GCM and HMAC-SHA-256 services.
The encrypted format is
`SWAE1.<key-version>.<nonce-base64url>.<ciphertext-and-tag-base64url>`.
AAD is canonical compact JSON containing `[1, purpose, session_uuid,
user_uuid, key_version]`. HMAC tokens use a separate key purpose, the
`SWCS1` format, a domain-separated input, and constant-time comparison.
Changing the active key version affects new payloads; older versions remain
available to decrypt or verify until safely retired.

The managed KMS provider is intentionally not implemented. Production
configuration rejects DPAPI and the crypto provider factory fails closed
until an approved managed provider is available. No authentication workflow,
HTTP CSRF mechanism, automatic re-encryption, or key rotation workflow is
implemented.

### Session refresh-token storage (Phase 1.6 Step C5)

`app.services.session_refresh_tokens.SessionRefreshTokenService` stores
refresh tokens only for active sessions. It uses the existing AES-256-GCM
service and maps the resulting encrypted bytes, 12-byte nonce, and key-version
identifier to `refresh_token_ciphertext`, `refresh_token_nonce`, and
`encryption_key_version`. It does not add schema or expose an API.

Encryption AAD binds each token to the fixed
`supabase-refresh-token` purpose, application session UUID, user UUID, and
encryption key version. Reads copy encrypted fields in a short database read,
close that session, and then perform key lookup and decryption. Writes encrypt
before opening a short transaction, and database updates replace all three
fields atomically. Clear operations set all three fields to `NULL`. Missing or
inconsistent fields, inactive sessions, authentication failures, and missing
key versions fail closed; plaintext refresh tokens are not logged or persisted.

This service does not implement login, cookies, session resolution, Supabase
Auth calls, refresh rotation, revocation workflows, or API endpoints.

## PDF ingestion flow

1. The upload route reads at most the configured byte limit plus one byte,
   validates the `.pdf` extension, PDF signature, file readability, password
   state, page count, and configured size/page limits.
2. The PDF-processing service stores `page.get_text("text", sort=False)`
   unchanged as the original extracted text. A separate layout pass captures
   page dimensions, text blocks/spans, bounding boxes, font metadata, embedded
   images, table candidates, and vector-graphic candidates.
3. A conservative geometry heuristic assigns a separate block reading order
   for straightforward single-, two-, or three-column layouts. Overlap or
   ambiguous layouts keep source block order and add a review warning; this
   analysis never rewrites `extracted_text`.
4. Each page is assigned a one-based page number and status. Pages without
   non-whitespace selectable text are rendered at the configured OCR DPI and
   passed to the page OCR provider. Embedded image regions on text-bearing
   pages are described for review, not automatically OCR'd. OCR failures and
   uncertain results are warnings.
5. A generated UUID identifies the document. The original PDF and a JSON record
   containing metadata, original extracted text, separate page and selected
   region OCR results, layout metadata, warnings, and outline are stored under
   that ID in the configured local directory. Temporary files are written
   before being moved into place.
6. The frontend requests metadata, pages, and outline separately. It renders
   original extracted text and OCR output in separate panels, with page
   references and uncertainty states.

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
raster images embedded alongside selectable text may be missed by automatic
OCR. Image-region metadata includes coordinates, effective resolution,
candidate-for-review indication, and a nearby figure/table caption when
detected. Candidate status is a size heuristic, not evidence that an image
contains text.

### Layout and selected-region processing

`services/pdf_processing/layout.py` reads PyMuPDF text blocks and spans with
their coordinates and available font properties. It also uses
`Page.get_image_info()` for embedded images and `Page.find_tables()` for
heuristic table regions. Large vector drawing groups are reported as possible
diagram/callout regions. Nearby captions are associated heuristically. The
system does not reconstruct table cells or interpret diagrams.

Reading order is exposed as block metadata, separate from the source string.
The geometric heuristic supports straightforward one-, two-, and three-column
cases with heading blocks, but it does not model arbitrary sidebars, floating
figures, or complex text flow. Overlapping spans/blocks and uncertain grouping
produce warnings and preserve source block order. The confidence field is a
qualitative heuristic state, not an accuracy score.

`GET /api/documents/{id}/pages/{page}/preview` renders a PNG at
`PAGE_PREVIEW_DPI` (default 120) after checking `MAX_PAGE_PREVIEW_PIXELS`
(default 8,000,000). The reader lets the student select a normalized rectangle
on this rendered page. `POST /api/documents/{id}/pages/{page}/ocr-regions`
maps that displayed rectangle through the page rotation, renders only the
selected crop at the OCR DPI, and stores the result, provider, confidence, and
review warnings separately in the page record. It does not merge selected
OCR text into `extracted_text`.

All document processing remains synchronous from the client perspective.
Uploads run in a worker thread, use configured file/page limits, and Tesseract
has a per-page timeout and render-pixel cap. Preview and selected-region
rendering have their own pixel limits. There is no queue or database; long
uploads still occupy a request until processing completes. Text ordering and
recognition can be imperfect, particularly for formulas, tables, columns,
superscripts, and diagram labels.

### Final synthetic audit observations

The regression suite verifies exact text/page association for generated text
fixtures and expected left-to-right block ordering for simple two- and
three-column pages. These are fixture results, not a general extraction
accuracy claim. A local Tesseract 5.5.3 run on 300-DPI, 40-DPI, and rotated
synthetic scans misread `V = I x R` in all three cases; all results required
review. Mean word-confidence values were 70.93, 67.03, and 79.51,
respectively, illustrating that such values do not verify technical content.
The OCR strings were `Engineering formulas: V=!1xR` (300 DPI),
`Engineering formulas: V=|x RFR` (40 DPI), and
`Engineering formulas: V =| xR` (rotated).

In one text-only local upload run, synthetic 1-, 25-, and 100-page files
(818 B, 9,368 B, and 36,557 B) completed in 0.044 s, 0.069 s, and 0.217 s.
A 100-page processor-only Python `tracemalloc` sample peaked at 708,663
Python-allocated bytes; this does not measure native PyMuPDF allocations or
Tesseract child-process memory. These small tests are not production
benchmarks. They support synchronous processing only for the current
local-development scope; large or OCR-heavy uploads may occupy a request for
longer and should eventually use a job mechanism.
A text-only 500-page upload at the configured limit completed in 3.892 s for
a 187,049-byte PDF, with a 4,938,119-byte Python `tracemalloc` peak. OCR was
not needed; this does not model 500 scanned pages, native memory, or
concurrent requests.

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

The local JSON record stores page-indexed extracted source text, block/span
metadata, and full-page/selected-region OCR independently from generated study
aids. No generated study content is produced by this phase. The original
PyMuPDF string is retained exactly as returned. Layout order is an additional
heuristic block view; it is not a guarantee of exact visual fidelity or intended
reading order for every PDF.

## Storage and external services

Original PDFs and extracted JSON records are stored under
`backend/data/documents` by default (`DOCUMENT_STORAGE_DIR` can override this);
generated UUIDs, not filenames, determine storage paths. The private `app`
schema currently holds the profile and session tables plus the profile
timestamp trigger; document records remain filesystem-based.
The configured root must not be within the frontend tree. A path inside the
repository is allowed only beneath the git-ignored `backend/data` or `uploads`
directories; external paths are also supported. Each document path is
canonicalized and checked against the root, symlinked document files are
rejected, and a stored record's IDs, page numbering, and page count are checked
before use. The original PDF is read only after its companion JSON validates,
and its byte count must match the stored metadata.

Writes use generated temporary names in the storage root and atomic
replacement. Failed writes clean up temporary and partially committed files.
The root and retained files are restricted to `0700` and `0600` on POSIX.
Windows standard-library permission bits do not set private NTFS ACLs, so
storage inherits the parent directory's ACL; a private user-profile directory
and verified ACLs are required for local privacy. PDF page previews and OCR
crops are in-memory; Tesseract receives image bytes over stdin. Upload files
are explicitly closed after processing.

This local development store is unencrypted at the application layer and has
no session authentication, document ownership enforcement, backup, or
multi-instance coordination. Document IDs are locators, not authorization: any
client able to reach the API and obtain an ID can retrieve the document. The
API is suitable only for controlled local development until authentication and
ownership checks are added. The storage service remains separate from PDF
processing, so ownership checks can be added without changing extraction.

`DELETE /api/documents/{id}` creates a tombstone before removing the source
PDF, extraction/OCR JSON, and other entries in the document ID namespace. The
store rejects symlinks, validates every associated path beneath the storage
root, and recursively checks document-scoped asset directories without
following links. Retrieval treats a tombstoned document as unavailable.
Interrupted deletions leave a tombstone; another delete request or the
explicit lifecycle command can resume removal. Logical unlink does not
guarantee physical erasure or removal from snapshots/backups, and there is no
application recovery workflow.

`DOCUMENT_RETENTION_DAYS` defaults to 90; `0` disables expiration. Retention
is based on upload timestamps and only removes complete documents whose
metadata and source-PDF size validate. Cleanup does not run at startup.
`python -m app.services.pdf_processing.lifecycle` is a dry-run by default;
`--execute` applies retention, resumes pending deletions, and removes only
generated regular temporary files older than the configured grace period.
Missing or corrupt pairs and unrecognized files are diagnostics only and
require manual review. Deployment should schedule cleanup explicitly under a
dedicated service account.

Application-layer encryption is deferred until key storage, rotation, and
recovery are defined; use BitLocker locally and managed encrypted
storage/KMS-based envelope encryption for deployment. Supabase/PostgreSQL can
be evaluated when ownership, persistence, or multi-device sync is required.

Gemini and text-to-speech remain planned provider integrations. Tesseract is
the current OCR provider; the protocol allows a different engine to be added
without changing the original-text field or API provenance model.
