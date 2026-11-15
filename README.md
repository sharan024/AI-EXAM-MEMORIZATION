# AI Exam Memorization Assistant

An academic study workspace for engineering students. The long-term goal is to
help students understand, listen to, memorize, revise, and reproduce material
from their own course PDFs while keeping the source material distinct from
AI-generated study aids.

## Project status

### Implemented

- FastAPI application configuration, local-development CORS, and
  `GET /api/health`.
- Responsive React/Vite dashboard with backend connection, loading, and
  unavailable states.
- Vite development proxy for `/api` requests.

### Verified

- Backend health endpoint and Vite-proxied health endpoint both return
  `{"status":"ok"}`.
- Backend `.env.example` loads through Uvicorn's `--env-file` option; the
  configured frontend origin passes a CORS preflight.
- Browser displays both connected and backend-unavailable states.
- Backend test suite passes (1 test); `npm run build` passes.
- `pip check` reports no broken requirements; production frontend dependency
  audit reports no vulnerabilities.

The test run emits a non-blocking Starlette deprecation warning about its
`TestClient` integration with `httpx`.

### Planned, not implemented

PDF upload and extraction, OCR, Gemini explanations, audio, memorization tools,
and exam practice are future work; the current dashboard does not claim to
provide them. See the [development roadmap](docs/DEVELOPMENT_ROADMAP.md).

### Outstanding

- The current foundation has no document-processing or study features.
- The test client emits the deprecation warning noted above.

## Requirements

- Python 3.13 or a compatible Python 3.11+ interpreter
- Node.js 20.19+ (or 22.12+) and npm
- Git

The UI uses a local Vite development server; no database, AI key, or GPU is
needed for the initial version.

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
`http://127.0.0.1:8000/docs`.

### Frontend

In a second terminal:

```powershell
cd frontend
npm install
Copy-Item .env.example .env
npm run dev
```

Open the local URL printed by Vite. The frontend calls the backend health
endpoint through the Vite development proxy.

## Run checks

```powershell
python -m pytest backend\tests
cd frontend
npm run build
```

## Accuracy and privacy principles

- Treat extracted PDF text as source content; do not silently rewrite it.
- Retain page references and source order in future processing features.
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
