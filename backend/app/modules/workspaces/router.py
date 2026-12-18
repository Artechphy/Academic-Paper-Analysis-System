"""Personal workspaces, original uploads, and structured analysis read views."""

import asyncio
from collections import OrderedDict
from contextlib import contextmanager
from hashlib import sha256
import logging
from pathlib import Path
import re
import threading
from time import monotonic
from typing import Annotated, Literal
from uuid import UUID, uuid4

import anyio
from fastapi import APIRouter, File, Form, HTTPException, Path as PathParam, Query, Request, Response, UploadFile
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.routing import APIRoute
from fastapi.security import HTTPAuthorizationCredentials
from urllib.parse import quote
from pymongo.errors import PyMongoError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.db.mongo_store import DocumentStoreError, read_render_asset, render_summary
from app.db.models import CheckRun, CheckViolation, Issue, IssueEvent, Paper, PaperTask, PaperVersion, PaperWorkspace, SpecSnapshot, User
from app.db.session import get_db
from app.engine.render_blocks import legacy_render_blocks
from app.modules.auth.router import Actor, Database, active_student_classes, current_user, require_role
from app.modules.auth.guidance import applicable, assign_group, lock_student
from app.modules.issues.anchor import normalize_pt_bbox, page_dimensions_pt
from app.modules.tasks.router import get_task
from app.modules.workspaces.analysis import (
    DISPATCH_FAILURE, StaleAnalysis, fail_analysis_dispatch, rejudge_draft, run_analysis,
)
from app.modules.workspaces.annotated_export import (
    ExportBusyError,
    get_annotated_export_job,
    prepare_annotated_export,
    read_annotated_export_job_pdf,
    submit_annotated_export_job,
)
from app.modules.workspaces.events import (
    WorkspaceEventBroker, emit_workspace_event, format_sse_frame, format_sse_heartbeat, utc_now_iso,
)
from app.modules.workspaces.preview_pdf import (
    get_preview_pdf_page_count,
    has_preview_pdf,
    preview_pdf_path,
)
from app.schemas.checks import IRSummary, ViolationResponse
from app.schemas.ir import DocumentIR
from app.schemas.revisions import AnnotatedPdfExportRequest
from app.services.check_service import _ir_summary, _violation_order
from app.services.paper_service import store_paper, upload_name

router = APIRouter(tags=["论文工作空间"])
logger = logging.getLogger(__name__)


class _VersionUploadRoute(APIRoute):
    def get_route_handler(self):
        handle_upload = super().get_route_handler()

        async def check_content_length(request: Request):
            # Run before FastAPI consumes or spools the multipart body.
            content_length = request.headers.get("content-length")
            if content_length is not None:
                try:
                    size = int(content_length)
                except ValueError as exc:
                    raise HTTPException(422, "Content-Length 无效") from exc
                if not 0 <= size <= settings.s0_max_upload_bytes + 65536:
                    raise HTTPException(422, "论文文件超出大小限制")
            return await handle_upload(request)

        return check_content_length


upload_router = APIRouter(route_class=_VersionUploadRoute)


def _workspace(db, workspace_id, actor, *, lock=False):
    workspace = db.get(PaperWorkspace, workspace_id, with_for_update=lock)
    if workspace is None:
        raise HTTPException(404, "工作空间不存在")
    if not ((actor.role == "student" and workspace.student_id == actor.id)
            or (actor.role == "mentor" and actor.id in (workspace.mentor_id, workspace.reviewer_id))):
        raise HTTPException(403, "无权访问论文过程工作空间")
    return workspace


def _version_query():
    return select(PaperVersion, Paper, CheckRun).join(Paper, Paper.id == PaperVersion.paper_id).outerjoin(
        CheckRun, CheckRun.id == PaperVersion.check_run_id,
    )


def _version_payload(version, paper, run):
    return {key: getattr(version, key) for key in (
        "id", "version_no", "analysis_status", "parse_error",
        "rulebook_summary", "note", "created_at",
    )} | {
        "spec_snapshot_id": run.spec_snapshot_id if run else version.spec_snapshot_id,
        "upload_snapshot_id": version.spec_snapshot_id, "run_id": run.id if run else None,
        "file_name": paper.file_name, "file_ext": paper.file_ext,
        "verdict": run.verdict if run else None, "score": float(run.score) if run else None,
        "error_count": run.error_count if run else 0, "warning_count": run.warning_count if run else 0,
    }


def _workspace_payload(workspace, task, student, versions):
    latest_valid = next((v for v in versions if v["id"] == workspace.latest_valid_version_id), None)
    needs_rejudge = bool(
        workspace.status in {"in_progress", "revision_requested"}
        and task.status == "published"
        and task.active_spec_snapshot_id is not None
        and latest_valid is not None
        and latest_valid["analysis_status"] == "completed"
        and latest_valid["spec_snapshot_id"] != task.active_spec_snapshot_id
    )
    return {key: getattr(workspace, key) for key in (
        "id", "task_id", "student_id", "class_id", "mentor_id", "reviewer_id", "status",
        "latest_version_no", "latest_valid_version_id",
    )} | {
        "task_title": task.title, "student_name": student.display_name,
        "active_spec_snapshot_id": task.active_spec_snapshot_id,
        "needs_rejudge": needs_rejudge,
        "versions": versions,
    }


def _versions(db, workspace_id):
    return [_version_payload(version, paper, run) for version, paper, run in db.execute(
        _version_query().where(PaperVersion.workspace_id == workspace_id, PaperVersion.is_void.is_(False))
        .order_by(PaperVersion.version_no)
    )]


@router.post("/tasks/{task_id}/claim", status_code=201)
def claim(task_id: UUID, actor: Actor, db: Database):
    require_role(actor, "student")
    lock_student(db, actor.id)
    task = get_task(db, task_id)
    if db.scalar(select(PaperWorkspace.id).where(PaperWorkspace.task_id == task.id, PaperWorkspace.student_id == actor.id)):
        raise HTTPException(409, "已认领该任务")
    choices = applicable(db.scalars(active_student_classes(actor.id)).all(), task)
    if (task.status != "published" or task.active_spec_snapshot_id is None
            or (task.target_class_ids and not choices)):
        raise HTTPException(403, "该任务不适用于当前学生")
    workspace = PaperWorkspace(task_id=task.id, student_id=actor.id)
    if len(choices) == 1:
        assign_group(workspace, choices[0])
    db.add(workspace)
    try:
        db.flush()
        payload = _workspace_payload(workspace, task, actor, [])
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "已认领该任务") from exc
    return payload


@router.get("/workspaces")
def list_workspaces(actor: Actor, db: Database):
    if actor.role == "secretary":
        raise HTTPException(403, "无权访问论文过程工作空间")
    query = select(PaperWorkspace, PaperTask, User).join(PaperTask, PaperTask.id == PaperWorkspace.task_id).join(
        User, User.id == PaperWorkspace.student_id,
    )
    if actor.role == "student":
        query = query.where(PaperWorkspace.student_id == actor.id)
    else:
        query = query.where((PaperWorkspace.mentor_id == actor.id) | (PaperWorkspace.reviewer_id == actor.id))
    return [_workspace_payload(workspace, task, student, _versions(db, workspace.id))
            for workspace, task, student in db.execute(query.order_by(PaperWorkspace.claimed_at.desc()))]


@router.get("/workspaces/{workspace_id}")
def workspace_detail(workspace_id: UUID, actor: Actor, db: Database):
    workspace = _workspace(db, workspace_id, actor)
    return _workspace_payload(workspace, db.get(PaperTask, workspace.task_id), db.get(User, workspace.student_id),
                              _versions(db, workspace_id))


def _remove_unreferenced_upload(sessions, storage_path):
    try:
        with sessions() as db:
            referenced = db.scalar(select(Paper.id).where(Paper.storage_path == storage_path).limit(1))
        if referenced is None:
            Path(storage_path).unlink(missing_ok=True)
    except Exception:
        logger.exception("Could not verify or remove uncommitted upload %s", storage_path)


@upload_router.post("/workspaces/{workspace_id}/versions", status_code=202)
def upload_version(workspace_id: UUID, request: Request, actor: Actor, db: Database,
                   file: Annotated[UploadFile, File()], note: Annotated[str | None, Form(max_length=4000)] = None):
    require_role(actor, "student")
    _workspace(db, workspace_id, actor)
    try:
        name = upload_name(file.filename)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    data = file.file.read(settings.s0_max_upload_bytes + 1)
    return _create_version(workspace_id, request, actor, db, data, name, note)


def _create_version(workspace_id, request, actor, db, data, name, note):
    if not data or len(data) > settings.s0_max_upload_bytes:
        raise HTTPException(422, "论文文件为空或超出大小限制")
    workspace = _workspace(db, workspace_id, actor, lock=True)
    # The authorization read may already have put the workspace in the identity map.
    db.refresh(workspace)
    task = db.get(PaperTask, workspace.task_id)
    if task.status == "archived":
        raise HTTPException(409, "任务已归档，不可继续上传新版本")
    formats = task.submission_policy.get("formats", ["docx", "pdf"])
    if Path(name).suffix.lower().lstrip(".") not in formats:
        raise HTTPException(422, "文件格式不符合任务的交付要求")
    if task.active_spec_snapshot_id is None:
        raise HTTPException(409, "任务尚无生效规范")
    identity = uuid4()
    sessions = sessionmaker(bind=db.get_bind())
    paper = store_paper(data, name, version_id=identity)
    storage_path = paper.storage_path
    try:
        workspace.latest_version_no += 1
        db.add(paper)
        db.flush()
        version = PaperVersion(id=identity, workspace_id=workspace.id, version_no=workspace.latest_version_no,
                               paper_id=paper.id, spec_snapshot_id=task.active_spec_snapshot_id,
                               analysis_status="pending", note=note, uploaded_by=actor.id)
        db.add(version)
        db.flush()
        emit_workspace_event(
            db,
            workspace_id=workspace.id,
            kind="version_uploaded",
            entity_id=version.id,
            version_id=version.id,
            actor_id=actor.id,
        )
        response = {"version_id": identity, "version_no": version.version_no, "spec_snapshot_id": version.spec_snapshot_id,
                    "analysis_status": "pending"}
        db.commit()
    except Exception:
        db.rollback()
        _remove_unreferenced_upload(sessions, storage_path)
        raise
    try:
        request.app.state.analysis_executor.submit(run_analysis, sessions, identity, request.app.state.document_store)
    except Exception as exc:
        logger.exception("Could not schedule analysis for version %s", identity)
        fail_analysis_dispatch(sessions, identity)
        raise HTTPException(503, DISPATCH_FAILURE) from exc
    return response


router.include_router(upload_router)


_TOC_LEADER_RE = re.compile(r"(?:[.．…·]\s*){3,}")
_PAGE_NUMBER_RE = re.compile(
    r"^(?:[-—–]\s*)?(?:\d{1,4}|[IVXLCDMⅠ-ⅿ]{1,8})(?:\s*[-—–])?$|^第\s*\d+\s*页$|^\d+\s*/\s*\d+$",
    re.IGNORECASE,
)
_BARE_SECTION_NUM_RE = re.compile(r"^\d+(?:\.\d+){1,4}$")
_TOC_HEADING_RE = re.compile(r"^(?:目\s*录|contents?)$", re.IGNORECASE)
_CONTROL_NOISE_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_ANNOTATABLE_ROLES = frozenset({
    "body_text",
    "chapter_heading",
    "section_heading",
    "section_l2_heading",
    "section_l3_heading",
    "section_l4_heading",
    "keywords_cn",
    "keywords_en",
    "figure_caption",
    "table_caption",
    "reference_entry",
    "cover_title",
    "cover_title_en",
})


def _is_annotatable_paragraph(paragraph: dict) -> bool:
    text = (paragraph.get("text") or "").strip()
    if not text:
        return False
    section = paragraph.get("section_key") or ""
    role = paragraph.get("role") or ""
    if section == "toc" or role == "toc_entry" or _TOC_HEADING_RE.fullmatch(text) or _TOC_LEADER_RE.search(text):
        return False
    if _PAGE_NUMBER_RE.fullmatch(text) or _BARE_SECTION_NUM_RE.fullmatch(text):
        return False
    if paragraph.get("object_kind") is not None or role == "underline_row":
        return False
    if role in _ANNOTATABLE_ROLES:
        return len(text) >= 2
    if _CONTROL_NOISE_RE.search(text):
        return False
    return len(text) >= 12


def _paragraphs(snapshot, *, page_dims=None, preview_boxes=None):
    dims = page_dims or {}
    pboxes = preview_boxes or {}
    for paragraph in (snapshot or {}).get("paragraphs", []):
        role = paragraph.get("role", "")
        level = re.fullmatch(r"section_l(\d+)_heading", role)
        heading_level = int(level[1]) if level else 1 if role in {"section_heading", "chapter_heading"} else None
        page_no = paragraph.get("page_no")
        normalized_bbox = None
        if page_no is not None and page_no in dims and paragraph.get("bbox"):
            normalized_bbox = normalize_pt_bbox(paragraph["bbox"], dims[page_no][0], dims[page_no][1])
        else:
            pbox = pboxes.get(str(paragraph["index"]))
            if isinstance(pbox, dict):
                if pbox.get("page_no") is not None:
                    page_no = pbox["page_no"]
                if isinstance(pbox.get("normalized_bbox"), dict):
                    normalized_bbox = pbox["normalized_bbox"]
        yield {
            "index": paragraph["index"],
            "section": paragraph.get("section_key"),
            "page_no": page_no,
            "role": role or None,
            "object_kind": paragraph.get("object_kind"),
            "text": paragraph["text"],
            "is_heading": heading_level is not None,
            "heading_level": heading_level,
            "normalized_bbox": normalized_bbox,
            "annotatable": _is_annotatable_paragraph(paragraph),
        }


def _version_for_actor(workspace_id, version_id, actor, db):
    _workspace(db, workspace_id, actor)
    row = db.execute(_version_query().where(PaperVersion.workspace_id == workspace_id, PaperVersion.id == version_id,
                                            PaperVersion.is_void.is_(False))).one_or_none()
    if row is None:
        raise HTTPException(404, "论文版本不存在")
    return row


@router.post("/workspaces/{workspace_id}/versions/{version_id}/reanalyze", status_code=202)
def reanalyze_docx(workspace_id: UUID, version_id: UUID, request: Request, actor: Actor, db: Database):
    """Create a fresh version via the normal upload path without modifying the original."""
    require_role(actor, "student")
    version, paper, _ = _version_for_actor(workspace_id, version_id, actor, db)
    if paper.file_ext != "docx" or version.analysis_status not in {"completed", "failed"}:
        raise HTTPException(409, "仅可重新分析已结束的 DOCX 版本")
    if getattr(request.app.state, "document_store", None) is None:
        raise HTTPException(503, "文档存储未启用，暂时无法生成图表预览")
    try:
        with Path(paper.storage_path).open("rb") as source:
            data = source.read(settings.s0_max_upload_bytes + 1)
    except OSError as exc:
        raise HTTPException(409, "原始论文不可用，请重新上传") from exc
    if sha256(data).hexdigest() != paper.sha256:
        raise HTTPException(409, "原件校验未通过，请重新上传")
    return _create_version(workspace_id, request, actor, db, data, paper.file_name,
                           f"使用 v{version.version_no} 原件按当前任务规范重新分析")


@contextmanager
def _document_store(request):
    store = getattr(request.app.state, "document_store", None)
    if store is None:
        raise HTTPException(503, "论文文档存储未启用")
    try:
        yield store
    except (PyMongoError, DocumentStoreError) as exc:
        logger.warning("Workspace document read failed", exc_info=True)
        raise HTTPException(503, "论文文档存储暂不可用") from exc


def _legacy_render(paper):
    document = DocumentIR.model_validate(paper.parsed_ir) if paper.parsed_ir is not None else None
    return legacy_render_blocks(document)


def _run_summary(run):
    return {key: getattr(run, key) for key in (
        "id", "workspace_version_id", "spec_snapshot_id", "checked_at", "verdict", "score",
        "error_count", "warning_count", "passed_rules_count", "skipped_rules_count", "duration_ms",
    )}


@router.get("/workspaces/{workspace_id}/versions/{version_id}/runs")
def list_runs(workspace_id: UUID, version_id: UUID, actor: Actor, db: Database):
    _version_for_actor(workspace_id, version_id, actor, db)
    runs = db.scalars(select(CheckRun).where(CheckRun.workspace_version_id == version_id)
                      .order_by(CheckRun.checked_at.desc(), CheckRun.id))
    return [_run_summary(run) for run in runs]


@router.get("/workspaces/{workspace_id}/versions/{version_id}/runs/{run_id}")
def run_detail(workspace_id: UUID, version_id: UUID, run_id: UUID, request: Request, actor: Actor, db: Database):
    version, paper, _ = _version_for_actor(workspace_id, version_id, actor, db)
    run = db.get(CheckRun, run_id)
    if not run or run.workspace_version_id != version.id:
        raise HTTPException(404, "该版本没有此分析运行")
    spec = db.get(SpecSnapshot, run.spec_snapshot_id)
    artifact = None
    if run.artifact_doc_id:
        with _document_store(request) as store:
            artifact = store.load_artifact(run.artifact_doc_id)
            if (artifact["version_id"] != str(version_id) or artifact["workspace_id"] != str(workspace_id)
                    or artifact["spec_snapshot_sha256"] != spec.sha256 or artifact["ir_doc_id"] != paper.ir_doc_id):
                raise DocumentStoreError("Artifact does not match the committed evaluation")
    findings = db.scalars(select(CheckViolation).where(CheckViolation.check_run_id == run.id))
    return _run_summary(run) | {
        "spec_snapshot": {key: getattr(spec, key) for key in
                          ("id", "code", "name", "version", "sha256", "rules_payload", "manual_checklist")},
        "rulebook_summary": run.rulebook_summary, "artifact": artifact,
        "violations": [ViolationResponse.model_validate(v) for v in sorted(findings, key=_violation_order)],
    }


@router.post("/workspaces/{workspace_id}/versions/{version_id}/runs")
def rejudge(workspace_id: UUID, version_id: UUID, request: Request, actor: Actor, db: Database):
    require_role(actor, "student")
    version, paper, _ = _version_for_actor(workspace_id, version_id, actor, db)
    workspace = db.get(PaperWorkspace, workspace_id)
    task = get_task(db, workspace.task_id)
    try:
        run = rejudge_draft(
            db,
            getattr(request.app.state, "document_store", None),
            workspace,
            version,
            paper,
            task,
            actor_id=actor.id,
        )
        payload = _run_summary(run)
        db.commit()
        return payload
    except StaleAnalysis as exc:
        raise HTTPException(409, str(exc)) from exc
    except (PyMongoError, DocumentStoreError) as exc:
        raise HTTPException(503, "暂时无法读取解析快照或保存重判结果") from exc


@router.get("/workspaces/{workspace_id}/versions/{version_id}")
def version_detail(workspace_id: UUID, version_id: UUID, request: Request, actor: Actor, db: Database,
                   run_id: UUID | None = None):
    version, paper, run = _version_for_actor(workspace_id, version_id, actor, db)
    if run_id is not None:
        run = db.get(CheckRun, run_id)
        if not run or run.workspace_version_id != version.id:
            raise HTTPException(404, "该版本没有此分析运行")
    history = db.execute(select(CheckRun.id, SpecSnapshot.name, SpecSnapshot.sha256, CheckRun.checked_at)
                         .join(SpecSnapshot, CheckRun.spec_snapshot_id == SpecSnapshot.id)
                         .where(CheckRun.workspace_version_id == version_id)
                         .order_by(CheckRun.checked_at.desc(), CheckRun.id)).mappings().all()
    findings = (db.scalars(select(CheckViolation).where(CheckViolation.check_run_id == run.id)).all() if run else [])
    if paper.ir_doc_id or version.render_doc_id:
        with _document_store(request) as store:
            summary = store.load_ir_summary(paper.ir_doc_id)
            rendering = store.get_render_summary(version.render_doc_id)
            if summary is None or rendering is None:
                raise DocumentStoreError(f"Missing committed documents for version {version_id}")
            paragraphs = store.load_paragraphs_preview(paper.ir_doc_id)
            page_dims = page_dimensions_pt(store.load_page_setups(paper.ir_doc_id))
            ir_summary = IRSummary.model_validate(summary)
    else:
        ir_summary = _ir_summary(paper.parsed_ir)
        paragraphs = (paper.parsed_ir or {}).get("paragraphs", [])
        page_dims = page_dimensions_pt((paper.parsed_ir or {}).get("page_setups"))
        legacy = _legacy_render(paper)
        rendering = render_summary(page_count=legacy.page_count, pages=legacy.pages, block_counts=legacy.block_counts)
    preview_boxes = None
    if isinstance(rendering, dict):
        rendering = dict(rendering)
        preview_boxes = rendering.pop("preview_paragraph_boxes", None)
    file_ext_lower = (paper.file_ext or "").lower()
    if file_ext_lower == "pdf":
        preview_pdf_ready = True
        preview_page_count = paper.page_count
    elif file_ext_lower == "docx":
        preview_pdf_ready = has_preview_pdf(paper.sha256)
        preview_page_count = (
            (rendering or {}).get("preview_page_count")
            if preview_pdf_ready
            else None
        )
        if preview_pdf_ready and not preview_page_count:
            preview_page_count = get_preview_pdf_page_count(paper.sha256)
    else:
        preview_pdf_ready = False
        preview_page_count = None
    return _version_payload(version, paper, run) | {
        "runs": [dict(row) for row in history], "current_run_id": version.check_run_id,
        "rulebook_summary": run.rulebook_summary if run and run.rulebook_summary is not None else version.rulebook_summary,
        "violations": [ViolationResponse.model_validate(finding) for finding in sorted(findings, key=_violation_order)],
        "ir_summary": ir_summary,
        "paragraphs": list(_paragraphs({"paragraphs": paragraphs}, page_dims=page_dims, preview_boxes=preview_boxes)),
        "render_summary": rendering,
        "preview_pdf_ready": preview_pdf_ready,
        "preview_page_count": preview_page_count,
    }


@router.get("/workspaces/{workspace_id}/versions/{version_id}/blocks")
def version_blocks(workspace_id: UUID, version_id: UUID, request: Request, actor: Actor, db: Database,
                   page: Annotated[int | None, Query(ge=1)] = None, section: str | None = None,
                   kind: Literal["paragraph", "table", "figure", "formula"] | None = None,
                   limit: Annotated[int, Query(ge=1, le=500)] = 100,
                   offset: Annotated[int, Query(ge=0)] = 0):
    version, paper, _ = _version_for_actor(workspace_id, version_id, actor, db)
    render_doc_id = version.render_doc_id
    if render_doc_id is not None:
        # Release the PG connection before querying MongoDB.
        db.close()
        with _document_store(request) as store:
            try:
                payload = store.list_render_blocks(render_doc_id, page=page, section=section, kind=kind,
                                                   limit=limit, offset=offset)
            except DocumentStoreError:
                raise
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
    else:
        legacy = _legacy_render(paper)
        if page is not None and legacy.page_count and page > legacy.page_count:
            raise HTTPException(422, "页码超出范围")
        matching = [block | {"block_id": f"legacy:{version_id}:{block['order']}"} for block in legacy.blocks
                    if (page is None or block["page_no"] == page)
                    and (section is None or block["section_key"] == section)
                    and (kind is None or block["kind"] == kind)]
        payload = render_summary(page_count=legacy.page_count, pages=legacy.pages,
                                 block_counts=legacy.block_counts) | {
            "page": page, "total": len(matching), "items": matching[offset:offset + limit],
        }
    payload.pop("block_counts")
    return {"version_id": version_id} | payload


@router.get("/workspaces/{workspace_id}/versions/{version_id}/assets/{sha256}")
def version_asset(workspace_id: UUID, version_id: UUID, sha256: Annotated[str, PathParam(pattern=r"^[0-9a-f]{64}$")],
                  request: Request, actor: Actor, db: Database):
    version, _, _ = _version_for_actor(workspace_id, version_id, actor, db)
    render_doc_id = version.render_doc_id
    # Release the PG connection before querying MongoDB and reading asset bytes from disk.
    db.close()
    if render_doc_id is None:
        raise HTTPException(404, "渲染资产不存在")
    with _document_store(request) as store:
        if not store.asset_belongs_to_render(render_doc_id, sha256):
            raise HTTPException(404, "渲染资产不存在")
    asset = read_render_asset(sha256)
    if asset is None:
        raise HTTPException(404, "渲染资产不存在")
    data, media_type = asset
    return Response(content=data, media_type=media_type, headers={"Cache-Control": "private, max-age=3600"})


_SINGLE_RANGE_RE = re.compile(r"^bytes=(\d*)-(\d*)$", re.IGNORECASE)
_PDF_STREAM_CHUNK = 65536
_SOURCE_PDF_VERIFY_CACHE: OrderedDict[tuple[str, int, int], str] = OrderedDict()
_SOURCE_PDF_VERIFY_CACHE_MAX = 256
_SOURCE_PDF_VERIFY_LOCK = threading.Lock()


def _verify_source_pdf_meta(
    *,
    file_ext: str,
    storage_path: str,
    expected_sha256: str,
    file_name: str,
) -> tuple[Path, int, dict[str, str]]:
    ext = (file_ext or "").lower()
    if ext not in {"pdf", "docx"}:
        raise HTTPException(409, "仅 PDF 或已生成预览 PDF 的 DOCX 版本支持 PDF 画布浏览")

    source = Path(storage_path)
    try:
        st = source.stat()
    except OSError as exc:
        raise HTTPException(409, "原始论文文件不可用，请重新上传") from exc

    cache_key = (str(source), st.st_mtime_ns, st.st_size)
    verified = False
    with _SOURCE_PDF_VERIFY_LOCK:
        cached_hash = _SOURCE_PDF_VERIFY_CACHE.get(cache_key)
        if cached_hash is not None:
            _SOURCE_PDF_VERIFY_CACHE.move_to_end(cache_key)
            if cached_hash == expected_sha256:
                verified = True
            else:
                raise HTTPException(409, "原始论文文件完整性校验失败")

    if not verified:
        hasher = sha256()
        try:
            with source.open("rb") as handle:
                while chunk := handle.read(262144):
                    hasher.update(chunk)
        except OSError as exc:
            raise HTTPException(409, "原始论文文件不可用，请重新上传") from exc
        digest = hasher.hexdigest()
        if digest != expected_sha256:
            raise HTTPException(409, "原始论文文件完整性校验失败")
        with _SOURCE_PDF_VERIFY_LOCK:
            _SOURCE_PDF_VERIFY_CACHE[cache_key] = digest
            _SOURCE_PDF_VERIFY_CACHE.move_to_end(cache_key)
            while len(_SOURCE_PDF_VERIFY_CACHE) > _SOURCE_PDF_VERIFY_CACHE_MAX:
                _SOURCE_PDF_VERIFY_CACHE.popitem(last=False)

    if ext == "docx":
        if not has_preview_pdf(expected_sha256):
            raise HTTPException(409, "当前 DOCX 版本暂无预览 PDF，已自动降级为文本视图")
        stream_path = preview_pdf_path(expected_sha256)
        try:
            total = stream_path.stat().st_size
        except OSError as exc:
            raise HTTPException(409, "DOCX 预览 PDF 暂不可用") from exc
        coord_space = "docx_preview_pdf"
        display_name = f"{Path(file_name or 'document').stem}.pdf"
    else:
        stream_path = source
        total = st.st_size
        coord_space = "source_pdf"
        display_name = file_name or "document.pdf"

    encoded_name = quote(display_name, safe="")
    headers = {
        "Accept-Ranges": "bytes",
        "Cache-Control": "private, max-age=3600",
        "X-Content-Type-Options": "nosniff",
        "X-Coord-Space": coord_space,
        "Content-Disposition": f"inline; filename=\"document.pdf\"; filename*=UTF-8''{encoded_name}",
    }
    return stream_path, total, headers


def _parse_single_range(header_value: str, file_size: int) -> tuple[int, int] | None:
    match = _SINGLE_RANGE_RE.fullmatch(header_value.strip())
    if not match or file_size <= 0:
        return None
    raw_start, raw_end = match.groups()
    if not raw_start and not raw_end:
        return None
    if not raw_start:
        suffix = int(raw_end)
        if suffix <= 0:
            return None
        return max(0, file_size - suffix), file_size - 1
    start = int(raw_start)
    if start >= file_size:
        return None
    if not raw_end:
        return start, file_size - 1
    end = int(raw_end)
    if end < start:
        return None
    return start, min(end, file_size - 1)


def _stream_file_slice(path: Path, start: int, length: int):
    with path.open("rb") as handle:
        handle.seek(start)
        remaining = length
        while remaining > 0:
            chunk = handle.read(min(_PDF_STREAM_CHUNK, remaining))
            if not chunk:
                break
            remaining -= len(chunk)
            yield chunk


@router.head("/workspaces/{workspace_id}/versions/{version_id}/source-pdf")
def head_source_pdf(workspace_id: UUID, version_id: UUID, actor: Actor, db: Database):
    _, paper, _ = _version_for_actor(workspace_id, version_id, actor, db)
    meta = {
        "file_ext": paper.file_ext,
        "storage_path": paper.storage_path,
        "expected_sha256": paper.sha256,
        "file_name": paper.file_name,
    }
    db.close()
    _, total, headers = _verify_source_pdf_meta(**meta)
    return Response(status_code=200, media_type="application/pdf",
                    headers=headers | {"Content-Length": str(total)})


@router.get("/workspaces/{workspace_id}/versions/{version_id}/source-pdf")
def get_source_pdf(workspace_id: UUID, version_id: UUID, request: Request, actor: Actor, db: Database):
    _, paper, _ = _version_for_actor(workspace_id, version_id, actor, db)
    meta = {
        "file_ext": paper.file_ext,
        "storage_path": paper.storage_path,
        "expected_sha256": paper.sha256,
        "file_name": paper.file_name,
    }
    db.close()
    source, total, headers = _verify_source_pdf_meta(**meta)
    range_header = request.headers.get("range")
    if not range_header:
        return StreamingResponse(
            _stream_file_slice(source, 0, total),
            status_code=200,
            media_type="application/pdf",
            headers=headers | {"Content-Length": str(total)},
        )
    parsed = _parse_single_range(range_header, total)
    if parsed is None:
        return Response(
            status_code=416,
            headers=headers | {"Content-Range": f"bytes */{total}"},
        )
    start, end = parsed
    length = end - start + 1
    return StreamingResponse(
        _stream_file_slice(source, start, length),
        status_code=206,
        media_type="application/pdf",
        headers=headers | {
            "Content-Range": f"bytes {start}-{end}/{total}",
            "Content-Length": str(length),
        },
    )


@router.post("/workspaces/{workspace_id}/versions/{version_id}/annotated-pdf")
def export_version_annotated_pdf(
    workspace_id: UUID,
    version_id: UUID,
    request: Request,
    actor: Actor,
    db: Database,
    payload: AnnotatedPdfExportRequest | None = None,
    run_id: UUID | None = None,
):
    """Export an annotated PDF for any completed DOCX or PDF version (200 on cache hit, 202 async job on miss)."""
    version, paper, run = _version_for_actor(workspace_id, version_id, actor, db)
    if run_id is not None:
        run = db.get(CheckRun, run_id)
        if run is None or run.workspace_version_id != version.id:
            raise HTTPException(404, "该版本没有此分析运行")
    if version.analysis_status != "completed" or run is None:
        raise HTTPException(409, "仅支持对已完成分析的论文版本导出批注版")
    file_ext = (paper.file_ext or "").lower()
    if file_ext not in {"docx", "pdf"}:
        raise HTTPException(409, "当前文件格式不支持导出批注版 PDF")

    issues_list = list(
        db.scalars(
            select(Issue)
            .where(Issue.workspace_id == workspace_id)
            .order_by(Issue.created_at.asc(), Issue.id.asc())
        )
    )
    issue_events_by_id: dict[UUID, list[dict]] = {item.id: [] for item in issues_list}
    if issues_list:
        ev_query = (
            select(IssueEvent, User.display_name, User.role)
            .outerjoin(User, User.id == IssueEvent.actor_id)
            .where(IssueEvent.issue_id.in_(list(issue_events_by_id)))
            .order_by(IssueEvent.id.asc())
        )
        for ev, author_name, author_role in db.execute(ev_query):
            issue_events_by_id[ev.issue_id].append(
                {
                    "id": ev.id,
                    "version_id": str(ev.version_id),
                    "action": ev.action,
                    "message": ev.message,
                    "author": author_name or "系统",
                    "role": author_role or "system",
                }
            )

    workspace_issue_rows = [
        {
            "id": str(item.id),
            "source": item.source,
            "rule_code": item.rule_code,
            "category": item.category,
            "title": item.title,
            "body": item.body,
            "status": item.status,
            "anchor": dict(item.anchor or {}),
            "events": issue_events_by_id.get(item.id, []),
        }
        for item in issues_list
    ]

    violation_rows = [
        {
            "rule_code": v.rule_code,
            "severity": v.severity,
            "location": dict(v.location or {}),
        }
        for v in sorted(
            db.scalars(select(CheckViolation).where(CheckViolation.check_run_id == run.id)),
            key=_violation_order,
        )
    ]

    export_args = {
        "version_id": version.id,
        "version_no": version.version_no,
        "run_id": run.id,
        "file_name": paper.file_name,
        "file_ext": file_ext,
        "paper_sha256": paper.sha256,
        "storage_path": Path(paper.storage_path),
        "ir_doc_id": paper.ir_doc_id,
        "parsed_ir": paper.parsed_ir,
        "raw_rulebook": list(run.rulebook_summary if run.rulebook_summary is not None else (version.rulebook_summary or [])),
        "violations": violation_rows,
        "workspace_issues": workspace_issue_rows,
        "page_mode": (payload or AnnotatedPdfExportRequest()).page_mode,
        "store": getattr(request.app.state, "document_store", None),
    }
    # Release DB connection before file I/O or background compilation.
    db.close()

    try:
        digest, _cached_path, export_name, cached_bytes = prepare_annotated_export(
            version_id=export_args["version_id"],
            version_no=export_args["version_no"],
            run_id=export_args["run_id"],
            file_name=export_args["file_name"],
            file_ext=export_args["file_ext"],
            paper_sha256=export_args["paper_sha256"],
            storage_path=export_args["storage_path"],
            raw_rulebook=export_args["raw_rulebook"],
            violations=export_args["violations"],
            workspace_issues=export_args["workspace_issues"],
            page_mode=export_args["page_mode"],
        )
    except FileNotFoundError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ExportBusyError as exc:
        raise HTTPException(503, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc
    except (ValueError, OSError) as exc:
        raise HTTPException(409, str(exc) or "批注版 PDF 生成失败") from exc

    if cached_bytes is not None:
        return Response(
            cached_bytes,
            media_type="application/pdf",
            headers={
                "Cache-Control": "private, no-store",
                "X-Content-Type-Options": "nosniff",
                "Content-Disposition": f"attachment; filename*=UTF-8''{quote(export_name, safe='')}",
            },
        )

    job = submit_annotated_export_job(
        workspace_id=workspace_id,
        export_args=export_args,
        digest=digest,
        export_name=export_name,
    )
    return JSONResponse(
        status_code=202,
        content={
            "job_id": job["job_id"],
            "status": job["status"],
            "version_id": job["version_id"],
            "export_name": job["export_name"],
        },
        headers={"Cache-Control": "no-store"},
    )


@router.get("/workspaces/{workspace_id}/versions/{version_id}/annotated-pdf/jobs/{job_id}")
def get_version_annotated_pdf_job(
    workspace_id: UUID,
    version_id: UUID,
    job_id: str,
    actor: Actor,
    db: Database,
):
    """Poll status of an asynchronous annotated PDF export job."""
    _version_for_actor(workspace_id, version_id, actor, db)
    db.close()
    job = get_annotated_export_job(job_id, workspace_id, version_id)
    if job is None:
        raise HTTPException(404, "批注版导出任务不存在或已过期")
    return {
        "job_id": job["job_id"],
        "status": job["status"],
        "error": job.get("error"),
        "export_name": job.get("export_name"),
    }


@router.get("/workspaces/{workspace_id}/versions/{version_id}/annotated-pdf/jobs/{job_id}/download")
def download_version_annotated_pdf_job(
    workspace_id: UUID,
    version_id: UUID,
    job_id: str,
    actor: Actor,
    db: Database,
):
    """Download the generated PDF once an asynchronous annotated PDF export job completes."""
    _version_for_actor(workspace_id, version_id, actor, db)
    db.close()
    job = get_annotated_export_job(job_id, workspace_id, version_id)
    if job is None:
        raise HTTPException(404, "批注版导出任务不存在或已过期")
    if job.get("status") != "completed":
        raise HTTPException(409, job.get("error") or "批注版 PDF 仍在生成中，请稍后重试")
    data = read_annotated_export_job_pdf(job)
    if data is None:
        raise HTTPException(404, "批注版 PDF 缓存已过期，请重新生成")
    export_name = str(job.get("export_name") or "annotated.pdf")
    return Response(
        data,
        media_type="application/pdf",
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(export_name, safe='')}",
        },
    )


_FORBIDDEN_QUERY_TOKEN_KEYS = frozenset({"token", "access_token", "jwt", "auth"})


def _parse_bearer_credentials(request: Request) -> HTTPAuthorizationCredentials | None:
    if any(key in request.query_params for key in _FORBIDDEN_QUERY_TOKEN_KEYS):
        raise HTTPException(
            401,
            "禁止在 URL 查询参数中传递认证令牌",
            headers={"WWW-Authenticate": "Bearer"},
        )
    raw = request.headers.get("authorization")
    if not raw:
        return None
    scheme, _, token = raw.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return HTTPAuthorizationCredentials(scheme="Bearer", credentials=token.strip())


def _authorize_workspace_stream(request: Request, workspace_id: UUID) -> None:
    """Authenticate and check workspace access in a short-lived DB session, releasing the pool slot immediately."""
    credentials = _parse_bearer_credentials(request)
    db_provider = request.app.dependency_overrides.get(get_db, get_db)
    db_gen = db_provider()
    try:
        db = next(db_gen)
        actor = current_user(db, credentials)
        _workspace(db, workspace_id, actor)
    finally:
        db_gen.close()


@router.get("/workspaces/{workspace_id}/events/stream")
async def stream_workspace_events(workspace_id: UUID, request: Request):
    await anyio.to_thread.run_sync(_authorize_workspace_stream, request, workspace_id)
    broker: WorkspaceEventBroker | None = getattr(request.app.state, "workspace_events", None)
    if broker is None:
        raise HTTPException(503, "实时事件通道暂不可用")
    last_event_id = request.headers.get("last-event-id")

    async def event_generator():
        async with broker.subscribe(workspace_id, last_event_id=last_event_id) as sub:
            yield format_sse_frame(
                "connected",
                {
                    "workspace_id": str(workspace_id),
                    "heartbeat_seconds": broker.heartbeat_seconds,
                    "ts": utc_now_iso(),
                },
            )
            next_heartbeat = monotonic() + broker.heartbeat_seconds
            try:
                while True:
                    if await request.is_disconnected():
                        break
                    wait_for_sec = max(0.05, min(0.5, next_heartbeat - monotonic()))
                    try:
                        frame = await asyncio.wait_for(sub.queue.get(), timeout=wait_for_sec)
                    except asyncio.TimeoutError:
                        if monotonic() >= next_heartbeat:
                            yield format_sse_heartbeat()
                            next_heartbeat = monotonic() + broker.heartbeat_seconds
                        continue
                    if frame is None:
                        break
                    yield format_sse_frame(frame["event"], frame["data"], event_id=frame["event_id"])
                    next_heartbeat = monotonic() + broker.heartbeat_seconds
            except asyncio.CancelledError:
                return

    return StreamingResponse(
        event_generator(),
        status_code=200,
        media_type="text/event-stream; charset=utf-8",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
        },
    )
