import uuid

from sqlalchemy import CheckConstraint, ForeignKey, Integer, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedAtMixin, PydanticJSON, UUIDPrimaryKeyMixin
from app.domain.template_schema import TemplateSchema


class TemplateSchemaRecord(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """One version of the Template Schema produced by analysing a template.

    Re-analysing a template adds a new version; a report references the exact version it used.
    """

    __tablename__ = "template_schemas"
    __table_args__ = (
        UniqueConstraint("template_id", "version"),
        CheckConstraint("version >= 1", name="version_positive"),
    )

    template_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("templates.id", ondelete="CASCADE"), nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    definition: Mapped[TemplateSchema] = mapped_column(PydanticJSON(TemplateSchema), nullable=False)
