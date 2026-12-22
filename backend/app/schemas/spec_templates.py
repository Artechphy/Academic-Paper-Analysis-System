"""Request and response models for specification templates."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

DegreeLevel = Literal["bachelor", "master", "doctor", "course", "general"]


class TemplateCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=64)
    version: str = Field(default="1.0.0", min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=128)
    description: str | None = None
    degree_level: DegreeLevel = "master"
    is_active: bool = True
    manual_checklist: list[str] = Field(default_factory=list)
    source_rule_set_id: UUID | None = None


class TemplateResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    code: str
    version: str
    name: str
    description: str | None
    degree_level: DegreeLevel
    is_default: bool
    is_active: bool
    manual_checklist: list[str]
    created_at: datetime
    updated_at: datetime
