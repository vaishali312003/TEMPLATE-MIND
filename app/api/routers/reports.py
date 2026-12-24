"""Draft, review, approval, export and download APIs for reports."""

from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.api.dependencies import get_db
from app.core.config import get_settings
from app.core.errors import InvalidStateError, LibreOfficeError
from app.db.models.report import ReportRecord
from app.db.repositories.event_data_repository import EventDataRepository
from app.db.repositories.provenance_repository import ProvenanceRepository
from app.db.repositories.report_repository import ReportRepository
from app.db.repositories.template_repository import TemplateRepository
from app.db.repositories.template_schema_repository import TemplateSchemaRepository
from app.db.repositories.uploaded_file_repository import UploadedFileRepository
from app.domain.enums import ContentSourceKind
from app.domain.provenance import (
    FieldProvenance,
    document_field_path,
    event_detail_path,
    section_field_path,
)
from app.integrations.libreoffice import LibreOfficeConverter
from app.modules.mapping_validation import DeterministicMapper, DeterministicValidator
from app.modules.report_renderer import DocxReportRenderer
from app.schemas.api import ReportResponse, ReviewRequest
from app.storage import create_object_storage

router = APIRouter(prefix="/reports", tags=["reports"])


def _response(record: ReportRecord) -> ReportResponse:
    return ReportResponse(
        id=record.id,
        status=record.status.value,
        mapping=record.mapping,
        event_data=record.event_data,
        validation=record.validation,
        draft_docx_key=record.draft_docx_key,
        draft_pdf_key=record.draft_pdf_key,
        final_docx_key=record.final_docx_key,
        final_pdf_key=record.final_pdf_key,
        pdf_status=(
            "available"
            if record.final_pdf_key or record.draft_pdf_key
            else "dependency_unavailable"
        ),
    )


@router.post("/templates/{template_id}/submissions/{submission_id}", response_model=ReportResponse, status_code=201)
async def generate_report(
    template_id: UUID,
    submission_id: UUID,
    session: Session = Depends(get_db),
) -> ReportResponse:
    start = perf_counter()
    template = TemplateRepository(session).require(template_id)
    schema_record = TemplateSchemaRepository(session).require_latest(template_id)
    event_record = EventDataRepository(session).require_for_submission(submission_id)
    report = ReportRepository(session).create(
        template_id=template_id,
        template_schema_id=schema_record.id,
        submission_id=submission_id,
    )

    mapping = DeterministicMapper().map(schema_record.definition, event_record.data)
    validation = DeterministicValidator().validate(schema_record.definition, event_record.data, mapping)

    uploaded = UploadedFileRepository(session).require(template.file_id)
    storage = create_object_storage(get_settings())
    template_bytes = storage.get(uploaded.storage_key)

    draft_docx_key = f"reports/{report.id}/draft.docx"
    draft_pdf_key: str | None = None
    with TemporaryDirectory(prefix="template-mind-") as directory:
        work = Path(directory)
        template_path = work / f"template.{uploaded.extension}"
        template_path.write_bytes(template_bytes)

        draft_docx_path = work / "draft.docx"
        image_paths: dict[str, Path] = {}
        if event_record.data.images:
            for image in event_record.data.images.images:
                image_bytes = storage.get(image.storage_key)
                image_path = work / f"image-{image.id}.jpg"
                image_path.write_bytes(image_bytes)
                image_paths[str(image.id)] = image_path

        DocxReportRenderer().render(
            template_path=template_path,
            output_path=draft_docx_path,
            schema=schema_record.definition,
            event_data=event_record.data,
            mapping=mapping,
            image_paths=image_paths,
        )
        storage.put(draft_docx_key, draft_docx_path.read_bytes())

        settings = get_settings()
        try:
            pdf_path = LibreOfficeConverter(
                settings.libreoffice_binary_path,
                settings.libreoffice_timeout_seconds,
            ).convert_docx_to_pdf(draft_docx_path, work)
            draft_pdf_key = f"reports/{report.id}/draft.pdf"
            storage.put(draft_pdf_key, pdf_path.read_bytes())
        except LibreOfficeError:
            draft_pdf_key = None

    duration_ms = max(0, int((perf_counter() - start) * 1000))
    record = ReportRepository(session).mark_draft(
        report.id,
        mapping=mapping,
        event_data=event_record.data,
        validation=validation,
        draft_docx_key=draft_docx_key,
        draft_pdf_key=draft_pdf_key,
        generation_duration_ms=duration_ms,
    )

    entries: list[FieldProvenance] = []
    for assignment in mapping.document_field_assignments:
        if assignment.source.detail_key:
            detail = event_record.data.details.get(assignment.source.detail_key)
            if detail:
                entries.append(FieldProvenance(field_path=document_field_path(assignment.field_key), sources=list(detail.sources)))
    for section_mapping in mapping.sections:
        for assignment in section_mapping.field_assignments:
            if assignment.source.detail_key:
                detail = event_record.data.details.get(assignment.source.detail_key)
                if detail:
                    entries.append(FieldProvenance(field_path=section_field_path(section_mapping.section_id, assignment.field_key), sources=list(detail.sources)))
    if event_record.data.attendance:
        for section_mapping in mapping.sections:
            if any(content.kind.value.startswith("attendance") for content in section_mapping.content):
                entries.append(
                    FieldProvenance(
                        field_path=f"sections.{section_mapping.section_id}.attendance",
                        sources=list(event_record.data.attendance.sources),
                    )
                )
    if event_record.data.feedback:
        for section_mapping in mapping.sections:
            if any(content.kind.value.startswith("feedback") for content in section_mapping.content):
                entries.append(
                    FieldProvenance(
                        field_path=f"sections.{section_mapping.section_id}.feedback",
                        sources=list(event_record.data.feedback.sources),
                    )
                )
    if event_record.data.images:
        image_sources = []
        for image in event_record.data.images.images:
            image_sources.extend(image.sources)
        if image_sources:
            for section_mapping in mapping.sections:
                if not any(content.kind is ContentSourceKind.IMAGES for content in section_mapping.content):
                    continue
                entries.append(
                    FieldProvenance(
                        field_path=f"sections.{section_mapping.section_id}.images",
                        sources=image_sources,
                    )
                )
    if entries:
        unique_entries = {entry.field_path: entry for entry in entries}
        ProvenanceRepository(session).replace_for_report(record.id, list(unique_entries.values()))
    return _response(record)


@router.get("/{report_id}", response_model=ReportResponse)
async def get_report(report_id: UUID, session: Session = Depends(get_db)) -> ReportResponse:
    return _response(ReportRepository(session).require(report_id))


@router.put("/{report_id}/review", response_model=ReportResponse)
async def save_review(
    report_id: UUID,
    request: ReviewRequest,
    session: Session = Depends(get_db),
) -> ReportResponse:
    report_repo = ReportRepository(session)
    record = report_repo.require(report_id)
    if record.status.value != "draft":
        raise InvalidStateError("A report can only be edited while it is a draft.", details={"id": str(report_id)})

    schema_record = TemplateSchemaRepository(session).require(record.template_schema_id)
    mapping = DeterministicMapper().map(schema_record.definition, request.event_data)
    validation = DeterministicValidator().validate(schema_record.definition, request.event_data, mapping)

    review_token = uuid4()
    draft_docx_key = f"reports/{report_id}/draft-reviewed-{review_token}.docx"
    draft_pdf_key: str | None = None
    # Re-render is handled by the same deterministic renderer using the corrected Event Data.
    template = TemplateRepository(session).require(record.template_id)
    uploaded = UploadedFileRepository(session).require(template.file_id)
    storage = create_object_storage(get_settings())
    with TemporaryDirectory(prefix="template-mind-") as directory:
        work = Path(directory)
        template_path = work / f"template.{uploaded.extension}"
        template_path.write_bytes(storage.get(uploaded.storage_key))
        draft_path = work / "draft.docx"
        image_paths: dict[str, Path] = {}
        if request.event_data.images:
            for image in request.event_data.images.images:
                image_path = work / f"image-{image.id}.jpg"
                image_path.write_bytes(storage.get(image.storage_key))
                image_paths[str(image.id)] = image_path
        DocxReportRenderer().render(template_path=template_path, output_path=draft_path, schema=schema_record.definition, event_data=request.event_data, mapping=mapping, image_paths=image_paths)
        storage.put(draft_docx_key, draft_path.read_bytes())

        settings = get_settings()
        try:
            pdf_path = LibreOfficeConverter(
                settings.libreoffice_binary_path,
                settings.libreoffice_timeout_seconds,
            ).convert_docx_to_pdf(draft_path, work)
            draft_pdf_key = f"reports/{report_id}/draft-reviewed-{review_token}.pdf"
            storage.put(draft_pdf_key, pdf_path.read_bytes())
        except LibreOfficeError:
            draft_pdf_key = None

    review_entries: dict[str, FieldProvenance] = {}
    for key, detail in request.event_data.details.items():
        review_entries[event_detail_path(key)] = FieldProvenance(
            field_path=event_detail_path(key),
            sources=list(detail.sources),
        )
    if request.event_data.attendance:
        for section_mapping in mapping.sections:
            if not any(content.kind.value.startswith("attendance") for content in section_mapping.content):
                continue
            review_entries[f"sections.{section_mapping.section_id}.attendance"] = FieldProvenance(
                field_path=f"sections.{section_mapping.section_id}.attendance",
                sources=list(request.event_data.attendance.sources),
            )
    if request.event_data.feedback:
        for section_mapping in mapping.sections:
            if not any(content.kind.value.startswith("feedback") for content in section_mapping.content):
                continue
            review_entries[f"sections.{section_mapping.section_id}.feedback"] = FieldProvenance(
                field_path=f"sections.{section_mapping.section_id}.feedback",
                sources=list(request.event_data.feedback.sources),
            )
    ProvenanceRepository(session).replace_for_report(report_id, list(review_entries.values()))

    record = report_repo.save_review(
        report_id,
        event_data=request.event_data,
        validation=validation,
        draft_docx_key=draft_docx_key,
        draft_pdf_key=draft_pdf_key,
        mapping=mapping,
    )
    session.flush()
    return _response(record)


@router.post("/{report_id}/approve", response_model=ReportResponse)
async def approve_report(report_id: UUID, session: Session = Depends(get_db)) -> ReportResponse:
    record = ReportRepository(session).require(report_id)
    if record.validation is not None and record.validation.has_errors:
        raise InvalidStateError("A report with validation errors cannot be approved.", details={"report_id": str(report_id)})
    record = ReportRepository(session).approve(report_id)
    return _response(record)


@router.post("/{report_id}/export", response_model=ReportResponse)
async def export_report(report_id: UUID, session: Session = Depends(get_db)) -> ReportResponse:
    record = ReportRepository(session).require(report_id)
    if record.status.value != "approved":
        raise InvalidStateError("Only approved reports can be exported.", details={"id": str(report_id), "status": record.status.value})

    storage = create_object_storage(get_settings())
    final_docx_key = f"reports/{report_id}/final.docx"
    final_pdf_key: str | None = None
    if not record.draft_docx_key:
        raise InvalidStateError("The approved report has no draft DOCX output.", details={"report_id": str(report_id)})
    draft_docx = storage.get(record.draft_docx_key)
    storage.put(final_docx_key, draft_docx)

    with TemporaryDirectory(prefix="template-mind-") as directory:
        draft_path = Path(directory) / "draft.docx"
        draft_path.write_bytes(draft_docx)
        settings = get_settings()
        try:
            pdf_path = LibreOfficeConverter(settings.libreoffice_binary_path, settings.libreoffice_timeout_seconds).convert_docx_to_pdf(draft_path, Path(directory))
            final_pdf_key = f"reports/{report_id}/final.pdf"
            storage.put(final_pdf_key, pdf_path.read_bytes())
        except LibreOfficeError:
            final_pdf_key = None

    record = ReportRepository(session).mark_exported(report_id, final_docx_key=final_docx_key, final_pdf_key=final_pdf_key)
    return _response(record)


@router.get("/{report_id}/download/{format}")
async def download_report(report_id: UUID, format: str, session: Session = Depends(get_db)) -> Response:
    record = ReportRepository(session).require(report_id)
    storage = create_object_storage(get_settings())
    if format == "draft-docx" and record.draft_docx_key:
        return Response(content=storage.get(record.draft_docx_key), media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    if format == "draft-pdf" and record.draft_pdf_key:
        return Response(content=storage.get(record.draft_pdf_key), media_type="application/pdf")
    if format == "final-docx" and record.final_docx_key:
        return Response(content=storage.get(record.final_docx_key), media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    if format == "final-pdf" and record.final_pdf_key:
        return Response(content=storage.get(record.final_pdf_key), media_type="application/pdf")
    from app.core.errors import NotFoundError

    raise NotFoundError("The requested report output is not available.", code="report_output_not_found")
