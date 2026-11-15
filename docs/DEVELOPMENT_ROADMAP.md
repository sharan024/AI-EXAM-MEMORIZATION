# Development roadmap

## Foundation (current)

- Establish backend and frontend scaffolding.
- Provide a health endpoint and a clean, responsive dashboard shell.
- Add project documentation, environment templates, and tests.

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
