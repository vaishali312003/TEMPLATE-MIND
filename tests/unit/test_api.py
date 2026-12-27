"""FastAPI application contract tests that do not require PostgreSQL."""

from app.main import app


def test_openapi_exposes_core_workflow_routes() -> None:
    paths = app.openapi()["paths"]

    assert "/templates" in paths
    assert "/submissions" in paths
    assert "/submissions/{submission_id}/attendance/{file_id}" in paths
    assert "/submissions/{submission_id}/feedback/{file_id}" in paths
    assert "/reports/templates/{template_id}/submissions/{submission_id}" in paths
    assert "/reports/{report_id}/approve" in paths
