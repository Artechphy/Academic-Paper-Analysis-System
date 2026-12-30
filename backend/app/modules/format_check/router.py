"""Format checks for students and mentors, the annotated PDF, and the package for the secretary (API-017, API-018)."""
from datetime import UTC, datetime
from hashlib import sha256
import logging
from pathlib import Path
import time
from urllib.parse import quote
from uuid import UUID
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.db.models import (
    FormatCheckBatch, FormatCheckBatchItem, FormatCheckResult, Paper, PaperTask, PaperVersion, PaperWorkspace, User,
)
from app.format_check import CHECKER_VERSION
from app.modules.auth.router import Actor, Database, require_role
from app.modules.format_check import jobs
from app.modules.format_check.pdf import (
    BEIJING, CheckedPaper, ReportRow, build_annotated_pdf, build_report, cached_pdf, safe_name, with_places,
)
from app.modules.format_check.service import (
    INTERRUPTED, Mode, begin, check_version, create_batch, find_result, find_targets, is_running, latest_batch,
    mode_of, percent, run_batch, scope_note, summarize,
)
from app.modules.tasks.router import _access_context, _task_visible, get_task
from app.modules.workspaces.router import _version_query, _workspace
from app.parsers.latex_annotator import ExportBusyError, ExportError

router = APIRouter(tags=["格式检测"])
logger = logging.getLogger(__name__)
PACKAGE_LOCK_TIMEOUT = 600.0  # Uploads and single papers take turns with a package.


def _counts(items, mode: Mode) -> dict:
    """A draft only gets its problems. Accuracy is for what was formally submitted."""
    summary = summarize(items, mode)
    if mode == "draft":
        return summary | {"passed": None, "checked": None, "percent": None}
    return summary | {"percent": percent(summary["passed"], summary["checked"])}


# One version

def _checked_version(db, workspace_id, version_id, actor):
    """The version, and its result if there is one. A mentor only gets to versions they have checked themselves."""
    workspace = _workspace(db, workspace_id, actor)
    row = db.execute(_version_query().where(
        PaperVersion.workspace_id == workspace.id, PaperVersion.id == version_id)).one_or_none()
    if row is None:
        raise HTTPException(404, "论文版本不存在")
    if actor.role == "student":
        return *row, find_result(db, version_id)
    if workspace.mentor_id != actor.id:
        raise HTTPException(403, "只有负责导师能看检查结果")
    result = db.scalar(select(FormatCheckResult).join(
        FormatCheckBatchItem, FormatCheckBatchItem.result_id == FormatCheckResult.id).join(
        FormatCheckBatch, FormatCheckBatch.id == FormatCheckBatchItem.batch_id).where(
        FormatCheckBatch.mentor_id == actor.id, FormatCheckBatchItem.version_id == version_id)
        .order_by(FormatCheckBatch.created_at.desc()).limit(1))
    if result is None:
        raise HTTPException(404, "你还没有检查过这个版本")
    return *row, result


def _result_payload(result: FormatCheckResult, mode: Mode) -> dict:
    payload = {"status": result.status, "error": result.error, "mode": mode, "checker_version": result.checker_version,
               "finished_at": result.finished_at, "scope": scope_note(mode)}
    empty = {"remaining": None, "spots": None, "passed": None, "checked": None, "percent": None, "items": [], "not_checked": []}
    return payload | (_counts(result.items, mode) if result.status == "completed" else empty)


@router.post("/workspaces/{workspace_id}/versions/{version_id}/format-check")
def check_own_version(workspace_id: UUID, version_id: UUID, request: Request, response: Response, actor: Actor,
                      db: Database):
    require_role(actor, "student")
    version, paper, _ = _checked_version(db, workspace_id, version_id, actor)
    if version.is_void:
        raise HTTPException(409, "这个版本已作废")
    if paper.file_ext != "docx":
        raise HTTPException(409, "只能检查 Word 稿，这个版本是 PDF")
    result = begin(db, version, paper)
    payload = _result_payload(result, mode_of(db, version_id))
    db.commit()
    if result.status != "completed":
        request.app.state.format_check_executor.submit(check_version, sessionmaker(bind=db.get_bind()), version_id)
        response.status_code = 202
    return payload


@router.get("/workspaces/{workspace_id}/versions/{version_id}/format-check")
def version_result(workspace_id: UUID, version_id: UUID, actor: Actor, db: Database):
    _, paper, result = _checked_version(db, workspace_id, version_id, actor)
    if result is None:
        raise HTTPException(404, "这个版本还没有检查过")
    payload, path, digest = _result_payload(result, mode_of(db, version_id)), Path(paper.storage_path), paper.sha256
    db.close()  # Finding the places reads two files, which needs no connection.
    return payload | {"items": with_places(payload["items"], path, digest)}


# Files

def _file(content: bytes, name: str, media_type: str) -> Response:
    return Response(content, media_type=media_type, headers={
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(name, safe='')}",
    })


def _job_payload(state: dict) -> dict:
    return {key: state[key] for key in ("job_id", "status", "error", "export_name", "done", "total")}


def _find_job(owner, job_id):
    state = jobs.find(owner, job_id)
    if state is None:
        raise HTTPException(404, "生成任务不存在或已过期，请重新生成")
    return state


def _job_file(owner, job_id) -> Response:
    state = _find_job(owner, job_id)
    if state["status"] == "failed":
        raise HTTPException(503, state["error"])
    if state["status"] != "completed":
        raise HTTPException(409, "还在生成，请稍后再下载")
    try:
        return _file(jobs.output(state).read_bytes(), state["export_name"], state["media_type"])
    except OSError as exc:
        raise HTTPException(404, "文件已过期，请重新生成") from exc


def _checked_paper(student: User, version, paper, result, mode) -> CheckedPaper:
    return CheckedPaper(
        student_name=student.display_name, student_no=student.student_no, version_no=version.version_no,
        file_name=paper.file_name, sha256=paper.sha256, path=Path(paper.storage_path), mode=mode, result_id=result.id,
        checker_version=result.checker_version, finished_at=result.finished_at, items=result.items)


def _pdf_owner(workspace_id, version_id):
    return f"pdf:{workspace_id}:{version_id}"


@router.post("/workspaces/{workspace_id}/versions/{version_id}/format-check/pdf")
def make_annotated_pdf(workspace_id: UUID, version_id: UUID, actor: Actor, db: Database):
    version, paper, result = _checked_version(db, workspace_id, version_id, actor)
    if result is None or result.status != "completed":
        raise HTTPException(404, "这个版本还没有检查结果")
    checked = _checked_paper(db.get(User, _workspace(db, workspace_id, actor).student_id), version, paper, result,
                             mode_of(db, version_id))
    db.close()
    name = f"{safe_name(Path(checked.file_name).stem)}_v{checked.version_no}_格式检查.pdf"
    if path := cached_pdf(checked):
        return _file(path.read_bytes(), name, "application/pdf")

    def work(target, progress):
        try:
            target.write_bytes(build_annotated_pdf(checked))
        except (OSError, ValueError) as exc:
            logger.warning("Annotated PDF failed for version %s", version_id, exc_info=True)
            raise jobs.JobFailed("论文原件读不到或校验失败") from exc

    state = jobs.start(_pdf_owner(workspace_id, version_id), export_name=name, media_type="application/pdf", total=1, work=work)
    return JSONResponse(_job_payload(state), 202, headers={"Cache-Control": "no-store"})


@router.get("/workspaces/{workspace_id}/versions/{version_id}/format-check/pdf/jobs/{job_id}")
def annotated_pdf_job(workspace_id: UUID, version_id: UUID, job_id: str, actor: Actor, db: Database):
    _checked_version(db, workspace_id, version_id, actor)
    return _job_payload(_find_job(_pdf_owner(workspace_id, version_id), job_id))


@router.get("/workspaces/{workspace_id}/versions/{version_id}/format-check/pdf/jobs/{job_id}/download")
def download_annotated_pdf(workspace_id: UUID, version_id: UUID, job_id: str, actor: Actor, db: Database):
    _checked_version(db, workspace_id, version_id, actor)
    db.close()
    return _job_file(_pdf_owner(workspace_id, version_id), job_id)


# All students of a mentor

def _batch_items(db, batch_id):
    return {item.student_id: (item, result) for item, result in db.execute(
        select(FormatCheckBatchItem, FormatCheckResult)
        .outerjoin(FormatCheckResult, FormatCheckResult.id == FormatCheckBatchItem.result_id)
        .where(FormatCheckBatchItem.batch_id == batch_id))}


def _batch_payload(db, batch: FormatCheckBatch) -> dict:
    """The batch as it was recorded, compared with what would be checked now. Students who left are not shown."""
    targets = find_targets(db, batch.mentor_id, db.get(PaperTask, batch.task_id))
    items = _batch_items(db, batch.id)
    versions = {version.id: (version, paper) for version, paper in db.execute(_version_query().where(
        PaperVersion.id.in_([item.version_id for item, _ in items.values() if item.version_id])))}
    rows = []
    for student_id, target in targets.items():
        if student_id not in items:
            continue
        item, result = items[student_id]
        version, paper = versions.get(item.version_id, (None, None))
        counts = _counts(result.items, item.mode) if result else dict.fromkeys(("remaining", "spots", "passed", "checked", "percent"))
        rows.append({
            "student": {"id": student_id, "name": target.student.display_name, "student_no": target.student.student_no},
            "class_name": target.class_name, "submitted": item.submission_id is not None,
            "workspace_id": item.workspace_id, "version_id": item.version_id,
            "version_no": version.version_no if version else None, "file_name": paper.file_name if paper else None,
            "mode": item.mode, "outcome": item.outcome, "reason": item.reason,
            **{key: counts[key] for key in ("remaining", "spots", "passed", "checked", "percent")},
            "not_checked": counts.get("not_checked", []),
            "stale": (item.version_id, item.submission_id) != target.key or batch.checker_version != CHECKER_VERSION,
        })
    order = {"checked": 0, "uncheckable": 1, "pending": 2, "no_paper": 3}
    rows.sort(key=lambda row: (order[row["outcome"]], -(row["spots"] or 0)))  # Stable: class list order otherwise.
    to_check = [item for item, _ in items.values() if item.outcome != "no_paper"]
    return {
        "id": batch.id, "task_id": batch.task_id, "checker_version": batch.checker_version, "created_at": batch.created_at,
        "running": any(item.outcome == "pending" for item in to_check), "total": len(to_check),
        "done": sum(item.outcome != "pending" for item in to_check), "rows": rows,
        "added_students": [target.student.display_name for key, target in targets.items() if key not in items],
        "scope": scope_note("final") + "草稿只列问题，不看必备部分，也不计算正确率。",
    }


def _mentor_task(db, task_id, actor) -> PaperTask:
    require_role(actor, "mentor")
    task = get_task(db, task_id)
    if not _task_visible(task, actor, *_access_context(db, actor)):
        raise HTTPException(403, "这个任务不在你的班级范围内")
    return task


@router.post("/tasks/{task_id}/format-check-batches")
def check_all_students(task_id: UUID, request: Request, response: Response, actor: Actor, db: Database):
    task = _mentor_task(db, task_id, actor)
    # A second click waits here and then finds the batch that the first one started.
    db.execute(select(User.id).where(User.id == actor.id).with_for_update(key_share=True)).one()
    batch = latest_batch(db, actor.id, task.id)
    if batch is not None and is_running(db, batch.id):
        return _batch_payload(db, batch)
    batch = create_batch(db, actor.id, task)
    payload = _batch_payload(db, batch)
    db.commit()
    if payload["running"]:
        request.app.state.format_check_executor.submit(run_batch, sessionmaker(bind=db.get_bind()), batch.id)
    response.status_code = 202
    return payload


@router.get("/tasks/{task_id}/format-check-batches/latest")
def latest_batch_report(task_id: UUID, actor: Actor, db: Database):
    _mentor_task(db, task_id, actor)
    batch = latest_batch(db, actor.id, task_id)
    if batch is None:
        raise HTTPException(404, "这个任务还没有检查过")
    return _batch_payload(db, batch)


# Package

def _own_batch(db, batch_id, actor) -> FormatCheckBatch:
    require_role(actor, "mentor")
    batch = db.get(FormatCheckBatch, batch_id)
    if batch is None:
        raise HTTPException(404, "这一批检查不存在")
    if batch.mentor_id != actor.id:
        raise HTTPException(403, "只能打包自己检查的论文")
    return batch


def _package_owner(batch_id):
    return f"package:{batch_id}"


def _require_package_access(db, state, actor):
    """Every student in the package must still be guided by this mentor. The batch alone does not show that."""
    packed = state.get("workspace_ids")
    guided = db.scalar(select(func.count()).select_from(PaperWorkspace).where(
        PaperWorkspace.id.in_([UUID(key) for key in packed or []]), PaperWorkspace.mentor_id == actor.id))
    if not packed or guided != len(packed):
        raise HTTPException(403, "包里有学生已经不由你指导，这个材料包不能再下载，请重新打包")


def _entry_names(students: list[User]) -> dict[UUID, str]:
    """学号_姓名. Students without a number are told apart by a counter."""
    names, used = {}, {}
    for student in students:
        name = safe_name(f"{student.student_no}_{student.display_name}" if student.student_no else student.display_name)
        used[name] = used.get(name, 0) + 1
        names[student.id] = name if student.student_no and used[name] == 1 else f"{name}_{used[name]}"
    return names


@router.post("/format-check-batches/{batch_id}/package")
def make_package(batch_id: UUID, actor: Actor, db: Database):
    batch = _own_batch(db, batch_id, actor)
    if state := jobs.running(_package_owner(batch_id)):
        return JSONResponse(_job_payload(state), 202, headers={"Cache-Control": "no-store"})
    task, as_of = db.get(PaperTask, batch.task_id), datetime.now(UTC)
    if latest_batch(db, actor.id, task.id).id != batch.id:
        raise HTTPException(409, "已经有更新的一批检查，请刷新页面")
    if is_running(db, batch_id):
        raise HTTPException(409, "还在检查，请等检查完成后再打包")
    items, targets = _batch_items(db, batch_id), find_targets(db, actor.id, task)
    submitted = {key: target for key, target in targets.items() if target.submission}
    if not submitted:
        raise HTTPException(409, "还没有学生正式提交，没有可以打包的论文")
    outdated = []
    for key, target in submitted.items():
        item, _ = items.get(key, (None, None))
        if (item is None or (item.version_id, item.submission_id) != target.key or item.reason == INTERRUPTED
                or batch.checker_version != CHECKER_VERSION):
            outdated.append(target.student.display_name)
    if outdated:
        raise HTTPException(409, f"这些学生的检查结果不是最新的，请重新检查后再打包：{'、'.join(outdated)}")

    names, rows, papers = _entry_names([target.student for target in submitted.values()]), [], []
    for key, target in targets.items():
        person = {"student_name": target.student.display_name, "student_no": target.student.student_no,
                  "class_name": target.class_name}
        if key not in submitted:
            rows.append(ReportRow(**person))
            continue
        item, result = items[key]
        submission = target.submission
        rows.append(ReportRow(
            **person, submission=f"第 {submission.sequence} 次提交（v{target.version.version_no}）"
            f"{submission.submitted_at.astimezone(BEIJING):%Y-%m-%d %H:%M}{'，逾期' if submission.is_overdue else ''}",
            reason=item.reason, summary=summarize(result.items, "final") if result else None))
        papers.append((names[key], target.student.display_name, submission.sha256, submission.file_ext,
                       _checked_paper(target.student, target.version, target.paper, result, "final") if result else None))
    rows.sort(key=lambda row: (row.submission is None, row.summary is None, -(row.summary or {}).get("spots", 0)))  # As on the page.
    report = {"title": task.title, "mentor": actor.display_name, "as_of": as_of, "checked_at": batch.created_at,
              "checker_version": batch.checker_version, "rows": rows}
    originals = settings.storage_dir / "formal-submissions"
    workspace_ids = [target.workspace.id for target in submitted.values()]
    db.close()

    def work(target_file, progress):
        with ZipFile(target_file, "w", ZIP_DEFLATED) as archive:
            for number, (name, student, digest, extension, checked) in enumerate(papers, 1):
                try:
                    original = (originals / digest).read_bytes()
                except OSError as exc:
                    raise jobs.JobFailed(f"{student}的论文原稿读不到，整包没有生成") from exc
                if sha256(original).hexdigest() != digest:
                    raise jobs.JobFailed(f"{student}的论文原稿校验失败，整包没有生成")
                archive.writestr(f"论文原稿/{name}.{extension}", original, ZIP_STORED)
                if checked:
                    try:
                        annotated = build_annotated_pdf(checked, lock_timeout=PACKAGE_LOCK_TIMEOUT)
                    except (ExportError, ExportBusyError, OSError, ValueError) as exc:
                        logger.warning("Package %s: annotated PDF failed", batch_id, exc_info=True)
                        raise jobs.JobFailed(f"{student}的批注版没有生成成功，整包没有生成，请重试") from exc
                    archive.writestr(f"批注版/{name}_批注版.pdf", annotated)
                progress(number)
                time.sleep(0.3)  # Others poll for the converter. Without a pause they would never get a turn.
            archive.writestr("整批报告.pdf", build_report(**report, lock_timeout=PACKAGE_LOCK_TIMEOUT))

    state = jobs.start(_package_owner(batch_id), export_name=f"{safe_name(task.title)}_格式检查_{as_of.astimezone(BEIJING):%Y%m%d}.zip",
                       media_type="application/zip", total=len(papers), work=work, package=True,
                       workspace_ids=workspace_ids)
    return JSONResponse(_job_payload(state), 202, headers={"Cache-Control": "no-store"})


@router.get("/format-check-batches/{batch_id}/package/jobs/{job_id}")
def package_job(batch_id: UUID, job_id: str, actor: Actor, db: Database):
    _own_batch(db, batch_id, actor)
    return _job_payload(_find_job(_package_owner(batch_id), job_id))


@router.get("/format-check-batches/{batch_id}/package/jobs/{job_id}/download")
def download_package(batch_id: UUID, job_id: str, actor: Actor, db: Database):
    _own_batch(db, batch_id, actor)
    _require_package_access(db, _find_job(_package_owner(batch_id), job_id), actor)
    db.close()
    return _job_file(_package_owner(batch_id), job_id)
