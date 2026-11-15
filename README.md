# AI Exam Memorization Assistant

An academic study workspace for engineering students. The long-term goal is to
help students understand, listen to, memorize, revise, and reproduce material
from their own course PDFs while keeping the source material distinct from
AI-generated study aids.

## Project status

The initial version is a foundation and dashboard shell. It includes a FastAPI
health endpoint and a React/Vite interface that checks the backend connection.
PDF extraction, OCR, Gemini explanations, audio, and practice workflows are
planned modules; they are not represented as working features yet.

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

## Checks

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
