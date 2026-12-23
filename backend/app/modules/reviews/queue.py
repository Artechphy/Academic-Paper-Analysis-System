"""Mentor continuous final review queue, auto-saved drafts, and immutable verdicts."""
from decimal import Decimal, ROUND_HALF_UP
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator
from sqlalchemy import exists, func, select

from app.db.models import (
    ClassGroup, FinalReview, FormalSubmission, Issue, PaperTask, PaperVersion, PaperWorkspace,
    ReviewAssignment, User,
)
from app.modules.auth.router import Actor, Database, RequestModel, require_role
from app.modules.issues.service import public_anchor, record_event, returned_title
from app.modules.reviews.consensus import assigned_submission_ids
from app.modules.reviews.router import _rubric, _submission_payload, now

router = APIRouter(tags=["连续终评"])

Verdict = Literal["approved", "revision_requested", "rejected"]


class ReviewExcerpt(BaseModel):
    model_config = ConfigDict(extra="forbid")
    paragraph_index: int | None = None
    page: int | None = None
    text: str = Field(min_length=1, max_length=1000)

    @field_validator("text")
    @classmethod
    def reject_nul(cls, value: str) -> str:
        if "\x00" in value:
            raise ValueError("摘录含非法空字符")
        return value.strip()


class ReviewDraftInput(RequestModel):
    verdict: Verdict | None = None
    scores: dict[str, int | float | None] = Field(default_factory=dict)
    comment: str = Field(default="", max_length=10000)
    excerpts: list[ReviewExcerpt] = Field(default_factory=list, max_length=30)

    @field_validator("comment")
    @classmethod
    def reject_nul_comment(cls, value: str) -> str:
        if "\x00" in value:
            raise ValueError("评语含非法空字符")
        return value


class ReviewSubmitInput(RequestModel):
    verdict: Verdict
    scores: dict[str, int | float]
    comment: str = Field(min_length=1, max_length=10000)
    excerpts: list[ReviewExcerpt] = Field(default_factory=list, max_length=30)
    create_issue: bool = False
    ai_assisted: StrictBool

    @field_validator("comment")
    @classmethod
    def require_non_blank_comment(cls, value: str) -> str:
        if "\x00" in value:
            raise ValueError("评语含非法空字符")
        if not value.strip():
            raise ValueError("请填写终评评语")
        return value.strip()


def _effective_reviewer_id(workspace: PaperWorkspace) -> UUID | None:
    return workspace.reviewer_id or workspace.mentor_id


def _assert_reviewer(workspace: PaperWorkspace, actor: User) -> None:
    require_role(actor, "mentor")
    if _effective_reviewer_id(workspace) != actor.id:
        raise HTTPException(403, "仅指定评审导师可执行终评")


def _assert_mentor_decides(db, sub: FormalSubmission) -> None:
    if assigned_submission_ids(db, [sub.id]):
        raise HTTPException(409, "这次提交已分派评委，由评委给出终评，导师不能再提交")


def _review_payload(review: FinalReview, reviewer_name: str | None = None) -> dict:
    return {
        "id": review.id,
        "workspace_id": review.workspace_id,
        "task_id": review.task_id,
        "submission_id": review.submission_id,
        "reviewer_id": review.reviewer_id,
        "reviewer_name": reviewer_name,
        "status": review.status,
        "verdict": review.verdict,
        "scores": review.scores,
        "weighted_score": float(review.weighted_score) if review.weighted_score is not None else None,
        "comment": review.comment,
        "excerpts": review.excerpts,
        "ai_assisted": review.ai_assisted,
        "submitted_at": review.submitted_at,
        "created_at": review.created_at,
        "updated_at": review.updated_at,
    }


def _validate_scores(raw_scores: dict[str, int | float | None], rubric: list[dict], *, require_all: bool):
    allowed = {d["id"]: Decimal(str(d["weight"])) for d in rubric}
    cleaned: dict[str, int | float] = {}
    for key, val in raw_scores.items():
        if key not in allowed:
            raise HTTPException(422, f"未知评分维度: {key}")
        if val is None:
            continue
        if isinstance(val, bool) or not isinstance(val, (int, float)) or val < 0 or val > 100:
            raise HTTPException(422, "各维度评分须为 0 至 100 的数值")
        cleaned[key] = val
    if require_all and set(cleaned) != set(allowed):
        raise HTTPException(422, "请完成全部评分维度后再提交终评")
    if set(cleaned) == set(allowed):
        total = sum(Decimal(str(cleaned[k])) * weight for k, weight in allowed.items()) / Decimal("100")
        weighted = total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    else:
        weighted = None
    return cleaned, weighted


def _carried_draft(db, workspace_id: UUID, latest_sub: FormalSubmission, current_review: FinalReview | None):
    if current_review is not None:
        return None
    last_submitted_seq = db.scalar(
        select(func.max(FormalSubmission.sequence))
        .join(FinalReview, FinalReview.submission_id == FormalSubmission.id)
        .where(
            FormalSubmission.workspace_id == workspace_id,
            FormalSubmission.sequence < latest_sub.sequence,
            FinalReview.status == "submitted",
        )
    ) or 0
    row = db.execute(
        select(FinalReview, FormalSubmission.sequence)
        .join(FormalSubmission, FormalSubmission.id == FinalReview.submission_id)
        .where(
            FormalSubmission.workspace_id == workspace_id,
            FormalSubmission.sequence < latest_sub.sequence,
            FormalSubmission.sequence > last_submitted_seq,
            FinalReview.status == "draft",
            FinalReview.assignment_id.is_(None),
        )
        .order_by(FormalSubmission.sequence.desc())
        .limit(1)
    ).first()
    if not row:
        return None
    draft, seq = row
    return {
        "submission_id": draft.submission_id,
        "sequence": seq,
        "verdict": draft.verdict,
        "scores": draft.scores,
        "weighted_score": float(draft.weighted_score) if draft.weighted_score is not None else None,
        "comment": draft.comment,
        "excerpts": draft.excerpts,
        "updated_at": draft.updated_at,
    }


def _queue_entries(db, actor_id: UUID, task_id: UUID | None = None) -> list[dict]:
    latest_seq_sq = (
        select(
            FormalSubmission.workspace_id,
            func.max(FormalSubmission.sequence).label("max_seq"),
            func.count(FormalSubmission.id).label("sub_count"),
        )
        .group_by(FormalSubmission.workspace_id)
        .subquery()
    )
    query = (
        select(
            PaperWorkspace,
            PaperTask,
            User,
            ClassGroup.name,
            FormalSubmission,
            FinalReview,
            latest_seq_sq.c.sub_count,
        )
        .join(latest_seq_sq, latest_seq_sq.c.workspace_id == PaperWorkspace.id)
        .join(
            FormalSubmission,
            (FormalSubmission.workspace_id == PaperWorkspace.id)
            & (FormalSubmission.sequence == latest_seq_sq.c.max_seq),
        )
        .join(PaperTask, PaperTask.id == PaperWorkspace.task_id)
        .join(User, User.id == PaperWorkspace.student_id)
        .outerjoin(ClassGroup, ClassGroup.id == PaperWorkspace.class_id)
        .outerjoin(
            FinalReview,
            (FinalReview.submission_id == FormalSubmission.id) & FinalReview.assignment_id.is_(None),
        )
        .where(
            func.coalesce(PaperWorkspace.reviewer_id, PaperWorkspace.mentor_id) == actor_id,
            # Reviewers of a round decide the submissions assigned to them. What the mentor submitted before stays listed.
            (FinalReview.status == "submitted")
            | ~exists().where(ReviewAssignment.submission_id == FormalSubmission.id),
        )
    )
    if task_id is not None:
        query = query.where(PaperWorkspace.task_id == task_id)

    entries = []
    for ws, task, student, class_name, sub, review, sub_count in db.execute(query):
        carried = _carried_draft(db, ws.id, sub, review)
        if review is not None:
            review_state = review.status
        elif carried is not None:
            review_state = "draft"
        else:
            review_state = "unstarted"
        entries.append({
            "workspace_id": ws.id,
            "task_id": task.id,
            "task_title": task.title,
            "student_id": student.id,
            "student_name": student.display_name,
            "student_no": student.student_no,
            "class_id": ws.class_id,
            "class_name": class_name,
            "workspace_status": ws.status,
            "submission": _submission_payload(sub),
            "review_state": review_state,
            "review": _review_payload(review) if review else None,
            "carried_draft": carried,
            "resubmitted_since_draft": carried is not None,
            "rubric_config": _rubric(task),
            "history_count": sub_count,
            "_sort_pending": 0 if review_state != "submitted" else 1,
            "_sort_sub_at": sub.submitted_at,
            "_sort_rev_at": review.submitted_at if review and review.submitted_at else sub.submitted_at,
        })

    pending = [e for e in entries if e["_sort_pending"] == 0]
    done = [e for e in entries if e["_sort_pending"] == 1]
    pending.sort(key=lambda e: (e["_sort_sub_at"], str(e["workspace_id"])))
    done.sort(key=lambda e: (e["_sort_rev_at"], str(e["workspace_id"])), reverse=True)
    ordered = pending + done
    for e in ordered:
        del e["_sort_pending"], e["_sort_sub_at"], e["_sort_rev_at"]
    return ordered


def _next_pending_submission_id(db, actor_id: UUID, current_workspace_id: UUID, task_id: UUID | None = None) -> UUID | None:
    same_task = _queue_entries(db, actor_id, task_id) if task_id else []
    for item in same_task:
        if item["review_state"] != "submitted" and item["workspace_id"] != current_workspace_id:
            return item["submission"]["id"]
    all_items = _queue_entries(db, actor_id, None)
    for item in all_items:
        if item["review_state"] != "submitted" and item["workspace_id"] != current_workspace_id:
            return item["submission"]["id"]
    return None


@router.get("/review-queue")
def list_review_queue(
    actor: Actor,
    db: Database,
    task_id: UUID | None = Query(default=None),
    status: Literal["all", "pending", "reviewed"] = Query(default="all"),
):
    require_role(actor, "mentor")
    entries = _queue_entries(db, actor.id, task_id)
    counts = {
        "total": len(entries),
        "pending": sum(1 for e in entries if e["review_state"] != "submitted"),
        "draft": sum(1 for e in entries if e["review_state"] == "draft"),
        "reviewed": sum(1 for e in entries if e["review_state"] == "submitted"),
    }
    if status == "pending":
        filtered = [e for e in entries if e["review_state"] != "submitted"]
    elif status == "reviewed":
        filtered = [e for e in entries if e["review_state"] == "submitted"]
    else:
        filtered = entries
    return {"counts": counts, "items": filtered}


@router.get("/review-queue/{submission_id}")
def review_queue_detail(submission_id: UUID, actor: Actor, db: Database):
    require_role(actor, "mentor")
    sub = db.get(FormalSubmission, submission_id)
    if sub is None:
        raise HTTPException(404, "正式交付记录不存在")
    workspace = db.get(PaperWorkspace, sub.workspace_id)
    _assert_reviewer(workspace, actor)
    task = db.get(PaperTask, workspace.task_id)
    student = db.get(User, workspace.student_id)
    group = db.get(ClassGroup, workspace.class_id) if workspace.class_id else None

    all_subs = db.scalars(
        select(FormalSubmission)
        .where(FormalSubmission.workspace_id == workspace.id)
        .order_by(FormalSubmission.sequence.desc())
    ).all()
    is_latest = bool(all_subs and all_subs[0].id == sub.id)
    current_review = db.scalar(
        select(FinalReview).where(FinalReview.submission_id == sub.id, FinalReview.assignment_id.is_(None))
    )
    if current_review is None or current_review.status != "submitted":
        _assert_mentor_decides(db, sub)
    carried = _carried_draft(db, workspace.id, sub, current_review) if is_latest else None

    prev_reviews = [
        _review_payload(rev, name) | {"sequence": seq}
        for rev, seq, name in db.execute(
            select(FinalReview, FormalSubmission.sequence, User.display_name)
            .join(FormalSubmission, FormalSubmission.id == FinalReview.submission_id)
            .join(User, User.id == FinalReview.reviewer_id)
            .where(
                FinalReview.workspace_id == workspace.id,
                FinalReview.status == "submitted",
                FinalReview.submission_id != sub.id,
            )
            .order_by(FormalSubmission.sequence.desc())
        )
    ]
    issues = db.scalars(
        select(Issue).where(Issue.workspace_id == workspace.id, Issue.source == "manual")
        .order_by(Issue.created_at.desc(), Issue.id)
    ).all()
    issues_summary = {
        "manual_open": sum(1 for i in issues if i.status != "closed"),
        "manual_closed": sum(1 for i in issues if i.status == "closed"),
        "items": [
            {
                "id": i.id,
                "title": i.title,
                "category": i.category,
                "status": i.status,
                "anchor": public_anchor(i.anchor),
            }
            for i in issues
        ],
    }
    reviewer_name = None
    if current_review is not None:
        reviewer = db.get(User, current_review.reviewer_id)
        reviewer_name = reviewer.display_name if reviewer else None

    return {
        "submission": _submission_payload(sub),
        "is_latest_submission": is_latest,
        "workspace": {
            "id": workspace.id,
            "task_id": task.id,
            "task_title": task.title,
            "student_id": student.id,
            "student_name": student.display_name,
            "student_no": student.student_no,
            "class_id": workspace.class_id,
            "class_name": group.name if group else None,
            "status": workspace.status,
        },
        "review": _review_payload(current_review, reviewer_name) if current_review else None,
        "carried_draft": carried,
        "resubmitted_since_draft": carried is not None,
        "previous_reviews": prev_reviews,
        "previous_submissions": [_submission_payload(s) for s in all_subs],
        "issues_summary": issues_summary,
        "rubric_config": _rubric(task),
        "next_pending_submission_id": _next_pending_submission_id(db, actor.id, workspace.id, task.id),
    }


def _lock_submission_for_review(db, submission_id: UUID, actor: User):
    sub = db.get(FormalSubmission, submission_id)
    if sub is None:
        raise HTTPException(404, "正式交付记录不存在")
    workspace = db.get(PaperWorkspace, sub.workspace_id, with_for_update=True)
    _assert_reviewer(workspace, actor)
    latest_seq = db.scalar(
        select(func.max(FormalSubmission.sequence)).where(FormalSubmission.workspace_id == workspace.id)
    )
    if sub.sequence != latest_seq:
        raise HTTPException(409, "学生已提交更新的正式版本，请切换到最新交付版本评审")
    review = db.scalar(
        select(FinalReview)
        .where(FinalReview.submission_id == sub.id, FinalReview.assignment_id.is_(None))
        .with_for_update()
    )
    if review is not None and review.status == "submitted":
        raise HTTPException(409, "该正式交付已完成终评，不可修改")
    # Read after the workspace row is locked: locking a round waits for that row, so the two cannot miss each other.
    _assert_mentor_decides(db, sub)
    task = db.get(PaperTask, workspace.task_id)
    return sub, workspace, task, review


@router.put("/submissions/{submission_id}/review/draft")
def save_review_draft(submission_id: UUID, data: ReviewDraftInput, actor: Actor, db: Database):
    sub, workspace, task, review = _lock_submission_for_review(db, submission_id, actor)
    rubric = _rubric(task)
    cleaned_scores, weighted = _validate_scores(data.scores, rubric, require_all=False)
    excerpts = [e.model_dump() for e in data.excerpts]
    if review is None:
        review = FinalReview(
            workspace_id=workspace.id,
            task_id=task.id,
            submission_id=sub.id,
            reviewer_id=actor.id,
            status="draft",
            verdict=data.verdict,
            scores=cleaned_scores,
            weighted_score=weighted,
            comment=data.comment,
            excerpts=excerpts,
        )
        db.add(review)
    else:
        review.reviewer_id = actor.id
        review.verdict = data.verdict
        review.scores = cleaned_scores
        review.weighted_score = weighted
        review.comment = data.comment
        review.excerpts = excerpts
        review.updated_at = now()
    db.flush()
    payload = _review_payload(review, actor.display_name)
    db.commit()
    return payload


@router.post("/submissions/{submission_id}/review/submit")
def submit_final_review(submission_id: UUID, data: ReviewSubmitInput, actor: Actor, db: Database):
    sub, workspace, task, review = _lock_submission_for_review(db, submission_id, actor)
    rubric = _rubric(task)
    cleaned_scores, weighted = _validate_scores(data.scores, rubric, require_all=True)
    excerpts = [e.model_dump() for e in data.excerpts]
    ts = now()
    if review is None:
        review = FinalReview(
            workspace_id=workspace.id,
            task_id=task.id,
            submission_id=sub.id,
            reviewer_id=actor.id,
            status="submitted",
            verdict=data.verdict,
            scores=cleaned_scores,
            weighted_score=weighted,
            comment=data.comment,
            excerpts=excerpts,
            ai_assisted=data.ai_assisted,
            submitted_at=ts,
        )
        db.add(review)
    else:
        review.reviewer_id = actor.id
        review.status = "submitted"
        review.verdict = data.verdict
        review.scores = cleaned_scores
        review.weighted_score = weighted
        review.comment = data.comment
        review.excerpts = excerpts
        review.ai_assisted = data.ai_assisted
        review.submitted_at = ts
        review.updated_at = ts

    workspace.status = "revision_requested" if data.verdict == "revision_requested" else "reviewed"
    if data.create_issue and data.verdict == "revision_requested":
        version = db.get(PaperVersion, sub.version_id)
        if version is not None:
            first_excerpt = excerpts[0] if excerpts else {}
            anchor = {
                "version_id": str(sub.version_id),
                "paragraph_index": first_excerpt.get("paragraph_index"),
                "page": first_excerpt.get("page"),
                "excerpt": first_excerpt.get("text", "")[:120],
            }
            issue = Issue(
                workspace_id=workspace.id,
                source="manual",
                status="open",
                title=returned_title(sub.sequence),
                category="内容",
                body=data.comment[:3000],
                anchor=anchor,
                ai_assisted=data.ai_assisted,
            )
            db.add(issue)
            record_event(db, issue, version, "create", actor=actor, ai_assisted=data.ai_assisted)

    db.flush()
    next_id = _next_pending_submission_id(db, actor.id, workspace.id, task.id)
    result = {
        "review": _review_payload(review, actor.display_name),
        "workspace_status": workspace.status,
        "next_pending_submission_id": next_id,
    }
    db.commit()
    return result
