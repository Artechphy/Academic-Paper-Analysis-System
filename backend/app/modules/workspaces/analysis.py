"""Persist analysis results after evaluating an immutable version outside a DB transaction."""

from contextlib import contextmanager
import logging
from pathlib import Path
from threading import Lock

from sqlalchemy import func, inspect, select, update
from sqlalchemy.orm import sessionmaker

from app.db.models import CheckRun, CheckViolation, Paper, PaperTask, PaperVersion, PaperWorkspace, SpecSnapshot
from app.engine.subsystem import SnapshotAnalysis, analyze_snapshot

logger = logging.getLogger(__name__)
DISPATCH_FAILURE = "分析任务调度失败，请重新上传或稍后重试"
_active_versions = set()
_active_lock = Lock()


def _error(message):
    return SnapshotAnalysis(parse_status="failed", parse_error=message, verdict="error", score=0, rulebook_entries=[])


def _finish(sessions, version_id, result):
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
        paper.parse_status, paper.parse_error = result.parse_status, result.parse_error
        paper.parsed_ir = document.model_dump(mode="json") if document is not None else None
        paper.page_count = document.page_count if document is not None else None
        paper.detected_title = (next((p.text[:512] for p in document.paragraphs if p.role == "cover_title"), None)
                                if document is not None else None)
        run = CheckRun(
            paper_id=paper.id, rule_set_id=task.source_rule_set_id, spec_snapshot_id=version.spec_snapshot_id,
            workspace_version_id=version.id,
            **result.model_dump(include={"verdict", "score", "error_count", "warning_count", "passed_rules_count",
                                         "skipped_rules_count", "duration_ms"}),
        )
        db.add(run)
        db.flush()
        # A snapshot rule keeps its original identity even if its template item is later removed.
        db.add_all(CheckViolation(check_run_id=run.id, **finding.model_dump(exclude={"rule_item_id"}))
                   for finding in result.violations)
        version.check_run_id = run.id
        version.analysis_status = "completed" if result.parse_status == "success" else "failed"
        version.parse_error = result.parse_error
        version.rulebook_summary = [item.model_dump(mode="json") for item in result.rulebook_entries]
        if version.analysis_status == "completed":
            previous_no = select(PaperVersion.version_no).where(
                PaperVersion.id == PaperWorkspace.latest_valid_version_id,
            ).correlate(PaperWorkspace).scalar_subquery()
            db.execute(update(PaperWorkspace).where(
                PaperWorkspace.id == workspace.id, func.coalesce(previous_no, 0) < version.version_no,
            ).values(latest_valid_version_id=version.id).execution_options(synchronize_session=False))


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


def run_analysis(sessions, version_id):
    with _analysis_owner(sessions, version_id) as owned_sessions:
        if owned_sessions is not None:
            _run_owned_analysis(owned_sessions, version_id)


def _run_owned_analysis(sessions, version_id):
    try:
        with sessions.begin() as db:
            version = db.get(PaperVersion, version_id, with_for_update=True)
            if version is None or version.analysis_status not in {"pending", "running"}:
                return
            version.analysis_status = "running"
            paper = db.get(Paper, version.paper_id)
            snapshot = db.get(SpecSnapshot, version.spec_snapshot_id)
            path, name, ext = Path(paper.storage_path), paper.file_name, paper.file_ext
            rules = snapshot.rules_payload

        result = analyze_snapshot(file_name=name, file_ext=ext, file_bytes=path.read_bytes(),
                                  spec_snapshot_rules=rules)
        _finish(sessions, version_id, result)
    except FileNotFoundError:
        _finish(sessions, version_id, _error("原始论文文件缺失，请重新上传。"))
    except Exception:
        logger.exception("Version analysis failed for %s", version_id)
        _finish(sessions, version_id, _error("论文分析未完成，请检查原件后重传。"))


def recover_analyses(sessions, executor):
    with sessions() as db:
        if not inspect(db.connection()).has_table("paper_versions"):
            return
        unfinished = db.scalars(
            select(PaperVersion.id).where(PaperVersion.analysis_status.in_(("pending", "running")))
            .order_by(PaperVersion.created_at)
        ).all()
    for version_id in unfinished:
        try:
            executor.submit(run_analysis, sessions, version_id)
        except Exception:
            logger.exception("Could not reschedule analysis for version %s", version_id)
            fail_analysis_dispatch(sessions, version_id)
