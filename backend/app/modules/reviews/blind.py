"""Conflict-avoidance deterministic blind review draw engine and strict double-blind redaction."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
import os
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pymupdf
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import (
    FinalReview,
    FormalSubmission,
    GuidanceHistory,
    PaperTask,
    PaperWorkspace,
    ReviewAssignment,
    ReviewRound,
    User,
)
from app.modules.reviews.consensus import evaluate_task_consensus

BLIND_SELF_CHECKLIST: list[str] = [
    "确认封面、致谢与页眉页脚已移除本人姓名与学号",
    "确认正文、图表与页脚中未出现指导教师姓名与班级标识",
    "确认本次提交版本为最终待盲审稿件，平台将自动剥离 PDF 文档元数据与原文件名",
]

DOUBLE_BLIND_ALLOWED_FIELDS = frozenset({
    "assignment_id",
    "round_id",
    "round_no",
    "mode",
    "blind_code",
    "status",
    "task_id",
    "task_title",
    "submission_id",
    "submission_sequence",
    "submitted_at",
    "is_overdue",
    "file_ext",
    "file_size",
    "spec_version",
    "spec_name",
    "auto_verdict",
    "auto_score",
    "error_count",
    "warning_count",
    "auto_issues",
    "rubric_config",
    "review_state",
    "review",
    "assigned_at",
})

DOUBLE_BLIND_FORBIDDEN_FIELDS = frozenset({
    "student_id",
    "student_name",
    "student_no",
    "class_id",
    "class_name",
    "mentor_id",
    "mentor_name",
    "file_name",
    "submitted_by",
    "manual_issues",
    "grace_grant",
    "workspace_id",
})


def _hash_rank(draw_seed: str, submission_id: UUID, reviewer_id: UUID) -> str:
    return sha256(f"{draw_seed}:{submission_id}:{reviewer_id}".encode("utf-8")).hexdigest()


def hard_exclusions_for_submission(
    db: Session,
    *,
    workspace: PaperWorkspace,
    submission_id: UUID,
    round_id: UUID | None = None,
) -> dict[UUID, list[str]]:
    """Build mapping of reviewer_id -> list of hard conflict reasons for a submission."""
    reasons: dict[UUID, list[str]] = defaultdict(list)

    # 1. Self student
    reasons[workspace.student_id].append("self_student")

    # 2. Current mentor
    if workspace.mentor_id is not None:
        reasons[workspace.mentor_id].append("current_mentor")

    # 3. Historical mentors/reviewers from guidance_history
    history_rows = db.execute(
        select(GuidanceHistory.mentor_id, GuidanceHistory.reviewer_id).where(
            GuidanceHistory.workspace_id == workspace.id
        )
    ).all()
    for hist_mentor_id, hist_reviewer_id in history_rows:
        if hist_mentor_id is not None and "historical_mentor" not in reasons[hist_mentor_id]:
            reasons[hist_mentor_id].append("historical_mentor")
        if hist_reviewer_id is not None and "historical_mentor" not in reasons[hist_reviewer_id]:
            reasons[hist_reviewer_id].append("historical_mentor")

    # 4. Already submitted a FinalReview for this submission in any round
    reviewed_ids = db.scalars(
        select(FinalReview.reviewer_id).where(
            FinalReview.submission_id == submission_id,
            FinalReview.status == "submitted",
        )
    ).all()
    for rid in reviewed_ids:
        if "already_reviewed_submission" not in reasons[rid]:
            reasons[rid].append("already_reviewed_submission")

    # Also exclude any reviewer already assigned (active or recused) to this submission in this round
    # or assigned in earlier rounds for this submission
    assign_rows = db.execute(
        select(ReviewAssignment.reviewer_id, ReviewAssignment.round_id, ReviewAssignment.status).where(
            ReviewAssignment.submission_id == submission_id
        )
    ).all()
    for rid, r_id, status in assign_rows:
        if round_id is not None and r_id == round_id:
            tag = "recused_in_round" if status == "recused" else "already_assigned_in_round"
            if tag not in reasons[rid]:
                reasons[rid].append(tag)
        elif status != "recused":
            if "already_assigned_prior_round" not in reasons[rid]:
                reasons[rid].append("already_assigned_prior_round")

    return dict(reasons)


def resolve_candidate_pool(db: Session, review_round: ReviewRound) -> list[User]:
    """Return active mentors in the round's configured pool (or all active mentors if empty)."""
    pool_raw = review_round.reviewer_pool_ids or []
    query = select(User).where(User.role == "mentor", User.is_active.is_(True))
    if pool_raw:
        pool_uuids = [UUID(str(uid)) for uid in pool_raw]
        query = query.where(User.id.in_(pool_uuids))
    return list(db.scalars(query.order_by(User.id)).all())


def _latest_task_submissions(db: Session, task_id: UUID) -> list[tuple[FormalSubmission, PaperWorkspace]]:
    latest_sq = (
        select(
            FormalSubmission.workspace_id,
            func.max(FormalSubmission.sequence).label("max_seq"),
        )
        .where(FormalSubmission.task_id == task_id)
        .group_by(FormalSubmission.workspace_id)
        .subquery()
    )
    rows = db.execute(
        select(FormalSubmission, PaperWorkspace)
        .join(
            latest_sq,
            (latest_sq.c.workspace_id == FormalSubmission.workspace_id)
            & (latest_sq.c.max_seq == FormalSubmission.sequence),
        )
        .join(PaperWorkspace, PaperWorkspace.id == FormalSubmission.workspace_id)
        .where(FormalSubmission.task_id == task_id)
        .order_by(FormalSubmission.submitted_at.asc(), FormalSubmission.id.asc())
    ).all()
    return [(sub, ws) for sub, ws in rows]


@dataclass(frozen=True)
class PlannedAssignment:
    submission_id: UUID
    workspace_id: UUID
    reviewer_id: UUID
    reviewer_name: str
    blind_code: str


@dataclass(frozen=True)
class DrawPlan:
    round_id: UUID
    draw_seed: str
    solvable: bool
    total_submissions: int
    assignments: list[PlannedAssignment]
    workload: list[dict[str, Any]]
    conflicts: list[dict[str, Any]]


def compute_draw_plan(db: Session, review_round: ReviewRound) -> DrawPlan:
    """Pure deterministic conflict-avoidance & load-balanced draw planner."""
    submissions = _latest_task_submissions(db, review_round.task_id)
    if review_round.mode == "arbitration":
        consensus_map = evaluate_task_consensus(db, review_round.task_id, [sub.id for sub, _ in submissions])
        raw_targets = (review_round.consensus_policy or {}).get("target_submission_ids") or []
        target_set = {UUID(str(uid)) for uid in raw_targets} if raw_targets else None
        filtered: list[tuple[FormalSubmission, PaperWorkspace]] = []
        for sub, ws in submissions:
            if target_set is not None and sub.id not in target_set:
                continue
            cons = consensus_map.get(sub.id)
            if cons and cons["consensus_status"] == "disputed" and not cons["arbitration_triggered"]:
                filtered.append((sub, ws))
        submissions = filtered
    candidates = resolve_candidate_pool(db, review_round)
    cand_by_id = {u.id: u for u in candidates}

    # Historical load in the same task (other rounds, excluding recused)
    hist_counts: dict[UUID, int] = defaultdict(int)
    hist_rows = db.execute(
        select(ReviewAssignment.reviewer_id, func.count(ReviewAssignment.id))
        .where(
            ReviewAssignment.task_id == review_round.task_id,
            ReviewAssignment.round_id != review_round.id,
            ReviewAssignment.status != "recused",
        )
        .group_by(ReviewAssignment.reviewer_id)
    ).all()
    for rid, cnt in hist_rows:
        hist_counts[rid] = int(cnt)

    round_counts: dict[UUID, int] = defaultdict(int)
    planned: list[PlannedAssignment] = []
    conflicts: list[dict[str, Any]] = []
    code_seq = 0

    for sub, ws in submissions:
        if review_round.mode == "mentor_default":
            target_id = ws.reviewer_id or ws.mentor_id
            if target_id is None:
                conflicts.append({
                    "submission_id": str(sub.id),
                    "required": 1,
                    "eligible_count": 0,
                    "excluded_reasons": {"missing_mentor": ["工作空间未分配指导教师或评审人"]},
                })
                continue
            target_user = db.get(User, target_id)
            if target_user is None or not target_user.is_active:
                conflicts.append({
                    "submission_id": str(sub.id),
                    "required": 1,
                    "eligible_count": 0,
                    "excluded_reasons": {str(target_id): ["指定导师账号不可用"]},
                })
                continue
            code_seq += 1
            round_counts[target_user.id] += 1
            cand_by_id.setdefault(target_user.id, target_user)
            planned.append(
                PlannedAssignment(
                    submission_id=sub.id,
                    workspace_id=ws.id,
                    reviewer_id=target_user.id,
                    reviewer_name=target_user.display_name,
                    blind_code=f"R{review_round.round_no}-{code_seq:04d}",
                )
            )
            continue

        exclusions = hard_exclusions_for_submission(
            db, workspace=ws, submission_id=sub.id, round_id=review_round.id
        )
        eligible = [u for u in candidates if u.id not in exclusions]
        needed = review_round.reviewers_per_paper

        if len(eligible) < needed:
            excluded_summary = {
                str(u.id): exclusions[u.id]
                for u in candidates
                if u.id in exclusions
            }
            conflicts.append({
                "submission_id": str(sub.id),
                "required": needed,
                "eligible_count": len(eligible),
                "excluded_reasons": excluded_summary,
            })
            continue

        chosen_for_sub: set[UUID] = set()
        for _ in range(needed):
            remaining = [u for u in eligible if u.id not in chosen_for_sub]
            remaining.sort(
                key=lambda u: (
                    round_counts[u.id],
                    hist_counts[u.id],
                    _hash_rank(review_round.draw_seed, sub.id, u.id),
                )
            )
            picked = remaining[0]
            chosen_for_sub.add(picked.id)
            round_counts[picked.id] += 1
            code_seq += 1
            planned.append(
                PlannedAssignment(
                    submission_id=sub.id,
                    workspace_id=ws.id,
                    reviewer_id=picked.id,
                    reviewer_name=picked.display_name,
                    blind_code=f"R{review_round.round_no}-{code_seq:04d}",
                )
            )

    workload = [
        {
            "reviewer_id": str(u.id),
            "reviewer_name": u.display_name,
            "round_assigned": round_counts[u.id],
            "historical_assigned": hist_counts[u.id],
        }
        for u in sorted(cand_by_id.values(), key=lambda x: (-round_counts[x.id], x.display_name, str(x.id)))
    ]

    solvable = len(submissions) > 0 and len(conflicts) == 0
    return DrawPlan(
        round_id=review_round.id,
        draw_seed=review_round.draw_seed,
        solvable=solvable,
        total_submissions=len(submissions),
        assignments=planned,
        workload=workload,
        conflicts=conflicts,
    )


def _sanitized_review_dto(review: FinalReview | None) -> dict[str, Any] | None:
    if review is None:
        return None
    return {
        "id": str(review.id),
        "round_no": review.round_no,
        "status": review.status,
        "verdict": review.verdict,
        "scores": review.scores or {},
        "weighted_score": float(review.weighted_score) if review.weighted_score is not None else None,
        "comment": review.comment,
        "excerpts": review.excerpts or [],
        "submitted_at": review.submitted_at.isoformat() if review.submitted_at else None,
        "updated_at": review.updated_at.isoformat() if review.updated_at else None,
    }


def _sanitized_auto_issues(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    raw_items = snapshot.get("auto_issues") or []
    return [
        {
            "id": str(item.get("id", "")),
            "rule_code": item.get("rule_code"),
            "title": str(item.get("title", "")),
            "status": str(item.get("status", "")),
            "remaining": item.get("remaining"),
        }
        for item in raw_items
        if isinstance(item, dict)
    ]


def project_blind_assignment_dto(
    *,
    assignment: ReviewAssignment,
    review_round: ReviewRound,
    task: PaperTask,
    submission: FormalSubmission,
    review: FinalReview | None,
    rubric_config: list[dict[str, Any]],
) -> dict[str, Any]:
    """Strict double-blind / blind assignment DTO projector (public contract entry for ADR-006@v1).

    Guarantees zero leakage of student/mentor/class/file_name/manual_issues/workspace_id fields.
    """
    snapshot = submission.snapshot or {}
    if review is None:
        review_state = "unstarted"
    elif review.status == "submitted":
        review_state = "submitted"
    else:
        review_state = "draft"

    dto = {
        "assignment_id": str(assignment.id),
        "round_id": str(review_round.id),
        "round_no": review_round.round_no,
        "mode": review_round.mode,
        "blind_code": assignment.blind_code,
        "status": assignment.status,
        "task_id": str(task.id),
        "task_title": task.title,
        "submission_id": str(submission.id),
        "submission_sequence": submission.sequence,
        "submitted_at": submission.submitted_at.isoformat() if submission.submitted_at else None,
        "is_overdue": bool(submission.is_overdue),
        "file_ext": submission.file_ext,
        "file_size": submission.file_size,
        "spec_version": snapshot.get("spec_version"),
        "spec_name": snapshot.get("spec_name"),
        "auto_verdict": snapshot.get("verdict"),
        "auto_score": snapshot.get("score"),
        "error_count": int(snapshot.get("error_count", 0)),
        "warning_count": int(snapshot.get("warning_count", 0)),
        "auto_issues": _sanitized_auto_issues(snapshot),
        "rubric_config": rubric_config,
        "review_state": review_state,
        "review": _sanitized_review_dto(review),
        "assigned_at": assignment.assigned_at.isoformat() if assignment.assigned_at else None,
    }
    # Defense-in-depth contract assertion: never emit any forbidden field
    assert set(dto.keys()) <= DOUBLE_BLIND_ALLOWED_FIELDS
    assert not (set(dto.keys()) & DOUBLE_BLIND_FORBIDDEN_FIELDS)
    return dto


def strip_pdf_metadata_bytes(raw_pdf: bytes) -> bytes:
    """Strip PDF Document Info & XMP XML metadata deterministically via PyMuPDF."""
    doc = pymupdf.open(stream=raw_pdf, filetype="pdf")
    try:
        doc.set_metadata({
            "author": "",
            "creator": "",
            "producer": "",
            "title": "",
            "subject": "",
            "keywords": "",
            "creationDate": "",
            "modDate": "",
        })
        doc.del_xml_metadata()
        return doc.tobytes(garbage=3, deflate=True, clean=True)
    finally:
        doc.close()


def get_or_create_redacted_pdf(submission: FormalSubmission) -> Path:
    """Verify original committed submission (PDF or DOCX) and return path to its cached redacted PDF copy."""
    orig_path = settings.storage_dir / "formal-submissions" / submission.sha256
    if not orig_path.is_file():
        raise FileNotFoundError("正式交付原件暂不可用")
    raw = orig_path.read_bytes()
    if sha256(raw).hexdigest() != submission.sha256:
        raise ValueError("正式交付原件完整性校验失败")

    cache_dir = settings.storage_dir / "blind-redacted-pdfs"
    cache_dir.mkdir(parents=True, exist_ok=True)
    target = cache_dir / f"{submission.sha256}.pdf"
    if target.is_file():
        return target

    ext = (submission.file_ext or "").lower()
    if ext == "pdf":
        source_pdf_bytes = raw
    elif ext == "docx":
        from app.modules.workspaces.preview_pdf import ensure_docx_preview_pdf

        preview_path, _, _ = ensure_docx_preview_pdf(orig_path, submission.sha256, [])
        if preview_path is None or not preview_path.is_file():
            raise FileNotFoundError("DOCX 脱敏预览 PDF 暂不可用")
        source_pdf_bytes = preview_path.read_bytes()
    else:
        raise ValueError("当前正式交付格式不支持脱敏 PDF 预览")

    cleaned = strip_pdf_metadata_bytes(source_pdf_bytes)
    tmp_path = cache_dir / f".{submission.sha256}.{uuid4().hex}.tmp"
    try:
        tmp_path.write_bytes(cleaned)
        os.replace(tmp_path, target)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
    return target


def active_blind_round_mode(db: Session, task_id: UUID) -> str | None:
    """Return the latest non-mentor_default blind review mode configured for a task, if any."""
    return db.scalar(
        select(ReviewRound.mode)
        .where(
            ReviewRound.task_id == task_id,
            ReviewRound.mode.in_(("single_blind", "double_blind", "arbitration")),
        )
        .order_by(ReviewRound.round_no.desc())
        .limit(1)
    )
