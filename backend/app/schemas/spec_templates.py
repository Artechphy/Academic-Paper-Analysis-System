"""Request and response models for specification templates."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator

DegreeLevel = Literal["bachelor", "master", "doctor", "course", "general"]
MAX_CONSTRAINTS = 10000


def is_publishable(degree_level: str) -> bool:
    """The checks follow one template, for master's theses (D-306, D-312). A copy keeps the degree of its source."""
    return degree_level == "master"


class TemplateCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=64)
    version: str = Field(default="1.0.0", min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=128)
    description: str | None = None
    is_active: bool = True
    manual_checklist: list[str] = Field(default_factory=list)
    agent_constraints: str = Field(default="", max_length=MAX_CONSTRAINTS)
    source_rule_set_id: UUID

    @field_validator("agent_constraints")
    @classmethod
    def clean_constraints(cls, value: str) -> str:
        if "\x00" in value:
            raise ValueError("约束说明含非法空字符")
        return value.strip()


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
    agent_constraints: str
    created_at: datetime
    updated_at: datetime

    @computed_field
    @property
    def publishable(self) -> bool:
        return is_publishable(self.degree_level)
