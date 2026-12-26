"""Task documents are append-only. Re-check eligibility for each attachment request."""
from hashlib import sha256
from io import BytesIO
from typing import Annotated
from urllib.parse import quote
from uuid import UUID
from zipfile import BadZipFile, ZipFile

from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile
from PIL import Image
from sqlalchemy import or_, select

from app.config import settings
from app.db.models import ClassGroup, SpecSnapshot, TaskMaterial, User
from app.modules.auth.router import Actor, Database, require_role
from app.modules.tasks.router import (
    FIXED_RUBRIC, SubmissionPolicy, _access_context, _task_payload, _task_visible, get_task,
)
from app.services.paper_service import _store, upload_name

router = APIRouter(tags=["任务资料"])
DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _access(db, actor, task):
    groups, claimed = _access_context(db, actor)
    if not _task_visible(task, actor, groups, claimed):
        raise HTTPException(403, "无权访问该任务资料")
    if task.target_class_ids:
        groups = groups.intersection(task.target_class_ids)
    return groups, claimed.get(task.id)


def _visible(db, actor, task):
    groups, workspace = _access(db, actor, task)
    query = select(TaskMaterial, User.display_name, ClassGroup.name).join(
        User, User.id == TaskMaterial.author_id).outerjoin(ClassGroup, ClassGroup.id == TaskMaterial.class_id
    ).where(TaskMaterial.task_id == task.id)
    if actor.role != "secretary":
        query = query.where(or_(TaskMaterial.class_id.is_(None),
                                TaskMaterial.class_id.in_([UUID(g) for g in groups])))
    return query, workspace


def _payload(item, author, group=None):
    return {key: getattr(item, key) for key in (
        "id", "kind", "class_id", "body", "file_name", "media_type", "sha256", "created_at",
    )} | {"author": author, "class_name": group}


@router.get("/tasks/{task_id}/materials")
def materials(task_id: UUID, actor: Actor, db: Database):
    task = get_task(db, task_id)
    query, workspace = _visible(db, actor, task)
    rows = db.execute(query.order_by(TaskMaterial.created_at.desc(), TaskMaterial.id))
    entries = [_payload(*row) for row in rows]
    spec = db.get(SpecSnapshot, task.active_spec_snapshot_id) if task.active_spec_snapshot_id else None
    summary = _task_payload(task, spec.version if spec else None, workspace)
    summary["rubric_config"] = task.rubric_config or FIXED_RUBRIC
    summary["submission_policy"] = SubmissionPolicy().model_dump() | task.submission_policy
    return {
        "task": summary,
        "snapshot": {key: getattr(spec, key) for key in (
            "id", "version", "name", "sha256", "manual_checklist", "agent_constraints",
        )} if spec else None,
        "templates": [item for item in entries if item["kind"] == "template"],
        "advice": [item for item in entries if item["kind"] == "advice"],
    }


def _persist(db, actor, item, file=None, group=None):
    if file:
        limit = 5 * 1024 * 1024 if group else settings.s0_max_upload_bytes
        data = file.file.read(limit + 1)
        if not data or len(data) > limit:
            raise HTTPException(422, "附件为空或超过大小上限")
        if group:
            try:
                with Image.open(BytesIO(data), formats=["PNG", "JPEG"]) as pic:
                    if pic.width * pic.height > 24000000 or getattr(pic, "is_animated", False):
                        raise ValueError()
                    png = pic.format == "PNG"
                    pic.load()
            except (OSError, ValueError, Image.DecompressionBombError):
                raise HTTPException(422, "请使用 2400 万像素以内的 PNG 或 JPEG 静态图片") from None
            item.file_name = "advice.png" if png else "advice.jpg"
            item.media_type = "image/png" if png else "image/jpeg"
        else:
            try:
                item.file_name = upload_name(file.filename)
                if item.file_name.lower().endswith(".docx"):
                    with ZipFile(BytesIO(data)) as doc:
                        if "word/document.xml" not in doc.namelist():
                            raise ValueError()
                    item.media_type = DOCX_TYPE
                else:
                    if not data.startswith(b"%PDF-") or b"%%EOF" not in data[-2048:]:
                        raise ValueError()
                    item.media_type = "application/pdf"
            except (BadZipFile, ValueError):
                raise HTTPException(422, "请上传有效的 DOCX 或 PDF 模板") from None
        item.sha256 = sha256(data).hexdigest()
        _store(data, settings.storage_dir / "task-materials" / item.sha256)
    db.add(item)
    db.flush()
    result = _payload(item, actor.display_name, group.name if group else None)
    db.commit()
    return result


@router.post("/tasks/{task_id}/materials/templates", status_code=201)
def upload_template(task_id: UUID, file: Annotated[UploadFile, File()], actor: Actor, db: Database):
    require_role(actor, "secretary")
    task = get_task(db, task_id, lock=True)
    if task.created_by != actor.id:
        raise HTTPException(403, "仅任务创建人可维护模板")
    if task.status not in ("draft", "published"):
        raise HTTPException(409, "任务已结束")
    return _persist(db, actor, TaskMaterial(task_id=task.id, author_id=actor.id, kind="template"), file)


@router.post("/tasks/{task_id}/materials/advice", status_code=201)
def post_advice(task_id: UUID, class_id: Annotated[UUID, Form()], body: Annotated[str, Form(max_length=5000)],
                actor: Actor, db: Database, image: Annotated[UploadFile | None, File()] = None):
    require_role(actor, "mentor")
    task = get_task(db, task_id, lock=True)
    groups, _ = _access(db, actor, task)
    if str(class_id) not in groups:
        raise HTTPException(403, "仅可为本人指导的适用班级发布建议")
    if task.status != "published":
        raise HTTPException(409, "任务不在发布期")
    if not body.strip() or "\x00" in body:
        raise HTTPException(422, "请填写选题建议")
    group = db.get(ClassGroup, class_id)
    item = TaskMaterial(task_id=task.id, author_id=actor.id, kind="advice", body=body.strip(), class_id=class_id)
    return _persist(db, actor, item, image, group)


@router.get("/tasks/{task_id}/materials/{material_id}/file")
def download(task_id: UUID, material_id: UUID, actor: Actor, db: Database):
    task = get_task(db, task_id)
    groups, _ = _access(db, actor, task)
    item = db.get(TaskMaterial, material_id)
    if not item or item.task_id != task.id or not item.sha256:
        raise HTTPException(404, "未找到附件")
    if item.class_id and actor.role != "secretary" and str(item.class_id) not in groups:
        raise HTTPException(403, "无权查看其他班级建议")
    try:
        data = (settings.storage_dir / "task-materials" / item.sha256).read_bytes()
    except OSError as exc:
        raise HTTPException(503, "附件暂不可用") from exc
    if sha256(data).hexdigest() != item.sha256:
        raise HTTPException(503, "附件校验失败")
    disposition = "attachment" if item.kind == "template" else "inline"
    return Response(data, media_type=item.media_type, headers={
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
        "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(item.file_name, safe='')}",
    })
