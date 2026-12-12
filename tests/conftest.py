from collections.abc import Iterator
from pathlib import Path

import pytest

from app.core.config import Settings, get_settings
from app.domain.enums import (
    ContentSourceKind,
    ContentType,
    DocumentFormat,
    ProvenanceMethod,
    SemanticType,
    ValidationCode,
    ValidationOrigin,
    ValidationSeverity,
)
from app.domain.event_data import EventData, EventDetail, TextValue
from app.domain.mapping import ContentReference, FieldAssignment, MappingResult, SectionMapping
from app.domain.provenance import SourceReference
from app.domain.template_schema import (
    SourceLocation,
    TemplateDocument,
    TemplateField,
    TemplateSchema,
    TemplateSection,
)
from app.domain.validation import ValidationIssue, ValidationReport

REQUIRED_ENV = {
    "DATABASE_URL": "postgresql://report_user:test-password@localhost:5432/report_generator_test",
    "LLM_PROVIDER": "openai",
    "LLM_MODEL": "test-model",
    "LLM_API_KEY": "test-llm-key",
    "EMBEDDING_MODEL": "test-embedding-model",
    "OCR_ENGINE": "tesseract",
}


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[None]:
    """Every test starts with no configuration variables and no .env file in the cwd."""
    for field_name in Settings.model_fields:
        monkeypatch.delenv(field_name.upper(), raising=False)
    monkeypatch.chdir(tmp_path)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def required_env(monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    """Set the minimum valid configuration and return it."""
    for name, value in REQUIRED_ENV.items():
        monkeypatch.setenv(name, value)
    return dict(REQUIRED_ENV)


# ------------------------------------------------------------ valid domain objects


@pytest.fixture
def sample_template_schema() -> TemplateSchema:
    return TemplateSchema(
        document=TemplateDocument(
            title="Activity Report",
            source_format=DocumentFormat.DOCX,
            sections=[
                TemplateSection(
                    id="event_overview",
                    semantic_type=SemanticType.EVENT_DETAILS,
                    order=1,
                    content_types=[ContentType.TEXT, ContentType.KEY_VALUE],
                    source_location=SourceLocation(element_start=1, element_end=4),
                    fields=[
                        TemplateField(
                            key="event_name",
                            label="Name of the Event",
                            source_location=SourceLocation(element_start=2),
                        )
                    ],
                )
            ],
        )
    )


@pytest.fixture
def sample_event_data() -> EventData:
    return EventData(
        details={
            "event_name": EventDetail(
                key="event_name",
                value=TextValue(value="Smart India Hackathon"),
                sources=[SourceReference(method=ProvenanceMethod.USER_EDIT)],
            )
        }
    )


@pytest.fixture
def sample_mapping_result() -> MappingResult:
    return MappingResult(
        sections=[
            SectionMapping(
                section_id="event_overview",
                field_assignments=[
                    FieldAssignment(
                        field_key="event_name",
                        source=ContentReference(
                            kind=ContentSourceKind.DETAIL, detail_key="event_name"
                        ),
                        confidence=0.9,
                    )
                ],
                confidence=0.9,
            )
        ]
    )


@pytest.fixture
def sample_validation_report() -> ValidationReport:
    return ValidationReport(
        issues=[
            ValidationIssue(
                code=ValidationCode.MISSING_REQUIRED_FIELD,
                severity=ValidationSeverity.ERROR,
                origin=ValidationOrigin.RULE,
                message="Venue is required but missing",
                section_id="event_overview",
                field_key="venue",
            )
        ]
    )
