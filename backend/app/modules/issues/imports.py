"""Opinions drafted by a mentor's local agent. Until the mentor who imported them approves one, only they can see it."""
from datetime import UTC, datetime
from hashlib import sha256
import re
from typing import Annotated, Any, Literal, Union
from uuid import UUID

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from pydantic import Discriminator, Field, StrictInt, Tag, ValidationError, model_validator
from sqlalchemy import select

from app.db.models import CommentDraft, CommentImport, Issue, PaperVersion
from app.modules.auth.router import Actor, Database, require_role
from app.modules.issues.anchor import MAX_EXCERPT_LEN
from app.modules.issues.locate import Paragraphs, locate
from app.modules.issues.router import Category, Input, Position, build_anchor, read_paragraphs
from app.modules.issues.service import IssueCode, open_issue, record_action
from app.modules.workspaces.router import _document_store, _version_query, _workspace

router = APIRouter(tags=["意见导入"])
FORMAT = "thesis-comments/1"
MAX_ITEMS, MAX_BYTES = 200, 1024 * 1024

Title = Annotated[str, Field(min_length=1, max_length=100)]
Body = Annotated[str, Field(min_length=1, max_length=3000)]
FromOne = Annotated[StrictInt, Field(ge=1)]
Ratio = Annotated[float, Field(ge=0, le=1, strict=True, allow_inf_nan=False)]


class Box(Input):
    x0: Ratio
    y0: Ratio
    x1: Ratio
    y1: Ratio

    @model_validator(mode="after")
    def in_order(self):
        if self.x0 >= self.x1 or self.y0 >= self.y1:
            raise ValueError("须满足 x0 < x1 且 y0 < y1")
        return self


class DraftAnchor(Input):
    excerpt: Annotated[str, Field(min_length=1, max_length=MAX_EXCERPT_LEN)]
    paragraph_index: FromOne | None = None
    page: FromOne | None = None
    bbox: Box | None = None

    @model_validator(mode="after")
    def box_needs_page(self):
        if self.bbox and self.page is None:
            raise ValueError("填写 bbox 时须同时填写 page")
        return self


class NewOpinion(Input):
    title: Title
    body: Body
    category: Category
    anchor: DraftAnchor


class Reply(Input):
    reply_to: IssueCode
    body: Body


class Target(Input):
    version_no: StrictInt
    sha256: str


def _kind(value: Any) -> str:
    return "reply" if isinstance(value, dict) and "reply_to" in value else "opinion"


class ImportFile(Input):
    format: Literal["thesis-comments/1"]
    version: Target
    items: Annotated[list[Annotated[Union[Annotated[NewOpinion, Tag("opinion")], Annotated[Reply, Tag("reply")]],
                                    Discriminator(_kind)]], Field(min_length=1, max_length=MAX_ITEMS)]


class Decision(Input):
    decision: Literal["approve", "reject"]
    title: Title | None = None
    body: Body | None = None
    category: Category | None = None
    position: Position | None = None


def _problem(error) -> str:
    """One line a person can act on: which item, which field, what is wrong."""
    where, fields = "", [str(part) for part in error["loc"]]
    if len(error["loc"]) > 1 and error["loc"][0] == "items":
        where, fields = f"第 {error['loc'][1] + 1} 条", fields[3:]
    context = error.get("ctx") or {}
    reason = {
        "missing": "缺少这一项",
        "extra_forbidden": "不能有这一项",
        "string_too_short": "不能为空",
        "string_too_long": f"超过 {context.get('max_length')} 字",
        "too_short": "至少要有 1 条",
        "too_long": f"超过 {MAX_ITEMS} 条",
        "json_invalid": "文件不是有效的 JSON",
        "literal_error": f"只能是 {context.get('expected')}".replace(" or ", " 或 "),
        "value_error": str(context.get("error")),
    }.get(error["type"], "格式不正确")
    return f"导入文件{where}{'的 ' + '.'.join(fields) if fields else ''}：{reason}，整个文件没有导入"


def _parse(data: bytes) -> ImportFile:
    try:
        return ImportFile.model_validate_json(data.removeprefix(b"\xef\xbb\xbf"))
    except ValidationError as exc:
        raise HTTPException(422, _problem(exc.errors()[0])) from exc


def _paragraphs(request, version, paper, rows) -> Paragraphs:
    boxes = {}
    if paper.file_ext != "pdf" and version.render_doc_id:
        with _document_store(request) as store:
            boxes = (store.get_render_summary(version.render_doc_id) or {}).get("preview_paragraph_boxes") or {}
    return Paragraphs.read(rows, boxes, is_pdf=paper.file_ext == "pdf")


def _excerpt_anchor(index, excerpt, version, paper, rows, box=None):
    """An anchor that keeps the excerpt itself, not the opening of its paragraph."""
    where = Position(anchor_kind="paragraph", paragraph_index=index) if box is None else Position(
        anchor_kind="pdf_bbox", paragraph_index=index, page=box["page"], bbox=box["bbox"])
    return build_anchor(where, version, paper, rows) | {"excerpt": excerpt, "scope": "excerpt"}


def _place(item: DraftAnchor, version, paper, rows, paragraphs):
    """The anchor to store for a new draft, and whether it could be placed. A position is never guessed."""
    index = None if item.paragraph_index is None else item.paragraph_index - 1
    place = locate(paragraphs, {"excerpt": item.excerpt, "scope": "excerpt", "paragraph_index": index, "page": item.page},
                   same_version=True)
    if place.paragraph_index is None:
        return {"version_id": str(version.id), "excerpt": item.excerpt, "scope": "excerpt",
                "paragraph_index": index, "page": item.page, "reason": place.reason}, "unlocated"
    # A box only draws a frame. It counts for nothing unless it is on the page the words are on.
    box = item.bbox and item.page == paragraphs[place.paragraph_index]["page"]
    return _excerpt_anchor(place.paragraph_index, item.excerpt, version, paper, rows,
                           {"page": item.page, "bbox": item.bbox.model_dump()} if box else None), "located"


def _payload(db, batches):
    """Imports with their drafts, as the mentor who imported them reviews them."""
    result = {batch.id: {
        "id": batch.id, "version_id": batch.version_id, "version_no": version_no, "file_name": batch.file_name,
        "item_count": batch.item_count, "created_at": batch.created_at, "drafts": [],
    } for batch, version_no in batches}
    drafts = db.execute(select(CommentDraft, Issue.title, Issue.status)
                        .outerjoin(Issue, Issue.id == CommentDraft.reply_to_issue_id)
                        .where(CommentDraft.import_id.in_(result)).order_by(CommentDraft.seq))
    for draft, title, status in drafts:
        result[draft.import_id]["drafts"].append({key: getattr(draft, key) for key in (
            "id", "seq", "title", "body", "category", "anchor", "locate_status", "review_status", "issue_id",
            "reviewed_at")} | {
            "reply_to": {"issue_id": draft.reply_to_issue_id, "title": title, "status": status}
            if draft.reply_to_issue_id else None})
    return list(result.values())


def _batches():
    return select(CommentImport, PaperVersion.version_no).join(PaperVersion, PaperVersion.id == CommentImport.version_id)


@router.post("/workspaces/{workspace_id}/versions/{version_id}/comment-imports", status_code=201)
def import_comments(workspace_id: UUID, version_id: UUID, request: Request, actor: Actor, db: Database,
                    file: Annotated[UploadFile, File()]):
    require_role(actor, "mentor")
    db.expire(_workspace(db, workspace_id, actor))  # Read again under the lock below.
    data = file.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "导入文件超过 1 MiB，没有导入")
    content = _parse(data)
    _workspace(db, workspace_id, actor, lock=True)
    version, paper = _version_for_import(db, workspace_id, version_id)
    if content.version.version_no != version.version_no or content.version.sha256.lower() != paper.sha256:
        raise HTTPException(409, f"导入文件针对的不是 v{version.version_no} 的这份原件，整个文件没有导入。"
                                 f"文件里写的是 v{content.version.version_no}")
    if paper.file_ext != "pdf":
        for seq, item in enumerate(content.items, 1):
            if isinstance(item, NewOpinion) and item.anchor.bbox:
                raise HTTPException(422, f"导入文件第 {seq} 条的 anchor.bbox：只用于 PDF 版本，整个文件没有导入")
    known = set(db.scalars(select(Issue.id).where(
        Issue.workspace_id == workspace_id, Issue.source == "manual",
        Issue.id.in_([item.reply_to for item in content.items if isinstance(item, Reply)]))))
    for seq, item in enumerate(content.items, 1):
        if isinstance(item, Reply) and item.reply_to not in known:
            raise HTTPException(422, f"导入文件第 {seq} 条的 reply_to：这篇论文没有这条意见，整个文件没有导入")
    rows = read_paragraphs(request, version, paper)
    paragraphs = _paragraphs(request, version, paper, rows)
    name = re.split(r"[\\/]", file.filename or "")[-1]
    batch = CommentImport(workspace_id=workspace_id, version_id=version.id, mentor_id=actor.id,
                          file_name=re.sub(r"[\x00-\x1f\x7f]", "", name)[:255] or "意见导入.json",
                          sha256=sha256(data).hexdigest(), format=FORMAT, item_count=len(content.items))
    db.add(batch)
    db.flush()
    for seq, item in enumerate(content.items, 1):
        draft = CommentDraft(import_id=batch.id, seq=seq, body=item.body)
        if isinstance(item, Reply):
            draft.reply_to_issue_id = item.reply_to
        else:
            draft.title, draft.category = item.title, item.category
            draft.anchor, draft.locate_status = _place(item.anchor, version, paper, rows, paragraphs)
        db.add(draft)
    db.flush()
    db.refresh(batch)
    result, = _payload(db, [(batch, version.version_no)])
    db.commit()  # No event is sent: the student must not learn that drafts exist.
    return result


def _version_for_import(db, workspace_id, version_id):
    row = db.execute(_version_query().where(PaperVersion.workspace_id == workspace_id,
                                            PaperVersion.id == version_id)).one_or_none()
    if row is None:
        raise HTTPException(404, "论文版本不存在")
    if row[0].is_void:
        raise HTTPException(409, "这一版已作废")
    return row


@router.get("/workspaces/{workspace_id}/comment-imports")
def list_comment_imports(workspace_id: UUID, actor: Actor, db: Database):
    """What this mentor imported here, newest first."""
    require_role(actor, "mentor")
    _workspace(db, workspace_id, actor)
    return _payload(db, db.execute(_batches().where(
        CommentImport.workspace_id == workspace_id, CommentImport.mentor_id == actor.id)
        .order_by(CommentImport.created_at.desc(), CommentImport.id)).all())


@router.get("/workspaces/{workspace_id}/comment-imports/{import_id}")
def get_comment_import(workspace_id: UUID, import_id: UUID, actor: Actor, db: Database):
    require_role(actor, "mentor")
    _workspace(db, workspace_id, actor)
    row = db.execute(_batches().where(CommentImport.id == import_id,
                                      CommentImport.workspace_id == workspace_id)).one_or_none()
    if row is None:
        raise HTTPException(404, "导入记录不存在")
    if row[0].mentor_id != actor.id:
        raise HTTPException(403, "只有导入的人能查看草稿")
    return _payload(db, [row])[0]


def _approved_anchor(draft, position, version, paper, request):
    if position is None:
        if draft.locate_status != "located":
            raise HTTPException(422, "这条草稿还没有对应到原文，请先选定位置再通过")
        return draft.anchor
    rows = read_paragraphs(request, version, paper)
    chosen = build_anchor(position, version, paper, rows)
    if position.anchor_kind == "paragraph":
        # The mentor may only be saying which of several matches was meant. Then the excerpt itself still applies.
        paragraphs, excerpt = _paragraphs(request, version, paper, rows), draft.anchor["excerpt"]
        order = {key: place for place, key in enumerate(paragraphs)}
        place = locate(paragraphs, {"excerpt": excerpt, "scope": "excerpt", "paragraph_index": position.paragraph_index},
                       same_version=True)
        if place.paragraph_index is not None and (
                order[place.paragraph_index] <= order[position.paragraph_index] <= order[place.last_index]):
            return _excerpt_anchor(place.paragraph_index, excerpt, version, paper, rows)
    return chosen


@router.post("/comment-drafts/{draft_id}/decision")
def decide_comment_draft(draft_id: UUID, data: Decision, request: Request, actor: Actor, db: Database):
    require_role(actor, "mentor")
    batch = db.scalar(select(CommentImport).join(CommentDraft, CommentDraft.import_id == CommentImport.id)
                      .where(CommentDraft.id == draft_id))
    if batch is None:
        raise HTTPException(404, "草稿不存在")
    if batch.mentor_id != actor.id:
        raise HTTPException(403, "只有导入的人能审核草稿")
    _workspace(db, batch.workspace_id, actor, lock=True)
    # Read the draft only now that nobody else can decide it.
    draft = db.scalar(select(CommentDraft).where(CommentDraft.id == draft_id).with_for_update())
    if draft.review_status != "pending":
        raise HTTPException(409, "这条草稿已经处理过，请刷新")
    changed = (data.title, data.category, data.position)
    if data.decision == "reject":
        if data.body is not None or changed != (None, None, None):
            raise HTTPException(422, "驳回时不能修改草稿")
        draft.review_status = "rejected"
    else:
        version, paper = _version_for_import(db, batch.workspace_id, batch.version_id)
        body = data.body or draft.body
        if draft.reply_to_issue_id:
            if changed != (None, None, None):
                raise HTTPException(422, "回复只能修改正文")
            event = record_action(db, db.get(Issue, draft.reply_to_issue_id), version, "comment", body,
                                  actor=actor, ai_assisted=True)
            db.flush()
            draft.event_id = event.id
        else:
            draft.issue_id = open_issue(
                db, batch.workspace_id, version, actor=actor, title=data.title or draft.title, body=body,
                category=data.category or draft.category, ai_assisted=True,
                anchor=_approved_anchor(draft, data.position, version, paper, request)).id
        draft.review_status = "approved"
    draft.reviewed_by, draft.reviewed_at = actor.id, datetime.now(UTC)
    db.flush()
    result, = _payload(db, db.execute(_batches().where(CommentImport.id == batch.id)).all())
    db.commit()
    return next(item for item in result["drafts"] if item["id"] == draft_id)
