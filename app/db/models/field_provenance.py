import uuid

from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedAtMixin, PydanticJSON, UUIDPrimaryKeyMixin
from app.domain.provenance import SourceReference


class FieldProvenanceRecord(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Traceability (rule 6): which input sources produced one field of a report."""

    __tablename__ = "field_provenance"
    __table_args__ = (UniqueConstraint("report_id", "field_path"),)

    report_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("reports.id", ondelete="CASCADE"), nullable=False
    )
    field_path: Mapped[str] = mapped_column(String(255), nullable=False)
    sources: Mapped[list[SourceReference]] = mapped_column(
        PydanticJSON(list[SourceReference]), nullable=False
    )
    note: Mapped[str | None] = mapped_column(String(255), nullable=True)
