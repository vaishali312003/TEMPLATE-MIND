"""Focused tests for DOCX parsing, mapping, validation and rendering."""

from pathlib import Path
from uuid import uuid4

import pandas as pd
from docx import Document

from app.domain.enums import DocumentFormat, ProvenanceMethod
from app.domain.event_data import (
    EventData,
    EventDetail,
    TextValue,
)
from app.domain.provenance import SourceReference
from app.modules.content_extraction import AttendanceProcessor, FeedbackProcessor
from app.modules.doc_processing import TemplateAnalyzer
from app.modules.mapping_validation import DeterministicMapper, DeterministicValidator
from app.modules.report_renderer import DocxReportRenderer


def test_template_analyzer_creates_sections(tmp_path: Path) -> None:
    source = tmp_path / "template.docx"
    document = Document()
    document.add_heading("Event Details", level=1)
    document.add_paragraph("Event Name: {{event_name}}")
    document.add_heading("Attendance", level=1)
    document.add_table(rows=1, cols=2)
    document.add_heading("Activity Images", level=1)
    document.add_heading("Feedback", level=1)
    document.save(source)

    schema = TemplateAnalyzer().analyze(source, DocumentFormat.DOCX)

    assert schema.document.source_format.value == "docx"
    assert len(schema.document.sections) == 4
    assert schema.document.sections[0].semantic_type.value == "event_details"
    assert schema.document.sections[1].semantic_type.value == "attendance"
    assert schema.document.sections[2].semantic_type.value == "activity_images"
    assert schema.document.sections[3].semantic_type.value == "feedback"


def test_attendance_and_feedback_are_calculated_by_python(tmp_path: Path) -> None:
    attendance_path = tmp_path / "attendance.csv"
    attendance_path.write_text("Name,Present\nA,yes\nB,no\nC,yes\n", encoding="utf-8")

    attendance = AttendanceProcessor().process(attendance_path, uuid4(), "Present")
    assert attendance.statistics.total_participants == 3
    assert attendance.statistics.present_count == 2
    assert attendance.statistics.absent_count == 1
    assert attendance.statistics.attendance_percentage == 66.67

    feedback_path = tmp_path / "feedback.xlsx"
    pd.DataFrame({"Rating": [4, 5, 3], "Comment": ["Good", "Great", "Average"]}).to_excel(
        feedback_path, index=False
    )
    feedback = FeedbackProcessor().process(feedback_path, uuid4())
    assert feedback.response_count == 3
    assert feedback.overall_average_rating == 4.0


def test_mapping_and_validation_are_schema_aware(tmp_path: Path) -> None:
    source = tmp_path / "template.docx"
    document = Document()
    document.add_heading("Event Details", level=1)
    document.add_paragraph("Event Name: {{event_name}}")
    document.save(source)

    schema = TemplateAnalyzer().analyze(source, DocumentFormat.DOCX)
    source_ref = SourceReference(method=ProvenanceMethod.USER_EDIT)
    event_data = EventData(
        details={
            "event_name": EventDetail(
                key="event_name",
                value=TextValue(value="Regional Hackathon"),
                sources=[source_ref],
            )
        }
    )

    mapping = DeterministicMapper().map(schema, event_data)
    report = DeterministicValidator().validate(schema, event_data, mapping)

    assert not report.errors


def test_docx_renderer_preserves_template_and_replaces_placeholder(tmp_path: Path) -> None:
    source = tmp_path / "template.docx"
    document = Document()
    document.add_heading("Event Details", level=1)
    document.add_paragraph("Event Name: {{event_name}}")
    document.save(source)

    schema = TemplateAnalyzer().analyze(source, DocumentFormat.DOCX)
    source_ref = SourceReference(method=ProvenanceMethod.USER_EDIT)
    event_data = EventData(
        details={
            "event_name": EventDetail(
                key="event_name",
                value=TextValue(value="Regional Hackathon"),
                sources=[source_ref],
            )
        }
    )
    mapping = DeterministicMapper().map(schema, event_data)
    output = tmp_path / "draft.docx"

    DocxReportRenderer().render(
        template_path=source,
        output_path=output,
        schema=schema,
        event_data=event_data,
        mapping=mapping,
    )

    rendered = Document(output)
    assert "Regional Hackathon" in "\n".join(paragraph.text for paragraph in rendered.paragraphs)
