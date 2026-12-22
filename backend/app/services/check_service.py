"""Rule queries and check-result ordering shared by the workspace APIs."""

from uuid import UUID

from sqlalchemy import select

from app.db.models import CheckViolation, RuleItem
from app.schemas.checks import IRSummary
from app.schemas.ir import DocumentIR


def rule_items_query(rule_set_id: UUID):
    return (
        select(RuleItem)
        .where(RuleItem.rule_set_id == rule_set_id)
        .order_by(RuleItem.sort_order, RuleItem.rule_code)
    )


def _ir_summary(snapshot: dict | None) -> IRSummary | None:
    if snapshot is None:
        return None
    document = DocumentIR.model_validate(snapshot)
    return IRSummary.model_validate(
        document.model_dump(
            include={"page_count", "stats", "sections", "capabilities", "is_image_only_pdf"}
        )
    )


def _violation_order(violation: CheckViolation):
    page = violation.location.get("page")
    index = violation.location.get("paragraph_index")
    return (page is not None, page or 0, index is not None, index or 0,
            0 if violation.severity == "error" else 1, violation.rule_code, str(violation.id))
