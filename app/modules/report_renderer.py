"""Deterministic DOCX rendering; AI mapping never writes document bytes directly."""

from collections.abc import Sequence
from pathlib import Path
from shutil import copy2

from docx import Document
from docx.text.paragraph import Paragraph

from app.core.errors import RenderingError
from app.domain.event_data import EventData
from app.domain.mapping import FieldAssignment, MappingResult
from app.domain.template_schema import TemplateSchema


class DocxReportRenderer:
    def render(
        self,
        *,
        template_path: Path,
        output_path: Path,
        schema: TemplateSchema,
        event_data: EventData,
        mapping: MappingResult,
        image_paths: dict[str, Path] | None = None,
    ) -> None:
        try:
            copy2(template_path, output_path)
            document = Document(str(output_path))

            for assignment in mapping.document_field_assignments:
                value = self._single_value(assignment.field_key, assignment, event_data)
                self._replace_placeholders(document.paragraphs, assignment.field_key, value)
                for table in document.tables:
                    for row in table.rows:
                        for cell in row.cells:
                            self._replace_placeholders(cell.paragraphs, assignment.field_key, value)

            for doc_section in document.sections:
                for paragraph in doc_section.header.paragraphs + doc_section.footer.paragraphs:
                    for assignment in mapping.document_field_assignments:
                        value = self._single_value(assignment.field_key, assignment, event_data)
                        self._replace_placeholders([paragraph], assignment.field_key, value)

            section_assignments = {item.section_id: item for item in mapping.sections}
            for template_section in schema.document.sections:
                section_mapping = section_assignments.get(template_section.id)
                heading = template_section.heading
                if section_mapping:
                    for assignment in section_mapping.field_assignments:
                        value = self._single_value(assignment.field_key, assignment, event_data)
                        self._replace_placeholders(document.paragraphs, assignment.field_key, value)
                        for table in document.tables:
                            for row in table.rows:
                                for cell in row.cells:
                                    self._replace_placeholders(cell.paragraphs, assignment.field_key, value)

                if heading:
                    target_heading = next((paragraph for paragraph in document.paragraphs if heading.lower() in paragraph.text.lower()), None)
                    if target_heading:
                        if event_data.attendance and template_section.semantic_type.value == "attendance":
                            table_data = event_data.attendance
                            table = document.add_table(rows=1, cols=len(table_data.columns))
                            table.style = (
                                template_section.table.style_name
                                if template_section.table and template_section.table.style_name
                                else "Table Grid"
                            )
                            for index, column in enumerate(table_data.columns):
                                table.cell(0, index).text = column.header
                            for record in table_data.records:
                                row = table.add_row()
                                for index, column in enumerate(table_data.columns):
                                    row.cells[index].text = record.values.get(column.key) or ""
                            if target_heading:
                                target_heading._p.addnext(table._tbl)

                        if event_data.images and template_section.semantic_type.value == "activity_images":
                            image_paths = image_paths or {}
                            for image in event_data.images.images:
                                try:
                                    image_path = image_paths.get(str(image.id))
                                    if image_path is not None:
                                        image_paragraph = document.add_paragraph()
                                        image_paragraph.add_run().add_picture(str(image_path), width=None)
                                        if target_heading:
                                            target_heading._p.addnext(image_paragraph._p)
                                except Exception as error:
                                    raise RenderingError("An activity image could not be inserted.") from error

                        if event_data.feedback and template_section.semantic_type.value == "feedback":
                            feedback = event_data.feedback
                            paragraph = document.add_paragraph()
                            if feedback.overall_average_rating is not None:
                                paragraph.add_run(f"Overall average rating: {feedback.overall_average_rating:.2f}").bold = True
                            if feedback.summary:
                                summary_paragraph = document.add_paragraph(feedback.summary.overview)
                                if target_heading:
                                    target_heading._p.addnext(summary_paragraph._p)

            document.save(str(output_path))
        except Exception as error:
            raise RenderingError("The DOCX report could not be rendered.") from error

    def _single_value(
        self,
        field_key: str,
        assignment: FieldAssignment,
        event_data: EventData,
    ) -> str:
        source = assignment.source
        if source.kind.value == "detail" and source.detail_key is not None:
            detail = event_data.details.get(source.detail_key)
            if detail:
                if detail.value.kind == "date_range":
                    return f"{detail.value.start.isoformat()} to {detail.value.end.isoformat()}"
                return str(detail.value.value)
        if source.statistic:
            if event_data.attendance:
                statistics = event_data.attendance.statistics
                value = getattr(statistics, source.statistic.value, None)
                if value is not None:
                    return str(value)
            if event_data.feedback:
                if source.statistic.value == "feedback_response_count":
                    return str(event_data.feedback.response_count)
                if source.statistic.value == "overall_average_rating" and event_data.feedback.overall_average_rating is not None:
                    return str(event_data.feedback.overall_average_rating)
        return ""

    def _replace_placeholders(self, paragraphs: Sequence[Paragraph], field_key: str, value: str) -> None:
        if not value:
            return
        candidates = ("{{" + field_key + "}}", "{" + field_key + "}")
        for paragraph in paragraphs:
            text = paragraph.text
            replaced = text
            for candidate in candidates:
                replaced = replaced.replace(candidate, value)
            if replaced != text:
                paragraph.text = replaced
