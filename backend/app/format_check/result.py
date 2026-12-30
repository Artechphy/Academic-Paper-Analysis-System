"""What every check gives back."""
from dataclasses import dataclass, field
from enum import StrEnum


class Status(StrEnum):
    PASSED = "passed"
    ISSUES = "issues"
    NOT_APPLICABLE = "not_applicable"
    UNREADABLE = "unreadable"


@dataclass(frozen=True)
class Spot:
    """One place where something is wrong."""
    message: str
    evidence: tuple[str, ...]  # Words from the paper that prove it.
    section: str  # The nearest heading.
    paragraph_index: int | None  # None when it is not about one paragraph, such as a page header.
    word_section: int | None = None  # For a page header and the like: the section of the Word file that has it.
    part: str | None = None  # What it is about in that section: header, footer or page.

    @property
    def order(self):
        return self.paragraph_index is None, self.paragraph_index or 0, self.word_section or 0


@dataclass(frozen=True)
class Issue:
    """All places with the same kind of error (D-202, D-215)."""
    kind: str
    spots: tuple[Spot, ...]


@dataclass
class CheckResult:
    check: str
    title: str
    status: Status
    reason: str | None = None  # Why it was not checked, or which part was not.
    issues: list[Issue] = field(default_factory=list)


class NotChecked(Exception):
    def __init__(self, status, reason):
        super().__init__(reason)
        self.status, self.reason = status, reason


def skip(reason):
    raise NotChecked(Status.NOT_APPLICABLE, reason)


def unread(reason):
    raise NotChecked(Status.UNREADABLE, reason)
