"""API models for check findings and the parsed document summary."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.engine.evaluator import Violation
from app.schemas.ir import DetectedSectionIR, DocumentStatsIR


class IRSummary(BaseModel):
    page_count: int
    stats: DocumentStatsIR
    sections: list[DetectedSectionIR]
    capabilities: dict[str, bool]
    is_image_only_pdf: bool


class ViolationResponse(Violation):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
