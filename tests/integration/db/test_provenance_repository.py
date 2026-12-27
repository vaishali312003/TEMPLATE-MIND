from collections.abc import Callable
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.db.models import ReportRecord
from app.db.repositories import ProvenanceRepository
from app.domain.enums import FileRole, ProvenanceMethod
from app.domain.provenance import FieldProvenance, SourceReference

pytestmark = pytest.mark.integration


def user_edit_entry(path: str, note: str | None = None) -> FieldProvenance:
    return FieldProvenance(
        field_path=path,
        sources=[SourceReference(method=ProvenanceMethod.USER_EDIT)],
        note=note,
    )


def file_entry(path: str) -> FieldProvenance:
    return FieldProvenance(
        field_path=path,
        sources=[
            SourceReference(
                file_id=uuid4(),
                file_role=FileRole.EVENT_DOCUMENT,
                method=ProvenanceMethod.EXTRACTED,
                locator="page=1",
            )
        ],
    )


def paths(provenance: ProvenanceRepository, report: ReportRecord) -> list[str]:
    return [record.field_path for record in provenance.list_for_report(report.id)]


def test_replace_stores_entries_sorted_by_path(
    session: Session, provenance: ProvenanceRepository, make_report: Callable[[], ReportRecord]
) -> None:
    report = make_report()
    entries = [
        file_entry("details.venue"),
        file_entry("details.event_name"),
        user_edit_entry("attendance.statistics.total_participants"),
    ]

    stored = provenance.replace_for_report(report.id, entries)
    session.expire_all()

    assert len(stored) == 3
    listed = provenance.list_for_report(report.id)
    assert [r.field_path for r in listed] == [
        "attendance.statistics.total_participants",
        "details.event_name",
        "details.venue",
    ]
    assert listed[1].sources == entries[1].sources


def test_replace_removes_the_previous_entries(
    session: Session, provenance: ProvenanceRepository, make_report: Callable[[], ReportRecord]
) -> None:
    report = make_report()
    provenance.replace_for_report(
        report.id, [file_entry("details.venue"), file_entry("details.event_name")]
    )

    provenance.replace_for_report(report.id, [file_entry("details.event_name")])
    session.expire_all()

    assert paths(provenance, report) == ["details.event_name"]


def test_replace_with_no_entries_clears_the_provenance(
    session: Session, provenance: ProvenanceRepository, make_report: Callable[[], ReportRecord]
) -> None:
    report = make_report()
    provenance.replace_for_report(report.id, [file_entry("details.venue")])

    provenance.replace_for_report(report.id, [])
    session.expire_all()

    assert paths(provenance, report) == []


def test_replace_rejects_duplicate_paths_and_keeps_the_existing_entries(
    session: Session, provenance: ProvenanceRepository, make_report: Callable[[], ReportRecord]
) -> None:
    report = make_report()
    provenance.replace_for_report(report.id, [file_entry("details.venue")])

    with pytest.raises(ConflictError) as exc_info:
        provenance.replace_for_report(
            report.id, [file_entry("details.event_name"), file_entry("details.event_name")]
        )
    session.expire_all()

    assert exc_info.value.code == "duplicate_field_path"
    assert paths(provenance, report) == ["details.venue"]


def test_replace_for_an_unknown_report_is_not_found(provenance: ProvenanceRepository) -> None:
    with pytest.raises(NotFoundError) as exc_info:
        provenance.replace_for_report(uuid4(), [file_entry("details.venue")])

    assert exc_info.value.code == "report_not_found"


def test_upsert_inserts_and_then_updates_in_place(
    session: Session, provenance: ProvenanceRepository, make_report: Callable[[], ReportRecord]
) -> None:
    report = make_report()
    first = provenance.upsert(report.id, file_entry("details.venue"))
    edited = user_edit_entry("details.venue", note="edited by the user")

    second = provenance.upsert(report.id, edited)
    session.expire_all()

    assert second.id == first.id
    records = provenance.list_for_report(report.id)
    assert len(records) == 1
    assert records[0].sources == edited.sources
    assert records[0].note == "edited by the user"


def test_upsert_for_an_unknown_report_is_not_found(
    provenance: ProvenanceRepository, make_report: Callable[[], ReportRecord]
) -> None:
    with pytest.raises(NotFoundError) as exc_info:
        provenance.upsert(uuid4(), user_edit_entry("details.venue"))

    assert exc_info.value.code == "report_not_found"
    assert make_report().id is not None


def test_get_for_field(
    provenance: ProvenanceRepository, make_report: Callable[[], ReportRecord]
) -> None:
    report = make_report()
    provenance.replace_for_report(report.id, [file_entry("details.venue")])

    found = provenance.get_for_field(report.id, "details.venue")

    assert found is not None
    assert found.field_path == "details.venue"
    assert provenance.get_for_field(report.id, "details.missing") is None
