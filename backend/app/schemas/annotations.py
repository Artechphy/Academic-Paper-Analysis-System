"""Opinions and format problems drawn in the margin of the annotated PDF, and the export request."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat

PageMode = Literal["issues_only", "full"]


class AnchorLocation(BaseModel):
    page: int | None = None
    paragraph_index: int | None = None
    bbox: Annotated[list[FiniteFloat], Field(min_length=4, max_length=4)] | None = None
    excerpt: str | None = None


class MarginNote(BaseModel):
    author: Literal["mentor", "student", "check"]
    label: str = ""  # Heads the card of a format check. Opinions are headed by who wrote them.
    status: Literal["open", "awaiting_review", "closed"]
    title: str
    text: str
    anchor: AnchorLocation
    boxes: list[list[FiniteFloat]] = []  # Every place on the page that this card is about, each drawn with a frame.


class AnnotatedPdfExportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    page_mode: PageMode = "issues_only"
