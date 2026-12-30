"""Run the format checks on versions, for one student or for all students of a mentor, and count the outcome (ADR-010).

Writes only the format check tables. It never touches papers, submissions or opinions, and sends no workspace events.
"""
from contextlib import contextmanager
from datetime import UTC, datetime
from hashlib import sha256
import json
import logging
from pathlib import Path
import subprocess
import sys
from threading import Lock
from typing import Literal, NamedTuple
from uuid import UUID, uuid4

from sqlalchemy import func, inspect, select
from sqlalchemy.exc import IntegrityError

from app.db.models import (
    ClassGroup, ClassMembership, FormalSubmission, FormatCheckBatch, FormatCheckBatchItem, FormatCheckResult, Paper,
    PaperTask, PaperVersion, PaperWorkspace, User,
)
from app.format_check import CHECKER_VERSION, TITLES
from app.modules.auth.guidance import applicable

logger = logging.getLogger(__name__)
Mode = Literal["draft", "final"]

CHECK_TIMEOUT = 60
BACKEND = Path(__file__).resolve().parents[3]
INTERRUPTED = "检查中断，请重新检查"
PDF_ONLY = "交的是 PDF，只能检查 Word 稿"
FINAL_ONLY = "C-13"  # Missing parts are normal in a draft.


def scope_note(mode: Mode) -> str:
    """Goes with every result, so nobody reads "no problems" or 100% as a judgement on fonts or margins."""
    start, parts, rest = ((f"草稿只列问题，看 {len(TITLES) - 1} 项固定检查", "页眉", "必备部分、") if mode == "draft"
                          else (f"格式正确率只看 {len(TITLES)} 项固定检查", "页眉、必备部分", ""))
    return (f"{start}：引用与参考文献、图表公式编号、标题与目录、残留文字、关键词、{parts}，页面、页眉页码和各部分的顺序，以及封面、摘要、目录、正文、标题、题注、表内文字、公式、文献表、引用标注和脚注的排版，关键词的写法，摘要里的图和表，致谢的字数，文献类型标志。"
            f"{rest}英文封面的排版，题目、姓名和专业等填得对不对，以及类型标志以外的文献著录细节不在内。")


# Counting

def summarize(items: list[dict], mode: Mode) -> dict:
    """The only place where problems and accuracy are counted, so every page and file shows the same numbers."""
    # The names of today, also for older results.
    shown = [item | {"title": TITLES.get(item["check"], item["title"]), "issues": [_with_spots(issue) for issue in item["issues"]]}
             for item in items if mode == "final" or item["check"] != FINAL_ONLY]
    checked = [item for item in shown if item["status"] in {"passed", "issues"}]
    return {
        "remaining": sum(len(item["issues"]) for item in shown),
        "spots": sum(len(issue["spots"]) for item in shown for issue in item["issues"]),
        "passed": sum(item["status"] == "passed" for item in checked),
        "checked": len(checked),
        "items": shown,
        # A check can find problems and still have parts it could not read.
        "not_checked": [{key: item[key] for key in ("check", "title", "reason")} for item in shown if item["reason"]],
    }


def _with_spots(issue: dict) -> dict:
    """Checkers up to 2026-12-29.1 saved one problem for each place. Their results stay as they were counted then."""
    return issue if "spots" in issue else {"kind": issue["message"], "spots": [issue]}


def count_note(summary: dict) -> str:
    """Problems and places are always written together."""
    return f"{summary['remaining']} 条，共 {summary['spots']} 处" if summary["remaining"] else "0 条"


def percent(passed: int, checked: int) -> int | None:
    """Rounded down, so that 26/29 does not read 90% (D-207)."""
    return 100 * passed // checked if checked else None


def mode_of(db, version_id: UUID) -> Mode:
    """Only a version that was formally submitted is read as final. Nobody can ask for the other view (D-311)."""
    submitted = db.scalar(select(FormalSubmission.id).where(FormalSubmission.version_id == version_id).limit(1))
    return "final" if submitted else "draft"


# Checking one version

_local_locks: dict[str, Lock] = {}


@contextmanager
def _exclusive(sessions, name: str, *, wait=True):
    """Hold a lock shared by all server processes. It disappears with the process, so nothing stays locked."""
    engine = sessions.kw["bind"]
    if engine.dialect.name != "postgresql":
        lock = _local_locks.setdefault(name, Lock())
        owned = lock.acquire(blocking=wait)
        try:
            yield owned
        finally:
            if owned:
                lock.release()
        return
    key = int.from_bytes(sha256(f"format-check:{name}".encode()).digest()[:8], "big", signed=True)
    with engine.connect() as connection:
        if wait:
            connection.execute(select(func.pg_advisory_lock(key)))
            owned = True
        else:
            owned = connection.scalar(select(func.pg_try_advisory_lock(key)))
        connection.commit()
        try:
            yield owned
        finally:
            if owned:
                connection.execute(select(func.pg_advisory_unlock(key)))
                connection.commit()


def find_result(db, version_id: UUID, checker_version=CHECKER_VERSION) -> FormatCheckResult | None:
    return db.scalar(select(FormatCheckResult).where(
        FormatCheckResult.version_id == version_id, FormatCheckResult.checker_version == checker_version))


def begin(db, version: PaperVersion, paper: Paper) -> FormatCheckResult:
    """The result of this version, ready to be worked on unless it is already completed."""
    row = find_result(db, version.id)
    if row is None:
        try:
            with db.begin_nested():
                row = FormatCheckResult(id=uuid4(), version_id=version.id, file_sha256=paper.sha256,
                                        checker_version=CHECKER_VERSION, status="running")
                db.add(row)
        except IntegrityError:  # Someone else started the same version at this moment.
            row = find_result(db, version.id)
    elif row.status == "failed":
        row.status, row.error, row.finished_at, row.started_at = "running", None, None, datetime.now(UTC)
    return row


def _examine(path: Path, digest: str) -> dict:
    """Check the original in a process of its own, which can be stopped when a file takes too long."""
    try:
        data = path.read_bytes()
    except OSError:
        return {"error": "论文原件暂时读不到"}
    if sha256(data).hexdigest() != digest:
        return {"error": "论文原件校验失败"}
    try:
        done = subprocess.run([sys.executable, "-m", "app.format_check"], input=data, cwd=BACKEND,
                              timeout=CHECK_TIMEOUT, capture_output=True)
    except subprocess.TimeoutExpired:
        return {"error": "检查超时，没有做完"}
    if done.returncode:
        logger.error("Format check stopped: %s", done.stderr.decode(errors="replace")[-2000:])
        return {"error": "检查出错，没有做完"}
    return json.loads(done.stdout)


def check_version(sessions, version_id: UUID) -> tuple[UUID, str | None]:
    """Check one version unless that is done already. Returns the result and, if it failed, why."""
    with _exclusive(sessions, f"version:{version_id}"):
        with sessions.begin() as db:
            version = db.get(PaperVersion, version_id)
            paper = db.get(Paper, version.paper_id)
            row = begin(db, version, paper)
            if row.status == "completed":
                return row.id, None
            result_id, path, digest = row.id, Path(paper.storage_path), paper.sha256
        try:
            answer = _examine(path, digest)
        except Exception:
            logger.exception("Format check failed for version %s", version_id)
            answer = {"error": "检查出错，没有做完"}
        with sessions.begin() as db:
            row = db.get(FormatCheckResult, result_id)
            row.items, row.error = answer.get("items"), answer.get("error")
            row.status = "failed" if row.error else "completed"
            row.finished_at = datetime.now(UTC)
            return row.id, row.error


# All students of a mentor

class Target(NamedTuple):
    """The version that should be checked for a student right now."""
    student: User
    class_name: str
    workspace: PaperWorkspace | None = None
    version: PaperVersion | None = None
    paper: Paper | None = None
    submission: FormalSubmission | None = None
    reason: str | None = None  # Why there is nothing to check.

    @property
    def mode(self) -> Mode | None:
        return None if self.version is None else "final" if self.submission else "draft"

    @property
    def key(self):
        return (self.version.id if self.version else None, self.submission.id if self.submission else None)


def find_targets(db, mentor_id: UUID, task: PaperTask) -> dict[UUID, Target]:
    """Students in the mentor's classes who are in this task's range, in the order of the class lists."""
    groups = applicable(db.scalars(select(ClassGroup).where(
        ClassGroup.mentor_id == mentor_id, ClassGroup.status == "active").order_by(ClassGroup.name, ClassGroup.id)).all(), task)
    names = {group.id: group.name for group in groups}
    students = {}
    for user, class_id in db.execute(
        select(User, ClassMembership.class_id).join(ClassMembership, ClassMembership.student_id == User.id)
        .where(ClassMembership.class_id.in_(names), ClassMembership.status == "active")
        .order_by(User.student_no, User.display_name, User.id)
    ):
        students.setdefault(user.id, (user, []))[1].append(class_id)
    spaces = {space.student_id: space for space in db.scalars(select(PaperWorkspace).where(
        PaperWorkspace.task_id == task.id, PaperWorkspace.student_id.in_(students)))}
    space_ids = [space.id for space in spaces.values()]
    submissions = {row.workspace_id: row for row in db.scalars(select(FormalSubmission).where(
        FormalSubmission.workspace_id.in_(space_ids)).order_by(FormalSubmission.sequence))}
    versions, newest = {}, {}
    for version, paper in db.execute(select(PaperVersion, Paper).join(Paper, Paper.id == PaperVersion.paper_id)
                                     .where(PaperVersion.workspace_id.in_(space_ids)).order_by(PaperVersion.version_no)):
        versions[version.id] = version, paper
        if not version.is_void:
            newest[version.workspace_id] = version, paper

    targets = {}
    for student_id, (user, class_ids) in students.items():
        space = spaces.get(student_id)
        class_name = names[space.class_id if space and space.class_id in class_ids else class_ids[0]]
        if space is None:
            targets[student_id] = Target(user, class_name, reason="还没有认领任务")
        elif space.mentor_id is None:
            targets[student_id] = Target(user, class_name, reason="还没有确定指导班级，需要教秘分配")
        elif space.mentor_id != mentor_id:
            continue  # Guided by the mentor of another class in this task.
        elif submission := submissions.get(space.id):
            targets[student_id] = Target(user, class_name, space, *versions[submission.version_id], submission)
        elif space.id in newest:
            targets[student_id] = Target(user, class_name, space, *newest[space.id])
        else:
            targets[student_id] = Target(user, class_name, space, reason="还没有上传论文")
    return targets


def create_batch(db, mentor_id: UUID, task: PaperTask) -> FormatCheckBatch:
    """Write down what is to be checked for each student. Versions with a result are finished at once."""
    batch = FormatCheckBatch(id=uuid4(), task_id=task.id, mentor_id=mentor_id, checker_version=CHECKER_VERSION,
                             created_at=datetime.now(UTC))
    db.add(batch)
    db.flush()
    targets = find_targets(db, mentor_id, task)
    done = dict(db.execute(select(FormatCheckResult.version_id, FormatCheckResult.id).where(
        FormatCheckResult.version_id.in_([target.version.id for target in targets.values() if target.version]),
        FormatCheckResult.checker_version == CHECKER_VERSION, FormatCheckResult.status == "completed")).all())
    for student_id, target in targets.items():
        item = FormatCheckBatchItem(batch_id=batch.id, student_id=student_id, mode=target.mode, outcome="pending",
                                    workspace_id=target.workspace.id if target.workspace else None,
                                    version_id=target.key[0], submission_id=target.key[1])
        if target.version is None:
            item.outcome, item.reason = "no_paper", target.reason
        elif target.paper.file_ext != "docx":
            item.outcome, item.reason = "uncheckable", PDF_ONLY
        elif target.version.id in done:
            item.outcome, item.result_id = "checked", done[target.version.id]
        db.add(item)
    db.flush()
    return batch


def latest_batch(db, mentor_id: UUID, task_id: UUID) -> FormatCheckBatch | None:
    return db.scalar(select(FormatCheckBatch).where(
        FormatCheckBatch.task_id == task_id, FormatCheckBatch.mentor_id == mentor_id)
        .order_by(FormatCheckBatch.created_at.desc(), FormatCheckBatch.id).limit(1))


def is_running(db, batch_id: UUID) -> bool:
    return db.scalar(select(FormatCheckBatchItem.id).where(
        FormatCheckBatchItem.batch_id == batch_id, FormatCheckBatchItem.outcome == "pending").limit(1)) is not None


def _unfinished(batch_id):
    # Another server process that restarted meanwhile may have marked a waiting batch as interrupted.
    return select(FormatCheckBatchItem).where(
        FormatCheckBatchItem.batch_id == batch_id,
        (FormatCheckBatchItem.outcome == "pending") | (FormatCheckBatchItem.reason == INTERRUPTED))


def run_batch(sessions, batch_id: UUID):
    with _exclusive(sessions, f"batch:{batch_id}"):
        with sessions() as db:
            waiting = [(item.id, item.version_id) for item in db.scalars(_unfinished(batch_id))]
        for item_id, version_id in waiting:
            try:
                result_id, error = check_version(sessions, version_id)
            except Exception:
                logger.exception("Format check failed for version %s", version_id)
                result_id, error = None, "检查出错，没有做完"
            with sessions.begin() as db:
                item = db.get(FormatCheckBatchItem, item_id)
                item.outcome = "uncheckable" if error else "checked"
                item.reason, item.result_id = error, None if error else result_id


def recover(sessions):
    """Mark what a stopped server left behind. Work that another server process holds is left alone."""
    with sessions() as db:
        if not inspect(db.connection()).has_table(FormatCheckResult.__tablename__):
            return
        batches = db.scalars(select(FormatCheckBatchItem.batch_id).where(
            FormatCheckBatchItem.outcome == "pending").distinct()).all()
        versions = db.scalars(select(FormatCheckResult.version_id).where(FormatCheckResult.status == "running")).all()
    for batch_id in batches:
        with _exclusive(sessions, f"batch:{batch_id}", wait=False) as owned:
            if owned:
                with sessions.begin() as db:
                    for item in db.scalars(select(FormatCheckBatchItem).where(
                            FormatCheckBatchItem.batch_id == batch_id, FormatCheckBatchItem.outcome == "pending")):
                        item.outcome, item.reason = "uncheckable", INTERRUPTED
    for version_id in versions:
        with _exclusive(sessions, f"version:{version_id}", wait=False) as owned:
            if owned:
                with sessions.begin() as db:
                    for row in db.scalars(select(FormatCheckResult).where(
                            FormatCheckResult.version_id == version_id, FormatCheckResult.status == "running")):
                        row.status, row.error, row.finished_at = "failed", INTERRUPTED, datetime.now(UTC)
