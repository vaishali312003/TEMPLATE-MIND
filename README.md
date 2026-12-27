# TEMPLATE-MIND

AI-Based Dynamic Report Generator backend. The service uploads DOCX/PDF templates, builds Pydantic Template Schemas, processes event details/attendance/images/feedback, maps content deterministically, generates reviewable DOCX drafts, and exports approved DOCX/PDF reports.

## Development

```powershell
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000/docs` for the API documentation.

PostgreSQL is required for runtime persistence and integration tests:

```powershell
$env:TEST_DATABASE_URL="postgresql://report_user:test-password@localhost:5432/report_generator_test"
.\.venv\Scripts\python.exe -m pytest tests/unit -q
.\.venv\Scripts\python.exe -m pytest tests/integration/db -q
.\.venv\Scripts\python.exe -m mypy app
.\.venv\Scripts\python.exe -m ruff check app tests
```

With Docker:

```powershell
Copy-Item .env.example .env
docker compose up --build
```

## Required Workflow

1. `POST /templates` uploads and analyzes a DOCX/PDF template.
2. `POST /submissions` creates an event submission.
3. Upload event files under `/submissions/{submission_id}/files`.
4. Set event details or process attendance, feedback, and images.
5. `POST /reports/templates/{template_id}/submissions/{submission_id}` creates a draft.
6. `PUT /reports/{report_id}/review` applies human corrections.
7. `POST /reports/{report_id}/approve` approves the reviewed report.
8. `POST /reports/{report_id}/export` creates final outputs.

Download outputs with `/reports/{report_id}/download/draft-docx`, `draft-pdf`, `final-docx`, or `final-pdf`.

## Configuration

Copy `.env.example` and configure `DATABASE_URL`, LLM credentials if structured AI extraction is used, LibreOffice, OCR, storage, and upload limits. LLM calls are optional; deterministic Python processes all attendance and feedback statistics.

PDF conversion uses LibreOffice on `LIBREOFFICE_BINARY_PATH`. S3 is configuration-compatible but requires a separate implementation; local storage is the initial backend.
