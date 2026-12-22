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
