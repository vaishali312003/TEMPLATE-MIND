"""HTTP request and response schemas."""

from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.domain.event_data import EventData
from app.domain.mapping import MappingResult
from app.domain.template_schema import TemplateSchema
from app.domain.validation import ValidationReport


class IdResponse(BaseModel):
    id: UUID


class TemplateResponse(BaseModel):
    id: UUID
    name: str
    source_format: str
    status: str
    file_id: UUID


class TemplateSchemaResponse(BaseModel):
    id: UUID
    template_id: UUID
    version: int
    definition: TemplateSchema


class SubmissionResponse(BaseModel):
    id: UUID
    status: str


class UploadedFileResponse(BaseModel):
    id: UUID
    role: str
    original_filename: str
    extension: str
    size_bytes: int
    sha256: str


class EventDataResponse(BaseModel):
    submission_id: UUID
    data: EventData


class ReportResponse(BaseModel):
    id: UUID
    status: str
    mapping: MappingResult | None = None
    event_data: EventData | None = None
    validation: ValidationReport | None = None
    draft_docx_key: str | None = None
    draft_pdf_key: str | None = None
    final_docx_key: str | None = None
    final_pdf_key: str | None = None
    pdf_status: str = "unavailable"


class ReviewRequest(BaseModel):
    event_data: EventData


class EventDetailsRequest(BaseModel):
    details: dict[str, Any] = Field(default_factory=dict)
