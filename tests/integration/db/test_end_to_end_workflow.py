"""Real DOCX MVP workflow verification with PostgreSQL and local storage."""

from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from docx import Document
from PIL import Image

from app.core.errors import InvalidStateError, LibreOfficeError
from app.db.repositories import (
    EventDataRepository,
    EventSubmissionRepository,
    ProvenanceRepository,
    ReportRepository,
    TemplateRepository,
    TemplateSchemaRepository,
    UploadedFileRepository,
)
from app.domain.enums import (
    DocumentFormat,
    FileRole,
    ProcessingStatus,
    ProvenanceMethod,
    ReportStatus,
)
from app.domain.event_data import EventData, EventDetail, TextValue
from app.domain.provenance import SourceReference
from app.integrations.libreoffice import LibreOfficeConverter
from app.modules.content_extraction import (
    AttendanceProcessor,
    FeedbackProcessor,
    ImageProcessor,
)
from app.modules.doc_processing import TemplateAnalyzer
from app.modules.mapping_validation import DeterministicMapper, DeterministicValidator
from app.modules.report_renderer import DocxReportRenderer
from app.storage.local import LocalObjectStorage

pytestmark = pytest.mark.integration


def test_real_docx_workflow_persists_lifecycle_review_and_provenance(
    session,
) -> None:
    with TemporaryDirectory(prefix="template-mind-e2e-") as directory:
        root = Path(directory)
        storage = LocalObjectStorage(root / "storage")

        template_path = root / "template.docx"
        template_document = Document()
        template_document.add_heading("Event Details", level=1)
        template_document.add_paragraph("Event Name: {{event_name}}")
        template_document.add_heading("Attendance", level=1)
        template_document.add_table(rows=1, cols=2)
        template_document.add_heading("Activity Images", level=1)
        template_document.add_heading("Feedback", level=1)
        template_document.save(template_path)
        template_bytes = template_path.read_bytes()
        template_digest = sha256(template_bytes).digest()

        template_key = "templates/real-template.docx"
        storage.put(template_key, template_bytes)

        files = UploadedFileRepository(session)
        template_file = files.add(
            role=FileRole.TEMPLATE,
            submission_id=None,
            original_filename="template.docx",
            extension="docx",
            size_bytes=len(template_bytes),
            sha256=sha256(template_bytes).hexdigest(),
            storage_key=template_key,
        )
        templates = TemplateRepository(session)
        template = templates.create(
            name="Real Activity Report",
            source_format=DocumentFormat.DOCX,
            file_id=template_file.id,
        )
        templates.mark_processing(template.id)

        schema = TemplateAnalyzer().analyze(template_path, DocumentFormat.DOCX)
        schema_record = TemplateSchemaRepository(session).add_version(
            template_id=template.id,
            definition=schema,
        )
        templates.mark_completed(template.id)

        submission = EventSubmissionRepository(session).create()

        attendance_path = root / "attendance.csv"
        attendance_path.write_text("Name,Present\nAyes,yes\nBbee,no\nCee,yes\n", encoding="utf-8")
        attendance_bytes = attendance_path.read_bytes()
        attendance_key = f"uploads/attendance/{submission.id}.csv"
        storage.put(attendance_key, attendance_bytes)
        attendance_file = files.add(
            role=FileRole.ATTENDANCE,
            submission_id=submission.id,
            original_filename="attendance.csv",
            extension="csv",
            size_bytes=len(attendance_bytes),
            sha256=sha256(attendance_bytes).hexdigest(),
            storage_key=attendance_key,
        )
        attendance = AttendanceProcessor().process(attendance_path, attendance_file.id, "Present")

        feedback_path = root / "feedback.csv"
        feedback_path.write_text("Rating,Comment\n5,Excellent\n4,Useful\n3,Average\n", encoding="utf-8")
        feedback_bytes = feedback_path.read_bytes()
        feedback_key = f"uploads/feedback/{submission.id}.csv"
        storage.put(feedback_key, feedback_bytes)
        feedback_file = files.add(
            role=FileRole.FEEDBACK,
            submission_id=submission.id,
            original_filename="feedback.csv",
            extension="csv",
            size_bytes=len(feedback_bytes),
            sha256=sha256(feedback_bytes).hexdigest(),
            storage_key=feedback_key,
        )
        feedback = FeedbackProcessor().process(feedback_path, feedback_file.id)

        event_document = files.add(
            role=FileRole.EVENT_DOCUMENT,
            submission_id=submission.id,
            original_filename="event.txt",
            extension="txt",
            size_bytes=23,
            sha256=sha256(b"Regional Hackathon").hexdigest(),
            storage_key=f"uploads/event_document/{submission.id}.txt",
        )
        event_source = SourceReference(
            file_id=event_document.id,
            file_role=FileRole.EVENT_DOCUMENT,
            method=ProvenanceMethod.EXTRACTED,
        )

        png = BytesIO()
        Image.new("RGB", (800, 600), color=(30, 140, 90)).save(png, format="PNG")
        image_bytes = png.getvalue()
        image_key = f"uploads/image/{submission.id}.png"
        storage.put(image_key, image_bytes)
        image_file = files.add(
            role=FileRole.IMAGE,
            submission_id=submission.id,
            original_filename="activity.png",
            extension="png",
            size_bytes=len(image_bytes),
            sha256=sha256(image_bytes).hexdigest(),
            storage_key=image_key,
        )
        images = ImageProcessor(storage).process([(image_file.id, image_bytes, "activity.png")])

        event_data = EventData(
            details={
                "event_name": EventDetail(
                    key="event_name",
                    label="Event Name",
                    value=TextValue(value="Regional Hackathon"),
                    sources=[event_source],
                )
            },
            attendance=attendance,
            images=images,
            feedback=feedback,
        )
        EventDataRepository(session).upsert(submission_id=submission.id, data=event_data)

        mapping = DeterministicMapper().map(schema, event_data)
        validation = DeterministicValidator().validate(schema, event_data, mapping)

        report = ReportRepository(session).create(
            template_id=template.id,
            template_schema_id=schema_record.id,
            submission_id=submission.id,
        )

        draft_docx_path = root / "draft.docx"
        image_paths = {
            str(image.id): root / f"image-{image.id}.jpg"
            for image in event_data.images.images
        }
        for image in event_data.images.images:
            image_paths[str(image.id)].write_bytes(storage.get(image.storage_key))

        DocxReportRenderer().render(
            template_path=template_path,
            output_path=draft_docx_path,
            schema=schema,
            event_data=event_data,
            mapping=mapping,
            image_paths=image_paths,
        )
        draft_key = f"reports/{report.id}/draft.docx"
        storage.put(draft_key, draft_docx_path.read_bytes())

        ReportRepository(session).mark_draft(
            report.id,
            mapping=mapping,
            event_data=event_data,
            validation=validation,
            draft_docx_key=draft_key,
            draft_pdf_key=None,
            generation_duration_ms=42,
        )

        provenance_entries = []
        for detail_key, detail in event_data.details.items():
            from app.domain.provenance import FieldProvenance, event_detail_path

            provenance_entries.append(
                FieldProvenance(field_path=event_detail_path(detail_key), sources=list(detail.sources))
            )
        ProvenanceRepository(session).replace_for_report(report.id, provenance_entries)

        corrected = event_data.model_copy(deep=True)
        corrected.details["event_name"].value = TextValue(value="Reviewed Regional Hackathon")
        corrected.details["event_name"].sources = [
            SourceReference(method=ProvenanceMethod.USER_EDIT)
        ]
        remapped = DeterministicMapper().map(schema, corrected)
        revalidated = DeterministicValidator().validate(schema, corrected, remapped)
        review_key = f"reports/{report.id}/draft-reviewed.docx"

        review_path = root / "draft-reviewed.docx"
        DocxReportRenderer().render(
            template_path=template_path,
            output_path=review_path,
            schema=schema,
            event_data=corrected,
            mapping=remapped,
            image_paths=image_paths,
        )
        storage.put(review_key, review_path.read_bytes())
        ReportRepository(session).save_review(
            report.id,
            event_data=corrected,
            validation=revalidated,
            draft_docx_key=review_key,
            draft_pdf_key=None,
            mapping=remapped,
        )
        from app.domain.provenance import FieldProvenance, event_detail_path

        ProvenanceRepository(session).replace_for_report(
            report.id,
            [
                FieldProvenance(
                    field_path=event_detail_path("event_name"),
                    sources=list(corrected.details["event_name"].sources),
                )
            ],
        )

        rendered = Document(review_path)
        rendered_text = "\n".join(paragraph.text for paragraph in rendered.paragraphs)
        assert "Reviewed Regional Hackathon" in rendered_text

        session.expire_all()
        loaded = ReportRepository(session).require(report.id)
        assert loaded.status is ReportStatus.DRAFT
        assert loaded.event_data.details["event_name"].value.value == "Reviewed Regional Hackathon"

        review_provenance = ProvenanceRepository(session).get_for_field(
            report.id, "details.event_name"
        )
        assert review_provenance is not None
        assert review_provenance.sources[0].method is ProvenanceMethod.USER_EDIT

        with pytest.raises(InvalidStateError):
            ReportRepository(session).mark_exported(
                report.id,
                final_docx_key=f"reports/{report.id}/final.docx",
                final_pdf_key=None,
            )

        ReportRepository(session).approve(report.id)
        final_docx_key = f"reports/{report.id}/final.docx"
        storage.put(final_docx_key, storage.get(review_key))
        exported = ReportRepository(session).mark_exported(
            report.id,
            final_docx_key=final_docx_key,
            final_pdf_key=None,
        )
        assert exported.status is ReportStatus.EXPORTED
        assert templates.require(template.id).status is ProcessingStatus.COMPLETED
        assert sha256(storage.get(template_key)).digest() == template_digest
        assert storage.get(final_docx_key).startswith(b"PK")


def test_missing_pdf_dependency_is_reported_without_fake_success() -> None:
    converter = LibreOfficeConverter(binary_path="definitely-missing-soffice", timeout_seconds=1)
    with TemporaryDirectory(prefix="template-mind-pdf-") as directory:
        work = Path(directory)
        source = work / "missing.docx"
        source.write_bytes(b"not a real DOCX")
        with pytest.raises(LibreOfficeError):
            converter.convert_docx_to_pdf(source, work)
