"""Deterministic semantic mapping and validation for existing Pydantic models."""

from app.domain.enums import (
    ColumnSourceKind,
    ContentSourceKind,
    SemanticType,
    StatisticKey,
    ValidationCode,
    ValidationOrigin,
    ValidationSeverity,
)
from app.domain.event_data import EventData
from app.domain.mapping import (
    ColumnAssignment,
    ContentReference,
    FieldAssignment,
    MappingResult,
    SectionMapping,
)
from app.domain.template_schema import TemplateSchema
from app.domain.validation import ValidationIssue, ValidationReport


class DeterministicMapper:
    def map(self, schema: TemplateSchema, event_data: EventData) -> MappingResult:
        document_assignments: list[FieldAssignment] = []
        for field in schema.document.fields:
            assignment = self._map_field(field.key, field.label, event_data)
            if assignment:
                document_assignments.append(assignment)

        section_mappings: list[SectionMapping] = []
        for section in schema.document.sections:
            field_assignments: list[FieldAssignment] = []
            content: list[ContentReference] = []
            column_assignments: list[ColumnAssignment] = []

            if section.semantic_type in {SemanticType.EVENT_DETAILS, SemanticType.OBJECTIVES}:
                for field in section.fields:
                    assignment = self._map_field(field.key, field.label, event_data)
                    if assignment:
                        field_assignments.append(assignment)

            if section.semantic_type is SemanticType.ATTENDANCE and event_data.attendance:
                content.append(ContentReference(kind=ContentSourceKind.ATTENDANCE_TABLE))
                content.append(ContentReference(kind=ContentSourceKind.ATTENDANCE_STATISTICS, statistic=StatisticKey.TOTAL_PARTICIPANTS))
                for field in section.fields:
                    key = field.key.lower()
                    statistic = {
                        "total_participants": StatisticKey.TOTAL_PARTICIPANTS,
                        "present_count": StatisticKey.PRESENT_COUNT,
                        "absent_count": StatisticKey.ABSENT_COUNT,
                        "attendance_percentage": StatisticKey.ATTENDANCE_PERCENTAGE,
                    }.get(key)
                    if statistic:
                        field_assignments.append(
                            FieldAssignment(
                                field_key=field.key,
                                source=ContentReference(kind=ContentSourceKind.ATTENDANCE_STATISTICS, statistic=statistic),
                                confidence=1.0,
                                rationale="Calculated from the attendance source",
                            )
                        )
                if section.table:
                    for index, column in enumerate(section.table.columns):
                        if column.key:
                            matching = next(
                                (attendance for attendance in event_data.attendance.columns if attendance.key == column.key),
                                None,
                            )
                            if matching:
                                column_assignments.append(
                                    ColumnAssignment(template_column_index=index, source_kind=ColumnSourceKind.ATTENDANCE_COLUMN, attendance_column_key=matching.key)
                                )

            if section.semantic_type is SemanticType.ACTIVITY_IMAGES and event_data.images:
                content.append(ContentReference(kind=ContentSourceKind.IMAGES))

            if section.semantic_type is SemanticType.FEEDBACK and event_data.feedback:
                    content.append(ContentReference(kind=ContentSourceKind.FEEDBACK_STATISTICS, statistic=StatisticKey.FEEDBACK_RESPONSE_COUNT))
                    if event_data.feedback.summary:
                        content.append(ContentReference(kind=ContentSourceKind.FEEDBACK_SUMMARY))

            confidence = 1.0 if field_assignments or content or column_assignments else 0.0
            section_mappings.append(
                SectionMapping(
                    section_id=section.id,
                    content=content,
                    field_assignments=field_assignments,
                    column_assignments=column_assignments,
                    confidence=confidence,
                )
            )
        return MappingResult(document_field_assignments=document_assignments, sections=section_mappings)

    def _map_field(self, field_key: str, label: str, event_data: EventData) -> FieldAssignment | None:
        candidates = {field_key.lower(), label.lower().replace(" ", "_")}
        for detail_key, detail in event_data.details.items():
            if detail_key.lower() in candidates or (detail.label and detail.label.lower() in candidates):
                return FieldAssignment(
                    field_key=field_key,
                    source=ContentReference(kind=ContentSourceKind.DETAIL, detail_key=detail_key),
                    confidence=1.0,
                    rationale="Exact key or label match",
                )
        return None


class DeterministicValidator:
    def validate(self, schema: TemplateSchema, event_data: EventData, mapping: MappingResult) -> ValidationReport:
        issues: list[ValidationIssue] = []
        mapped_document = {assignment.field_key for assignment in mapping.document_field_assignments}
        for field in schema.document.fields:
            if field.required and field.key not in mapped_document:
                issues.append(self._missing_field("document", field.key))

        mapped_sections = {section.section_id: section for section in mapping.sections}
        for section in schema.document.sections:
            section_mapping = mapped_sections.get(section.id)
            if section.required and (section_mapping is None or (not section_mapping.content and not section_mapping.field_assignments and not section_mapping.column_assignments)):
                issues.append(
                    ValidationIssue(
                        code=ValidationCode.MISSING_SECTION_CONTENT,
                        severity=ValidationSeverity.ERROR,
                        origin=ValidationOrigin.RULE,
                        message=f"Required section '{section.id}' has no mapped content.",
                        section_id=section.id,
                    )
                )
            for field in section.fields:
                mapped = section_mapping.field_assignments if section_mapping else []
                if field.required and field.key not in {assignment.field_key for assignment in mapped}:
                    issues.append(self._missing_field(section.id, field.key))

            if section.semantic_type is SemanticType.ATTENDANCE and event_data.attendance is None:
                    issues.append(
                        ValidationIssue(code=ValidationCode.MISSING_SECTION_CONTENT, severity=ValidationSeverity.ERROR, origin=ValidationOrigin.RULE, message="Attendance section requires attendance data.", section_id=section.id)
                    )
            if section.semantic_type is SemanticType.ACTIVITY_IMAGES and (
                not event_data.images or not event_data.images.images
            ):
                    issues.append(
                        ValidationIssue(code=ValidationCode.MISSING_SECTION_CONTENT, severity=ValidationSeverity.ERROR, origin=ValidationOrigin.RULE, message="Activity image section has no available images.", section_id=section.id)
                    )
            if section.semantic_type is SemanticType.FEEDBACK and event_data.feedback is None:
                    issues.append(
                        ValidationIssue(code=ValidationCode.MISSING_SECTION_CONTENT, severity=ValidationSeverity.ERROR, origin=ValidationOrigin.RULE, message="Feedback section has no feedback data.", section_id=section.id)
                    )
        return ValidationReport(issues=issues)

    def _missing_field(self, section_id: str, field_key: str) -> ValidationIssue:
        return ValidationIssue(
            code=ValidationCode.MISSING_REQUIRED_FIELD,
            severity=ValidationSeverity.ERROR,
            origin=ValidationOrigin.RULE,
            message=f"Required field '{field_key}' is missing.",
            section_id=section_id if section_id != "document" else None,
            field_key=field_key,
        )
