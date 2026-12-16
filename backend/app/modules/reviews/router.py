"""Immutable formal paper submissions and confirmation snapshots."""
from datetime import UTC, datetime
from hashlib import sha256
import json
from pathlib import Path
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import Field
from sqlalchemy import func, select

from app.config import settings
from app.db.models import (
    CheckRun, FinalReview, FormalSubmission, Issue, Paper, PaperTask, PaperVersion,
    ReviewAssignment, ReviewRound, SpecSnapshot, SubmissionGraceGrant, User,
)
from app.modules.auth.router import Actor, Database, RequestModel, require_role
from app.modules.reviews.blind import BLIND_SELF_CHECKLIST, active_blind_round_mode
from app.modules.tasks.router import FIXED_RUBRIC, SubmissionPolicy
from app.modules.workspaces.router import _version_for_actor, _workspace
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
        "run_id": item.run_id,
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


def _ensure_submittable(db, workspace, task: PaperTask, version: PaperVersion, paper: Paper, run: CheckRun | None):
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
    if version.is_void or version.analysis_status != "completed" or run is None:
        raise HTTPException(409, "请先选择已完成分析的有效版本")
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


def _build_preview(
    db, workspace, task: PaperTask, version: PaperVersion, paper: Paper, run: CheckRun,
    policy: dict, *, is_overdue: bool = False, grace_grant: SubmissionGraceGrant | None = None,
) -> dict:
    spec_id = run.spec_snapshot_id or version.spec_snapshot_id
    spec = db.get(SpecSnapshot, spec_id)
    if spec is None:
        raise HTTPException(409, "规范快照不可用")
    issues = db.scalars(
        select(Issue).where(Issue.workspace_id == workspace.id).order_by(Issue.source, Issue.created_at, Issue.id)
    ).all()
    auto_issues = [
        {"id": str(i.id), "rule_code": i.rule_code, "title": i.title, "status": i.status, "remaining": i.remaining}
        for i in issues if i.source == "auto"
    ]
    manual_issues = [
        {"id": str(i.id), "title": i.title, "category": i.category, "status": i.status}
        for i in issues if i.source == "manual"
    ]
    auto_open = sum(1 for i in auto_issues if i["status"] != "closed")
    manual_open = sum(1 for i in manual_issues if i["status"] != "closed")
    rubric_config = _rubric(task)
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
        "version_id": str(version.id),
        "version_no": version.version_no,
        "run_id": str(run.id),
        "spec_snapshot_id": str(spec.id),
        "spec_version": spec.version,
        "spec_name": spec.name,
        "spec_sha256": spec.sha256,
        "file_name": paper.file_name,
        "file_ext": paper.file_ext,
        "file_size": paper.file_size,
        "file_sha256": paper.sha256,
        "verdict": run.verdict,
        "score": float(run.score),
        "error_count": run.error_count,
        "warning_count": run.warning_count,
        "auto_open": auto_open,
        "manual_open": manual_open,
        "auto_issues": auto_issues,
        "manual_issues": manual_issues,
        "rubric_config": rubric_config,
        "submission_policy": policy,
        "is_overdue": is_overdue,
        "grace_grant": grace_info,
    }
    confirmation = sha256(json.dumps(snapshot, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    max_seq = db.scalar(
        select(func.max(FormalSubmission.sequence)).where(FormalSubmission.workspace_id == workspace.id)
    ) or 0
    blind_mode = active_blind_round_mode(db, task.id)
    return {
        "version_id": version.id,
        "version_no": version.version_no,
        "run_id": run.id,
        "spec_snapshot_id": spec.id,
        "spec_version": spec.version,
        "spec_name": spec.name,
        "file_name": paper.file_name,
        "file_ext": paper.file_ext,
        "file_size": paper.file_size,
        "file_sha256": paper.sha256,
        "verdict": run.verdict,
        "score": float(run.score),
        "error_count": run.error_count,
        "warning_count": run.warning_count,
        "auto_open": auto_open,
        "manual_open": manual_open,
        "rubric_config": rubric_config,
        "submission_policy": policy,
        "submit_deadline": task.submit_deadline,
        "is_overdue": is_overdue,
        "grace_grant": grace_info,
        "blind_review_mode": blind_mode,
        "blind_self_checklist": list(BLIND_SELF_CHECKLIST) if blind_mode else [],
        "next_sequence": max_seq + 1,
        "confirmation": confirmation,
        "snapshot": snapshot,
    }


@router.get("/workspaces/{workspace_id}/submissions/preview")
def preview_submission(workspace_id: UUID, actor: Actor, db: Database, version_id: UUID = Query()):
    require_role(actor, "student")
    workspace = _workspace(db, workspace_id, actor)
    task = db.get(PaperTask, workspace.task_id)
    version, paper, run = _version_for_actor(workspace_id, version_id, actor, db)
    policy, is_overdue, grace_grant = _ensure_submittable(db, workspace, task, version, paper, run)
    return _build_preview(db, workspace, task, version, paper, run, policy, is_overdue=is_overdue, grace_grant=grace_grant)


@router.post("/workspaces/{workspace_id}/submissions")
def confirm_submission(workspace_id: UUID, data: ConfirmSubmission, actor: Actor, db: Database):
    require_role(actor, "student")
    workspace = _workspace(db, workspace_id, actor, lock=True)
    existing = db.scalar(
        select(FormalSubmission).where(
            FormalSubmission.workspace_id == workspace.id,
            FormalSubmission.version_id == data.version_id,
            FormalSubmission.confirmation == data.confirmation,
        )
    )
    if existing is not None:
        return _submission_payload(existing)

    task = db.get(PaperTask, workspace.task_id)
    version, paper, run = _version_for_actor(workspace_id, data.version_id, actor, db)
    policy, is_overdue, grace_grant = _ensure_submittable(db, workspace, task, version, paper, run)
    plan = _build_preview(db, workspace, task, version, paper, run, policy, is_overdue=is_overdue, grace_grant=grace_grant)
    if data.confirmation != plan["confirmation"]:
        raise HTTPException(409, "版本状态、问题或规范已变化，请重新确认后再提交")

    try:
        raw = Path(paper.storage_path).read_bytes()
    except OSError as exc:
        raise HTTPException(503, "论文原件暂不可用") from exc
    if sha256(raw).hexdigest() != paper.sha256:
        raise HTTPException(503, "论文原件校验失败")
    _store(raw, settings.storage_dir / "formal-submissions" / paper.sha256)

    submission = FormalSubmission(
        workspace_id=workspace.id,
        task_id=task.id,
        student_id=workspace.student_id,
        sequence=plan["next_sequence"],
        version_id=version.id,
        run_id=run.id,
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
    return [_submission_payload(item) for item in rows]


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
    query = (
        select(FinalReview, FormalSubmission.sequence, User.display_name, ReviewRound.mode)
        .join(FormalSubmission, FormalSubmission.id == FinalReview.submission_id)
        .join(User, User.id == FinalReview.reviewer_id)
        .outerjoin(ReviewAssignment, ReviewAssignment.id == FinalReview.assignment_id)
        .outerjoin(ReviewRound, ReviewRound.id == ReviewAssignment.round_id)
        .where(FinalReview.workspace_id == workspace_id)
        .order_by(FormalSubmission.sequence.desc(), FinalReview.round_no.asc(), FinalReview.created_at.asc(), FinalReview.id.asc())
    )
    if actor.role == "student":
        query = query.where(FinalReview.status == "submitted")
    rows = db.execute(query).all()
    blind_index_by_sub_round: dict[tuple[UUID, int], int] = {}
    items = []
    for review, seq, name, round_mode in rows:
        is_blind = round_mode in {"single_blind", "double_blind", "arbitration"}
        if actor.role == "student" and is_blind:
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
            "submitted_at": review.submitted_at,
            "updated_at": review.updated_at,
        })
    return items
