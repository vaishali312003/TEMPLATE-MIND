from itertools import product

import pytest

from app.domain.enums import ProcessingStatus, ReportStatus
from app.domain.lifecycle import (
    PROCESSING_TRANSITIONS,
    REPORT_TRANSITIONS,
    can_transition_processing,
    can_transition_report,
)

ALLOWED_PROCESSING = {
    (ProcessingStatus.PENDING, ProcessingStatus.PROCESSING),
    (ProcessingStatus.PROCESSING, ProcessingStatus.COMPLETED),
    (ProcessingStatus.PROCESSING, ProcessingStatus.FAILED),
    (ProcessingStatus.COMPLETED, ProcessingStatus.PROCESSING),
    (ProcessingStatus.FAILED, ProcessingStatus.PROCESSING),
}

ALLOWED_REPORT = {
    (ReportStatus.GENERATING, ReportStatus.DRAFT),
    (ReportStatus.GENERATING, ReportStatus.FAILED),
    (ReportStatus.DRAFT, ReportStatus.APPROVED),
    (ReportStatus.APPROVED, ReportStatus.EXPORTED),
}


def test_every_status_has_a_transition_entry() -> None:
    assert set(PROCESSING_TRANSITIONS) == set(ProcessingStatus)
    assert set(REPORT_TRANSITIONS) == set(ReportStatus)


@pytest.mark.parametrize(("current", "target"), list(product(ProcessingStatus, repeat=2)))
def test_processing_transitions_match_the_lifecycle(
    current: ProcessingStatus, target: ProcessingStatus
) -> None:
    assert can_transition_processing(current, target) is ((current, target) in ALLOWED_PROCESSING)


@pytest.mark.parametrize(("current", "target"), list(product(ReportStatus, repeat=2)))
def test_report_transitions_match_the_lifecycle(
    current: ReportStatus, target: ReportStatus
) -> None:
    assert can_transition_report(current, target) is ((current, target) in ALLOWED_REPORT)


def test_exported_and_failed_reports_are_final() -> None:
    assert REPORT_TRANSITIONS[ReportStatus.EXPORTED] == frozenset()
    assert REPORT_TRANSITIONS[ReportStatus.FAILED] == frozenset()


def test_a_report_cannot_be_exported_without_passing_through_approval() -> None:
    assert not can_transition_report(ReportStatus.DRAFT, ReportStatus.EXPORTED)
    assert not can_transition_report(ReportStatus.GENERATING, ReportStatus.EXPORTED)
