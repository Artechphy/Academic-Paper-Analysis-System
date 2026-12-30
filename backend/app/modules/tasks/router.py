"""Template configuration, frozen snapshots, and task discovery."""

from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import math
import re
from uuid import UUID
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import AwareDatetime, Field, JsonValue, StrictBool, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.db.models import (
    ClassGroup, FormalSubmission, PaperTask, PaperVersion, PaperWorkspace, RuleSet, SpecSnapshot, TaskSpecUpgrade,
)
from app.modules.auth.router import Actor, Database, RequestModel, active_student_classes, require_role
from app.schemas.spec_templates import MAX_CONSTRAINTS, DegreeLevel, TemplateCreate, TemplateResponse, is_publishable

router = APIRouter(tags=["任务与规范"])


FIXED_RUBRIC = [
    {"id": "topic", "label": "选题价值与综述", "weight": 25},
    {"id": "method", "label": "研究方法与深度", "weight": 30},
    {"id": "experiment", "label": "实验与数据分析", "weight": 30},
    {"id": "writing", "label": "学术规范与写作", "weight": 15},
]

_RUBRIC_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,32}$")


def validate_rubric_config(raw: list[Any] | None) -> list[dict[str, Any]]:
    """Validate optional custom rubric dimensions (1..8 items, unique ids, positive weights summing to 100)."""
    if not raw:
        return [dict(item) for item in FIXED_RUBRIC]
    if not isinstance(raw, list) or not (1 <= len(raw) <= 8):
        raise ValueError("评分表维度数量须在 1 到 8 项之间")

    cleaned: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    total_weight = 0.0
    for idx, item in enumerate(raw, start=1):
        if not isinstance(item, dict):
            raise ValueError(f"第 {idx} 项评分维度格式非法")
        dim_id = item.get("id")
        label = item.get("label")
        weight = item.get("weight")
        if not isinstance(dim_id, str) or not _RUBRIC_ID_RE.fullmatch(dim_id.strip()):
            raise ValueError(f"第 {idx} 项评分维度 id 须为 1-32 位字母/数字/下划线/连字符")
        dim_id_clean = dim_id.strip()
        if dim_id_clean in seen_ids:
            raise ValueError(f"评分维度 id 重复：{dim_id_clean}")
        seen_ids.add(dim_id_clean)

        if not isinstance(label, str) or "\x00" in label:
            raise ValueError(f"第 {idx} 项评分维度名称非法")
        label_clean = label.strip()
        if not (1 <= len(label_clean) <= 40):
            raise ValueError(f"第 {idx} 项评分维度名称须为 1-40 字")

        if isinstance(weight, bool) or not isinstance(weight, (int, float)):
            raise ValueError(f"第 {idx} 项评分维度权重必须为数值")
        weight_f = float(weight)
        if not math.isfinite(weight_f) or weight_f <= 0 or weight_f > 100:
            raise ValueError(f"第 {idx} 项评分维度权重须在 (0, 100] 范围内")
        weight_val: int | float = int(weight_f) if weight_f.is_integer() else round(weight_f, 2)
        total_weight += weight_f
        cleaned.append({"id": dim_id_clean, "label": label_clean, "weight": weight_val})

    if abs(round(total_weight, 4) - 100.0) > 1e-4:
        raise ValueError(f"评分维度权重总和必须等于 100（当前为 {round(total_weight, 2):g}）")
    return cleaned


class SubmissionPolicy(RequestModel):
    mode: Literal["soft"] = "soft"
    formats: list[Literal["docx", "pdf"]] = Field(default_factory=lambda: ["docx", "pdf"], min_length=1, max_length=2)
    allow_resubmit: StrictBool = True


class TaskCreate(RequestModel):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = None
    academic_term: str | None = Field(default=None, max_length=64)
    degree_level: DegreeLevel
    source_rule_set_id: UUID
    target_class_ids: list[UUID] = Field(default_factory=list)
    submit_deadline: AwareDatetime
    review_deadline: AwareDatetime | None = None
    submission_policy: SubmissionPolicy | None = None
    rubric_config: list[JsonValue] | None = None
    template_files: list[JsonValue] | None = None

    @model_validator(mode="after")
    def validate_task(self):
        if not self.title.strip():
            raise ValueError("请填写任务名称")
        if self.review_deadline and self.review_deadline <= self.submit_deadline:
            raise ValueError("评审截止须晚于提交截止")
        if self.template_files:
            raise ValueError("请通过资料上传入口添加模板")
        if self.rubric_config is not None:
            validate_rubric_config(self.rubric_config)
        if self.submission_policy and len(set(self.submission_policy.formats)) != len(self.submission_policy.formats):
            raise ValueError("交付格式不可重复")
        return self


class ConfirmedConstraints(RequestModel):
    """What the secretary writes for students' agents, confirmed against the original specification."""
    agent_constraints: str = Field(max_length=MAX_CONSTRAINTS)
    constraints_confirmed: StrictBool

    @field_validator("agent_constraints")
    @classmethod
    def require_constraints(cls, value: str) -> str:
        if "\x00" in value:
            raise ValueError("约束说明含非法空字符")
        if not value.strip():
            raise ValueError("请填写给 Agent 的约束说明")
        return value.strip()

    @field_validator("constraints_confirmed")
    @classmethod
    def require_confirmation(cls, value: bool) -> bool:
        if not value:
            raise ValueError("请先对照规范原文确认约束说明")
        return value


def _template(db, template_id, *, lock=False):
    template = db.get(RuleSet, template_id, with_for_update=lock)
    if template is None:
        raise HTTPException(404, "规范模板不存在")
    return template


def publishable_template(db, template_id, *, lock=False):
    """A task must not ask for one standard while the papers are checked against another."""
    template = _template(db, template_id, lock=lock)
    if not is_publishable(template.degree_level):
        raise HTTPException(409, f"“{template.name}”不能用于论文任务。格式检查只对照硕士学位论文规范，请选用它或它的克隆")
    return template


@router.get("/spec-templates")
def list_templates(actor: Actor, db: Database) -> list[TemplateResponse]:
    return [TemplateResponse.model_validate(row) for row in db.scalars(
        select(RuleSet).order_by(RuleSet.is_default.desc(), RuleSet.code, RuleSet.version)
    )]


@router.post("/spec-templates", status_code=201)
def create_template(request: TemplateCreate, actor: Actor, db: Database) -> TemplateResponse:
    require_role(actor, "secretary")
    fields = request.model_dump(exclude={"source_rule_set_id"})
    source = _template(db, request.source_rule_set_id, lock=True)
    fields["degree_level"] = source.degree_level
    for key in ("description", "manual_checklist", "agent_constraints"):
        if key not in request.model_fields_set:
            fields[key] = getattr(source, key)
    try:
        template = RuleSet(**fields, is_default=False)
        db.add(template)
        db.flush()
        response = TemplateResponse.model_validate(template)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "规范模板编号或版本冲突") from exc
    return response


@router.get("/spec-templates/{template_id}")
def template_detail(template_id: UUID, actor: Actor, db: Database) -> TemplateResponse:
    return TemplateResponse.model_validate(_template(db, template_id))


def freeze_snapshot(db, actor, *, source_rule_set_id, code, version, name, degree_level, manual_checklist,
                    agent_constraints):
    """Write an immutable specification. It carries no detection rules, so rules_payload is always empty."""
    payload = {"code": code, "version": version, "name": name, "degree_level": degree_level,
               "manual_checklist": list(manual_checklist or []), "rules_payload": [],
               "agent_constraints": agent_constraints}
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    snapshot = SpecSnapshot(source_rule_set_id=source_rule_set_id, created_by=actor.id,
                            constraints_confirmed_by=actor.id, constraints_confirmed_at=datetime.now(timezone.utc),
                            sha256=sha256(canonical.encode()).hexdigest(), **payload)
    db.add(snapshot)
    db.flush()
    return snapshot


def get_task(db, task_id, *, lock=False):
    task = db.get(PaperTask, task_id, with_for_update=lock)
    if task is None:
        raise HTTPException(404, "论文任务不存在")
    return task


def _access_context(db, actor):
    if actor.role == "student":
        groups = db.scalars(active_student_classes(actor.id)).all()
        claimed = dict(db.execute(select(PaperWorkspace.task_id, PaperWorkspace.id)
                                  .where(PaperWorkspace.student_id == actor.id)).all())
        return {str(group.id) for group in groups}, claimed
    if actor.role == "mentor":
        classes = db.scalars(select(ClassGroup.id).where(ClassGroup.mentor_id == actor.id,
                                                         ClassGroup.status == "active"))
        return {str(class_id) for class_id in classes}, {}
    return set(), {}


def _task_visible(task, actor, class_ids, claimed):
    if actor.role == "secretary" or task.id in claimed:
        return True
    if task.status == "draft" or (actor.role == "student" and task.status != "published"):
        return False
    return not task.target_class_ids or not class_ids.isdisjoint(task.target_class_ids)


def _task_payload(task, snapshot_version, workspace_id):
    return {key: getattr(task, key) for key in (
        "id", "title", "status", "degree_level", "active_spec_snapshot_id", "submit_deadline", "review_deadline",
        "target_class_ids", "description", "academic_term", "source_rule_set_id", "submission_policy",
        "rubric_config", "template_files", "published_at",
    )} | {"active_spec_version": snapshot_version, "claimed_workspace_id": workspace_id}


def _tasks_query():
    return select(PaperTask, SpecSnapshot.version).outerjoin(
        SpecSnapshot, PaperTask.active_spec_snapshot_id == SpecSnapshot.id,
    )


@router.get("/spec-snapshots/{snapshot_id}")
def get_snapshot(snapshot_id: UUID, actor: Actor, db: Database):
    snapshot = db.get(SpecSnapshot, snapshot_id)
    if snapshot is None:
        raise HTTPException(404, "规范快照不存在")
    if actor.role != "secretary":
        groups, claimed = _access_context(db, actor)
        task_ids = set(db.scalars(select(PaperTask.id).where(PaperTask.active_spec_snapshot_id == snapshot_id)))
        task_ids.update(db.scalars(
            select(TaskSpecUpgrade.task_id).where(
                (TaskSpecUpgrade.previous_snapshot_id == snapshot_id) | (TaskSpecUpgrade.new_snapshot_id == snapshot_id)
            )
        ))
        visible = False
        if task_ids:
            tasks = db.scalars(select(PaperTask).where(PaperTask.id.in_(task_ids)))
            visible = any(_task_visible(task, actor, groups, claimed) for task in tasks)
        if not visible:
            # Also allow reading snapshots referenced by accessible workspace versions or formal submissions.
            ws_filter = (
                (PaperWorkspace.student_id == actor.id)
                if actor.role == "student"
                else ((PaperWorkspace.mentor_id == actor.id) | (PaperWorkspace.reviewer_id == actor.id))
            )
            ws_ids = list(db.scalars(select(PaperWorkspace.id).where(ws_filter)))
            if ws_ids:
                visible = bool(
                    db.scalar(
                        select(PaperVersion.id).where(
                            PaperVersion.workspace_id.in_(ws_ids), PaperVersion.spec_snapshot_id == snapshot_id
                        ).limit(1)
                    )
                    or db.scalar(
                        select(FormalSubmission.id).where(
                            FormalSubmission.workspace_id.in_(ws_ids), FormalSubmission.spec_snapshot_id == snapshot_id
                        ).limit(1)
                    )
                )
        if not visible:
            raise HTTPException(403, "无权查看该规范快照")
    return {key: getattr(snapshot, key) for key in (
        "id", "source_rule_set_id", "code", "version", "name", "degree_level", "sha256",
        "rules_payload", "manual_checklist", "agent_constraints", "constraints_confirmed_at", "created_at",
    )}


@router.post("/tasks", status_code=201)
def create_task(request: TaskCreate, actor: Actor, db: Database):
    require_role(actor, "secretary")
    publishable_template(db, request.source_rule_set_id)
    if request.target_class_ids:
        actual = set(db.scalars(select(ClassGroup.id).where(ClassGroup.id.in_(request.target_class_ids))))
        if actual != set(request.target_class_ids):
            raise HTTPException(404, "目标班级不存在")
    fields = request.model_dump(exclude={"target_class_ids", "submission_policy", "rubric_config", "template_files"})
    fields["review_deadline"] = request.review_deadline or request.submit_deadline + timedelta(days=7)
    task = PaperTask(**fields, created_by=actor.id,
                     target_class_ids=list(dict.fromkeys(map(str, request.target_class_ids))),
                     submission_policy=(request.submission_policy or SubmissionPolicy()).model_dump(),
                     rubric_config=validate_rubric_config(request.rubric_config),
                     template_files=request.template_files or [])
    db.add(task)
    db.flush()
    response = _task_payload(task, None, None)
    db.commit()
    return response


@router.post("/tasks/{task_id}/publish")
def publish_task(task_id: UUID, request: ConfirmedConstraints, actor: Actor, db: Database):
    require_role(actor, "secretary")
    task = get_task(db, task_id, lock=True)
    if task.status != "draft" or task.active_spec_snapshot_id is not None:
        raise HTTPException(409, "该任务已经发布或不再是草稿")
    template = publishable_template(db, task.source_rule_set_id, lock=True)
    snapshot = freeze_snapshot(
        db, actor, source_rule_set_id=template.id, code=template.code, version=template.version, name=template.name,
        degree_level=template.degree_level, manual_checklist=template.manual_checklist,
        agent_constraints=request.agent_constraints,
    )
    task.status, task.active_spec_snapshot_id = "published", snapshot.id
    task.published_at = datetime.now(timezone.utc)
    response = _task_payload(task, snapshot.version, None)
    db.commit()
    return response


@router.get("/tasks")
def list_tasks(actor: Actor, db: Database):
    groups, claimed = _access_context(db, actor)
    return [_task_payload(task, version, claimed.get(task.id))
            for task, version in db.execute(_tasks_query().order_by(PaperTask.created_at.desc(), PaperTask.id))
            if _task_visible(task, actor, groups, claimed)]


@router.get("/tasks/{task_id}")
def task_detail(task_id: UUID, actor: Actor, db: Database):
    row = db.execute(_tasks_query().where(PaperTask.id == task_id)).one_or_none()
    if row is None:
        raise HTTPException(404, "论文任务不存在")
    task, version = row
    groups, claimed = _access_context(db, actor)
    if not _task_visible(task, actor, groups, claimed):
        raise HTTPException(403, "无权访问该任务")
    return _task_payload(task, version, claimed.get(task.id))
