"""Task specification snapshot upgrades, structured diffs, and batch IR rejudge (D-05 / EX-03)."""
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
import json
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator
from pymongo.errors import PyMongoError
from sqlalchemy import select

from app.db.models import (
    CheckRun, Paper, PaperTask, PaperVersion, PaperWorkspace, SpecSnapshot, TaskAuditLog, TaskSpecUpgrade, User,
)
from app.db.mongo_store import DocumentStoreError
from app.modules.auth.router import Actor, Database, RequestModel, require_role
from app.modules.tasks.router import (
    _access_context, _task_visible, _template, _template_rules, _validated_rules, get_task,
)
from app.modules.workspaces.analysis import StaleAnalysis, rejudge_draft
from app.schemas.rules import Severity, validate_rule_params

router = APIRouter(tags=["规范升版与重判"])


class RuleOverride(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    rule_code: str = Field(min_length=1, max_length=64)
    enabled: bool | None = None
    severity: Severity | None = None
    params: dict[str, JsonValue] | None = None


class SpecUpgradeRequest(RequestModel):
    version: str = Field(min_length=1, max_length=32)
    summary: str = Field(min_length=1, max_length=2000)
    base: Literal["current_snapshot", "template"] = "current_snapshot"
    source_rule_set_id: UUID | None = None
    rule_overrides: list[RuleOverride] = Field(default_factory=list)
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


def compute_spec_diff(
    previous: SpecSnapshot,
    new_rules: list[dict],
    new_checklist: list[str],
    new_version: str,
) -> dict:
    old_map = {r["rule_code"]: r for r in (previous.rules_payload or [])}
    new_map = {r["rule_code"]: r for r in new_rules}

    added = []
    removed = []
    changed = []

    for code, rule in new_map.items():
        if code not in old_map:
            added.append({
                "rule_code": code,
                "rule_name": rule.get("name", code),
                "severity": rule.get("severity"),
                "enabled": rule.get("enabled", True),
                "params": rule.get("params", {}),
            })
            continue
        prev = old_map[code]
        field_changes = {}
        for field in ("enabled", "severity", "applies_to", "params", "name"):
            if prev.get(field) != rule.get(field):
                field_changes[field] = {"before": prev.get(field), "after": rule.get(field)}
        if field_changes:
            changed.append({
                "rule_code": code,
                "rule_name": rule.get("name") or prev.get("name") or code,
                "changes": field_changes,
            })

    for code, prev in old_map.items():
        if code not in new_map:
            removed.append({
                "rule_code": code,
                "rule_name": prev.get("name", code),
            })

    old_cl = list(previous.manual_checklist or [])
    new_cl = list(new_checklist or [])
    checklist_added = [item for item in new_cl if item not in old_cl]
    checklist_removed = [item for item in old_cl if item not in new_cl]

    total = len(added) + len(removed) + len(changed) + len(checklist_added) + len(checklist_removed)
    return {
        "previous_version": previous.version,
        "new_version": new_version,
        "added": added,
        "removed": removed,
        "changed": changed,
        "checklist_added": checklist_added,
        "checklist_removed": checklist_removed,
        "total_changes": total,
        "has_changes": total > 0,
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
        "rule_count": len(snap.rules_payload or []),
        "manual_checklist": snap.manual_checklist,
        "created_at": snap.created_at,
    }


def _pending_rejudge_count(db, task_id: UUID, active_snapshot_id: UUID) -> int:
    rows = db.execute(
        select(PaperWorkspace.id, CheckRun.spec_snapshot_id)
        .join(PaperVersion, PaperVersion.id == PaperWorkspace.latest_valid_version_id)
        .outerjoin(CheckRun, CheckRun.id == PaperVersion.check_run_id)
        .where(
            PaperWorkspace.task_id == task_id,
            PaperWorkspace.status.in_(("in_progress", "revision_requested")),
            PaperVersion.is_void.is_(False),
            PaperVersion.analysis_status == "completed",
        )
    ).all()
    return sum(1 for _, snap_id in rows if snap_id != active_snapshot_id)


def _upgrade_payload(record: TaskSpecUpgrade, prev_ver: str | None, new_ver: str | None, actor_name: str | None) -> dict:
    return {
        "id": record.id,
        "task_id": record.task_id,
        "previous_snapshot_id": record.previous_snapshot_id,
        "previous_version": prev_ver,
        "new_snapshot_id": record.new_snapshot_id,
        "new_version": new_ver,
        "summary": record.summary,
        "diff": record.diff_payload,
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
        template = _template(db, tpl_id, lock=True)
        source_rule_set_id = template.id
        base_rules = _validated_rules(_template_rules(db, template))
        checklist = list(template.manual_checklist or [])
        code, name, degree_level = template.code, template.name, template.degree_level
    else:
        base_rules = deepcopy(previous.rules_payload or [])
        checklist = list(previous.manual_checklist or [])
        code, name, degree_level = previous.code, previous.name, previous.degree_level

    if request.manual_checklist is not None:
        checklist = list(request.manual_checklist)

    if request.rule_overrides:
        by_code = {rule["rule_code"]: rule for rule in base_rules}
        for ov in request.rule_overrides:
            rule = by_code.get(ov.rule_code)
            if rule is None:
                raise HTTPException(422, f"当前规范中不存在规则：{ov.rule_code}")
            if ov.enabled is not None:
                rule["enabled"] = ov.enabled
            if ov.severity is not None:
                rule["severity"] = ov.severity
            if ov.params is not None:
                merged = dict(rule.get("params") or {}) | ov.params
                try:
                    validate_rule_params(rule["rule_code"], merged, applies_to=rule.get("applies_to", "both"))
                except ValueError as exc:
                    raise HTTPException(422, str(exc)) from exc
                rule["params"] = merged

    try:
        for rule in base_rules:
            validate_rule_params(rule["rule_code"], rule.get("params", {}), applies_to=rule.get("applies_to", "both"))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

    diff = compute_spec_diff(previous, base_rules, checklist, request.version)
    if not diff["has_changes"]:
        raise HTTPException(409, "新规范与当前快照无实质差异")

    payload = {
        "code": code,
        "version": request.version,
        "name": name,
        "degree_level": degree_level,
        "manual_checklist": checklist,
        "rules_payload": base_rules,
    }
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    new_snapshot = SpecSnapshot(
        source_rule_set_id=source_rule_set_id,
        created_by=actor.id,
        sha256=sha256(canonical.encode()).hexdigest(),
        **json.loads(canonical),
    )
    db.add(new_snapshot)
    db.flush()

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
            "total_changes": diff["total_changes"],
        },
    ))
    db.flush()

    pending_count = _pending_rejudge_count(db, task.id, new_snapshot.id)
    response = {
        "upgrade": _upgrade_payload(record, previous.version, new_snapshot.version, actor.display_name),
        "previous_snapshot": _snapshot_summary(previous),
        "new_snapshot": _snapshot_summary(new_snapshot),
        "diff": diff,
        "pending_rejudge_count": pending_count,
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


@router.post("/tasks/{task_id}/rejudge")
def batch_rejudge_task(task_id: UUID, request: Request, actor: Actor, db: Database):
    require_role(actor, "secretary")
    task = get_task(db, task_id)
    if task.status != "published" or task.active_spec_snapshot_id is None:
        raise HTTPException(409, "仅可对进行中的已发布任务执行批量重判")
    active_snap = db.get(SpecSnapshot, task.active_spec_snapshot_id)
    store = getattr(request.app.state, "document_store", None)

    candidates = db.execute(
        select(PaperWorkspace, PaperVersion, Paper, User)
        .join(PaperVersion, PaperVersion.id == PaperWorkspace.latest_valid_version_id)
        .join(Paper, Paper.id == PaperVersion.paper_id)
        .join(User, User.id == PaperWorkspace.student_id)
        .where(
            PaperWorkspace.task_id == task_id,
            PaperWorkspace.status.in_(("in_progress", "revision_requested")),
            PaperVersion.is_void.is_(False),
            PaperVersion.analysis_status == "completed",
        )
        .order_by(PaperWorkspace.claimed_at, PaperWorkspace.id)
    ).all()

    items = []
    rejudged = skipped = failed = 0
    for workspace, version, paper, student in candidates:
        existing = db.scalar(
            select(CheckRun).where(
                CheckRun.workspace_version_id == version.id,
                CheckRun.spec_snapshot_id == task.active_spec_snapshot_id,
            )
        )
        if existing is not None:
            skipped += 1
            items.append({
                "workspace_id": workspace.id,
                "student_name": student.display_name,
                "version_id": version.id,
                "version_no": version.version_no,
                "status": "skipped",
                "run_id": existing.id,
                "verdict": existing.verdict,
                "error_count": existing.error_count,
            })
            continue
        try:
            run = rejudge_draft(db, store, workspace, version, paper, task, actor_id=actor.id)
            db.commit()
            rejudged += 1
            items.append({
                "workspace_id": workspace.id,
                "student_name": student.display_name,
                "version_id": version.id,
                "version_no": version.version_no,
                "status": "rejudged",
                "run_id": run.id,
                "verdict": run.verdict,
                "error_count": run.error_count,
            })
        except (StaleAnalysis, PyMongoError, DocumentStoreError) as exc:
            db.rollback()
            failed += 1
            items.append({
                "workspace_id": workspace.id,
                "student_name": student.display_name,
                "version_id": version.id,
                "version_no": version.version_no,
                "status": "failed",
                "error": str(exc),
            })

    return {
        "task_id": task.id,
        "spec_snapshot_id": active_snap.id,
        "spec_version": active_snap.version,
        "total_eligible": len(candidates),
        "rejudged_count": rejudged,
        "skipped_count": skipped,
        "failed_count": failed,
        "items": items,
    }
