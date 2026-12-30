"""Task specification upgrades and what they change for students."""
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import Field, field_validator
from sqlalchemy import select

from app.db.models import SpecSnapshot, TaskAuditLog, TaskSpecUpgrade, User
from app.modules.auth.router import Actor, Database, require_role
from app.modules.tasks.router import (
    ConfirmedConstraints, _access_context, _task_visible, freeze_snapshot, get_task, publishable_template,
)

router = APIRouter(tags=["规范升版"])


class SpecUpgradeRequest(ConfirmedConstraints):
    version: str = Field(min_length=1, max_length=32)
    summary: str = Field(min_length=1, max_length=2000)
    base: Literal["current_snapshot", "template"] = "current_snapshot"
    source_rule_set_id: UUID | None = None
    manual_checklist: list[str] | None = None

    @field_validator("version", "summary")
    @classmethod
    def non_blank(cls, value: str) -> str:
        if "\x00" in value:
            raise ValueError("内容包含非法空字符")
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("版本号与变更说明不能为空")
        return cleaned


def compute_spec_diff(previous: SpecSnapshot, new: SpecSnapshot) -> dict:
    old, current = previous.manual_checklist or [], new.manual_checklist or []
    old_lines, lines = previous.agent_constraints.splitlines(), new.agent_constraints.splitlines()
    return {
        "previous_version": previous.version,
        "new_version": new.version,
        "checklist_added": [item for item in current if item not in old],
        "checklist_removed": [item for item in old if item not in current],
        "constraints_added": [line for line in lines if line.strip() and line not in old_lines],
        "constraints_removed": [line for line in old_lines if line.strip() and line not in lines],
    }


def _snapshot_summary(snap: SpecSnapshot) -> dict:
    return {
        "id": snap.id,
        "source_rule_set_id": snap.source_rule_set_id,
        "code": snap.code,
        "version": snap.version,
        "name": snap.name,
        "degree_level": snap.degree_level,
        "sha256": snap.sha256,
        "manual_checklist": snap.manual_checklist,
        "agent_constraints": snap.agent_constraints,
        "created_at": snap.created_at,
    }


def _upgrade_payload(record: TaskSpecUpgrade, prev_ver: str | None, new_ver: str | None, actor_name: str | None) -> dict:
    return {
        "id": record.id,
        "task_id": record.task_id,
        "previous_snapshot_id": record.previous_snapshot_id,
        "previous_version": prev_ver,
        "new_snapshot_id": record.new_snapshot_id,
        "new_version": new_ver,
        "summary": record.summary,
        # Upgrades recorded before detection was removed also list rule changes. Those are not reported.
        "diff": {
            "previous_version": prev_ver, "new_version": new_ver,
            **{key: record.diff_payload.get(key, []) for key in (
                "checklist_added", "checklist_removed", "constraints_added", "constraints_removed")},
        },
        "upgraded_by": record.upgraded_by,
        "upgraded_by_name": actor_name,
        "created_at": record.created_at,
    }


@router.post("/tasks/{task_id}/spec-upgrades", status_code=201)
def upgrade_task_spec(task_id: UUID, request: SpecUpgradeRequest, actor: Actor, db: Database):
    require_role(actor, "secretary")
    task = get_task(db, task_id, lock=True)
    if task.status != "published" or task.active_spec_snapshot_id is None:
        raise HTTPException(409, "仅可对进行中的已发布任务执行规范升版")

    previous = db.get(SpecSnapshot, task.active_spec_snapshot_id)
    if previous is None:
        raise HTTPException(409, "当前任务的规范快照不可用")
    if request.version == previous.version:
        raise HTTPException(409, "新规范版本号须与当前版本不同")

    source_rule_set_id = previous.source_rule_set_id or task.source_rule_set_id
    if request.source_rule_set_id is not None or request.base == "template":
        tpl_id = request.source_rule_set_id or task.source_rule_set_id
        template = publishable_template(db, tpl_id, lock=True)
        source_rule_set_id = template.id
        checklist = list(template.manual_checklist or [])
        code, name, degree_level = template.code, template.name, template.degree_level
    else:
        checklist = list(previous.manual_checklist or [])
        code, name, degree_level = previous.code, previous.name, previous.degree_level

    if request.manual_checklist is not None:
        checklist = list(request.manual_checklist)

    new_snapshot = freeze_snapshot(
        db, actor, source_rule_set_id=source_rule_set_id, code=code, version=request.version, name=name,
        degree_level=degree_level, manual_checklist=checklist, agent_constraints=request.agent_constraints,
    )
    diff = compute_spec_diff(previous, new_snapshot)

    task.active_spec_snapshot_id = new_snapshot.id
    task.updated_at = datetime.now(timezone.utc)
    record = TaskSpecUpgrade(
        task_id=task.id,
        previous_snapshot_id=previous.id,
        new_snapshot_id=new_snapshot.id,
        summary=request.summary,
        diff_payload=diff,
        upgraded_by=actor.id,
    )
    db.add(record)
    db.add(TaskAuditLog(
        task_id=task.id,
        actor_id=actor.id,
        action="spec_upgrade",
        reason=request.summary,
        details={
            "previous_snapshot_id": str(previous.id),
            "previous_version": previous.version,
            "new_snapshot_id": str(new_snapshot.id),
            "new_version": new_snapshot.version,
        },
    ))
    db.flush()

    response = {
        "upgrade": _upgrade_payload(record, previous.version, new_snapshot.version, actor.display_name),
        "previous_snapshot": _snapshot_summary(previous),
        "new_snapshot": _snapshot_summary(new_snapshot),
        "diff": diff,
    }
    db.commit()
    return response


@router.get("/tasks/{task_id}/spec-upgrades")
def list_task_spec_upgrades(task_id: UUID, actor: Actor, db: Database):
    task = get_task(db, task_id)
    groups, claimed = _access_context(db, actor)
    if not _task_visible(task, actor, groups, claimed):
        raise HTTPException(403, "无权查看该任务的规范变更记录")
    records = db.scalars(
        select(TaskSpecUpgrade)
        .where(TaskSpecUpgrade.task_id == task_id)
        .order_by(TaskSpecUpgrade.created_at.desc(), TaskSpecUpgrade.id)
    ).all()
    if not records:
        return []
    snap_ids = {r.previous_snapshot_id for r in records} | {r.new_snapshot_id for r in records}
    snaps = {s.id: s.version for s in db.scalars(select(SpecSnapshot).where(SpecSnapshot.id.in_(snap_ids)))}
    actor_ids = {r.upgraded_by for r in records}
    users = {u.id: u.display_name for u in db.scalars(select(User).where(User.id.in_(actor_ids)))}
    return [
        _upgrade_payload(r, snaps.get(r.previous_snapshot_id), snaps.get(r.new_snapshot_id), users.get(r.upgraded_by))
        for r in records
    ]
