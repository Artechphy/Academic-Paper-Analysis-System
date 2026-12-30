"""Files that take a while to make: one annotated PDF, or the package for the secretary.

State and output are files, so any server process can answer for a job. The process doing the work holds a lock on
the job, which is how a job left behind by a stopped server is told from one that is still running.
"""
from concurrent.futures import ThreadPoolExecutor
import fcntl
import json
import logging
from pathlib import Path
import time
from uuid import uuid4

from app.config import settings
from app.parsers.latex_annotator import ExportBusyError, ExportError

logger = logging.getLogger(__name__)
TTL_SECONDS = 3600
UNFINISHED = {"queued", "running"}
# One thread for packages and one for single papers, so that a package does not hold up a student.
_packages = ThreadPoolExecutor(max_workers=1, thread_name_prefix="format-package")
_papers = ThreadPoolExecutor(max_workers=1, thread_name_prefix="format-pdf")


class JobFailed(RuntimeError):
    """The message is shown to the person who asked for the file."""


def _folder() -> Path:
    return settings.revisions_dir.resolve() / "format-check-jobs"


def _write(state: dict):
    target = _folder() / f"{state['job_id']}.json"
    temporary = target.with_suffix(f".{uuid4().hex}.tmp")
    temporary.write_text(json.dumps(state | {"updated_at": time.time()}, ensure_ascii=False), encoding="utf-8")
    temporary.replace(target)


def _abandoned(job_id: str) -> bool:
    try:
        with (_folder() / f"{job_id}.lock").open("rb") as handle:
            fcntl.flock(handle.fileno(), fcntl.LOCK_SH | fcntl.LOCK_NB)
            return True
    except BlockingIOError:
        return False
    except OSError:
        return True


def _read(path: Path) -> dict | None:
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
        if state["status"] in UNFINISHED and _abandoned(state["job_id"]):
            state = json.loads(path.read_text(encoding="utf-8"))  # It may have finished in between.
            if state["status"] in UNFINISHED:
                state |= {"status": "failed", "error": "生成中断，请重新生成"}
        return state
    except (OSError, ValueError, KeyError):
        return None


def prune():
    """Files hold papers and results, so they are not kept longer than it takes to download them."""
    cutoff = time.time() - TTL_SECONDS
    for path in _folder().glob("*"):
        try:
            if path.stat().st_mtime < cutoff and not (path.suffix == ".lock" and not _abandoned(path.stem)):
                path.unlink(missing_ok=True)
        except OSError:
            continue


def find(owner: str, job_id: str) -> dict | None:
    if not job_id.isalnum():
        return None
    state = _read(_folder() / f"{job_id}.json")
    return state if state and state["owner"] == owner else None


def running(owner: str) -> dict | None:
    for path in _folder().glob("*.json"):
        state = _read(path)
        if state and state["owner"] == owner and state["status"] in UNFINISHED:
            return state
    return None


def output(state: dict) -> Path:
    return _folder() / f"{state['job_id']}.out"


def start(owner: str, *, export_name: str, media_type: str, total: int, work, package=False, workspace_ids=()) -> dict:
    """Run `work(target, progress)` in the background. It writes the file to `target`.

    `workspace_ids` records whose papers a package holds, so that access can be checked again on download.
    """
    _folder().mkdir(parents=True, exist_ok=True)
    prune()
    state = {"job_id": uuid4().hex, "owner": owner, "export_name": export_name, "media_type": media_type,
             "status": "queued", "error": None, "done": 0, "total": total,
             "workspace_ids": [str(key) for key in workspace_ids]}
    lock = (_folder() / f"{state['job_id']}.lock").open("wb")
    fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
    _write(state)

    def progress(done):
        _write(state | {"status": "running", "done": done})

    def run():
        target, partial = output(state), output(state).with_suffix(".partial")
        with lock:
            try:
                progress(0)
                work(partial, progress)
                partial.replace(target)
                _write(state | {"status": "completed", "done": total})
            except (JobFailed, ExportError, ExportBusyError) as exc:
                _write(state | {"status": "failed", "error": str(exc)})
            except Exception:
                logger.exception("Could not make %s for %s", export_name, owner)
                _write(state | {"status": "failed", "error": "生成失败，请稍后重试"})
            finally:
                partial.unlink(missing_ok=True)

    (_packages if package else _papers).submit(run)
    return state
