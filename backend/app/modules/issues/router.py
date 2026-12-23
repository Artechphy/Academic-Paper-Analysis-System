"""Workspace-scoped issue threads. Each action records the version actually reviewed."""
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator
from sqlalchemy import select

from app.db.models import Issue, IssueEvent, PaperVersion, User
from app.modules.auth.router import Actor, Database, require_role
from app.modules.issues.anchor import AnchorValidationError, validate_and_normalize_anchor
from app.modules.issues.service import public_anchor, record_event
from app.modules.workspaces.events import emit_workspace_event
from app.parsers.preview_pdf import get_preview_pdf_page_count, has_preview_pdf
from app.modules.workspaces.router import _document_store, _version_for_actor, _workspace

router = APIRouter(tags=["论文问题"])


class Basis(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    version_id: UUID

    @field_validator("*", mode="before")
    @classmethod
    def reject_nul(cls, value):
        if isinstance(value, str) and "\x00" in value:
            raise ValueError("内容含非法空字符")
        return value


class ManualIssue(Basis):
    anchor_kind: Literal["paragraph", "pdf_bbox"] = "paragraph"
    paragraph_index: int | None = None
    page: int | None = None
    bbox: dict[str, Any] | None = None
    quads: list[Any] | None = None
    excerpt: str | None = None
    category: Literal["内容", "方法", "逻辑", "其他"]
    title: str = Field(min_length=1, max_length=100)
    body: str = Field(min_length=1, max_length=3000)
    ai_assisted: StrictBool


class Action(Basis):
    action: Literal["comment", "request_review", "close", "reopen", "return"]
    message: str = Field(default="", max_length=3000)


def _threads(db, workspace_id, issue_id=None):
    query = select(Issue).where(Issue.workspace_id == workspace_id, Issue.source == "manual")
    if issue_id:
        query = query.where(Issue.id == issue_id)
    threads = {i.id: {k: getattr(i, k) for k in (
        "id", "source", "title", "body", "category", "status", "ai_assisted",
    )} | {"anchor": public_anchor(i.anchor), "events": []} for i in db.scalars(query.order_by(Issue.created_at.desc(), Issue.id))}
    if threads:
        events = (select(IssueEvent, PaperVersion.version_no, User.display_name, User.role)
                  .join(PaperVersion, IssueEvent.version_id == PaperVersion.id)
                  .outerjoin(User, User.id == IssueEvent.actor_id)
                  .where(IssueEvent.issue_id.in_(threads)).order_by(IssueEvent.id))
        for e, number, name, role in db.execute(events):
            threads[e.issue_id]["events"].append({
                "id": e.id, "version_no": number, "version_id": e.version_id,
                "action": e.action, "message": e.message, "author": name or "系统", "role": role or "system",
                "status": e.status, "resolution": e.resolution, "ai_assisted": e.ai_assisted,
                "created_at": e.created_at, "anchor": public_anchor(e.anchor),
            })
    return list(threads.values())


def _save(db, issue):
    db.flush()
    thread, = _threads(db, issue.workspace_id, issue.id)
    db.commit()
    return thread


@router.get("/workspaces/{workspace_id}/issues")
def list_issues(workspace_id: UUID, actor: Actor, db: Database):
    _workspace(db, workspace_id, actor, lock=True)
    return _threads(db, workspace_id)


def _create_manual_thread(workspace_id: UUID, data: ManualIssue, request: Request, actor: Actor, db: Database):
    _workspace(db, workspace_id, actor, lock=True)
    version, paper = _version_for_actor(workspace_id, data.version_id, actor, db)
    if version.analysis_status != "completed":
        raise HTTPException(409, "请先选择解析完成的版本")
    if paper.ir_doc_id:
        with _document_store(request) as store:
            paragraphs = store.load_paragraphs_preview(paper.ir_doc_id)
    else:
        paragraphs = (paper.parsed_ir or {}).get("paragraphs", [])
    preview_ready = False
    preview_pages = None
    if (paper.file_ext or "").lower() == "docx":
        preview_ready = has_preview_pdf(paper.sha256)
        if preview_ready:
            preview_pages = get_preview_pdf_page_count(paper.sha256)
    try:
        anchor = validate_and_normalize_anchor(
            anchor_kind=data.anchor_kind,
            version_id=version.id,
            file_ext=paper.file_ext,
            page_count=paper.page_count,
            paragraphs=paragraphs,
            paragraph_index=data.paragraph_index,
            page=data.page,
            bbox=data.bbox,
            quads=data.quads,
            excerpt=data.excerpt,
            preview_pdf_ready=preview_ready,
            preview_page_count=preview_pages,
        )
    except AnchorValidationError as exc:
        raise HTTPException(exc.status_code, exc.detail) from exc
    if actor.role == "student":
        anchor = anchor | {"authored_by_role": "student"}
    issue = Issue(workspace_id=workspace_id, source="manual", status="open", title=data.title,
                  category=data.category, body=data.body, anchor=anchor, ai_assisted=data.ai_assisted)
    db.add(issue)
    record_event(db, issue, version, "create", actor=actor, ai_assisted=data.ai_assisted)
    db.flush()
    emit_workspace_event(
        db,
        workspace_id=workspace_id,
        kind="issue_created",
        entity_id=issue.id,
        version_id=version.id,
        actor_id=actor.id,
    )
    return _save(db, issue)


@router.post("/workspaces/{workspace_id}/issues", status_code=201)
def create_issue(workspace_id: UUID, data: ManualIssue, request: Request, actor: Actor, db: Database):
    require_role(actor, "mentor")
    return _create_manual_thread(workspace_id, data, request, actor, db)


@router.post("/workspaces/{workspace_id}/questions", status_code=201)
def create_student_question(workspace_id: UUID, data: ManualIssue, request: Request, actor: Actor, db: Database):
    require_role(actor, "student")
    return _create_manual_thread(workspace_id, data, request, actor, db)


@router.post("/workspaces/{workspace_id}/issues/{issue_id}/events")
def add_event(workspace_id: UUID, issue_id: UUID, data: Action, actor: Actor, db: Database):
    workspace = _workspace(db, workspace_id, actor, lock=True)
    issue = db.get(Issue, issue_id)
    if not issue or issue.workspace_id != workspace_id or issue.source != "manual":
        raise HTTPException(404, "问题不存在")
    action = data.action
    if action != "comment":
        require_role(actor, "student" if action == "request_review" else "mentor")
    version, _ = _version_for_actor(workspace_id, data.version_id, actor, db)
    if version.analysis_status != "completed":
        raise HTTPException(409, "所选版本尚未完成解析")
    if action == "comment":
        if not data.message:
            raise HTTPException(422, "请填写评论")
    elif action == "request_review":
        origin = db.get(PaperVersion, UUID(issue.anchor["version_id"]))
        if (issue.status != "open" or version.id != workspace.latest_valid_version_id
                or version.version_no <= origin.version_no):
            raise HTTPException(409, "请上传修改稿，选择最新有效版本后申请复核")
        issue.status = "awaiting_review"
    elif action == "return" and issue.status == "awaiting_review":
        if not data.message:
            raise HTTPException(422, "请写明哪里还没改好")
        issue.status = "open"
    elif action == "close" and issue.status != "closed":
        issue.status = "closed"
    elif action == "reopen" and issue.status == "closed":
        issue.status = "open"
    else:
        raise HTTPException(409, "问题状态已变化，请刷新")
    record_event(db, issue, version, action, data.message, actor=actor)
    emit_workspace_event(
        db,
        workspace_id=workspace_id,
        kind="issue_event",
        entity_id=issue.id,
        version_id=version.id,
        action=action,
        actor_id=actor.id,
    )
    return _save(db, issue)
