"""Authoritative multi-reviewer consensus aggregation & arbitration dispute evaluation (ADR-007@v1)."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime
import math
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import FinalReview, FormalSubmission, ReviewAssignment, ReviewRound, User

CONSENSUS_STATUS_LABELS: dict[str, str] = {
    "not_applicable": "单评委直评",
    "pending": "多评委评审中",
    "agreed": "已达共识",
    "disputed": "分歧待仲裁",
    "arbitrated": "仲裁已定稿",
}

VERDICT_LABELS_ZH: dict[str, str] = {
    "approved": "通过",
    "revision_requested": "退回修改",
    "rejected": "不通过",
}

ROUND_MODE_LABELS_ZH: dict[str, str] = {
    "mentor_default": "导师直评",
    "single_blind": "单盲抽签",
    "double_blind": "双盲抽签",
    "arbitration": "分歧仲裁",
}

VERDICT_SEVERITY_ORDER = {"rejected": 0, "revision_requested": 1, "approved": 2}


def validate_consensus_policy(raw: dict[str, Any] | None) -> dict[str, Any]:
    """Validate and normalize review_rounds.consensus_policy JSONB payload."""
    if not raw:
        return {"mode": "unanimous"}
    if not isinstance(raw, dict):
        raise ValueError("共识策略必须为 JSON 对象")

    allowed_keys = {"mode", "max_score_spread", "target_submission_ids"}
    unknown = set(raw.keys()) - allowed_keys
    if unknown:
        raise ValueError(f"共识策略包含不支持的字段：{', '.join(sorted(unknown))}")

    mode = raw.get("mode", "unanimous")
    if mode != "unanimous":
        raise ValueError("当前共识策略 mode 仅支持 unanimous")

    normalized: dict[str, Any] = {"mode": "unanimous"}

    if "max_score_spread" in raw and raw["max_score_spread"] is not None:
        spread = raw["max_score_spread"]
        if isinstance(spread, bool) or not isinstance(spread, (int, float)):
            raise ValueError("分差阈值 max_score_spread 必须为数值")
        spread_f = float(spread)
        if not math.isfinite(spread_f) or spread_f <= 0 or spread_f > 100:
            raise ValueError("分差阈值 max_score_spread 须在 (0, 100] 范围内")
        normalized["max_score_spread"] = round(spread_f, 2)

    if "target_submission_ids" in raw and raw["target_submission_ids"] is not None:
        raw_targets = raw["target_submission_ids"]
        if not isinstance(raw_targets, list):
            raise ValueError("target_submission_ids 必须为数组")
        cleaned_targets: list[str] = []
        seen: set[str] = set()
        for item in raw_targets:
            try:
                uid = str(UUID(str(item)))
            except (TypeError, ValueError) as exc:
                raise ValueError("target_submission_ids 包含非法 UUID") from exc
            if uid not in seen:
                seen.add(uid)
                cleaned_targets.append(uid)
        normalized["target_submission_ids"] = cleaned_targets

    return normalized


def _format_score(score: float | None) -> str:
    if score is None:
        return ""
    return f"{score:g}"


def format_reviewer_summary(breakdown: list[dict[str, Any]]) -> str:
    """Format compact single-line reviewer breakdown summary for secretary dashboard & export."""
    if not breakdown:
        return ""
    base_parts: list[str] = []
    arb_parts: list[str] = []
    for item in breakdown:
        name = item.get("reviewer_name") or item.get("blind_code") or "评委"
        status = item.get("status")
        if status == "submitted" and item.get("verdict"):
            verdict_zh = VERDICT_LABELS_ZH.get(str(item["verdict"]), str(item["verdict"]))
            score_s = _format_score(item.get("weighted_score"))
            piece = f"{name}:{verdict_zh}({score_s})" if score_s else f"{name}:{verdict_zh}"
        elif status == "in_progress":
            piece = f"{name}:评审中"
        else:
            piece = f"{name}:待评"
        if item.get("round_mode") == "arbitration":
            arb_parts.append(f"仲裁·{piece}")
        else:
            base_parts.append(piece)
    base_text = " / ".join(base_parts)
    if arb_parts:
        arb_text = " / ".join(arb_parts)
        return f"{base_text} ｜ {arb_text}" if base_text else arb_text
    return base_text


def _evaluate_from_records(
    *,
    submission_id: UUID,
    workspace_id: UUID | None,
    round_entries: list[tuple[ReviewRound, ReviewAssignment, FinalReview | None]],
    user_names: dict[UUID, str],
) -> dict[str, Any]:
    """Pure deterministic consensus evaluator from loaded round/assignment/review records."""
    if not round_entries:
        return {
            "submission_id": str(submission_id),
            "workspace_id": str(workspace_id) if workspace_id else None,
            "round_no": None,
            "round_mode": None,
            "effective_reviewer_count": 0,
            "submitted_review_count": 0,
            "has_in_progress_draft": False,
            "consensus_status": "not_applicable",
            "dispute_reason": None,
            "score_spread": None,
            "arbitration_triggered": False,
            "arbitration_round_no": None,
            "final_verdict": None,
            "final_weighted_score": None,
            "finalized_at": None,
            "reviewer_breakdown": [],
            "reviewer_summary": "",
        }

    # Group active (non-recused) entries by round
    by_round: dict[UUID, list[tuple[ReviewRound, ReviewAssignment, FinalReview | None]]] = defaultdict(list)
    round_objs: dict[UUID, ReviewRound] = {}
    for rr, assign, rev in round_entries:
        if assign.status == "recused":
            continue
        by_round[rr.id].append((rr, assign, rev))
        round_objs[rr.id] = rr

    if not by_round:
        return {
            "submission_id": str(submission_id),
            "workspace_id": str(workspace_id) if workspace_id else None,
            "round_no": None,
            "round_mode": None,
            "effective_reviewer_count": 0,
            "submitted_review_count": 0,
            "has_in_progress_draft": False,
            "consensus_status": "not_applicable",
            "dispute_reason": None,
            "score_spread": None,
            "arbitration_triggered": False,
            "arbitration_round_no": None,
            "final_verdict": None,
            "final_weighted_score": None,
            "finalized_at": None,
            "reviewer_breakdown": [],
            "reviewer_summary": "",
        }

    non_arb_rounds = sorted(
        [r for r in round_objs.values() if r.mode != "arbitration"],
        key=lambda r: r.round_no,
        reverse=True,
    )
    arb_rounds = sorted(
        [r for r in round_objs.values() if r.mode == "arbitration"],
        key=lambda r: r.round_no,
        reverse=True,
    )

    base_round = non_arb_rounds[0] if non_arb_rounds else None
    arb_round = arb_rounds[0] if arb_rounds else None
    # Only consider arbitration rounds that came after base_round (if base_round exists)
    if base_round is not None and arb_round is not None and arb_round.round_no < base_round.round_no:
        arb_round = None

    active_rounds: list[ReviewRound] = []
    if base_round is not None:
        active_rounds.append(base_round)
    if arb_round is not None:
        active_rounds.append(arb_round)

    breakdown: list[dict[str, Any]] = []
    has_in_progress = False
    for rr in active_rounds:
        entries = sorted(
            by_round[rr.id],
            key=lambda tup: (tup[1].blind_code, tup[1].assigned_at),
        )
        for _, assign, rev in entries:
            is_submitted = rev is not None and rev.status == "submitted"
            if (rev is not None and rev.status == "draft") or assign.status == "in_progress":
                has_in_progress = True
            breakdown.append({
                "round_no": rr.round_no,
                "round_mode": rr.mode,
                "assignment_id": str(assign.id),
                "blind_code": assign.blind_code,
                "reviewer_id": str(assign.reviewer_id),
                "reviewer_name": user_names.get(assign.reviewer_id, "未命名导师"),
                "status": "submitted" if is_submitted else ("in_progress" if assign.status == "in_progress" or (rev is not None and rev.status == "draft") else "assigned"),
                "verdict": rev.verdict if is_submitted else None,
                "weighted_score": float(rev.weighted_score) if (is_submitted and rev.weighted_score is not None) else None,
                "comment": rev.comment if is_submitted else None,
                "submitted_at": rev.submitted_at.isoformat() if (is_submitted and rev.submitted_at) else None,
            })

    base_entries = by_round[base_round.id] if base_round is not None else []
    arb_entries = by_round[arb_round.id] if arb_round is not None else []

    base_submitted = [rev for _, _, rev in base_entries if rev is not None and rev.status == "submitted"]
    arb_submitted = [rev for _, _, rev in arb_entries if rev is not None and rev.status == "submitted"]

    effective_count = len(base_entries) + len(arb_entries)
    submitted_count = len(base_submitted) + len(arb_submitted)

    current_round = arb_round or base_round
    assert current_round is not None

    consensus_status = "pending"
    dispute_reason: str | None = None
    score_spread: float | None = None
    arbitration_triggered = arb_round is not None
    arbitration_round_no = arb_round.round_no if arb_round is not None else None
    final_verdict: str | None = None
    final_weighted_score: float | None = None
    finalized_at: datetime | None = None

    if base_round is not None and len(base_entries) > 0 and len(base_submitted) == len(base_entries):
        base_verdicts = {r.verdict for r in base_submitted if r.verdict}
        base_scores = [float(r.weighted_score) for r in base_submitted if r.weighted_score is not None]
        if len(base_scores) >= 2:
            score_spread = round(max(base_scores) - min(base_scores), 2)
        elif len(base_scores) == 1:
            score_spread = 0.0

        policy = base_round.consensus_policy or {}
        max_spread_raw = policy.get("max_score_spread")
        max_spread = float(max_spread_raw) if isinstance(max_spread_raw, (int, float)) and not isinstance(max_spread_raw, bool) else None

        verdict_conflict = len(base_verdicts) > 1
        spread_conflict = max_spread is not None and len(base_scores) >= 2 and (score_spread or 0.0) > max_spread

        if not verdict_conflict and not spread_conflict:
            consensus_status = "agreed"
            final_verdict = next(iter(base_verdicts)) if base_verdicts else None
            final_weighted_score = round(sum(base_scores) / len(base_scores), 2) if base_scores else None
            submitted_dts = [r.submitted_at for r in base_submitted if r.submitted_at is not None]
            finalized_at = max(submitted_dts) if submitted_dts else None
        else:
            reasons: list[str] = []
            if verdict_conflict:
                ordered_v = sorted(base_verdicts, key=lambda v: VERDICT_SEVERITY_ORDER.get(v, 99))
                reasons.append(
                    "评委结论不一致（" + " vs ".join(VERDICT_LABELS_ZH.get(v, v) for v in ordered_v) + "）"
                )
            if spread_conflict and max_spread is not None and score_spread is not None:
                reasons.append(f"加权分差 {score_spread:g} 超过阈值 {max_spread:g}")
            dispute_reason = "；".join(reasons)

            if arb_round is not None and len(arb_entries) > 0 and len(arb_submitted) == len(arb_entries):
                consensus_status = "arbitrated"
                arb_verdicts = [r.verdict for r in arb_submitted if r.verdict]
                if arb_verdicts:
                    counts = Counter(arb_verdicts)
                    # Majority vote; deterministic tie-break by stricter severity
                    final_verdict = sorted(
                        counts.keys(),
                        key=lambda v: (-counts[v], VERDICT_SEVERITY_ORDER.get(v, 99)),
                    )[0]
                arb_scores = [float(r.weighted_score) for r in arb_submitted if r.weighted_score is not None]
                final_weighted_score = round(sum(arb_scores) / len(arb_scores), 2) if arb_scores else None
                arb_dts = [r.submitted_at for r in arb_submitted if r.submitted_at is not None]
                finalized_at = max(arb_dts) if arb_dts else None
            else:
                consensus_status = "disputed"
    elif base_round is None and arb_round is not None and len(arb_entries) > 0 and len(arb_submitted) == len(arb_entries):
        # Edge case: arbitration round exists standalone
        consensus_status = "arbitrated"
        arb_verdicts = [r.verdict for r in arb_submitted if r.verdict]
        if arb_verdicts:
            counts = Counter(arb_verdicts)
            final_verdict = sorted(
                counts.keys(),
                key=lambda v: (-counts[v], VERDICT_SEVERITY_ORDER.get(v, 99)),
            )[0]
        arb_scores = [float(r.weighted_score) for r in arb_submitted if r.weighted_score is not None]
        final_weighted_score = round(sum(arb_scores) / len(arb_scores), 2) if arb_scores else None
        arb_dts = [r.submitted_at for r in arb_submitted if r.submitted_at is not None]
        finalized_at = max(arb_dts) if arb_dts else None

    return {
        "submission_id": str(submission_id),
        "workspace_id": str(workspace_id) if workspace_id else None,
        "round_no": current_round.round_no,
        "round_mode": current_round.mode,
        "effective_reviewer_count": effective_count,
        "submitted_review_count": submitted_count,
        "has_in_progress_draft": has_in_progress,
        "consensus_status": consensus_status,
        "dispute_reason": dispute_reason,
        "score_spread": score_spread,
        "arbitration_triggered": arbitration_triggered,
        "arbitration_round_no": arbitration_round_no,
        "final_verdict": final_verdict,
        "final_weighted_score": final_weighted_score,
        "finalized_at": finalized_at.isoformat() if finalized_at else None,
        "finalized_at_dt": finalized_at,
        "reviewer_breakdown": breakdown,
        "reviewer_summary": format_reviewer_summary(breakdown),
    }


def evaluate_submission_consensus(
    db: Session,
    *,
    submission_id: UUID,
    workspace_id: UUID | None = None,
) -> dict[str, Any]:
    """Authoritative consensus evaluation for a single FormalSubmission (ADR-007@v1 public entry)."""
    rows = db.execute(
        select(ReviewRound, ReviewAssignment, FinalReview)
        .join(ReviewAssignment, ReviewAssignment.round_id == ReviewRound.id)
        .outerjoin(FinalReview, FinalReview.assignment_id == ReviewAssignment.id)
        .where(
            ReviewAssignment.submission_id == submission_id,
            ReviewRound.status.in_(("locked", "completed")),
        )
        .order_by(ReviewRound.round_no.asc(), ReviewAssignment.blind_code.asc())
    ).all()

    if workspace_id is None:
        if rows:
            workspace_id = rows[0][1].workspace_id
        else:
            sub = db.get(FormalSubmission, submission_id)
            workspace_id = sub.workspace_id if sub else None

    reviewer_ids = {assign.reviewer_id for _, assign, _ in rows}
    user_names = (
        {
            uid: name
            for uid, name in db.execute(
                select(User.id, User.display_name).where(User.id.in_(reviewer_ids))
            ).all()
        }
        if reviewer_ids
        else {}
    )
    result = _evaluate_from_records(
        submission_id=submission_id,
        workspace_id=workspace_id,
        round_entries=[(rr, assign, rev) for rr, assign, rev in rows],
        user_names=user_names,
    )
    result.pop("finalized_at_dt", None)
    return result


def evaluate_task_consensus(
    db: Session,
    task_id: UUID | None,
    submission_ids: list[UUID] | None = None,
) -> dict[UUID, dict[str, Any]]:
    """Batch consensus evaluation for all (or selected) submissions of a task in O(1) queries.

    Without a task, submission_ids is required and may span several tasks.
    """
    if task_id is None and submission_ids is None:
        raise ValueError("submission_ids is required when task_id is None")
    query = (
        select(ReviewRound, ReviewAssignment, FinalReview)
        .join(ReviewAssignment, ReviewAssignment.round_id == ReviewRound.id)
        .outerjoin(FinalReview, FinalReview.assignment_id == ReviewAssignment.id)
        .where(ReviewRound.status.in_(("locked", "completed")))
        .order_by(ReviewRound.round_no.asc(), ReviewAssignment.blind_code.asc())
    )
    if task_id is not None:
        query = query.where(ReviewRound.task_id == task_id)
    if submission_ids is not None:
        if not submission_ids:
            return {}
        query = query.where(ReviewAssignment.submission_id.in_(submission_ids))

    rows = db.execute(query).all()
    grouped: dict[UUID, list[tuple[ReviewRound, ReviewAssignment, FinalReview | None]]] = defaultdict(list)
    ws_by_sub: dict[UUID, UUID] = {}
    reviewer_ids: set[UUID] = set()
    for rr, assign, rev in rows:
        grouped[assign.submission_id].append((rr, assign, rev))
        ws_by_sub[assign.submission_id] = assign.workspace_id
        reviewer_ids.add(assign.reviewer_id)

    user_names = (
        {
            uid: name
            for uid, name in db.execute(
                select(User.id, User.display_name).where(User.id.in_(reviewer_ids))
            ).all()
        }
        if reviewer_ids
        else {}
    )

    target_ids = list(dict.fromkeys(submission_ids)) if submission_ids is not None else list(grouped.keys())
    out: dict[UUID, dict[str, Any]] = {}
    for sub_id in target_ids:
        out[sub_id] = _evaluate_from_records(
            submission_id=sub_id,
            workspace_id=ws_by_sub.get(sub_id),
            round_entries=grouped.get(sub_id, []),
            user_names=user_names,
        )
    return out


def assigned_submission_ids(db: Session, submission_ids: list[UUID]) -> set[UUID]:
    """Submissions whose conclusion belongs to a review round, not to the mentor's ordinary final review.

    Assignments are only written when a round is locked. A recused one still counts, because the secretary reassigns it.
    """
    if not submission_ids:
        return set()
    return set(db.scalars(
        select(ReviewAssignment.submission_id).where(ReviewAssignment.submission_id.in_(submission_ids)).distinct()
    ))


def submission_conclusions(db: Session, submission_ids: list[UUID]) -> dict[UUID, dict[str, Any]]:
    """The one conclusion that every page shows for a submission, whoever finalizes it (ADR-007@v1)."""
    if not submission_ids:
        return {}
    assigned = assigned_submission_ids(db, submission_ids)
    consensus = evaluate_task_consensus(db, None, submission_ids)
    mentor_reviews = {
        review.submission_id: review
        for review in db.scalars(select(FinalReview).where(
            FinalReview.submission_id.in_(submission_ids),
            FinalReview.assignment_id.is_(None),
            FinalReview.status == "submitted",
        ))
    }
    out: dict[UUID, dict[str, Any]] = {}
    for submission_id in submission_ids:
        review = mentor_reviews.get(submission_id)
        if submission_id in assigned:
            result = consensus[submission_id]
            final = result["consensus_status"] in ("agreed", "arbitrated")
            out[submission_id] = {
                "state": "final" if final else "reviewing",
                "by": "round",
                "verdict": result["final_verdict"] if final else None,
                "weighted_score": result["final_weighted_score"] if final else None,
            }
        elif review is not None:
            out[submission_id] = {
                "state": "final",
                "by": "mentor",
                "verdict": review.verdict,
                "weighted_score": float(review.weighted_score) if review.weighted_score is not None else None,
            }
        else:
            out[submission_id] = {"state": "waiting", "by": "mentor", "verdict": None, "weighted_score": None}
    return out


def sanitize_consensus_for_blind_reviewer(consensus: dict[str, Any]) -> dict[str, Any]:
    """Return a blind-safe consensus summary without reviewer identities or workspace_id."""
    return {
        "round_no": consensus.get("round_no"),
        "round_mode": consensus.get("round_mode"),
        "effective_reviewer_count": consensus.get("effective_reviewer_count", 0),
        "submitted_review_count": consensus.get("submitted_review_count", 0),
        "consensus_status": consensus.get("consensus_status"),
        "arbitration_triggered": bool(consensus.get("arbitration_triggered")),
        "final_verdict": consensus.get("final_verdict"),
    }
