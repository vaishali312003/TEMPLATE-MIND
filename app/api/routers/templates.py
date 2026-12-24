"""Template upload, analysis, and schema APIs."""

from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi import APIRouter, Depends, Form, UploadFile
from sqlalchemy.orm import Session

from app.api.dependencies import get_db
from app.api.uploads import validate_and_store_upload
from app.core.config import get_settings
from app.core.errors import ProcessingError
from app.db.repositories.template_repository import TemplateRepository
from app.db.repositories.template_schema_repository import TemplateSchemaRepository
from app.db.repositories.uploaded_file_repository import UploadedFileRepository
from app.domain.enums import DocumentFormat, FileRole
from app.modules.doc_processing import TemplateAnalyzer
from app.schemas.api import TemplateResponse, TemplateSchemaResponse
from app.storage import create_object_storage

router = APIRouter(prefix="/templates", tags=["templates"])


@router.get("", response_model=list[TemplateResponse])
async def list_templates(session: Session = Depends(get_db)) -> list[TemplateResponse]:
    records = TemplateRepository(session).list_recent()
    return [
        TemplateResponse(
            id=record.id,
            name=record.name,
            source_format=record.source_format.value,
            status=record.status.value,
            file_id=record.file_id,
        )
        for record in records
    ]


@router.post("", response_model=TemplateResponse, status_code=201)
async def upload_template(
    file: UploadFile,
    name: str = Form(...),
    session: Session = Depends(get_db),
) -> TemplateResponse:
    settings = get_settings()
    storage = create_object_storage(settings)
    _, key, filename, size, sha256, data = await validate_and_store_upload(
        file,
        allowed_extensions=set(settings.allowed_template_extensions),
        max_bytes=settings.max_upload_size_bytes,
        storage=storage,
        role="template",
    )

    uploaded = UploadedFileRepository(session).add(
        role=FileRole.TEMPLATE,
        submission_id=None,
        original_filename=filename,
        extension=Path(filename).suffix.lower().lstrip("."),
        size_bytes=size,
        sha256=sha256,
        storage_key=key,
    )
    source_format = DocumentFormat(uploaded.extension)
    template_repo = TemplateRepository(session)
    template = template_repo.create(name=name, source_format=source_format, file_id=uploaded.id)
    template_repo.mark_processing(template.id)

    try:
        with TemporaryDirectory(prefix="template-mind-") as directory:
            source_path = Path(directory) / f"template.{uploaded.extension}"
            source_path.write_bytes(data)
            schema = TemplateAnalyzer().analyze(source_path, source_format)
        TemplateSchemaRepository(session).add_version(template_id=template.id, definition=schema)
        template_repo.mark_completed(template.id)
    except Exception as error:
        template_repo.mark_failed(template.id, error_code="template_analysis_failed", error_message=str(error))
        if isinstance(error, ProcessingError):
            raise
        raise ProcessingError("Template analysis failed.") from error

    return TemplateResponse(
        id=template.id,
        name=template.name,
        source_format=template.source_format.value,
        status=template.status.value,
        file_id=template.file_id,
    )


@router.get("/{template_id}", response_model=TemplateResponse)
async def get_template(template_id: str, session: Session = Depends(get_db)) -> TemplateResponse:
    from uuid import UUID

    record = TemplateRepository(session).require(UUID(template_id))
    return TemplateResponse(
        id=record.id,
        name=record.name,
        source_format=record.source_format.value,
        status=record.status.value,
        file_id=record.file_id,
    )


@router.get("/{template_id}/schemas/latest", response_model=TemplateSchemaResponse)
async def get_latest_schema(template_id: str, session: Session = Depends(get_db)) -> TemplateSchemaResponse:
    from uuid import UUID

    record = TemplateSchemaRepository(session).require_latest(UUID(template_id))
    return TemplateSchemaResponse(id=record.id, template_id=record.template_id, version=record.version, definition=record.definition)
