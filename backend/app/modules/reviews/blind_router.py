"""Multi-round blind review draw management, recusal/reassignment, and double-blind review queue APIs."""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import secrets
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import Field, JsonValue, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.db.models import (
    FinalReview,
    FormalSubmission,
    PaperTask,
    PaperWorkspace,
    ReviewAssignment,
    ReviewDrawAuditLog,
    ReviewRound,
    User,
)
from app.modules.auth.router import Actor, Database, RequestModel, require_role
from app.modules.reviews.blind import (
    compute_draw_plan,
    get_or_create_redacted_pdf,
    hard_exclusions_for_submission,
    project_blind_assignment_dto,
)
from app.modules.reviews.consensus import (
    evaluate_submission_consensus,
    evaluate_task_consensus,
    sanitize_consensus_for_blind_reviewer,
    validate_consensus_policy,
)
from app.modules.reviews.queue import ReviewDraftInput, Verdict, _validate_scores
from app.modules.reviews.router import DOCX_TYPE, _rubric, now
from app.modules.tasks.router import get_task
from app.modules.workspaces.events import emit_workspace_event
from app.modules.workspaces.router import _parse_single_range, _stream_file_slice

router = APIRouter(tags=["多轮盲审与双盲终评"])

RoundMode = Literal["mentor_default", "single_blind", "double_blind", "arbitration"]


class CreateReviewRoundInput(RequestModel):
    mode: RoundMode
    reviewers_per_paper: int = Field(default=1, ge=1, le=5)
    reviewer_pool_ids: list[UUID] = Field(default_factory=list, max_length=500)
    target_submission_ids: list[UUID] = Field(default_factory=list, max_length=500)
    draw_seed: str | None = Field(default=None, max_length=128)
    consensus_policy: dict[str, JsonValue] = Field(default_factory=dict)

    @field_validator("draw_seed")
    @classmethod
    def clean_seed(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if "\x00" in value:
            raise ValueError("种子含非法空字符")
        cleaned = value.strip()
        return cleaned or None

    @field_validator("consensus_policy")
    @classmethod
    def clean_policy(cls, value: dict[str, JsonValue]) -> dict[str, JsonValue]:
        return validate_consensus_policy(value)


class RecuseInput(RequestModel):
    reason: str = Field(min_length=1, max_length=1000)

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, value: str) -> str:
        if "\x00" in value:
            raise ValueError("理由含非法空字符")
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("请填写回避理由")
        return cleaned


class ReassignInput(RequestModel):
    new_reviewer_id: UUID
    reason: str = Field(min_length=1, max_length=1000)

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, value: str) -> str:
        if "\x00" in value:
            raise ValueError("理由含非法空字符")
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("请填写改派理由")
        return cleaned


class BlindReviewSubmitInput(RequestModel):
    verdict: Verdict
    scores: dict[str, int | float]
    comment: str = Field(min_length=1, max_length=10000)
    excerpts: list[dict[str, Any]] = Field(default_factory=list, max_length=30)

    @field_validator("comment")
    @classmethod
    def require_non_blank_comment(cls, value: str) -> str:
        if "\x00" in value:
            raise ValueError("评语含非法空字符")
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("请填写终评评语")
        return cleaned


def _round_payload(db, r: ReviewRound) -> dict[str, Any]:
    assign_rows = db.execute(
        select(ReviewAssignment, User.display_name)
        .join(User, User.id == ReviewAssignment.reviewer_id)
        .where(ReviewAssignment.round_id == r.id)
        .order_by(ReviewAssignment.blind_code.asc(), ReviewAssignment.assigned_at.asc())
    ).all()
    counts = {"total": 0, "assigned": 0, "in_progress": 0, "submitted": 0, "recused": 0}
    assignments = []
    for a, reviewer_name in assign_rows:
        counts["total"] += 1
        counts[a.status] = counts.get(a.status, 0) + 1
        assignments.append({
            "id": a.id,
            "submission_id": a.submission_id,
            "workspace_id": a.workspace_id,
            "reviewer_id": a.reviewer_id,
            "reviewer_name": reviewer_name,
            "blind_code": a.blind_code,
            "status": a.status,
            "recused_reason": a.recused_reason,
            "assigned_at": a.assigned_at,
        })
    return {
        "id": r.id,
        "task_id": r.task_id,
        "round_no": r.round_no,
        "mode": r.mode,
        "reviewers_per_paper": r.reviewers_per_paper,
        "consensus_policy": r.consensus_policy,
        "reviewer_pool_ids": r.reviewer_pool_ids,
        "draw_seed": r.draw_seed,
        "status": r.status,
        "created_by": r.created_by,
        "locked_at": r.locked_at,
        "created_at": r.created_at,
        "updated_at": r.updated_at,
        "counts": counts,
        "assignments": assignments,
    }


def _get_round(db, task_id: UUID, round_id: UUID, *, lock: bool = False) -> ReviewRound:
    review_round = db.get(ReviewRound, round_id, with_for_update=lock)
    if review_round is None or review_round.task_id != task_id:
        raise HTTPException(404, "评审轮次不存在")
    return review_round


def _get_assignment_for_reviewer(
    db, assignment_id: UUID, actor: User, *, lock: bool = False
) -> tuple[ReviewAssignment, ReviewRound, PaperTask, FormalSubmission]:
    require_role(actor, "mentor")
    assignment = db.get(ReviewAssignment, assignment_id, with_for_update=lock)
    if assignment is None:
        raise HTTPException(404, "盲审指派记录不存在")
    if assignment.reviewer_id != actor.id or assignment.status == "recused":
        raise HTTPException(403, "仅当前受派盲审评委可访问该指派记录")
    review_round = db.get(ReviewRound, assignment.round_id)
    task = db.get(PaperTask, assignment.task_id)
    submission = db.get(FormalSubmission, assignment.submission_id)
    if review_round is None or task is None or submission is None:
        raise HTTPException(404, "关联盲审记录不存在")
    return assignment, review_round, task, submission


def _blind_queue_rows(db, actor_id: UUID, task_id: UUID | None = None):
    query = (
        select(ReviewAssignment, ReviewRound, PaperTask, FormalSubmission, FinalReview)
        .join(ReviewRound, ReviewRound.id == ReviewAssignment.round_id)
        .join(PaperTask, PaperTask.id == ReviewAssignment.task_id)
        .join(FormalSubmission, FormalSubmission.id == ReviewAssignment.submission_id)
        .outerjoin(FinalReview, FinalReview.assignment_id == ReviewAssignment.id)
        .where(
            ReviewAssignment.reviewer_id == actor_id,
            ReviewAssignment.status != "recused",
            ReviewRound.status.in_(("locked", "completed")),
        )
    )
    if task_id is not None:
        query = query.where(ReviewAssignment.task_id == task_id)
    rows = db.execute(
        query.order_by(ReviewRound.round_no.asc(), ReviewAssignment.blind_code.asc(), ReviewAssignment.assigned_at.asc())
    ).all()
    items = []
    for assignment, review_round, task, submission, review in rows:
        items.append(
            project_blind_assignment_dto(
                assignment=assignment,
                review_round=review_round,
                task=task,
                submission=submission,
                review=review,
                rubric_config=_rubric(task),
            )
        )
    return items


# ---------------------------------------------------------------------------
# Secretary: review rounds, draw preview/lock, reassignment & immutable audits
# ---------------------------------------------------------------------------


@router.get("/tasks/{task_id}/review-rounds")
def list_review_rounds(task_id: UUID, actor: Actor, db: Database):
    require_role(actor, "secretary")
    get_task(db, task_id)
    rounds = db.scalars(
        select(ReviewRound).where(ReviewRound.task_id == task_id).order_by(ReviewRound.round_no.asc())
    ).all()
    mentors = db.scalars(
        select(User).where(User.role == "mentor", User.is_active.is_(True)).order_by(User.display_name, User.id)
    ).all()
    return {
        "task_id": task_id,
        "available_reviewers": [
            {"id": m.id, "username": m.username, "display_name": m.display_name, "department": m.department}
            for m in mentors
        ],
        "rounds": [_round_payload(db, r) for r in rounds],
    }


@router.get("/tasks/{task_id}/review-rounds/consensus")
def task_review_consensus(task_id: UUID, actor: Actor, db: Database):
    require_role(actor, "secretary")
    get_task(db, task_id)
    latest_sq = (
        select(
            FormalSubmission.workspace_id,
            func.max(FormalSubmission.sequence).label("max_seq"),
        )
        .where(FormalSubmission.task_id == task_id)
        .group_by(FormalSubmission.workspace_id)
        .subquery()
    )
    sub_rows = db.execute(
        select(FormalSubmission, PaperWorkspace, User.display_name, User.student_no)
        .join(
            latest_sq,
            (latest_sq.c.workspace_id == FormalSubmission.workspace_id)
            & (latest_sq.c.max_seq == FormalSubmission.sequence),
        )
        .join(PaperWorkspace, PaperWorkspace.id == FormalSubmission.workspace_id)
        .join(User, User.id == PaperWorkspace.student_id)
        .where(FormalSubmission.task_id == task_id)
        .order_by(FormalSubmission.submitted_at.asc(), FormalSubmission.id.asc())
    ).all()
    sub_ids = [sub.id for sub, _, _, _ in sub_rows]
    consensus_map = evaluate_task_consensus(db, task_id, sub_ids)
    items: list[dict[str, Any]] = []
    counts = {
        "total_submissions": len(sub_rows),
        "not_applicable": 0,
        "pending": 0,
        "agreed": 0,
        "disputed": 0,
        "arbitrated": 0,
    }
    for sub, ws, student_name, student_no in sub_rows:
        cons = dict(consensus_map.get(sub.id, {}))
        cons.pop("finalized_at_dt", None)
        status_key = cons.get("consensus_status", "not_applicable")
        counts[status_key] = counts.get(status_key, 0) + 1
        items.append({
            **cons,
            "workspace_id": str(ws.id),
            "workspace_status": ws.status,
            "student_name": student_name,
            "student_no": student_no,
            "submission_sequence": sub.sequence,
        })
    return {
        "task_id": task_id,
        "counts": counts,
        "items": items,
    }


@router.post("/tasks/{task_id}/review-rounds", status_code=201)
def create_review_round(task_id: UUID, data: CreateReviewRoundInput, actor: Actor, db: Database):
    require_role(actor, "secretary")
    task = get_task(db, task_id, lock=True)
    if task.status not in {"published", "closed"}:
        raise HTTPException(409, "仅可对已发布或已截稿的任务配置评审轮次")
    if data.mode == "mentor_default" and data.reviewers_per_paper != 1:
        raise HTTPException(422, "默认导师终评模式每篇仅支持 1 位评委")
    if data.mode == "arbitration" and data.reviewers_per_paper > 3:
        raise HTTPException(422, "仲裁轮次每篇最多支持 3 位仲裁评委")

    policy = dict(data.consensus_policy or {"mode": "unanimous"})
    if data.mode == "arbitration":
        latest_sq = (
            select(
                FormalSubmission.workspace_id,
                func.max(FormalSubmission.sequence).label("max_seq"),
            )
            .where(FormalSubmission.task_id == task.id)
            .group_by(FormalSubmission.workspace_id)
            .subquery()
        )
        latest_sub_ids = list(
            db.scalars(
                select(FormalSubmission.id)
                .join(
                    latest_sq,
                    (latest_sq.c.workspace_id == FormalSubmission.workspace_id)
                    & (latest_sq.c.max_seq == FormalSubmission.sequence),
                )
                .where(FormalSubmission.task_id == task.id)
            ).all()
        )
        consensus_map = evaluate_task_consensus(db, task.id, latest_sub_ids)
        eligible_disputed = {
            sid
            for sid, cons in consensus_map.items()
            if cons["consensus_status"] == "disputed" and not cons["arbitration_triggered"]
        }
        explicit_targets = list(dict.fromkeys(data.target_submission_ids))
        if explicit_targets:
            invalid_targets = [str(sid) for sid in explicit_targets if sid not in eligible_disputed]
            if invalid_targets:
                raise HTTPException(
                    status_code=409,
                    detail={
                        "message": "指定仲裁目标包含非分歧待仲裁或已发起仲裁的论文提交",
                        "invalid_submission_ids": invalid_targets,
                    },
                )
            policy["target_submission_ids"] = [str(sid) for sid in explicit_targets]
        else:
            if not eligible_disputed:
                raise HTTPException(409, "当前任务暂无分歧待仲裁论文，无需发起仲裁轮次")
            policy["target_submission_ids"] = [str(sid) for sid in sorted(eligible_disputed, key=str)]

    pool_ids: list[str] = []
    if data.reviewer_pool_ids:
        unique_ids = list(dict.fromkeys(data.reviewer_pool_ids))
        valid_mentors = db.scalars(
            select(User.id).where(User.id.in_(unique_ids), User.role == "mentor", User.is_active.is_(True))
        ).all()
        if len(valid_mentors) != len(unique_ids):
            raise HTTPException(422, "候选评委池包含非活跃或非导师角色账号")
        pool_ids = [str(uid) for uid in unique_ids]

    max_round = db.scalar(
        select(func.max(ReviewRound.round_no)).where(ReviewRound.task_id == task.id)
    ) or 0
    review_round = ReviewRound(
        task_id=task.id,
        round_no=max_round + 1,
        mode=data.mode,
        reviewers_per_paper=data.reviewers_per_paper,
        consensus_policy=policy,
        reviewer_pool_ids=pool_ids,
        draw_seed=data.draw_seed or f"seed-{secrets.token_hex(8)}",
        status="draft",
        created_by=actor.id,
    )
    db.add(review_round)
    db.flush()
    db.add(
        ReviewDrawAuditLog(
            task_id=task.id,
            round_id=review_round.id,
            actor_id=actor.id,
            action="create_round",
            reason="",
            details={
                "round_no": review_round.round_no,
                "mode": review_round.mode,
                "reviewers_per_paper": review_round.reviewers_per_paper,
                "draw_seed": review_round.draw_seed,
                "reviewer_pool_count": len(pool_ids),
            },
        )
    )
    db.commit()
    return _round_payload(db, review_round)


@router.post("/tasks/{task_id}/review-rounds/{round_id}/preview-draw")
def preview_review_draw(task_id: UUID, round_id: UUID, actor: Actor, db: Database):
    require_role(actor, "secretary")
    get_task(db, task_id)
    review_round = _get_round(db, task_id, round_id)
    if review_round.status != "draft":
        raise HTTPException(409, "仅草稿状态轮次支持抽签预览")
    plan = compute_draw_plan(db, review_round)
    db.add(
        ReviewDrawAuditLog(
            task_id=task_id,
            round_id=review_round.id,
            actor_id=actor.id,
            action="preview_draw",
            reason="",
            details={
                "draw_seed": plan.draw_seed,
                "solvable": plan.solvable,
                "total_submissions": plan.total_submissions,
                "planned_count": len(plan.assignments),
                "conflict_count": len(plan.conflicts),
            },
        )
    )
    db.commit()
    return {
        "round_id": plan.round_id,
        "draw_seed": plan.draw_seed,
        "solvable": plan.solvable,
        "total_submissions": plan.total_submissions,
        "assignments": [
            {
                "submission_id": a.submission_id,
                "blind_code": a.blind_code,
                "reviewer_id": a.reviewer_id,
                "reviewer_name": a.reviewer_name,
            }
            for a in plan.assignments
        ],
        "workload": plan.workload,
        "conflicts": plan.conflicts,
    }


@router.post("/tasks/{task_id}/review-rounds/{round_id}/lock")
def lock_review_draw(task_id: UUID, round_id: UUID, actor: Actor, db: Database):
    require_role(actor, "secretary")
    get_task(db, task_id, lock=True)
    review_round = _get_round(db, task_id, round_id, lock=True)
    if review_round.status != "draft":
        raise HTTPException(409, "该评审轮次已锁定，不可重复派发")

    plan = compute_draw_plan(db, review_round)
    if plan.total_submissions == 0:
        raise HTTPException(409, "当前任务暂无已正式提交论文，无法锁定抽签")
    if not plan.solvable:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "部分论文满足硬回避约束的候选评委数量不足，拒绝锁定派发",
                "conflicts": plan.conflicts,
            },
        )

    ts = now()
    for item in plan.assignments:
        db.add(
            ReviewAssignment(
                round_id=review_round.id,
                task_id=task_id,
                workspace_id=item.workspace_id,
                submission_id=item.submission_id,
                reviewer_id=item.reviewer_id,
                blind_code=item.blind_code,
                status="assigned",
                assigned_by=actor.id,
                assigned_at=ts,
            )
        )
    review_round.status = "locked"
    review_round.locked_at = ts
    review_round.updated_at = ts
    db.flush()
    db.add(
        ReviewDrawAuditLog(
            task_id=task_id,
            round_id=review_round.id,
            actor_id=actor.id,
            action="lock_draw",
            reason="",
            details={
                "draw_seed": plan.draw_seed,
                "mode": review_round.mode,
                "reviewers_per_paper": review_round.reviewers_per_paper,
                "total_submissions": plan.total_submissions,
                "assigned_count": len(plan.assignments),
                "workload": plan.workload,
                "assignments": [
                    {
                        "submission_id": str(a.submission_id),
                        "reviewer_id": str(a.reviewer_id),
                        "blind_code": a.blind_code,
                    }
                    for a in plan.assignments
                ],
            },
        )
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "抽签指派存在唯一性冲突，请重试") from exc
    return _round_payload(db, review_round)


@router.get("/tasks/{task_id}/review-rounds/{round_id}/audit-logs")
def list_round_audit_logs(task_id: UUID, round_id: UUID, actor: Actor, db: Database):
    require_role(actor, "secretary")
    get_task(db, task_id)
    _get_round(db, task_id, round_id)
    rows = db.execute(
        select(ReviewDrawAuditLog, User.display_name)
        .join(User, User.id == ReviewDrawAuditLog.actor_id)
        .where(ReviewDrawAuditLog.round_id == round_id)
        .order_by(ReviewDrawAuditLog.created_at.desc(), ReviewDrawAuditLog.id.desc())
    ).all()
    return [
        {
            "id": log.id,
            "task_id": log.task_id,
            "round_id": log.round_id,
            "assignment_id": log.assignment_id,
            "actor_id": log.actor_id,
            "actor_name": name,
            "action": log.action,
            "reason": log.reason,
            "details": log.details,
            "created_at": log.created_at,
        }
        for log, name in rows
    ]


@router.post("/review-assignments/{assignment_id}/recuse")
def recuse_assignment(assignment_id: UUID, data: RecuseInput, actor: Actor, db: Database):
    assignment, review_round, _, _ = _get_assignment_for_reviewer(db, assignment_id, actor, lock=True)
    if assignment.status == "submitted":
        raise HTTPException(409, "已提交终评的指派不可申请回避")
    assignment.status = "recused"
    assignment.recused_reason = data.reason
    assignment.updated_at = now()
    db.add(
        ReviewDrawAuditLog(
            task_id=assignment.task_id,
            round_id=review_round.id,
            assignment_id=assignment.id,
            actor_id=actor.id,
            action="recuse",
            reason=data.reason,
            details={"blind_code": assignment.blind_code, "reviewer_id": str(actor.id)},
        )
    )
    db.commit()
    return {"assignment_id": assignment.id, "blind_code": assignment.blind_code, "status": assignment.status}


@router.post("/review-assignments/{assignment_id}/reassign")
def reassign_blind_reviewer(assignment_id: UUID, data: ReassignInput, actor: Actor, db: Database):
    require_role(actor, "secretary")
    assignment = db.get(ReviewAssignment, assignment_id, with_for_update=True)
    if assignment is None:
        raise HTTPException(404, "盲审指派记录不存在")
    if assignment.status == "submitted":
        raise HTTPException(409, "已提交终评的指派不可改派")

    review_round = db.get(ReviewRound, assignment.round_id, with_for_update=True)
    workspace = db.get(PaperWorkspace, assignment.workspace_id)
    if review_round is None or workspace is None:
        raise HTTPException(404, "关联轮次或工作空间不存在")

    new_reviewer = db.get(User, data.new_reviewer_id)
    if new_reviewer is None or new_reviewer.role != "mentor" or not new_reviewer.is_active:
        raise HTTPException(422, "改派目标必须为有效活跃导师账号")

    exclusions = hard_exclusions_for_submission(
        db,
        workspace=workspace,
        submission_id=assignment.submission_id,
        round_id=review_round.id,
    )
    if new_reviewer.id in exclusions:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "改派目标违反硬回避约束",
                "reasons": exclusions[new_reviewer.id],
            },
        )

    old_reviewer_id = assignment.reviewer_id
    ts = now()
    if assignment.status != "recused":
        assignment.status = "recused"
        assignment.recused_reason = data.reason
        assignment.updated_at = ts

    # Generate next unique blind_code in this round for the replacement assignment
    existing_count = db.scalar(
        select(func.count(ReviewAssignment.id)).where(ReviewAssignment.round_id == review_round.id)
    ) or 0
    new_code = f"R{review_round.round_no}-{existing_count + 1:04d}"
    replacement = ReviewAssignment(
        round_id=review_round.id,
        task_id=assignment.task_id,
        workspace_id=assignment.workspace_id,
        submission_id=assignment.submission_id,
        reviewer_id=new_reviewer.id,
        blind_code=new_code,
        status="assigned",
        assigned_by=actor.id,
        assigned_at=ts,
    )
    db.add(replacement)
    db.flush()
    db.add(
        ReviewDrawAuditLog(
            task_id=assignment.task_id,
            round_id=review_round.id,
            assignment_id=replacement.id,
            actor_id=actor.id,
            action="reassign",
            reason=data.reason,
            details={
                "previous_assignment_id": str(assignment.id),
                "previous_reviewer_id": str(old_reviewer_id),
                "previous_blind_code": assignment.blind_code,
                "new_assignment_id": str(replacement.id),
                "new_reviewer_id": str(new_reviewer.id),
                "new_blind_code": replacement.blind_code,
            },
        )
    )
    db.commit()
    return {
        "previous_assignment_id": assignment.id,
        "assignment": {
            "id": replacement.id,
            "submission_id": replacement.submission_id,
            "reviewer_id": replacement.reviewer_id,
            "reviewer_name": new_reviewer.display_name,
            "blind_code": replacement.blind_code,
            "status": replacement.status,
            "assigned_at": replacement.assigned_at,
        },
    }


# ---------------------------------------------------------------------------
# Reviewer: double-blind continuous review queue, draft/submit & redacted PDF
# ---------------------------------------------------------------------------


@router.get("/blind-reviews/queue")
def list_blind_review_queue(
    actor: Actor,
    db: Database,
    task_id: UUID | None = Query(default=None),
    status: Literal["all", "pending", "reviewed"] = Query(default="all"),
):
    require_role(actor, "mentor")
    items = _blind_queue_rows(db, actor.id, task_id=task_id)
    counts = {
        "total": len(items),
        "pending": sum(1 for i in items if i["review_state"] != "submitted"),
        "draft": sum(1 for i in items if i["review_state"] == "draft"),
        "reviewed": sum(1 for i in items if i["review_state"] == "submitted"),
    }
    if status == "pending":
        filtered = [i for i in items if i["review_state"] != "submitted"]
    elif status == "reviewed":
        filtered = [i for i in items if i["review_state"] == "submitted"]
    else:
        filtered = items
    return {"counts": counts, "items": filtered}


@router.get("/blind-reviews/{assignment_id}")
def get_blind_review_detail(assignment_id: UUID, actor: Actor, db: Database):
    assignment, review_round, task, submission = _get_assignment_for_reviewer(db, assignment_id, actor)
    review = db.scalar(select(FinalReview).where(FinalReview.assignment_id == assignment.id))
    return project_blind_assignment_dto(
        assignment=assignment,
        review_round=review_round,
        task=task,
        submission=submission,
        review=review,
        rubric_config=_rubric(task),
    )


@router.put("/blind-reviews/{assignment_id}/draft")
def save_blind_review_draft(assignment_id: UUID, data: ReviewDraftInput, actor: Actor, db: Database):
    assignment, review_round, task, submission = _get_assignment_for_reviewer(db, assignment_id, actor, lock=True)
    if assignment.status == "submitted":
        raise HTTPException(409, "该盲审终评已提交，不可修改")
    review = db.scalar(
        select(FinalReview).where(FinalReview.assignment_id == assignment.id).with_for_update()
    )
    if review is not None and review.status == "submitted":
        raise HTTPException(409, "该盲审终评已提交，不可修改")

    cleaned_scores, weighted = _validate_scores(data.scores, _rubric(task), require_all=False)
    excerpts = [item.model_dump() for item in data.excerpts]
    ts = now()
    if review is None:
        review = FinalReview(
            workspace_id=assignment.workspace_id,
            task_id=assignment.task_id,
            submission_id=submission.id,
            reviewer_id=actor.id,
            round_no=review_round.round_no,
            assignment_id=assignment.id,
            status="draft",
            verdict=data.verdict,
            scores=cleaned_scores,
            weighted_score=weighted,
            comment=data.comment,
            excerpts=excerpts,
            updated_at=ts,
        )
        db.add(review)
    else:
        review.verdict = data.verdict
        review.scores = cleaned_scores
        review.weighted_score = weighted
        review.comment = data.comment
        review.excerpts = excerpts
        review.updated_at = ts

    assignment.status = "in_progress"
    assignment.updated_at = ts
    db.commit()
    return project_blind_assignment_dto(
        assignment=assignment,
        review_round=review_round,
        task=task,
        submission=submission,
        review=review,
        rubric_config=_rubric(task),
    )


@router.post("/blind-reviews/{assignment_id}/submit")
def submit_blind_review(assignment_id: UUID, data: BlindReviewSubmitInput, actor: Actor, db: Database):
    assignment, review_round, task, submission = _get_assignment_for_reviewer(db, assignment_id, actor, lock=True)
    if assignment.status == "submitted":
        raise HTTPException(409, "该盲审终评已提交，不可重复提交")
    review = db.scalar(
        select(FinalReview).where(FinalReview.assignment_id == assignment.id).with_for_update()
    )
    if review is not None and review.status == "submitted":
        raise HTTPException(409, "该盲审终评已提交，不可重复提交")

    cleaned_scores, weighted = _validate_scores(data.scores, _rubric(task), require_all=True)
    ts = now()
    if review is None:
        review = FinalReview(
            workspace_id=assignment.workspace_id,
            task_id=assignment.task_id,
            submission_id=submission.id,
            reviewer_id=actor.id,
            round_no=review_round.round_no,
            assignment_id=assignment.id,
            status="submitted",
            verdict=data.verdict,
            scores=cleaned_scores,
            weighted_score=weighted,
            comment=data.comment,
            excerpts=data.excerpts,
            submitted_at=ts,
            updated_at=ts,
        )
        db.add(review)
    else:
        review.status = "submitted"
        review.verdict = data.verdict
        review.scores = cleaned_scores
        review.weighted_score = weighted
        review.comment = data.comment
        review.excerpts = data.excerpts
        review.submitted_at = ts
        review.updated_at = ts

    assignment.status = "submitted"
    assignment.updated_at = ts
    db.flush()

    # Auto-complete the locked round once all non-recused assignments are submitted.
    remaining_open = db.scalar(
        select(func.count(ReviewAssignment.id)).where(
            ReviewAssignment.round_id == review_round.id,
            ReviewAssignment.status.in_(("assigned", "in_progress")),
        )
    ) or 0
    if review_round.status == "locked" and remaining_open == 0:
        review_round.status = "completed"
        review_round.updated_at = ts

    # Evaluate authoritative consensus & finalize workspace when agreed or arbitrated (D-10).
    consensus = evaluate_submission_consensus(
        db, submission_id=submission.id, workspace_id=assignment.workspace_id
    )
    if consensus["consensus_status"] in ("agreed", "arbitrated") and consensus["final_verdict"]:
        workspace = db.get(PaperWorkspace, assignment.workspace_id, with_for_update=True)
        if workspace is not None:
            new_ws_status = (
                "revision_requested" if consensus["final_verdict"] == "revision_requested" else "reviewed"
            )
            if workspace.status != new_ws_status:
                workspace.status = new_ws_status
                workspace.updated_at = ts
            emit_workspace_event(
                db,
                workspace_id=workspace.id,
                kind="review_finalized",
                entity_id=submission.id,
                actor_id=None,
            )

    dto = project_blind_assignment_dto(
        assignment=assignment,
        review_round=review_round,
        task=task,
        submission=submission,
        review=review,
        rubric_config=_rubric(task),
    )
    queue_items = _blind_queue_rows(db, actor.id, task_id=assignment.task_id)
    next_pending = next(
        (i["assignment_id"] for i in queue_items if i["assignment_id"] != str(assignment.id) and i["review_state"] != "submitted"),
        None,
    )
    db.commit()
    return {
        "assignment": dto,
        "next_pending_assignment_id": next_pending,
        "consensus": sanitize_consensus_for_blind_reviewer(consensus),
    }


def _blind_pdf_headers(blind_code: str) -> dict[str, str]:
    safe_code = "".join(ch for ch in blind_code if ch.isalnum() or ch in ("-", "_")) or "blind"
    return {
        "Accept-Ranges": "bytes",
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
        "Content-Disposition": f'inline; filename="{safe_code}.pdf"',
    }


def _resolve_redacted_pdf(submission: FormalSubmission) -> tuple[Path, int]:
    if (submission.file_ext or "").lower() not in {"pdf", "docx"}:
        raise HTTPException(409, "仅 PDF 或 DOCX 正式交付支持脱敏 PDF 流")
    try:
        redacted_path = get_or_create_redacted_pdf(submission)
    except FileNotFoundError as exc:
        raise HTTPException(503, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return redacted_path, redacted_path.stat().st_size


@router.head("/blind-reviews/{assignment_id}/source-pdf")
def head_blind_source_pdf(assignment_id: UUID, actor: Actor, db: Database):
    assignment, _, _, submission = _get_assignment_for_reviewer(db, assignment_id, actor)
    blind_code = assignment.blind_code
    db.close()
    _, total = _resolve_redacted_pdf(submission)
    return Response(
        status_code=200,
        media_type="application/pdf",
        headers=_blind_pdf_headers(blind_code) | {"Content-Length": str(total)},
    )


@router.get("/blind-reviews/{assignment_id}/source-pdf")
def get_blind_source_pdf(assignment_id: UUID, request: Request, actor: Actor, db: Database):
    assignment, _, _, submission = _get_assignment_for_reviewer(db, assignment_id, actor)
    blind_code = assignment.blind_code
    db.close()
    redacted_path, total = _resolve_redacted_pdf(submission)
    headers = _blind_pdf_headers(blind_code)
    range_header = request.headers.get("range")
    if not range_header:
        return StreamingResponse(
            _stream_file_slice(redacted_path, 0, total),
            status_code=200,
            media_type="application/pdf",
            headers=headers | {"Content-Length": str(total)},
        )
    parsed = _parse_single_range(range_header, total)
    if parsed is None:
        return Response(
            status_code=416,
            headers=headers | {"Content-Range": f"bytes */{total}"},
        )
    start, end = parsed
    length = end - start + 1
    return StreamingResponse(
        _stream_file_slice(redacted_path, start, length),
        status_code=206,
        media_type="application/pdf",
        headers=headers | {
            "Content-Range": f"bytes {start}-{end}/{total}",
            "Content-Length": str(length),
        },
    )


@router.get("/blind-reviews/{assignment_id}/original")
def download_blind_original(assignment_id: UUID, actor: Actor, db: Database):
    assignment, _, _, submission = _get_assignment_for_reviewer(db, assignment_id, actor)
    safe_code = "".join(ch for ch in assignment.blind_code if ch.isalnum() or ch in ("-", "_")) or "blind"
    if submission.file_ext == "pdf":
        redacted_path, _ = _resolve_redacted_pdf(submission)
        data = redacted_path.read_bytes()
        media_type = "application/pdf"
        ext = "pdf"
    else:
        orig_path = settings.storage_dir / "formal-submissions" / submission.sha256
        try:
            data = orig_path.read_bytes()
        except OSError as exc:
            raise HTTPException(503, "正式交付原件暂不可用") from exc
        if sha256(data).hexdigest() != submission.sha256:
            raise HTTPException(409, "正式交付原件完整性校验失败")
        media_type = DOCX_TYPE
        ext = "docx"
    return Response(
        data,
        media_type=media_type,
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": f'attachment; filename="{safe_code}.{ext}"',
        },
    )
