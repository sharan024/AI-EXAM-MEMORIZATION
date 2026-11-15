# Development roadmap

## Foundation (implemented and verified)

- Backend and frontend scaffolding, environment templates, and project
  documentation are in place.
- The API health endpoint, local CORS configuration, frontend development
  proxy, PDF ingestion API, document text reader, and responsive dashboard are
  implemented.
- Verified on Python 3.13.11 and Node.js 26.13.1: backend tests pass, the
  frontend production build passes, synthetic PDF uploads work through the
  browser, and page navigation displays extracted source and OCR text.
- Workspace VS Code settings select the existing `backend/.venv` interpreter;
  Pylance resolves the backend test dependencies.
- `pip check` reports no broken requirements.
- Outstanding: the test run emits a non-blocking Starlette deprecation warning
  for its `TestClient` integration with `httpx`. AI study features are not
  implemented.

## 1. Source-faithful PDF ingestion (implemented)

- Upload and validate PDFs using extension, signature, actual byte count,
  readability, password, and page-count checks; limits are configurable.
- Extract page-wise text with PyMuPDF, retaining page numbers, extraction
  statuses, warnings, PDF metadata, and the original uploaded PDF.
- Store originals and extraction records in git-ignored local storage.
- Return embedded PDF outlines or clearly labeled, unconfirmed typographic
  heading heuristics.
- Flag pages without selectable text and define an OCR provider protocol.
- Synthetic-PDF tests cover validation, extraction, persistence, metadata,
  page/outline APIs, and OCR-required pages.

### Remaining limitations

- OCR is covered in Phase 1.1 below.
- PyMuPDF content order may differ from visual reading order for complex
  layouts.
- Local storage has no authentication, ownership enforcement,
  application-layer encryption, backup, or multi-instance coordination.

## 1.1 OCR for scanned pages (implemented)

- Added a Tesseract provider using the existing OCR seam; PyMuPDF renders only
  pages with no selectable text, and OCR text remains separate from original
  extracted text.
- Persist OCR status, provider, mean word confidence, word counts, and review
  warnings. OCR failures do not discard the uploaded PDF.
- Added configurable enablement, language, render DPI, page-pixel limit,
  per-page timeout, and confidence threshold. Tesseract is a system executable;
  no Python OCR package, model, or GPU dependency was added.
- Synthetic tests cover scanned and mixed PDFs, one-based page references,
  confidence review, empty output, disabled OCR, failure handling, rotated
  pages, and technical text in a table.

### Remaining limitations

- Full-page OCR is automatic only for pages without selectable text. Explicit
  selected-region OCR for text-bearing pages is implemented in Phase 1.2.
- Confidence is not an accuracy guarantee. Formulas, tables, multi-column
  layouts, superscripts, and diagram labels require manual comparison.
- Blank pages and scans that produce no recognized text both require review.
- OCR is synchronous during upload and can be slow for large scanned
  documents.

## 1.2 Layout analysis and selected-region OCR (implemented)

- Added page dimensions, text block/span geometry, available font metadata,
  and a separate heuristic reading order for straightforward single-, two-,
  and three-column layouts. Original `extracted_text` remains unchanged;
  uncertain order and overlapping text are flagged.
- Added embedded image metadata, effective-resolution checks, table-region
  heuristics, figure/table caption association, and vector-graphic candidates.
  Candidate regions are not automatically OCR'd, reconstructed, or interpreted.
- Added a bounded page PNG preview and an interactive frontend selection flow.
  OCR applies only to the selected crop, maps through page rotation, persists
  provider/confidence/warnings, and remains separate from original and
  full-page OCR text.
- Added preview and selected-region pixel limits, synthetic single-, two-, and
  three-column layouts, table/figure/overlap fixtures, rotated crop tests,
  API coverage, and a frontend build check.

### Remaining limitations

- Reading-order, table, caption, image-candidate, and vector-region detection
  are heuristics. Complex sidebars, floating content, and overlapping blocks
  can still require manual review; no table reconstruction or diagram
  interpretation is provided.
- OCR confidence is not an accuracy guarantee, especially for formulas,
  superscripts, labels, and low-resolution images.
- Upload and region processing remain synchronous from the client perspective;
  the application has no background job system.

## 1.3 Secure local document storage (implemented)

- Restricted configured storage roots to paths outside the frontend tree and,
  when inside the repository, to git-ignored data directories.
- Validated generated document paths, rejected symlinked document files, and
  checked stored IDs, page numbering/count, and source-PDF size before access.
- Applied POSIX `0700` directory and `0600` file permissions, retained
  temporary-file atomic writes with cleanup on failure, and explicitly closed
  upload files after processing.
- Added synthetic storage tests for traversal, root restrictions, metadata
  corruption/mismatch, missing and altered source files, symlinks where
  supported, permissions, failed-write cleanup, and non-leaking API errors.
- Documented that IDs do not authorize access, Windows ACLs are inherited,
  storage is unencrypted at the application layer, and authentication,
  ownership, backup, and multi-instance support are not implemented.

### Remaining limitations

- The API has no authentication or ownership enforcement; a client that can
  reach it and obtain a document ID can access that document.
- Application-layer encryption is deferred until key management, rotation,
  and recovery are defined. Use BitLocker locally and managed encrypted
  storage/KMS-based encryption in deployment.
- Windows permission bits do not configure private NTFS ACLs. Files inherit
  the configured storage directory's ACL, which must be reviewed.
- The store's update lock is process-local; concurrent multi-instance storage
  and distributed locking are not supported.

## 1.4 Document deletion, retention, and lifecycle (implemented)

- Added `DELETE /api/documents/{document_id}` with a tombstone written before
  removal. Tombstoned documents are immediately unavailable; interrupted
  deletion can be resumed by repeating the request or running lifecycle
  cleanup.
- Deletion removes the original PDF, extraction/OCR metadata, and all
  ID-namespaced files/directories after validating paths and rejecting
  symlinks. Partial failures preserve the tombstone.
- Added `DOCUMENT_RETENTION_DAYS` (90-day default; `0` disables expiration),
  based on upload timestamps and restricted to valid metadata/source pairs.
  Cleanup is explicit and dry-run by default; there is no startup cleanup.
- Added orphan diagnostics for missing PDFs/metadata, invalid records,
  pending deletions, symlinks, stale temporary files, and unrecognized entries.
  Only expired valid documents, prior tombstones, and generated regular
  temporary files older than the grace period are cleanup candidates;
  uncertain orphans remain report-only.
- Added confirmed deletion in the reader, deletion loading/error/success states,
  duplicate-request protection, and clearing the active reader after success.

### Remaining limitations

- The API still has no authentication or ownership enforcement and is suitable
  only for controlled local development.
- Deletion is a logical unlink, not guaranteed secure media erasure; snapshots
  and backups may retain data, and there is no application recovery workflow.
- Windows ACLs are inherited and must be reviewed by the operator. Cleanup is
  local and process-based, without distributed coordination or backup.

## 1.5 Final PDF ingestion audit (implemented and verified)

- Inspected the extraction, OCR, layout, region, storage, lifecycle, API,
  schema, frontend, configuration, and documentation paths.
- Added synthetic regression cases for empty uploads, embedded scanned regions
  on pages with selectable text, and 300-DPI full-page scans.
- The final local backend suite passes (75 passed, 5 Windows-specific tests
  skipped); `pip check` is clean and the frontend
  TypeScript/production build passes. No frontend test runner is configured.
- Synthetic 1-, 25-, and 100-page text extraction and upload checks preserved
  page text and numbering; two- and three-column fixtures matched expected
  analyzed order.
- Tesseract 5.5.3 processed high-resolution, low-resolution, and rotated
  synthetic scans, but misread `V = I x R` in all three and emitted review
  warnings. OCR output must not be presented as verified technical content.
- Synthetic text-only upload timings were 0.044 s (1 page), 0.069 s (25
  pages), and 0.217 s (100 pages). These small fixtures are not a production
  performance guarantee; traced Python allocations also exclude native
  library and OCR subprocess memory.

### Audit conclusions and remaining work

- Source text, OCR output, page references, layout metadata, warnings, and
  lifecycle behavior are separately represented and covered by tests. Layout
  and heading analysis remain heuristics; table and diagram regions are not
  reconstructed or interpreted.
- OCR confidence is not a correctness score. Formula, terminology, diagram
  label, and table recognition need source comparison.
- Synchronous upload is acceptable only for the current bounded local
  development use. Measure representative deployment workloads and introduce
  background jobs before serving large or concurrent documents.
- Authentication and ownership checks, a production storage design, backup
  and recovery, and deployment-level resource controls remain prerequisites
  for multi-user or production use.

## 1.6 Database foundation (Steps C1-C2 implemented)

- Added the private `app` schema and `app.user_profiles`, linked to
  `auth.users(id)`, through Alembic. Supabase Auth owns identity and
  credentials; the profile table contains application-specific data only.
- Added `app.app_sessions` for opaque-session metadata and fields intended for
  encrypted refresh-token storage. The table is not exposed through API routes;
  the C5 internal service now stores and retrieves encrypted refresh tokens.
- Alembic is the sole application-schema migration authority.
- Not implemented: authentication endpoints/session handling, the session
  resolver, document ownership, RLS, or production runtime/migration role
  separation.

### Step C4 cryptographic foundation (implemented)

- Added a Windows DPAPI `CurrentUser` key provider with explicit key
  provisioning, purpose separation, protected files outside the repository,
  create-only atomic writes, and no replacement of missing/corrupt keys.
- Added versioned AES-256-GCM payload encryption with fresh 12-byte nonces,
  authentication tags, and canonical context-bound AAD.
- Added separate versioned HMAC-SHA-256 signing and constant-time verification
  for future CSRF use.
- Local keys are provisioned explicitly with
  `python -m app.core.key_setup` from `backend\`; the default protected-key
  path is `%LOCALAPPDATA%\Studywell\keys`.
- Production rejects the local provider. Managed KMS integration, use of these
  primitives in authentication workflows, authentication endpoints, HTTP
  CSRF, automatic re-encryption, document ownership, and RLS remain
  unimplemented.

### Step C5 session refresh-token storage (implemented)

- Added an internal service that stores refresh-token ciphertext, nonce, and
  key version in the existing `app.app_sessions` columns.
- AES-GCM associated data binds ciphertext to its purpose, session UUID, and
  user UUID. Writes encrypt before database transactions; reads close the
  database session before key lookup and decryption.
- Retrieval is limited to active sessions. Clear operations null all encrypted
  fields, and malformed, unauthenticated, or unavailable-key data fails
  closed.
- Authentication endpoints, Supabase Auth integration, session resolution,
  refresh-token rotation, cookie handling, and revocation workflows remain
  future work.

## 2. Reader and speech

- Extend the implemented page-wise text reader with section navigation.
- Add a replaceable speech service, beginning with an evaluated provider.
- Track the currently spoken text segment for highlighting and navigation.

## 3. Grounded AI assistance

- Add Gemini through an isolated AI service and dedicated prompt modules.
- Require page/passage citations in outputs and separate generated content.
- Explain terminology and concepts without rewriting source text.
- Handle missing citations, provider errors, and rate limits explicitly.

## 4. Recall tools

- Ordered heading extraction, mnemonics, and heading-recall practice.
- Formula detection, variable explanations, worked examples, and recall.
- Diagram extraction, preserved labels, drawing instructions, and blank recall.
- Exam questions and answer evaluation against cited source passages.

## 5. Persistence and deployment

- Extend the initial profile schema only after the session, ownership, and
  authorization stages are approved.
- Provision separate production migration and runtime database roles before
  application requests use PostgreSQL.
- Add authentication/ownership, RLS, backup, observability, scheduled
  lifecycle execution, and production storage hardening before handling real
  student documents at scale.

## Quality gates

- Preserve original source text and references through every processing stage.
- Test extraction against measurable page/content fixtures.
- Treat AI output as generated and fallible; never merge it into source text.
- Review security, privacy, accessibility, and failure handling per capability.
