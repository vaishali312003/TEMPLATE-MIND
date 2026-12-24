from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.db.models import TemplateRecord, TemplateSchemaRecord
from app.db.repositories.base import BaseRepository
from app.domain.template_schema import TemplateSchema


class TemplateSchemaRepository(BaseRepository[TemplateSchemaRecord]):
    """Versioned Template Schemas. Re-analysing a template adds a new version."""

    def __init__(self, session: Session) -> None:
        super().__init__(session, TemplateSchemaRecord, "template_schema")

    def add_version(self, *, template_id: UUID, definition: TemplateSchema) -> TemplateSchemaRecord:
        """Store ``definition`` as the next version of the template (1, 2, 3, ...)."""
        # Lock the template row so two analyses of the same template cannot pick the same version.
        template = self.session.get(TemplateRecord, template_id, with_for_update=True)
        if template is None:
            raise NotFoundError(
                "The template was not found.",
                code="template_not_found",
                details={"id": str(template_id)},
            )
        latest_version = self.session.scalar(
            select(func.max(TemplateSchemaRecord.version)).where(
                TemplateSchemaRecord.template_id == template_id
            )
        )
        record = TemplateSchemaRecord(
            template_id=template_id,
            version=(latest_version or 0) + 1,
            definition=definition,
        )
        return self._add(
            record,
            on_unique=ConflictError(
                "Another analysis stored a schema version for this template at the same time.",
                code="template_schema_version_conflict",
                details={"template_id": str(template_id)},
            ),
        )

    def get_latest(self, template_id: UUID) -> TemplateSchemaRecord | None:
        stmt = (
            select(TemplateSchemaRecord)
            .where(TemplateSchemaRecord.template_id == template_id)
            .order_by(TemplateSchemaRecord.version.desc())
            .limit(1)
        )
        return self.session.scalars(stmt).first()

    def require_latest(self, template_id: UUID) -> TemplateSchemaRecord:
        record = self.get_latest(template_id)
        if record is None:
            raise NotFoundError(
                "The template has no analysed schema yet.",
                code="template_schema_not_found",
                details={"template_id": str(template_id)},
            )
        return record
