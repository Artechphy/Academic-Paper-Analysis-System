"""Task lifecycle management (deadline extension, archiving), per-student grace grants, and audit logs."""
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import AwareDatetime, Field, field_validator
from sqlalchemy import select

from app.db.models import (
    ClassMembership, PaperWorkspace, SpecSnapshot, SubmissionGraceGrant, TaskAuditLog, User,
)
from app.modules.auth.router import Actor, Database, RequestModel, require_role
from app.modules.tasks.router import _task_payload, get_task

router = APIRouter(tags=["任务延期与宽限审计"])
REVIEW_PERIOD = timedelta(days=7)  # The same default as for a new task.


def _now() -> datetime:
    return datetime.now(UTC)


class TaskLifecyclePatch(RequestModel):
    submit_deadline: AwareDatetime | None = None
    review_deadline: AwareDatetime | None = None
    status: Literal["published", "closed", "completed", "archived"] | None = None
    reason: str = Field(default="", max_length=1000)

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, value: str) -> str:
        if "\x00" in value:
            raise ValueError("原因含非法空字符")
        return value.strip()


class GraceGrantCreate(RequestModel):
    student_id: UUID
    expires_at: AwareDatetime
    reason: str = Field(min_length=1, max_length=1000)

    @field_validator("reason")
    @classmethod
    def require_reason(cls, value: str) -> str:
        if "\x00" in value:
            raise ValueError("原因含非法空字符")
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("请填写宽限授权原因")
        return cleaned


def _grant_status(grant: SubmissionGraceGrant, ts: datetime) -> str:
    if grant.consumed_submission_id is not None:
        return "consumed"
    if grant.revoked_at is not None:
        return "revoked"
    if grant.expires_at < ts:
        return "expired"
    return "active"


def _grant_payload(grant: SubmissionGraceGrant, users: dict[UUID, User], ts: datetime) -> dict:
    student = users.get(grant.student_id)
    granter = users.get(grant.granted_by)
    revoker = users.get(grant.revoked_by) if grant.revoked_by else None
    return {
        "id": grant.id,
        "task_id": grant.task_id,
        "workspace_id": grant.workspace_id,
        "student_id": grant.student_id,
        "student_name": student.display_name if student else None,
        "student_no": student.student_no if student else None,
        "granted_by": grant.granted_by,
        "granted_by_name": granter.display_name if granter else None,
        "expires_at": grant.expires_at,
        "reason": grant.reason,
        "status": _grant_status(grant, ts),
        "revoked_at": grant.revoked_at,
        "revoked_by": grant.revoked_by,
        "revoked_by_name": revoker.display_name if revoker else None,
        "consumed_submission_id": grant.consumed_submission_id,
        "created_at": grant.created_at,
    }


@router.patch("/tasks/{task_id}")
def update_task_lifecycle(task_id: UUID, request: TaskLifecyclePatch, actor: Actor, db: Database):
    require_role(actor, "secretary")
    task = get_task(db, task_id, lock=True)
    if task.status == "draft":
        raise HTTPException(409, "草稿任务请先发布后再调整期限或状态")
    if task.status == "archived":
        raise HTTPException(409, "已归档任务不可再修改")
    if request.submit_deadline is None and request.review_deadline is None and request.status is None:
        raise HTTPException(422, "请提供待调整的截止时间或状态")

    ts = _now()
    new_submit = request.submit_deadline or task.submit_deadline
    new_review = request.review_deadline or task.review_deadline
    if request.review_deadline is None and new_review is not None and new_review <= new_submit:
        new_review = new_submit + REVIEW_PERIOD  # The page no longer asks for it, so it must not block an extension.
    if new_review is not None and new_review <= new_submit:
        raise HTTPException(422, "评审截止须晚于提交截止")

    deadline_changed = (
        (request.submit_deadline is not None and request.submit_deadline != task.submit_deadline)
        or (request.review_deadline is not None and request.review_deadline != task.review_deadline)
    )
    status_changed = request.status is not None and request.status != task.status

    if deadline_changed:
        details = {
            "before": {
                "submit_deadline": task.submit_deadline.isoformat(),
                "review_deadline": task.review_deadline.isoformat() if task.review_deadline else None,
            },
            "after": {
                "submit_deadline": new_submit.isoformat(),
                "review_deadline": new_review.isoformat() if new_review else None,
            },
        }
        task.submit_deadline = new_submit
        task.review_deadline = new_review
        db.add(TaskAuditLog(
            task_id=task.id,
            actor_id=actor.id,
            action="extend_deadline",
            reason=request.reason or "调整任务截止时间",
            details=details,
        ))

    if status_changed:
        action_map = {
            "closed": "close",
            "completed": "complete",
            "archived": "archive",
            "published": "reopen",
        }
        old_status = task.status
        task.status = request.status
        db.add(TaskAuditLog(
            task_id=task.id,
            actor_id=actor.id,
            action=action_map[request.status],
            reason=request.reason or f"任务状态变更：{old_status} -> {request.status}",
            details={"before_status": old_status, "after_status": request.status},
        ))

    task.updated_at = ts
    snap = db.get(SpecSnapshot, task.active_spec_snapshot_id) if task.active_spec_snapshot_id else None
    db.flush()
    payload = _task_payload(task, snap.version if snap else None, None)
    db.commit()
    return payload


@router.post("/tasks/{task_id}/grace-grants", status_code=201)
def create_grace_grant(task_id: UUID, request: GraceGrantCreate, actor: Actor, db: Database):
    require_role(actor, "secretary")
    task = get_task(db, task_id, lock=True)
    if task.status not in {"published", "closed"}:
        raise HTTPException(409, "仅可对已发布或已截止的任务授予宽限权限")
    ts = _now()
    if request.expires_at <= ts:
        raise HTTPException(422, "宽限截止时间须晚于当前时间")

    student = db.get(User, request.student_id)
    if student is None or student.role != "student":
        raise HTTPException(404, "目标学生账号不存在")

    workspace = db.scalar(
        select(PaperWorkspace).where(
            PaperWorkspace.task_id == task.id,
            PaperWorkspace.student_id == student.id,
        )
    )
    if workspace is None and task.target_class_ids:
        target_uuids = [UUID(cid) for cid in task.target_class_ids]
        in_target = db.scalar(
            select(ClassMembership.id).where(
                ClassMembership.student_id == student.id,
                ClassMembership.class_id.in_(target_uuids),
                ClassMembership.status == "active",
            ).limit(1)
        )
        if not in_target:
            raise HTTPException(422, "该学生不在本任务适用范围内")

    grant = SubmissionGraceGrant(
        task_id=task.id,
        workspace_id=workspace.id if workspace else None,
        student_id=student.id,
        granted_by=actor.id,
        expires_at=request.expires_at,
        reason=request.reason,
    )
    db.add(grant)
    db.flush()
    db.add(TaskAuditLog(
        task_id=task.id,
        actor_id=actor.id,
        action="grant_grace",
        target_student_id=student.id,
        reason=request.reason,
        details={
            "grant_id": str(grant.id),
            "expires_at": request.expires_at.isoformat(),
        },
    ))
    db.flush()
    users = {student.id: student, actor.id: actor}
    payload = _grant_payload(grant, users, ts)
    db.commit()
    return payload


@router.get("/tasks/{task_id}/grace-grants")
def list_grace_grants(task_id: UUID, actor: Actor, db: Database):
    require_role(actor, "secretary")
    get_task(db, task_id)
    grants = db.scalars(
        select(SubmissionGraceGrant)
        .where(SubmissionGraceGrant.task_id == task_id)
        .order_by(SubmissionGraceGrant.created_at.desc(), SubmissionGraceGrant.id)
    ).all()
    if not grants:
        return []
    uid_set = set()
    for g in grants:
        uid_set.add(g.student_id)
        uid_set.add(g.granted_by)
        if g.revoked_by:
            uid_set.add(g.revoked_by)
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(uid_set)))}
    ts = _now()
    return [_grant_payload(g, users, ts) for g in grants]


@router.delete("/tasks/{task_id}/grace-grants/{grant_id}")
def revoke_grace_grant(task_id: UUID, grant_id: UUID, actor: Actor, db: Database):
    require_role(actor, "secretary")
    get_task(db, task_id)
    grant = db.get(SubmissionGraceGrant, grant_id, with_for_update=True)
    if grant is None or grant.task_id != task_id:
        raise HTTPException(404, "宽限授权记录不存在")
    if grant.consumed_submission_id is not None:
        raise HTTPException(409, "该宽限授权已被用于正式提交，不可撤销")
    if grant.revoked_at is not None:
        raise HTTPException(409, "该宽限授权已撤销")
    ts = _now()
    grant.revoked_at = ts
    grant.revoked_by = actor.id
    db.add(TaskAuditLog(
        task_id=task_id,
        actor_id=actor.id,
        action="revoke_grace",
        target_student_id=grant.student_id,
        reason="撤销未使用的宽限授权",
        details={"grant_id": str(grant.id)},
    ))
    db.flush()
    users = {
        u.id: u
        for u in db.scalars(select(User).where(User.id.in_({grant.student_id, grant.granted_by, actor.id})))
    }
    payload = _grant_payload(grant, users, ts)
    db.commit()
    return payload


@router.get("/tasks/{task_id}/audit-logs")
def list_task_audit_logs(task_id: UUID, actor: Actor, db: Database):
    require_role(actor, "secretary")
    get_task(db, task_id)
    logs = db.scalars(
        select(TaskAuditLog)
        .where(TaskAuditLog.task_id == task_id)
        .order_by(TaskAuditLog.created_at.desc(), TaskAuditLog.id)
    ).all()
    if not logs:
        return []
    uids = {log.actor_id for log in logs} | {log.target_student_id for log in logs if log.target_student_id}
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(uids)))}
    return [
        {
            "id": log.id,
            "task_id": log.task_id,
            "action": log.action,
            "actor_id": log.actor_id,
            "actor_name": users[log.actor_id].display_name if log.actor_id in users else None,
            "target_student_id": log.target_student_id,
            "target_student_name": (
                users[log.target_student_id].display_name
                if log.target_student_id and log.target_student_id in users
                else None
            ),
            "reason": log.reason,
            "details": log.details,
            "created_at": log.created_at,
        }
        for log in logs
    ]
