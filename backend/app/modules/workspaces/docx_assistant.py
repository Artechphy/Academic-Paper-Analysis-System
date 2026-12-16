"""Student-only isolated Phase 5 DOCX auxiliary revision tool (D-03)."""
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request, Response
from sqlalchemy import select

from app.db.models import Paper, PaperVersion, RevisionSession
from app.db.mongo_store import DocumentStoreError
from app.engine.evaluator import evaluate
from app.modules.auth.router import Actor, Database, require_role
from app.modules.workspaces.router import _create_version, _version_for_actor
from app.parsers.docx_parser import parse_docx
from app.revisions.consolidator import consolidate
from app.schemas.ir import DocumentIR
from app.schemas.revisions import AnnotatedPdfExportRequest, AutoFixRequest, ParagraphEditRequest
from app.services import revision_service as rev_service
from app.services.check_service import rule_items_query

router = APIRouter(tags=["DOCX 独立辅助修订"])
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
PDF_MIME = "application/pdf"


def _student_docx_version(workspace_id: UUID, version_id: UUID, actor: Actor, db: Database):
    require_role(actor, "student")
    version, paper, run = _version_for_actor(workspace_id, version_id, actor, db)
    if paper.file_ext != "docx" or version.analysis_status != "completed" or run is None:
        raise HTTPException(409, "仅支持对已分析完成的 DOCX 版本启动独立辅助修订")
    return version, paper, run


def _owned_session(db, session_id: UUID, version: PaperVersion, paper: Paper):
    session = db.get(RevisionSession, session_id)
    if session is None or session.paper_id != paper.id:
        raise HTTPException(404, "DOCX 辅助修订会话不存在")
    return session


def _load_ir_for_version(request: Request, paper: Paper) -> DocumentIR:
    store = getattr(request.app.state, "document_store", None)
    if paper.ir_doc_id and store is not None:
        try:
            ir = store.load_ir(paper.ir_doc_id)
            if ir is not None:
                return DocumentIR.model_validate(ir)
        except DocumentStoreError:
            pass
    if paper.parsed_ir is not None:
        return DocumentIR.model_validate(paper.parsed_ir)
    try:
        raw = Path(paper.storage_path).read_bytes()
    except OSError as exc:
        raise HTTPException(503, "原始 DOCX 文件不可用") from exc
    return parse_docx(raw, paper.file_name)


@router.post("/workspaces/{workspace_id}/versions/{version_id}/docx-assistant", status_code=201)
def open_docx_assistant(
    workspace_id: UUID,
    version_id: UUID,
    request: Request,
    actor: Actor,
    db: Database,
    force_new: bool = False,
):
    version, paper, run = _student_docx_version(workspace_id, version_id, actor, db)
    if not force_new:
        existing = db.scalar(
            select(RevisionSession)
            .where(RevisionSession.check_run_id == run.id, RevisionSession.paper_id == paper.id)
            .order_by(RevisionSession.updated_at.desc(), RevisionSession.id)
            .limit(1)
        )
        if existing is not None:
            return rev_service._detail(db, existing, paper)

    document = _load_ir_for_version(request, paper)
    rules = db.scalars(rule_items_query(run.rule_set_id)).all()
    result = evaluate(document, rules)
    session_id = uuid4()
    original = [issue.model_dump(mode="json") for issue in rev_service._responses(result.violations, session_id)]
    now = datetime.now(timezone.utc)
    snapshot = rev_service._snapshot(document, rules, original)
    snapshot["_original_ir"] = document.model_dump(mode="json")

    session = RevisionSession(
        id=session_id,
        check_run_id=run.id,
        paper_id=paper.id,
        rule_set_id=run.rule_set_id,
        target_file_name=paper.file_name,
        verdict=result.verdict,
        score=result.score,
        error_count=result.error_count,
        warning_count=result.warning_count,
        original_error_count=result.error_count,
        current_ir=snapshot,
        current_violations=original,
        rulebook=[
            entry.model_dump(mode="json")
            for entry in consolidate(original, original, rules, editable=True)
        ],
        changes=[],
        modified_paragraphs=[],
        created_at=now,
        updated_at=now,
    )
    db.add(session)
    db.flush()
    try:
        orig_bytes = Path(paper.storage_path).read_bytes()
    except OSError as exc:
        db.rollback()
        raise HTTPException(503, "原始 DOCX 文件不可用") from exc
    rev_service._write_copy(db, session, orig_bytes)
    detail = rev_service._detail(db, session, paper)
    db.commit()
    return detail


@router.post("/workspaces/{workspace_id}/versions/{version_id}/docx-assistant/{session_id}/auto-fix")
def assistant_auto_fix(
    workspace_id: UUID,
    version_id: UUID,
    session_id: UUID,
    actor: Actor,
    db: Database,
    payload: AutoFixRequest | None = None,
):
    version, paper, _ = _student_docx_version(workspace_id, version_id, actor, db)
    _owned_session(db, session_id, version, paper)
    try:
        detail = rev_service.auto_fix(db, session_id, payload or AutoFixRequest())
        db.commit()
        return detail
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc


@router.patch("/workspaces/{workspace_id}/versions/{version_id}/docx-assistant/{session_id}/paragraphs/{paragraph_index}")
def assistant_edit_paragraph(
    workspace_id: UUID,
    version_id: UUID,
    session_id: UUID,
    paragraph_index: int,
    payload: ParagraphEditRequest,
    actor: Actor,
    db: Database,
):
    version, paper, _ = _student_docx_version(workspace_id, version_id, actor, db)
    _owned_session(db, session_id, version, paper)
    try:
        edit_res = rev_service.edit(db, session_id, paragraph_index, payload)
        detail = rev_service.get(db, session_id)
        db.commit()
        return {"edit": edit_res, "session": detail}
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc


@router.get("/workspaces/{workspace_id}/versions/{version_id}/docx-assistant/{session_id}/download")
def assistant_download_docx(
    workspace_id: UUID,
    version_id: UUID,
    session_id: UUID,
    actor: Actor,
    db: Database,
):
    version, paper, _ = _student_docx_version(workspace_id, version_id, actor, db)
    _owned_session(db, session_id, version, paper)
    try:
        path, name = rev_service.download(db, session_id, "docx")
        data = Path(path).read_bytes()
    except (ValueError, OSError) as exc:
        raise HTTPException(404, "辅助修订稿件不可用") from exc
    return Response(
        data,
        media_type=DOCX_MIME,
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(name, safe='')}",
        },
    )


@router.post("/workspaces/{workspace_id}/versions/{version_id}/docx-assistant/{session_id}/annotated-pdf")
def assistant_export_annotated_pdf(
    workspace_id: UUID,
    version_id: UUID,
    session_id: UUID,
    actor: Actor,
    db: Database,
    payload: AnnotatedPdfExportRequest | None = None,
):
    """Export an annotated PDF directly from the student's isolated DOCX assistant session."""
    version, paper, _ = _student_docx_version(workspace_id, version_id, actor, db)
    _owned_session(db, session_id, version, paper)
    page_mode = (payload or AnnotatedPdfExportRequest()).page_mode
    try:
        rev_service.export_pdf(db, session_id, page_mode)
        path, name = rev_service.download(db, session_id, "annotated_pdf")
        data = Path(path).read_bytes()
        db.commit()
    except RuntimeError as exc:
        db.rollback()
        raise HTTPException(503, str(exc)) from exc
    except (ValueError, OSError) as exc:
        db.rollback()
        raise HTTPException(409, "批注 PDF 导出失败") from exc
    return Response(
        data,
        media_type=PDF_MIME,
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(name, safe='')}",
        },
    )


@router.post("/workspaces/{workspace_id}/versions/{version_id}/docx-assistant/{session_id}/import-version", status_code=202)
def assistant_import_as_new_version(
    workspace_id: UUID,
    version_id: UUID,
    session_id: UUID,
    request: Request,
    actor: Actor,
    db: Database,
):
    """Explicitly import the isolated revised DOCX working copy as a brand-new immutable PaperVersion."""
    version, paper, _ = _student_docx_version(workspace_id, version_id, actor, db)
    session = _owned_session(db, session_id, version, paper)
    try:
        path, name = rev_service.download(db, session_id, "docx")
        data = Path(path).read_bytes()
    except (ValueError, OSError) as exc:
        raise HTTPException(409, "辅助修订副本不可用，无法导入为新版本") from exc
    note = f"自 v{version.version_no} 独立 DOCX 辅助修订导入（修订次 #{session.version}）"
    return _create_version(workspace_id, request, actor, db, data, name, note)
