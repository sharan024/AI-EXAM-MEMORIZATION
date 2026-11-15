# System architecture

## Initial architecture

```text
React + TypeScript + Vite
        │  /api (Vite development proxy)
        ▼
FastAPI ── health route
```

The browser UI is a single-page application. FastAPI owns server-side
processing and exposes a versioned API prefix (`/api` by default). The initial
frontend proxy forwards `/api` requests to the local backend.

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

Future extraction results should store page-indexed source text and structural
elements independently from generated study aids. Generated items should carry
references to the source page(s) and passage(s) used. OCR confidence and
uncertain formula/label recognition should remain reviewable metadata; an
uncertain value must not be silently normalized into authoritative source
content.

## Storage and external services

The initial version has no database. Supabase/PostgreSQL can be evaluated when
document ownership, persistence, or multi-device sync is required. Gemini is
an external AI provider behind a service boundary. Edge TTS is an option for an
initial speech provider, subject to testing and privacy/availability review.
OCR should be selected per deployment needs rather than installing a large
local OCR stack by default.
