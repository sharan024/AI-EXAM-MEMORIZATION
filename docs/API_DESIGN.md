# API design

## Conventions

- Base path: `/api` (configurable via `API_PREFIX`).
- JSON responses use explicit Pydantic schemas.
- Errors should be meaningful and must not silently return success-shaped data.
- Future document endpoints must retain page references and expose uncertain
  extraction separately from source text.

## Implemented

### `GET /api/health`

Returns `200 OK` when the API process is responsive:

```json
{
  "status": "ok"
}
```

This is a process health check, not a readiness check for future external
services.

## Planned endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/documents` | Validate and ingest a PDF; return a document ID and processing status. |
| `GET` | `/api/documents/{document_id}` | Retrieve document metadata and processing state. |
| `GET` | `/api/documents/{document_id}/pages/{page_number}` | Retrieve original extracted text and page metadata. |
| `GET` | `/api/documents/{document_id}/outline` | Retrieve ordered headings with page references. |
| `POST` | `/api/study/explanations` | Request source-grounded explanation with cited passages. |

These are design targets, not implemented endpoints. Upload limits, authentication,
retention, and error response details must be settled before exposing document
processing beyond local development.
