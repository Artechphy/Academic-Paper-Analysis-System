"""Fixed format checks on one Word file. Reads the original bytes and writes nothing (ADR-010)."""
from app.format_check.checks import CHECKER_VERSION, TITLES, CheckResult, Issue, Status, check_docx

__all__ = ["CHECKER_VERSION", "CheckResult", "Issue", "Status", "TITLES", "check_docx"]
