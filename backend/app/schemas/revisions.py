"""Rulebook entries and the annotated PDF export request."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat

PageMode = Literal["issues_only", "full"]


class AnchorLocation(BaseModel):
    page: int | None = None
    paragraph_index: int | None = None
    bbox: Annotated[list[FiniteFloat], Field(min_length=4, max_length=4)] | None = None
    excerpt: str | None = None


class RulebookEntry(BaseModel):
    rule_code: str
    rule_name: str
    category: str
    severity: Literal["error", "warning"]
    scope: Literal["global", "cluster", "point"]
    status: Literal["open", "fixed", "ignored"]
    total_count: int
    original_count: int
    expected: str
    actual_summary: str
    guidance: str
    bubble_note: str
    can_auto_fix: bool
    affected_paragraphs: list[int]
    affected_pages: list[int]
    representative_anchors: list[AnchorLocation]


class AnnotatedPdfExportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    page_mode: PageMode = "issues_only"
