from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.core.errors import ConflictError, NotFoundError
from app.db.models import FieldProvenanceRecord, ReportRecord
from app.db.repositories.base import BaseRepository
from app.domain.provenance import FieldProvenance


class ProvenanceRepository(BaseRepository[FieldProvenanceRecord]):
    """Traceability (rule 6): which input sources produced each field of a report."""

    def __init__(self, session: Session) -> None:
        super().__init__(session, FieldProvenanceRecord, "field_provenance")

    def list_for_report(self, report_id: UUID) -> list[FieldProvenanceRecord]:
        stmt = (
            select(FieldProvenanceRecord)
            .where(FieldProvenanceRecord.report_id == report_id)
            .order_by(FieldProvenanceRecord.field_path)
        )
        return list(self.session.scalars(stmt))

    def get_for_field(self, report_id: UUID, field_path: str) -> FieldProvenanceRecord | None:
        stmt = select(FieldProvenanceRecord).where(
            FieldProvenanceRecord.report_id == report_id,
            FieldProvenanceRecord.field_path == field_path,
        )
        return self.session.scalars(stmt).one_or_none()

    def replace_for_report(
        self, report_id: UUID, entries: Sequence[FieldProvenance]
    ) -> list[FieldProvenanceRecord]:
        """Replace all provenance of a report with ``entries`` (used when a report is generated)."""
        if self.session.get(ReportRecord, report_id) is None:
            raise NotFoundError(
                "The report was not found.",
                code="report_not_found",
                details={"id": str(report_id)},
            )
        seen: set[str] = set()
        for entry in entries:
            if entry.field_path in seen:
                raise ConflictError(
                    "Provenance entries must have unique field paths.",
                    code="duplicate_field_path",
                    details={"field_path": entry.field_path},
                )
            seen.add(entry.field_path)

        self.session.execute(
            delete(FieldProvenanceRecord).where(FieldProvenanceRecord.report_id == report_id)
        )
        records = [
            FieldProvenanceRecord(
                report_id=report_id,
                field_path=entry.field_path,
                sources=list(entry.sources),
                note=entry.note,
            )
            for entry in entries
        ]
        self._add_all(
            records,
            on_unique=ConflictError(
                "Provenance entries must have unique field paths.", code="duplicate_field_path"
            ),
        )
        return records

    def upsert(self, report_id: UUID, entry: FieldProvenance) -> FieldProvenanceRecord:
        """Create or replace the provenance of one field (used when the user edits a field)."""
        stmt = (
            select(FieldProvenanceRecord)
            .where(
                FieldProvenanceRecord.report_id == report_id,
                FieldProvenanceRecord.field_path == entry.field_path,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        existing = self.session.scalars(stmt).one_or_none()
        if existing is not None:
            existing.sources = list(entry.sources)
            existing.note = entry.note
            flag_modified(existing, "sources")
            self.session.flush()
            return existing
        return self._add(
            FieldProvenanceRecord(
                report_id=report_id,
                field_path=entry.field_path,
                sources=list(entry.sources),
                note=entry.note,
            ),
            on_unique=ConflictError(
                "The provenance of this field was stored at the same time by another request.",
                code="provenance_conflict",
                details={"field_path": entry.field_path},
            ),
            on_foreign_key=NotFoundError(
                "The report was not found.",
                code="report_not_found",
                details={"id": str(report_id)},
            ),
        )
