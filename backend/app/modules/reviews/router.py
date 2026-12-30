"""Immutable formal paper submissions and confirmation snapshots."""
from datetime import UTC, datetime
from hashlib import sha256
import json
from pathlib import Path
from subprocess import TimeoutExpired
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import Field
from sqlalchemy import func, select

from app.config import settings
from app.db.models import (
    FinalReview, FormalSubmission, Issue, Paper, PaperTask, PaperVersion,
    ReviewAssignment, ReviewRound, SpecSnapshot, SubmissionGraceGrant, TaskSpecUpgrade, User,
)
from app.modules.auth.router import Actor, Database, RequestModel, require_role
from app.modules.format_check.service import find_result, summarize
from app.modules.reviews.blind import BLIND_SELF_CHECKLIST, active_blind_round_mode
from app.modules.reviews.consensus import submission_conclusions
from app.modules.tasks.router import FIXED_RUBRIC, SubmissionPolicy
from app.modules.tasks.upgrades import compute_spec_diff
from app.modules.workspaces.router import _version_for_actor, _workspace
from app.parsers.entry import can_open
from app.services.paper_service import _store

router = APIRouter(tags=["正式交付"])
DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def now() -> datetime:
    return datetime.now(UTC)


class ConfirmSubmission(RequestModel):
    version_id: UUID
    confirmation: str = Field(min_length=64, max_length=64)


def _policy(task: PaperTask) -> dict:
    return SubmissionPolicy().model_dump() | (task.submission_policy or {})


def _rubric(task: PaperTask) -> list[dict]:
    return task.rubric_config or FIXED_RUBRIC


def _submission_payload(item: FormalSubmission) -> dict:
    return {
        "id": item.id,
        "workspace_id": item.workspace_id,
        "task_id": item.task_id,
        "student_id": item.student_id,
        "sequence": item.sequence,
        "version_id": item.version_id,
        "spec_snapshot_id": item.spec_snapshot_id,
        "confirmation": item.confirmation,
        "file_name": item.file_name,
        "file_ext": item.file_ext,
        "file_size": item.file_size,
        "sha256": item.sha256,
        "is_overdue": item.is_overdue,
        "snapshot": item.snapshot,
        "submitted_by": item.submitted_by,
        "submitted_at": item.submitted_at,
    }


def _active_grace_grant(db, task_id: UUID, student_id: UUID, ts: datetime) -> SubmissionGraceGrant | None:
    return db.scalar(
        select(SubmissionGraceGrant)
        .where(
            SubmissionGraceGrant.task_id == task_id,
            SubmissionGraceGrant.student_id == student_id,
            SubmissionGraceGrant.revoked_at.is_(None),
            SubmissionGraceGrant.consumed_submission_id.is_(None),
            SubmissionGraceGrant.expires_at >= ts,
        )
        .order_by(SubmissionGraceGrant.expires_at.desc(), SubmissionGraceGrant.created_at.desc())
        .limit(1)
    )


def _ensure_submittable(db, workspace, task: PaperTask, version: PaperVersion, paper: Paper):
    if task.status not in {"published", "closed"}:
        raise HTTPException(409, "任务不在提交期")
    ts = now()
    is_overdue = False
    grace_grant = None
    if task.status == "closed" or ts > task.submit_deadline:
        grace_grant = _active_grace_grant(db, task.id, workspace.student_id, ts)
        if grace_grant is None:
            raise HTTPException(409, "已超过提交截止时间")
        is_overdue = True
    if version.is_void:
        raise HTTPException(409, "该版本已作废，请选择其他版本")
    policy = _policy(task)
    if paper.file_ext not in policy["formats"]:
        raise HTTPException(409, "当前任务不支持提交该文件格式")
    existing_count = db.scalar(
        select(func.count(FormalSubmission.id)).where(FormalSubmission.workspace_id == workspace.id)
    ) or 0
    if existing_count > 0:
        if workspace.status == "reviewed":
            raise HTTPException(409, "论文已完成终评，不可重复提交")
        if workspace.status != "revision_requested" and not policy["allow_resubmit"]:
            raise HTTPException(409, "当前任务不允许重复正式提交")
    return policy, is_overdue, grace_grant


def _read_original(db, paper: Paper) -> bytes:
    """The original is checked on its own. Whether it has been parsed, or could be, does not matter here.

    Ends the current transaction first, so a slow check never holds a row lock or a database connection.
    A version keeps its file forever, so the result is still valid afterwards.
    """
    path, digest, file_ext = Path(paper.storage_path), paper.sha256, paper.file_ext
    db.rollback()
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise HTTPException(503, "论文原件暂不可用") from exc
    if sha256(raw).hexdigest() != digest:
        raise HTTPException(503, "论文原件校验失败")
    try:
        usable = can_open(raw, file_ext)
    except TimeoutExpired as exc:
        raise HTTPException(503, "暂时无法检查论文原件，请稍后重试") from exc
    if not usable:
        raise HTTPException(409, "论文原件无法打开，请检查文件后重新上传")
    return raw


def _spec_changes(db, task: PaperTask, uploaded: SpecSnapshot, current: SpecSnapshot) -> dict | None:
    if uploaded.id == current.id:
        return None
    # Walk back from the current specification to the one in force at upload.
    summaries, cursor = [], current.id
    upgrades = {row.new_snapshot_id: row for row in db.scalars(
        select(TaskSpecUpgrade).where(TaskSpecUpgrade.task_id == task.id))}
    while cursor != uploaded.id and cursor in upgrades:
        summaries.append(upgrades[cursor].summary)
        cursor = upgrades[cursor].previous_snapshot_id
    return compute_spec_diff(uploaded, current) | {"summaries": summaries[::-1]}


def _build_preview(
    db, workspace, task: PaperTask, version: PaperVersion, paper: Paper,
    policy: dict, *, is_overdue: bool = False, grace_grant: SubmissionGraceGrant | None = None,
) -> dict:
    spec = db.get(SpecSnapshot, task.active_spec_snapshot_id) if task.active_spec_snapshot_id else None
    uploaded_spec = db.get(SpecSnapshot, version.spec_snapshot_id)
    if spec is None or uploaded_spec is None:
        raise HTTPException(409, "规范快照不可用")
    manual_issues = [
        {"id": str(i.id), "title": i.title, "category": i.category, "status": i.status}
        for i in db.scalars(select(Issue).where(Issue.workspace_id == workspace.id, Issue.source == "manual")
                            .order_by(Issue.created_at, Issue.id))
    ]
    open_issues = [i for i in manual_issues if i["status"] != "closed"]
    rubric_config = _rubric(task)
    next_sequence = (db.scalar(
        select(func.max(FormalSubmission.sequence)).where(FormalSubmission.workspace_id == workspace.id)
    ) or 0) + 1
    grace_info = None
    if grace_grant is not None:
        granter = db.get(User, grace_grant.granted_by)
        grace_info = {
            "id": str(grace_grant.id),
            "granted_by": str(grace_grant.granted_by),
            "granted_by_name": granter.display_name if granter else None,
            "expires_at": grace_grant.expires_at.isoformat(),
            "reason": grace_grant.reason,
        }
    snapshot = {
        "sequence": next_sequence,
        "version_id": str(version.id),
        "version_no": version.version_no,
        "spec_snapshot_id": str(spec.id),
        "uploaded_spec_snapshot_id": str(uploaded_spec.id),
        "spec_version": spec.version,
        "spec_name": spec.name,
        "spec_sha256": spec.sha256,
        "constraints_sha256": sha256(spec.agent_constraints.encode("utf-8")).hexdigest(),
        "file_name": paper.file_name,
        "file_ext": paper.file_ext,
        "file_size": paper.file_size,
        "file_sha256": paper.sha256,
        "manual_open": len(open_issues),
        "manual_issues": manual_issues,
        "rubric_config": rubric_config,
        "submission_policy": policy,
        "is_overdue": is_overdue,
        "grace_grant": grace_info,
    }
    confirmation = sha256(json.dumps(snapshot, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    blind_mode = active_blind_round_mode(db, task.id)
    return {
        "version_id": version.id,
        "version_no": version.version_no,
        "spec_snapshot_id": spec.id,
        "uploaded_spec_snapshot_id": uploaded_spec.id,
        "spec_changes": _spec_changes(db, task, uploaded_spec, spec),
        "open_issues": open_issues,
        "spec_version": spec.version,
        "spec_name": spec.name,
        "file_name": paper.file_name,
        "file_ext": paper.file_ext,
        "file_size": paper.file_size,
        "file_sha256": paper.sha256,
        "manual_open": len(open_issues),
        "rubric_config": rubric_config,
        "submission_policy": policy,
        "submit_deadline": task.submit_deadline,
        "is_overdue": is_overdue,
        "grace_grant": grace_info,
        "blind_review_mode": blind_mode,
        "blind_self_checklist": list(BLIND_SELF_CHECKLIST) if blind_mode else [],
        "next_sequence": next_sequence,
        "confirmation": confirmation,
        "snapshot": snapshot,
    }


def _self_check(db, version: PaperVersion) -> dict | None:
    """The problems already known, read as a draft: how a final paper would fare is not shown before submitting (D-311).

    Not part of the confirmation, and never a reason to refuse.
    """
    result = find_result(db, version.id)
    if result is None:
        return None
    summary = summarize(result.items, "draft") if result.status == "completed" else {"remaining": None, "spots": None, "items": []}
    return {"status": result.status, "error": result.error, "remaining": summary["remaining"], "spots": summary["spots"],
            "problems": [{"title": item["title"], "count": len(item["issues"])} for item in summary["items"] if item["issues"]]}


@router.get("/workspaces/{workspace_id}/submissions/preview")
def preview_submission(workspace_id: UUID, actor: Actor, db: Database, version_id: UUID = Query()):
    require_role(actor, "student")
    workspace = _workspace(db, workspace_id, actor)
    task = db.get(PaperTask, workspace.task_id)
    version, paper = _version_for_actor(workspace_id, version_id, actor, db)
    policy, is_overdue, grace_grant = _ensure_submittable(db, workspace, task, version, paper)
    _read_original(db, paper)
    return _build_preview(db, workspace, task, version, paper, policy, is_overdue=is_overdue, grace_grant=grace_grant
                          ) | {"format_check": _self_check(db, version)}


def _already_delivered(db, workspace, data: ConfirmSubmission) -> FormalSubmission | None:
    """The delivery this request already made. Once the paper is returned, its confirmation is simply out of date."""
    if workspace.status == "revision_requested":
        return None
    return db.scalar(
        select(FormalSubmission).where(
            FormalSubmission.workspace_id == workspace.id,
            FormalSubmission.version_id == data.version_id,
            FormalSubmission.confirmation == data.confirmation,
        )
    )


@router.post("/workspaces/{workspace_id}/submissions")
def confirm_submission(workspace_id: UUID, data: ConfirmSubmission, actor: Actor, db: Database):
    require_role(actor, "student")
    delivered = _already_delivered(db, _workspace(db, workspace_id, actor), data)
    if delivered is not None:
        return _submission_payload(delivered)
    _, paper = _version_for_actor(workspace_id, data.version_id, actor, db)
    raw = _read_original(db, paper)
    # The same request may have been completed while the file was being checked, so look again under the lock.
    workspace = _workspace(db, workspace_id, actor, lock=True)
    delivered = _already_delivered(db, workspace, data)
    if delivered is not None:
        return _submission_payload(delivered)

    # Hold the task so its specification cannot be upgraded between this check and the commit.
    task = db.get(PaperTask, workspace.task_id, with_for_update={"read": True}, populate_existing=True)
    version, paper = _version_for_actor(workspace_id, data.version_id, actor, db)
    policy, is_overdue, grace_grant = _ensure_submittable(db, workspace, task, version, paper)
    plan = _build_preview(db, workspace, task, version, paper, policy, is_overdue=is_overdue, grace_grant=grace_grant)
    if data.confirmation != plan["confirmation"]:
        raise HTTPException(409, "规范或提交状态已变化，请重新确认后再提交")

    _store(raw, settings.storage_dir / "formal-submissions" / paper.sha256)

    submission = FormalSubmission(
        workspace_id=workspace.id,
        task_id=task.id,
        student_id=workspace.student_id,
        sequence=plan["next_sequence"],
        version_id=version.id,
        spec_snapshot_id=plan["spec_snapshot_id"],
        confirmation=plan["confirmation"],
        file_name=paper.file_name,
        file_ext=paper.file_ext,
        file_size=paper.file_size,
        sha256=paper.sha256,
        is_overdue=is_overdue,
        snapshot=plan["snapshot"],
        submitted_by=actor.id,
    )
    db.add(submission)
    workspace.status = "submitted"
    db.flush()
    if grace_grant is not None:
        grace_grant.consumed_submission_id = submission.id
        grace_grant.workspace_id = workspace.id
    payload = _submission_payload(submission)
    db.commit()
    return payload


@router.get("/workspaces/{workspace_id}/submissions")
def list_submissions(workspace_id: UUID, actor: Actor, db: Database):
    _workspace(db, workspace_id, actor)
    rows = db.scalars(
        select(FormalSubmission)
        .where(FormalSubmission.workspace_id == workspace_id)
        .order_by(FormalSubmission.sequence.desc())
    ).all()
    conclusions = submission_conclusions(db, [item.id for item in rows])
    return [_submission_payload(item) | {"conclusion": conclusions[item.id]} for item in rows]


@router.get("/workspaces/{workspace_id}/submissions/{submission_id}/original")
def download_submission_original(workspace_id: UUID, submission_id: UUID, actor: Actor, db: Database):
    _workspace(db, workspace_id, actor)
    sub = db.get(FormalSubmission, submission_id)
    if sub is None or sub.workspace_id != workspace_id:
        raise HTTPException(404, "正式交付记录不存在")
    try:
        data = (settings.storage_dir / "formal-submissions" / sub.sha256).read_bytes()
    except OSError as exc:
        raise HTTPException(503, "正式交付原件暂不可用") from exc
    if sha256(data).hexdigest() != sub.sha256:
        raise HTTPException(503, "正式交付原件校验失败")
    media_type = DOCX_TYPE if sub.file_ext == "docx" else "application/pdf"
    return Response(
        data,
        media_type=media_type,
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(sub.file_name, safe='')}",
        },
    )


@router.get("/workspaces/{workspace_id}/reviews")
def list_workspace_reviews(workspace_id: UUID, actor: Actor, db: Database):
    _workspace(db, workspace_id, actor)
    return visible_reviews(db, workspace_id, as_student=actor.role == "student")


def visible_reviews(db, workspace_id: UUID, *, as_student: bool) -> list[dict]:
    """Students see submitted reviews only, and blind reviewers under a code name."""
    query = (
        select(FinalReview, FormalSubmission.sequence, User.display_name, ReviewRound.mode)
        .join(FormalSubmission, FormalSubmission.id == FinalReview.submission_id)
        .join(User, User.id == FinalReview.reviewer_id)
        .outerjoin(ReviewAssignment, ReviewAssignment.id == FinalReview.assignment_id)
        .outerjoin(ReviewRound, ReviewRound.id == ReviewAssignment.round_id)
        .where(FinalReview.workspace_id == workspace_id)
        .order_by(FormalSubmission.sequence.desc(), FinalReview.round_no.asc(), FinalReview.created_at.asc(), FinalReview.id.asc())
    )
    if as_student:
        query = query.where(FinalReview.status == "submitted")
    rows = db.execute(query).all()
    blind_index_by_sub_round: dict[tuple[UUID, int], int] = {}
    items = []
    for review, seq, name, round_mode in rows:
        is_blind = round_mode in {"single_blind", "double_blind", "arbitration"}
        if as_student and is_blind:
            key = (review.submission_id, review.round_no)
            idx = blind_index_by_sub_round.get(key, 0)
            blind_index_by_sub_round[key] = idx + 1
            if round_mode == "arbitration":
                display_name = "匿名仲裁专家"
            else:
                letter = chr(ord("A") + (idx % 26))
                display_name = f"匿名评审专家 {letter}"
            reviewer_id = None
        else:
            display_name = name
            reviewer_id = review.reviewer_id
        items.append({
            "id": review.id,
            "submission_id": review.submission_id,
            "sequence": seq,
            "round_no": review.round_no,
            "review_mode": round_mode or "mentor_default",
            "reviewer_id": reviewer_id,
            "reviewer_name": display_name,
            "status": review.status,
            "verdict": review.verdict,
            "scores": review.scores,
            "weighted_score": float(review.weighted_score) if review.weighted_score is not None else None,
            "comment": review.comment,
            "excerpts": review.excerpts,
            "ai_assisted": review.ai_assisted,
            "submitted_at": review.submitted_at,
            "updated_at": review.updated_at,
        })
    return items
