# Development roadmap

## Foundation (implemented and verified)

- Backend and frontend scaffolding, environment templates, and project
  documentation are in place.
- The API health endpoint, local CORS configuration, frontend development
  proxy, and responsive dashboard are implemented.
- Verified on Python 3.13.11 and Node.js 26.13.1: backend tests pass, the
  frontend production build passes, the direct and proxied health checks
  succeed, and the browser shows both connected and unavailable states.
- `pip check` reports no broken requirements; the production frontend
  dependency audit reports no vulnerabilities.
- Outstanding: the test run emits a non-blocking Starlette deprecation warning
  for its `TestClient` integration with `httpx`. No PDF or AI study features
  are implemented yet.

## 1. Source-faithful PDF ingestion

- Validate PDF uploads and impose size/page limits.
- Extract text by page with PyMuPDF while retaining source order and metadata.
- Identify headings conservatively; keep the raw extracted text available.
- Define an OCR provider interface and surface confidence/uncertainty.
- Add tests with synthetic, non-copyrighted sample documents.

## 2. Reader and speech

- Build page/section navigation and original-content reader.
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
