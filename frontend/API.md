<<<<<<< HEAD
# API contract (frontend ↔ backend)
Base path `/api/v1`. JSON uses snake_case. Errors: `{ "code", "message", "details" }` (same as `AppError.to_dict`).
CORS: allow `http://localhost:5173`. Statuses: `pending | processing | completed | failed`.

| Method and path | Request | Response |
|---|---|---|
| GET /templates | | Template[] |
| POST /templates | multipart `file` | Template |
| GET /templates/{id} | | Template (polled until completed or failed) |
| POST /event-submissions | multipart: template_id, event_name, event_date, venue, description, objectives; files event_documents[], attendance[], feedback[], images[] | {id, status} |
| GET /event-submissions/{id} | | {id, status} |
| POST /reports | {template_id, event_submission_id} | Report |
| GET /reports/{id} | | Report (polled while generating) |
| PATCH /reports/{id} | Report | Report, re-validated |
| POST /reports/{id}/approve | | Report |
| GET /reports/{id}/preview | | PDF |
| GET /reports/{id}/export?format=docx\|pdf | | file, approved reports only |
| POST /auth/login (only if auth is added) | {email, password} | {access_token} |

Template: `{ id, title, status, sections: [{ id, heading, hint, kind: "text"|"fields"|"table", labels: string[], required }] }`

Report: `{ id, status: "generating"|"draft"|"approved"|"exported"|"failed",
sections: [{ section_id, heading, text, confidence, sources: string[], table?: string[][], stats?: {}, images?: [{url, caption}] }],
issues: [{ severity: "error"|"warning", message, section_id? }] }`

`heading`, `hint`, `kind` and `labels` are UI views of the domain `TemplateSchema`; the backend converts.
Image `url` must load in an `<img>` tag (signed URL if protected).
=======
# TEMPLATE-MIND Backend API

The actual FastAPI base URL is configurable in the frontend with `VITE_API_URL` and defaults to `http://localhost:8000`. There is no `/api/v1` prefix.

JSON uses snake_case. Application errors are returned as:

```json
{"code":"...","message":"...","details":{}}
```

## Templates

| Method | Path | Request | Response |
|---|---|---|---|
| GET | `/templates` | - | TemplateResponse[] |
| POST | `/templates` | multipart `name`, `file` | TemplateResponse |
| GET | `/templates/{template_id}` | - | TemplateResponse |
| GET | `/templates/{template_id}/schemas/latest` | - | TemplateSchemaResponse |

TemplateResponse includes `id`, `name`, `source_format`, `status`, and `file_id`. Supported template formats are DOCX and PDF.

## Submissions

| Method | Path | Request | Response |
|---|---|---|---|
| POST | `/submissions` | - | `{id,status}` |
| POST | `/submissions/{submission_id}/files` | multipart `file`; query `role` | UploadedFileResponse |
| PUT | `/submissions/{submission_id}/event-details` | `{details: {...}}` | EventDataResponse |
| POST | `/submissions/{submission_id}/attendance/{file_id}` | optional `present_column` query | EventDataResponse |
| POST | `/submissions/{submission_id}/feedback/{file_id}` | - | EventDataResponse |
| POST | `/submissions/{submission_id}/images` | multipart field `files` | EventDataResponse |

Valid submission file roles are `event_document`, `attendance`, `feedback`, and `image`. `template` files must use `/templates`.

## Reports

| Method | Path | Request | Response |
|---|---|---|---|
| POST | `/reports/templates/{template_id}/submissions/{submission_id}` | - | ReportResponse |
| GET | `/reports/{report_id}` | - | ReportResponse |
| PUT | `/reports/{report_id}/review` | `{event_data:{...}}` | ReportResponse |
| POST | `/reports/{report_id}/approve` | - | ReportResponse |
| POST | `/reports/{report_id}/export` | - | ReportResponse |
| GET | `/reports/{report_id}/download/{format}` | - | Blob |

Download formats are `draft-docx`, `draft-pdf`, `final-docx`, and `final-pdf`. Approval is required before export. PDF creation depends on LibreOffice and may leave `draft_pdf_key` or `final_pdf_key` null.

## Authentication and Gaps

The backend currently has no authentication endpoint or middleware. `VITE_AUTH` and the frontend login route are not required for backend integration.

The backend also has no public image URL endpoint or report-list endpoint. The frontend therefore does not fabricate image URLs and does not claim a report list is available.

## Frontend Data Mapping

The frontend transforms backend snake_case Template and Report responses into existing UI types. It preserves report IDs, status values, validation issues, attendance tables, and statistics. Image storage keys are internal and are not exposed as browser URLs.
>>>>>>> 8fb2fb8 (Integrate frontend with backend API)
