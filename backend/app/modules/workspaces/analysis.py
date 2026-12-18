"""Persist analysis results after evaluating an immutable version outside a DB transaction."""

from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
import logging
from pathlib import Path
from threading import Lock, RLock

from pymongo.errors import PyMongoError
from sqlalchemy import func, inspect, select, update
from sqlalchemy.engine import Connection
from sqlalchemy.orm import sessionmaker

from app.db.mongo_store import DocumentStoreError, save_render_asset
from app.db.models import CheckRun, CheckViolation, Paper, PaperTask, PaperVersion, PaperWorkspace, SpecSnapshot
from app.modules.issues.service import sync_issues
from app.modules.workspaces.events import emit_workspace_event
from app.modules.workspaces.preview_pdf import ensure_docx_preview_pdf
from app.engine.render_blocks import extract_render_blocks
from app.engine.subsystem import SnapshotAnalysis, analyze_snapshot

logger = logging.getLogger(__name__)
DISPATCH_FAILURE = "分析任务调度失败，请重新上传或稍后重试"
_active_versions = set()
_active_lock = Lock()
_local_document_lock = RLock()
_DOCUMENT_LOCK = (1936025200, 4)


@dataclass(frozen=True)
class DocumentPointers:
    ir_doc_id: str
    artifact_doc_id: str
    render_doc_id: str


def _pg_text(value):
    if isinstance(value, str):
        return value.replace("\x00", "")
    if isinstance(value, list):
        return [_pg_text(item) for item in value]
    if isinstance(value, dict):
        return {_pg_text(key): _pg_text(item) for key, item in value.items()}
    return value


def _error(message):
    return SnapshotAnalysis(parse_status="failed", parse_error=message, verdict="error", score=0, rulebook_entries=[])


def record_run(db, version, result, rule_set_id, snapshot_id, artifact_id, *, run_id=None):
    summary = _pg_text([item.model_dump(mode="json") for item in result.rulebook_entries])
    run = CheckRun(
        id=run_id, paper_id=version.paper_id, rule_set_id=rule_set_id, spec_snapshot_id=snapshot_id,
        workspace_version_id=version.id, artifact_doc_id=artifact_id, rulebook_summary=summary,
        **result.model_dump(include={"verdict", "score", "error_count", "warning_count", "passed_rules_count",
                                     "skipped_rules_count", "duration_ms"}),
    )
    db.add(run)
    db.flush()
    db.add_all(CheckViolation(check_run_id=run.id, **_pg_text(finding.model_dump(exclude={"rule_item_id"})))
               for finding in result.violations)
    db.flush()  # Publish the pointer only after all findings have been written.
    # Compatibility projection for readers of the current result.
    version.check_run_id = run.id
    version.artifact_doc_id = artifact_id
    version.rulebook_summary = summary
    return run


def _finish(sessions, version_id, result, pointers=None):
    with sessions.begin() as db:
        version = db.get(PaperVersion, version_id)
        if version is None:
            return
        workspace = db.get(PaperWorkspace, version.workspace_id, with_for_update=True)
        db.refresh(version)
        if version.analysis_status in {"completed", "failed"}:
            return
        paper = db.get(Paper, version.paper_id)
        task = db.get(PaperTask, workspace.task_id)
        document = result.parsed_ir
        paper.parse_status, paper.parse_error = result.parse_status, _pg_text(result.parse_error)
        paper.parsed_ir = document.model_dump(mode="json") if document is not None and pointers is None else None
        if pointers is not None:
            paper.ir_doc_id = pointers.ir_doc_id
            version.artifact_doc_id = pointers.artifact_doc_id
            version.render_doc_id = pointers.render_doc_id
        paper.page_count = document.page_count if document is not None else None
        paper.detected_title = (next((_pg_text(p.text)[:512] for p in document.paragraphs if p.role == "cover_title"), None)
                                if document is not None else None)
        run = record_run(db, version, result, task.source_rule_set_id, version.spec_snapshot_id,
                         pointers.artifact_doc_id if pointers else None)
        version.analysis_status = "completed" if result.parse_status == "success" else "failed"
        version.parse_error = paper.parse_error
        if version.analysis_status == "completed":
            previous_no = select(PaperVersion.version_no).where(
                PaperVersion.id == PaperWorkspace.latest_valid_version_id,
            ).correlate(PaperWorkspace).scalar_subquery()
            promoted = db.execute(update(PaperWorkspace).where(
                PaperWorkspace.id == workspace.id, func.coalesce(previous_no, 0) < version.version_no,
            ).values(latest_valid_version_id=version.id).execution_options(synchronize_session=False))
            if promoted.rowcount:
                sync_issues(db, version, result, paper.sha256)
        emit_workspace_event(
            db,
            workspace_id=workspace.id,
            kind="analysis_completed" if version.analysis_status == "completed" else "analysis_failed",
            entity_id=run.id,
            version_id=version.id,
            actor_id=version.uploaded_by,
        )


def fail_analysis_dispatch(sessions, version_id):
    _finish(sessions, version_id, _error(DISPATCH_FAILURE))


@contextmanager
def _analysis_owner(sessions, version_id):
    engine = sessions.kw["bind"]
    if engine.dialect.name == "postgresql":
        key = int.from_bytes(version_id.bytes[:8], byteorder="big", signed=True)
        # The session lock survives transaction commits and is released if a worker dies.
        with engine.connect() as connection:
            owned = connection.scalar(select(func.pg_try_advisory_lock(key)))
            connection.commit()
            try:
                yield sessionmaker(bind=connection) if owned else None
            finally:
                if owned:
                    connection.execute(select(func.pg_advisory_unlock(key)))
                    connection.commit()
        return
    with _active_lock:
        owned = version_id not in _active_versions
        if owned:
            _active_versions.add(version_id)
    try:
        yield sessions if owned else None
    finally:
        if owned:
            with _active_lock:
                _active_versions.remove(version_id)


@contextmanager
def _document_guard(sessions, *, exclusive=False):
    """Coordinate PG pointer commits with the reference scan and Mongo deletion."""
    bind = sessions.kw["bind"]
    if bind.dialect.name != "postgresql":
        with _local_document_lock:
            yield sessions
        return
    if not isinstance(bind, Connection):
        with bind.connect() as connection, _document_guard(sessionmaker(bind=connection), exclusive=exclusive) as owned:
            yield owned
        return
    lock = func.pg_advisory_lock if exclusive else func.pg_advisory_lock_shared
    unlock = func.pg_advisory_unlock if exclusive else func.pg_advisory_unlock_shared
    bind.execute(select(lock(*_DOCUMENT_LOCK)))
    bind.commit()
    try:
        yield sessions
    finally:
        bind.execute(select(unlock(*_DOCUMENT_LOCK)))
        bind.commit()


def gc_unreferenced_documents(sessions, store):
    """All historical references count, even for versions hidden from the UI."""
    with _document_guard(sessions, exclusive=True) as owned:
        with owned() as db:
            irs = db.scalars(select(Paper.ir_doc_id).where(Paper.ir_doc_id.is_not(None))).all()
            artifacts = db.scalars(select(PaperVersion.artifact_doc_id)
                                   .where(PaperVersion.artifact_doc_id.is_not(None))).all()
            artifacts.extend(db.scalars(select(CheckRun.artifact_doc_id)
                                        .where(CheckRun.artifact_doc_id.is_not(None))))
            renders = db.scalars(select(PaperVersion.render_doc_id).where(PaperVersion.render_doc_id.is_not(None))).all()
        return store.gc_orphan_documents(irs, artifacts, renders)


def rejudge_version_from_mongo(store, ir_doc_id, file_name, file_ext, spec_snapshot_rules):
    ir = store.load_ir(ir_doc_id)
    if ir is None:
        raise DocumentStoreError(f"IR header missing: {ir_doc_id}")
    return analyze_snapshot(file_name=file_name, file_ext=file_ext, parsed_ir=ir,
                            spec_snapshot_rules=spec_snapshot_rules)


def run_analysis(sessions, version_id, store=None):
    with _analysis_owner(sessions, version_id) as owned_sessions:
        if owned_sessions is not None:
            _run_owned_analysis(owned_sessions, version_id, store)


def _run_owned_analysis(sessions, version_id, store):
    try:
        with sessions.begin() as db:
            version = db.get(PaperVersion, version_id, with_for_update=True)
            if version is None or version.analysis_status not in {"pending", "running"}:
                return
            version.analysis_status = "running"
            paper = db.get(Paper, version.paper_id)
            snapshot = db.get(SpecSnapshot, version.spec_snapshot_id)
            path, name, ext = Path(paper.storage_path), paper.file_name, paper.file_ext
            digest, snapshot_hash = paper.sha256, snapshot.sha256
            workspace_id, version_no = version.workspace_id, version.version_no
            rules = snapshot.rules_payload

        data = path.read_bytes()
        result = analyze_snapshot(file_name=name, file_ext=ext, file_bytes=data,
                                  spec_snapshot_rules=rules)
        if store is None or result.parse_status != "success":
            _finish(sessions, version_id, result)
            return
        if sha256(data).hexdigest() != digest:
            raise DocumentStoreError("Original file has changed since upload")
        render = extract_render_blocks(data, ext, result.parsed_ir)
        preview_pdf_ready = False
        preview_page_count = None
        preview_paragraph_boxes: dict = {}
        if ext == "docx":
            preview_path, preview_page_count, preview_paragraph_boxes = ensure_docx_preview_pdf(
                path, digest, result.parsed_ir.paragraphs,
            )
            preview_pdf_ready = preview_path is not None
        with _document_guard(sessions) as owned:
            for asset_id, asset in render.assets.items():
                if save_render_asset(asset) != asset_id:
                    raise DocumentStoreError("Unexpected rendering asset digest")
            ir_id = store.save_ir(digest, result.parsed_ir.model_dump(mode="json"))
            artifact_id = store.save_artifact(version_id, workspace_id, version_no, ir_id, snapshot_hash,
                                              result.model_dump(mode="json", exclude={"parsed_ir"}))
            pagination = "saved" if any(p.page_no for p in result.parsed_ir.paragraphs) else "flow"
            render_id = store.save_render_blocks(
                digest, render.blocks, render.page_count, render.pages, render.block_counts,
                file_ext=ext, pagination_source=pagination,
                preview_pdf_ready=preview_pdf_ready if ext == "docx" else None,
                preview_page_count=preview_page_count if ext == "docx" else None,
                preview_paragraph_boxes=preview_paragraph_boxes if ext == "docx" else None,
            )
            _finish(owned, version_id, result, DocumentPointers(ir_id, artifact_id, render_id))
    except FileNotFoundError:
        _finish(sessions, version_id, _error("原始论文文件缺失，请重新上传。"))
    except (PyMongoError, DocumentStoreError):
        logger.exception("Document persistence failed for %s", version_id)
        _finish(sessions, version_id, _error("论文文档存储失败，请稍后重试。"))
    except Exception:
        logger.exception("Version analysis failed for %s", version_id)
        _finish(sessions, version_id, _error("论文分析未完成，请检查原件后重传。"))


def recover_analyses(sessions, executor, store=None):
    with sessions() as db:
        if not inspect(db.connection()).has_table("paper_versions"):
            return
        unfinished = db.scalars(
            select(PaperVersion.id).where(PaperVersion.analysis_status.in_(("pending", "running")))
            .order_by(PaperVersion.created_at)
        ).all()
    for version_id in unfinished:
        try:
            executor.submit(run_analysis, sessions, version_id, store)
        except Exception:
            logger.exception("Could not reschedule analysis for version %s", version_id)
            fail_analysis_dispatch(sessions, version_id)


class StaleAnalysis(ValueError):
    """The draft, its submission status or the applicable snapshot changed during evaluation."""


def rejudge_draft(db, store, workspace, version, paper, task, *, actor_id=None):
    """Reuse immutable IR. Check the current assignment again after expensive evaluation."""
    from uuid import uuid4

    def eligible():
        return (workspace.status in {"in_progress", "revision_requested"} and task.status == "published"
                and workspace.latest_valid_version_id == version.id and not version.is_void
                and version.analysis_status == "completed" and task.active_spec_snapshot_id is not None)

    if not eligible():
        raise StaleAnalysis("仅可重判当前未提交的有效草稿")
    snapshot_id = task.active_spec_snapshot_id
    query = select(CheckRun).where(CheckRun.workspace_version_id == version.id,
                                   CheckRun.spec_snapshot_id == snapshot_id)
    existing = db.scalar(query)
    if existing:
        return existing
    snapshot = db.get(SpecSnapshot, snapshot_id)
    if paper.ir_doc_id:
        if store is None:
            raise DocumentStoreError("Document store unavailable")
        result = rejudge_version_from_mongo(store, paper.ir_doc_id, paper.file_name, paper.file_ext,
                                            snapshot.rules_payload)
    elif paper.parsed_ir:
        result = analyze_snapshot(file_name=paper.file_name, file_ext=paper.file_ext, parsed_ir=paper.parsed_ir,
                                  spec_snapshot_rules=snapshot.rules_payload)
    else:
        raise StaleAnalysis("原版本缺少解析快照，无法免重传重判")

    db.refresh(workspace, with_for_update=True)
    db.refresh(task, with_for_update={"read": True})
    db.refresh(version, with_for_update=True)
    if not eligible() or snapshot_id != task.active_spec_snapshot_id:
        raise StaleAnalysis("草稿状态或生效规范已变化，请刷新")
    existing = db.scalar(query)
    if existing:
        return existing
    run_id = uuid4()
    artifact_id = None
    if paper.ir_doc_id:
        if db.get_bind().dialect.name == "postgresql":
            db.execute(select(func.pg_advisory_xact_lock_shared(*_DOCUMENT_LOCK)))
        artifact_id = store.save_artifact(
            version.id, workspace.id, version.version_no, paper.ir_doc_id, snapshot.sha256,
            result.model_dump(mode="json", exclude={"parsed_ir"}), run_id=run_id,
        )
    run = record_run(db, version, result, snapshot.source_rule_set_id or task.source_rule_set_id,
                     snapshot_id, artifact_id, run_id=run_id)
    sync_issues(db, version, result, paper.sha256)
    emit_workspace_event(
        db,
        workspace_id=workspace.id,
        kind="rejudge_completed",
        entity_id=run.id,
        version_id=version.id,
        actor_id=actor_id,
    )
    return run
