# Project overview

## Purpose

AI Exam Memorization Assistant is intended to help engineering and university
students study from their own academic PDFs. It should support understanding,
listening, memorization, revision, and answer practice without silently
changing the source.

## Intended users

Engineering students and university examination candidates, with VTU students
as an initial audience.

## Product principles

1. **Source fidelity:** preserve original wording, order, technical terms,
   formulas, labels, and page references.
2. **Clear provenance:** show whether content came from the PDF or was generated
   as a study aid; link generated explanations to source pages/passages.
3. **Visible uncertainty:** flag OCR and extraction uncertainty instead of
   presenting guesses as facts.
4. **Incremental assistance:** use cloud AI services for generative features;
   do not require local large-model hardware.
5. **Privacy by default:** never commit documents, credentials, or local data.

## Implemented in the current phase

- Upload a PDF with file-size, page-count, extension, signature, encryption,
  and readability validation.
- Extract selectable text page by page with PyMuPDF and retain page numbers,
  page status, warnings, and PDF metadata.
- Store the original PDF and extraction record locally; document records are
  not yet database-backed.
- OCR pages without selectable text using Tesseract, while keeping OCR output
  and confidence warnings separate from source extraction.
- Capture page dimensions, text block/span geometry and font metadata, and
  heuristic image, table, and vector-graphic regions.
- Provide a separate heuristic reading order for straightforward columns;
  preserve original extracted text and warn when ordering is uncertain.
- Let students inspect a bounded page preview and request OCR for a selected
  region, with the result persisted separately from source text.
- Read document metadata, individual extracted pages, and a detected outline
  through the API and frontend.
- Display source text, full-page OCR, and selected-region OCR distinctly; mark
  uncertain extraction and OCR for review.
- Delete the active document with confirmation; remove source, extraction/OCR
  data, and ID-scoped files using a recoverable-in-progress tombstone.
- Configure a 90-day local retention period and inspect/clean storage with an
  explicit dry-run-by-default command. Expired complete records and old
  generated temporary files are eligible; uncertain orphans are report-only.

The implementation and current limits are documented in the
[API design](API_DESIGN.md) and [system architecture](SYSTEM_ARCHITECTURE.md).

## Identity and session schema foundation

Supabase Auth manages user identity and credentials. Alembic manages
application-schema migrations. The private `app.user_profiles` table stores
application-specific profile data linked to `auth.users(id)`;
`app.app_sessions` defines fields for opaque sessions and encrypted
refresh-token storage. Neither table is exposed through API routes. The C4
cryptographic foundation provides AES-256-GCM and HMAC-SHA-256 services with
versioned keys protected locally using Windows DPAPI CurrentUser. The C5
internal session refresh-token service uses AES-GCM to store ciphertext,
nonce, and key version in the existing session fields, with AAD binding to
session and user identifiers. Authentication endpoints/session handling, the
session resolver, document ownership, and RLS are not implemented.

## Final ingestion audit

**Tested:** Backend regression tests exercise synthetic text PDFs, one-based
page references, two- and three-column ordering, page coordinates, headings,
tables, image/vector regions, OCR confidence and failure paths, mixed pages,
selected-region OCR, and document lifecycle safety. Synthetic text-only
uploads with 1, 25, and 100 pages matched their expected page text exactly.
Tesseract 5.5.3 processed high-resolution, low-resolution, and rotated scans,
but misread `V = I x R` in all three and marked them for review.

**Partially supported:** Geometric reading order, heading detection, image
candidate flags, caption association, table detection, and vector-graphic
regions are heuristics. Full-page OCR applies only where no selectable text is
found; embedded images on text-bearing pages require explicit region
selection.

**Known limitations:** Synthetic tests do not establish accuracy for
arbitrary PDFs. OCR confidence is a review signal, not correctness. Upload and
OCR remain synchronous from the client's perspective. The frontend has a
production build/type check but no configured test runner. Private profile and
session schemas exist, but the frontend has no authentication and documents
have no database records or ownership enforcement.

The local API has no authentication or ownership checks. Document IDs do not
authorize access, so the application is suitable only for controlled local
development until those controls are implemented. Deletion is a logical
filesystem unlink, not guaranteed physical erasure or backup removal.

## Planned capabilities

- Expanded original-content reader with section navigation and text-to-speech.
- Source-grounded teacher explanations, kept separate from extracted content.
- Ordered heading extraction, mnemonics, memory maps, and recall practice.
- Diagram and formula study tools that retain source labels and references.
- Exam questions and answer feedback with citations to the source.

Speech, Gemini explanations, mnemonics, memory maps, formula and diagram
practice, and exam answer evaluation are not implemented yet. Layout, table,
and diagram-region analysis is heuristic and does not reconstruct or interpret
the document's visual content.
