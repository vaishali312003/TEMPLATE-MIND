"""Content extraction and normalization for the four MVP content types."""

from datetime import date
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pandas as pd  # type: ignore[import-untyped]
from PIL import Image

from app.core.errors import UnprocessableContentError
from app.domain.enums import (
    FileRole,
    ProvenanceMethod,
)
from app.domain.event_data import (
    ActivityImage,
    AttendanceColumn,
    AttendanceData,
    AttendanceStatistics,
    EventData,
    EventDetail,
    FeedbackData,
    FieldValue,
    ImageData,
    ParticipantRecord,
    RatingQuestionStatistics,
    TextValue,
)
from app.domain.provenance import SourceReference
from app.storage.base import ObjectStorage


class AttendanceProcessor:
    def process(
        self,
        path: Path,
        file_id: UUID,
        present_column: str | None = None,
    ) -> AttendanceData:
        try:
            suffix = path.suffix.lower()
            frame = pd.read_excel(path) if suffix in {".xlsx", ".xls"} else pd.read_csv(path)
        except Exception as error:
            raise UnprocessableContentError("The attendance file could not be read.") from error
        if frame.empty:
            raise UnprocessableContentError("The attendance file contains no participant rows.")

        frame = frame.where(pd.notna(frame), None)
        normalized_columns: list[AttendanceColumn] = []
        key_map: dict[str, str] = {}
        for index, raw_header in enumerate(frame.columns):
            header = str(raw_header).strip() or f"Column {index + 1}"
            key = "".join(char.lower() if char.isalnum() else "_" for char in header)
            key = "_".join(filter(None, key.split("_"))) or f"column_{index + 1}"
            base = key
            suffix_index = 2
            while key in key_map:
                key = f"{base}_{suffix_index}"
                suffix_index += 1
            key_map[key] = str(raw_header)
            normalized_columns.append(AttendanceColumn(key=key, header=header))

        records: list[ParticipantRecord] = []
        present_count: int | None = None
        for row_number, (_, row) in enumerate(frame.iterrows(), start=1):
            values: dict[str, str | None] = {}
            for column in normalized_columns:
                raw_value = row[key_map.get(column.key, column.header)]
                values[column.key] = None if raw_value is None else str(raw_value)

            present_value = None
            if present_column:
                matching = next(
                    (column for column in normalized_columns if column.header.lower() == present_column.lower()),
                    None,
                )
                if matching:
                    present_value = values.get(matching.key)
            present: bool | None = None
            if present_value is not None:
                text = str(present_value).strip().lower()
                if text in {"yes", "y", "true", "present", "1", "p", "attended"}:
                    present = True
                elif text in {"no", "n", "false", "absent", "0", "a", "missed"}:
                    present = False
            records.append(ParticipantRecord(row_number=row_number, values=values, present=present))

        if any(record.present is not None for record in records):
            present_count = sum(record.present is True for record in records)
            absent_count = sum(record.present is False for record in records)
        else:
            absent_count = None
        total = len(records)
        percentage = (present_count / total * 100) if present_count is not None and total else None
        statistics = AttendanceStatistics(
            total_participants=total,
            present_count=present_count,
            absent_count=absent_count,
            attendance_percentage=round(percentage, 2) if percentage is not None else None,
        )
        source = SourceReference(file_id=file_id, file_role=FileRole.ATTENDANCE, method=ProvenanceMethod.PARSED)
        return AttendanceData(columns=normalized_columns, records=records, statistics=statistics, sources=[source])


class FeedbackProcessor:
    def process(self, path: Path, file_id: UUID) -> FeedbackData:
        try:
            suffix = path.suffix.lower()
            frame = pd.read_excel(path) if suffix in {".xlsx", ".xls"} else pd.read_csv(path)
        except Exception as error:
            raise UnprocessableContentError("The feedback file could not be read.") from error
        if frame.empty:
            raise UnprocessableContentError("The feedback file contains no responses.")

        rating_questions: list[RatingQuestionStatistics] = []
        for raw_header in frame.columns:
            header = str(raw_header).strip()
            numeric = pd.to_numeric(frame[raw_header], errors="coerce").dropna()
            integers = [int(value) for value in numeric if float(value).is_integer()]
            if not integers:
                continue
            minimum = min(integers)
            maximum = max(integers)
            if minimum < 0 or maximum > 10:
                continue
            distribution: dict[int, int] = {}
            for value in integers:
                distribution[value] = distribution.get(value, 0) + 1
            response_count = len(integers)
            average = sum(value * count for value, count in distribution.items()) / response_count
            rating_questions.append(
                RatingQuestionStatistics(
                    question=header,
                    response_count=response_count,
                    average=round(average, 2),
                    minimum=minimum,
                    maximum=maximum,
                    distribution=distribution,
                )
            )

        overall = None
        if rating_questions:
            overall = round(
                sum(question.average * question.response_count for question in rating_questions)
                / sum(question.response_count for question in rating_questions),
                2,
            )
        source = SourceReference(file_id=file_id, file_role=FileRole.FEEDBACK, method=ProvenanceMethod.COMPUTED)
        return FeedbackData(
            response_count=len(frame),
            rating_questions=rating_questions,
            overall_average_rating=overall,
            summary=None,
            sources=[source],
        )


class ImageProcessor:
    def __init__(self, storage: ObjectStorage) -> None:
        self.storage = storage

    def process(
        self,
        images: list[tuple[UUID, bytes, str]],
        max_width: int = 1600,
        max_height: int = 1600,
    ) -> ImageData:
        processed: list[ActivityImage] = []
        for file_id, data, original_filename in images:
            try:
                from io import BytesIO

                with Image.open(BytesIO(data)) as image:
                    image.load()
                    processed_image = image.convert("RGB")
                    processed_image.thumbnail((max_width, max_height), Image.Resampling.LANCZOS)
                    from io import BytesIO

                    output = BytesIO()
                    processed_image.save(output, format="JPEG", quality=88, optimize=True)
                    width, height = processed_image.size
                    key = f"processed/images/{file_id}.jpg"
                    self.storage.put(key, output.getvalue())
            except Exception as error:
                raise UnprocessableContentError(
                    f"The image could not be processed: {original_filename}"
                ) from error
            source = SourceReference(file_id=file_id, file_role=FileRole.IMAGE, method=ProvenanceMethod.CLASSIFIED)
            processed.append(
                ActivityImage(
                    id=uuid4(),
                    file_id=file_id,
                    storage_key=key,
                    width_px=width,
                    height_px=height,
                    caption=None,
                    sources=[source],
                )
            )
        return ImageData(images=processed)


class EventDetailExtractor:
    def extract_json(
        self,
        payload: dict[str, Any],
        source: SourceReference,
    ) -> EventData:
        details: dict[str, EventDetail] = {}
        for raw_key, raw_value in payload.items():
            key = "".join(char.lower() if char.isalnum() else "_" for char in str(raw_key))
            key = "_".join(filter(None, key.split("_")))
            if not key or raw_value is None:
                continue
            text = str(raw_value).strip()
            if not text:
                continue
            detail_source = source
            value: FieldValue
            try:
                parsed_date = date.fromisoformat(text)
                from app.domain.event_data import DateValue

                value = DateValue(value=parsed_date)
            except ValueError:
                if text.isdigit():
                    from app.domain.event_data import IntegerValue

                    value = IntegerValue(value=int(text))
                else:
                    value = TextValue(value=text)
            details[key] = EventDetail(key=key, value=value, sources=[detail_source])
        return EventData(details=details)
