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
- Local storage has no authentication, deletion/retention policy, encryption,
  backup, or multi-instance coordination.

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

- OCR is page-granular and does not run on pages that contain any selectable
  text, so raster regions within those pages can be missed.
- Confidence is not an accuracy guarantee. Formulas, tables, multi-column
  layouts, superscripts, and diagram labels require manual comparison.
- Blank pages and scans that produce no recognized text both require review.
- OCR is synchronous during upload and can be slow for large scanned
  documents.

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

- Evaluate Supabase/PostgreSQL only when persistence requirements are defined.
- Add authentication, retention/deletion policies, observability, and deployment
  hardening before handling real student documents at scale.

## Quality gates

- Preserve original source text and references through every processing stage.
- Test extraction against measurable page/content fixtures.
- Treat AI output as generated and fallible; never merge it into source text.
- Review security, privacy, accessibility, and failure handling per capability.
