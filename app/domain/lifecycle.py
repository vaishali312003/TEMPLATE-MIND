"""Allowed lifecycle transitions.

The repositories enforce these rules whenever a status changes; the API and the pipelines use
the same functions to decide what to offer or attempt.

* Processing (templates and event submissions):
  ``pending -> processing -> completed | failed``. A completed or failed run may be started
  again (re-analysis of a template, retry after a failure).
* Reports: ``generating -> draft | failed``, ``draft -> approved``, ``approved -> exported``.
  ``exported`` and ``failed`` are final. Review edits happen only while a report is a draft.
"""

from collections.abc import Mapping
from types import MappingProxyType

from app.domain.enums import ProcessingStatus, ReportStatus

PROCESSING_TRANSITIONS: Mapping[ProcessingStatus, frozenset[ProcessingStatus]] = MappingProxyType(
    {
        ProcessingStatus.PENDING: frozenset({ProcessingStatus.PROCESSING}),
        ProcessingStatus.PROCESSING: frozenset(
            {ProcessingStatus.COMPLETED, ProcessingStatus.FAILED}
        ),
        ProcessingStatus.COMPLETED: frozenset({ProcessingStatus.PROCESSING}),
        ProcessingStatus.FAILED: frozenset({ProcessingStatus.PROCESSING}),
    }
)

REPORT_TRANSITIONS: Mapping[ReportStatus, frozenset[ReportStatus]] = MappingProxyType(
    {
        ReportStatus.GENERATING: frozenset({ReportStatus.DRAFT, ReportStatus.FAILED}),
        ReportStatus.DRAFT: frozenset({ReportStatus.APPROVED}),
        ReportStatus.APPROVED: frozenset({ReportStatus.EXPORTED}),
        ReportStatus.EXPORTED: frozenset(),
        ReportStatus.FAILED: frozenset(),
    }
)


def can_transition_processing(current: ProcessingStatus, target: ProcessingStatus) -> bool:
    return target in PROCESSING_TRANSITIONS[current]


def can_transition_report(current: ReportStatus, target: ReportStatus) -> bool:
    return target in REPORT_TRANSITIONS[current]
