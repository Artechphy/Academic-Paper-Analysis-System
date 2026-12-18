"""Version-level dense annotated PDF export (auto violations + mentor notes + student questions/discussions)."""
from __future__ import annotations

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import time
from typing import Any
from uuid import UUID, uuid4

import pymupdf

from app.config import settings
from app.db.mongo_store import DocumentStoreError
from app.parsers.docx_parser import parse_docx
from app.revisions.latex_annotator import ExportError, compile_annotated_pdf, convert_docx_to_pdf
from app.schemas.ir import DocumentIR, ParagraphIR
from app.schemas.revisions import AnchorLocation, PageMode, RulebookEntry

_CACHE_SCHEMA_VERSION = "v2_dense"
CACHE_MAX_BYTES = 512 * 1024 * 1024  # 512 MiB combined LRU cap
_COMPILE_LOCK_FILENAME = "compile.lock"
_JOB_TTL_SECONDS = 3600.0
_EXPORT_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="annotated-export")


class ExportBusyError(RuntimeError):
    """Raised when the cross-worker compile lock cannot be acquired within timeout."""


def _annotated_cache_dir() -> Path:
    return settings.revisions_dir.resolve() / "version-annotated-cache"


def _pdf_cache_dir() -> Path:
    return settings.revisions_dir.resolve() / "pdf-cache"


def _jobs_dir() -> Path:
    return _annotated_cache_dir() / "jobs"


@contextmanager
def acquire_compile_lock(timeout_seconds: float = 5.0):
    """Cross-worker exclusive file lock ensuring at most 1 LibreOffice/XeLaTeX process at a time."""
    lock_path = settings.revisions_dir.resolve() / _COMPILE_LOCK_FILENAME
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+b") as lock_file:
        deadline = time.monotonic() + max(0.0, timeout_seconds)
        while True:
            try:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise ExportBusyError("当前正在生成其他批注文档，请稍后重试")
                time.sleep(0.1)
        try:
            yield
        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


def enforce_cache_lru(
    cache_dirs: tuple[Path, ...] | list[Path],
    max_bytes: int = CACHE_MAX_BYTES,
    keep_paths: set[Path] | None = None,
) -> int:
    """Evict oldest cached PDFs by mtime across cache_dirs until total <= max_bytes."""
    protected: set[Path] = set()
    for p in keep_paths or set():
        try:
            protected.add(p.resolve())
        except OSError:
            protected.add(p)

    entries: list[tuple[int, int, Path]] = []
    total = 0
    for directory in cache_dirs:
        if not directory.is_dir():
            continue
        for path in directory.glob("*.pdf"):
            if path.name.endswith(".tmp.pdf"):
                continue
            try:
                st = path.stat()
            except OSError:
                continue
            if not path.is_file():
                continue
            total += st.st_size
            entries.append((st.st_mtime_ns, st.st_size, path))

    if total <= max_bytes:
        return 0

    entries.sort(key=lambda item: item[0])
    evicted = 0
    for _mtime_ns, size, path in entries:
        if total <= max_bytes:
            break
        try:
            resolved = path.resolve()
        except OSError:
            resolved = path
        if resolved in protected:
            continue
        try:
            path.unlink(missing_ok=True)
            total -= size
            evicted += 1
        except OSError:
            continue
    return evicted


def _prune_old_jobs(jobs_dir: Path) -> None:
    if not jobs_dir.is_dir():
        return
    cutoff = time.time() - _JOB_TTL_SECONDS
    for path in jobs_dir.glob("*.json"):
        try:
            if path.stat().st_mtime < cutoff:
                path.unlink(missing_ok=True)
        except OSError:
            continue


def _write_job_state(job_id: str, data: dict[str, Any]) -> None:
    jobs_dir = _jobs_dir()
    jobs_dir.mkdir(parents=True, exist_ok=True)
    target = jobs_dir / f"{job_id}.json"
    tmp = jobs_dir / f"{job_id}-{uuid4().hex}.tmp.json"
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        tmp.replace(target)
    finally:
        tmp.unlink(missing_ok=True)


def get_annotated_export_job(
    job_id: str,
    workspace_id: UUID,
    version_id: UUID,
) -> dict[str, Any] | None:
    if not job_id or "/" in job_id or "\\" in job_id or ".." in job_id:
        return None
    path = _jobs_dir() / f"{job_id}.json"
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if data.get("workspace_id") != str(workspace_id) or data.get("version_id") != str(version_id):
        return None
    return data


def read_annotated_export_job_pdf(job: dict[str, Any]) -> bytes | None:
    digest = job.get("digest")
    if not isinstance(digest, str) or not digest:
        return None
    cached_path = _annotated_cache_dir() / f"{digest}.pdf"
    if not cached_path.is_file():
        return None
    try:
        if cached_path.stat().st_size <= 0:
            return None
        os.utime(cached_path, None)
        return cached_path.read_bytes()
    except OSError:
        return None


def _load_paragraphs(
    *,
    store: Any,
    ir_doc_id: str | None,
    parsed_ir: dict[str, Any] | None,
    storage_path: Path,
    file_name: str,
    file_ext: str,
) -> list[ParagraphIR]:
    if ir_doc_id and store is not None:
        try:
            ir = store.load_ir(ir_doc_id)
            if ir is not None:
                return DocumentIR.model_validate(ir).paragraphs
        except (DocumentStoreError, ValueError):
            pass
    if parsed_ir is not None:
        try:
            return DocumentIR.model_validate(parsed_ir).paragraphs
        except ValueError:
            pass
    if file_ext == "docx":
        try:
            return parse_docx(storage_path.read_bytes(), file_name).paragraphs
        except (OSError, ValueError):
            pass
    return []


def _page_rects(source_pdf: Path) -> dict[int, tuple[float, float]]:
    rects: dict[int, tuple[float, float]] = {}
    try:
        with pymupdf.open(source_pdf, filetype="pdf") as pdf:
            for idx, page in enumerate(pdf, start=1):
                rects[idx] = (float(page.rect.width), float(page.rect.height))
    except (RuntimeError, ValueError, OSError):
        return {}
    return rects


def _resolve_anchor_location(
    anchor: dict[str, Any],
    page_rects: dict[int, tuple[float, float]],
) -> AnchorLocation:
    page = anchor.get("page")
    page_no = int(page) if isinstance(page, int) and page >= 1 else None
    paragraph_index = anchor.get("paragraph_index")
    para_idx = int(paragraph_index) if isinstance(paragraph_index, int) and paragraph_index >= 0 else None
    excerpt = anchor.get("excerpt")
    excerpt_text = str(excerpt).strip() if excerpt else None

    bbox_pt: list[float] | None = None
    raw_bbox = anchor.get("bbox")
    raw_norm = anchor.get("normalized_bbox")
    if (
        isinstance(raw_bbox, list)
        and len(raw_bbox) == 4
        and all(isinstance(v, (int, float)) for v in raw_bbox)
    ):
        bbox_pt = [float(v) for v in raw_bbox]
    elif (
        page_no is not None
        and page_no in page_rects
        and isinstance(raw_bbox if isinstance(raw_bbox, dict) else raw_norm, dict)
    ):
        box_dict = raw_bbox if isinstance(raw_bbox, dict) else raw_norm
        width, height = page_rects[page_no]
        try:
            x0 = float(box_dict["x0"]) * width
            y0 = float(box_dict["y0"]) * height
            x1 = float(box_dict["x1"]) * width
            y1 = float(box_dict["y1"]) * height
            if 0.0 <= x0 < x1 <= width + 1.0 and 0.0 <= y0 < y1 <= height + 1.0:
                bbox_pt = [x0, y0, x1, y1]
        except (KeyError, TypeError, ValueError):
            bbox_pt = None

    return AnchorLocation(
        page=page_no,
        paragraph_index=para_idx,
        bbox=bbox_pt,
        excerpt=excerpt_text,
    )


def _human_issue_entries(
    workspace_issues: list[dict[str, Any]],
    version_id: UUID,
    page_rects: dict[int, tuple[float, float]],
) -> list[RulebookEntry]:
    """Convert mentor annotations, student questions, and discussion comments on this version into margin cards."""
    entries: list[RulebookEntry] = []
    version_str = str(version_id)

    for item in workspace_issues:
        source = item.get("source")
        anchor = item.get("anchor") or {}
        events = item.get("events") or []
        anchored_here = anchor.get("version_id") == version_str
        events_here = [e for e in events if e.get("version_id") == version_str]

        if source == "manual":
            if not anchored_here and not events_here:
                continue
            loc = _resolve_anchor_location(anchor, page_rects)
            first_role = (events[0].get("role") if events else None) or anchor.get("authored_by_role")
            is_student_question = first_role == "student" or anchor.get("authored_by_role") == "student"
            status = "fixed" if item.get("status") == "closed" else "open"
            severity = "warning" if item.get("status") == "awaiting_review" else "error"
            category_name = str(item.get("category") or "其他")
            title = str(item.get("title") or ("学生提问" if is_student_question else "导师批注")).strip()
            body = str(item.get("body") or "").strip()

            replies = [
                e for e in events
                if e.get("action") in {"comment", "request_review", "close", "reopen"}
                and str(e.get("message") or "").strip()
            ]
            if replies:
                last_reply = replies[-1]
                reply_role = "学生" if last_reply.get("role") == "student" else (
                    "导师" if last_reply.get("role") == "mentor" else str(last_reply.get("author") or "")
                )
                reply_msg = str(last_reply.get("message") or "").strip()
                bubble = f"{body[:24]} | {reply_role}:{reply_msg}" if body else f"{reply_role}:{reply_msg}"
            else:
                bubble = body or title

            entries.append(
                RulebookEntry(
                    rule_code=f"{'STUDENT_Q' if is_student_question else 'MANUAL_ISSUE'}_{str(item.get('id', ''))[:8]}",
                    rule_name=f"{category_name}·{title}"[:60],
                    category="student_question" if is_student_question else "manual_issue",
                    severity=severity,
                    scope="point",
                    status=status,
                    total_count=0 if status == "fixed" else 1,
                    original_count=1,
                    expected=category_name,
                    actual_summary=title[:1200],
                    guidance=(body or title)[:1200],
                    bubble_note=bubble[:60],
                    can_auto_fix=False,
                    affected_paragraphs=[loc.paragraph_index] if loc.paragraph_index is not None else [],
                    affected_pages=[loc.page] if loc.page is not None else [],
                    representative_anchors=[loc],
                )
            )
            continue

        human_comments = [
            e for e in events
            if e.get("action") in {"comment", "request_review"}
            and str(e.get("message") or "").strip()
            and (anchored_here or e.get("version_id") == version_str)
        ]
        if not human_comments:
            continue

        loc = _resolve_anchor_location(anchor, page_rects)
        issue_title = str(item.get("title") or item.get("rule_code") or "格式问题").strip()
        for idx, comment in enumerate(human_comments[-3:]):
            c_role = comment.get("role")
            is_student = c_role == "student"
            author_label = "学生" if is_student else ("导师" if c_role == "mentor" else str(comment.get("author") or "成员"))
            msg = str(comment.get("message") or "").strip()
            entries.append(
                RulebookEntry(
                    rule_code=f"AUTO_DISC_{str(item.get('id', ''))[:8]}_{idx}",
                    rule_name=f"{author_label}·{issue_title}"[:60],
                    category="student_question" if is_student else "discussion_comment",
                    severity="warning",
                    scope="point",
                    status="open",
                    total_count=1,
                    original_count=1,
                    expected=issue_title[:200],
                    actual_summary=msg[:1200],
                    guidance=msg[:1200],
                    bubble_note=f"{author_label}：{msg}"[:60],
                    can_auto_fix=False,
                    affected_paragraphs=[loc.paragraph_index] if loc.paragraph_index is not None else [],
                    affected_pages=[loc.page] if loc.page is not None else [],
                    representative_anchors=[loc],
                )
            )

    return entries


def _enrich_dense_auto_entries(
    raw_rulebook: list[dict[str, Any]],
    violations: list[dict[str, Any]],
) -> list[RulebookEntry]:
    """Expand auto rulebook anchors from per-violation locations so every affected page gets rich annotations."""
    auto_entries = [RulebookEntry.model_validate(entry) for entry in raw_rulebook]
    if not violations:
        return auto_entries

    by_rule: dict[str, list[AnchorLocation]] = defaultdict(list)
    seen_per_rule_page: dict[tuple[str, int | None], int] = defaultdict(int)
    seen_para: set[tuple[str, int]] = set()

    for v in violations:
        code = str(v.get("rule_code") or "")
        loc = v.get("location") or {}
        if not code or not isinstance(loc, dict):
            continue
        page = loc.get("page")
        page_no = int(page) if isinstance(page, int) and page >= 1 else None
        p_idx = loc.get("paragraph_index")
        para_no = int(p_idx) if isinstance(p_idx, int) and p_idx >= 0 else None
        if page_no is None and para_no is None:
            continue
        if para_no is not None and (code, para_no) in seen_para:
            continue
        if seen_per_rule_page[(code, page_no)] >= 2:
            continue
        raw_bbox = loc.get("bbox")
        bbox = (
            [float(x) for x in raw_bbox]
            if isinstance(raw_bbox, list) and len(raw_bbox) == 4 and all(isinstance(x, (int, float)) for x in raw_bbox)
            else None
        )
        by_rule[code].append(
            AnchorLocation(
                page=page_no,
                paragraph_index=para_no,
                bbox=bbox,
                excerpt=str(loc.get("excerpt") or "").strip() or None,
            )
        )
        seen_per_rule_page[(code, page_no)] += 1
        if para_no is not None:
            seen_para.add((code, para_no))

    enriched: list[RulebookEntry] = []
    used_codes: set[str] = set()
    for entry in auto_entries:
        extra = by_rule.get(entry.rule_code)
        if extra and entry.rule_code not in used_codes:
            used_codes.add(entry.rule_code)
            existing_keys = {(a.page, a.paragraph_index) for a in entry.representative_anchors}
            merged = list(entry.representative_anchors)
            for cand in extra:
                key = (cand.page, cand.paragraph_index)
                if key not in existing_keys:
                    existing_keys.add(key)
                    merged.append(cand)
            enriched.append(entry.model_copy(update={"representative_anchors": merged[:40]}))
        else:
            enriched.append(entry)
    return enriched


def _verify_source_file(storage_path: Path, expected_sha256: str) -> None:
    hasher = sha256()
    try:
        with storage_path.open("rb") as handle:
            while chunk := handle.read(262144):
                hasher.update(chunk)
    except OSError as exc:
        raise FileNotFoundError("原始论文文件不可用，请重新上传") from exc
    if hasher.hexdigest() != expected_sha256:
        raise ValueError("原始论文文件完整性校验失败")


def _cache_digest(
    *,
    version_id: UUID,
    run_id: UUID,
    paper_sha256: str,
    page_mode: PageMode,
    raw_rulebook: list[dict[str, Any]],
    violations: list[dict[str, Any]],
    workspace_issues: list[dict[str, Any]],
) -> str:
    payload = {
        "schema": _CACHE_SCHEMA_VERSION,
        "version_id": str(version_id),
        "run_id": str(run_id),
        "paper_sha256": paper_sha256,
        "page_mode": page_mode,
        "rulebook": raw_rulebook,
        "violations_count": len(violations),
        "workspace_issues": workspace_issues,
    }
    return sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def prepare_annotated_export(
    *,
    version_id: UUID,
    version_no: int,
    run_id: UUID,
    file_name: str,
    file_ext: str,
    paper_sha256: str,
    storage_path: Path,
    raw_rulebook: list[dict[str, Any]],
    violations: list[dict[str, Any]] | None = None,
    workspace_issues: list[dict[str, Any]] | None = None,
    manual_issues: list[dict[str, Any]] | None = None,
    page_mode: PageMode = "issues_only",
) -> tuple[str, Path, str, bytes | None]:
    """Validate inputs, compute cache digest/path, and return cached bytes if present."""
    if page_mode not in {"issues_only", "full"}:
        raise ValueError("不支持的批注版导出模式")
    if file_ext not in {"docx", "pdf"}:
        raise ValueError("当前文件格式不支持导出批注版 PDF")

    _verify_source_file(storage_path, paper_sha256)
    export_name = f"{Path(file_name).stem}_v{version_no}_批注版.pdf"
    issue_rows = list(workspace_issues if workspace_issues is not None else (manual_issues or []))
    violation_rows = list(violations or [])

    cache_dir = _annotated_cache_dir()
    digest = _cache_digest(
        version_id=version_id,
        run_id=run_id,
        paper_sha256=paper_sha256,
        page_mode=page_mode,
        raw_rulebook=raw_rulebook,
        violations=violation_rows,
        workspace_issues=issue_rows,
    )
    cached_path = cache_dir / f"{digest}.pdf"
    if cached_path.is_file():
        try:
            if cached_path.stat().st_size > 0:
                os.utime(cached_path, None)
                return digest, cached_path, export_name, cached_path.read_bytes()
        except OSError:
            pass
    return digest, cached_path, export_name, None


def build_version_annotated_pdf(
    *,
    version_id: UUID,
    version_no: int,
    run_id: UUID,
    file_name: str,
    file_ext: str,
    paper_sha256: str,
    storage_path: Path,
    ir_doc_id: str | None,
    parsed_ir: dict[str, Any] | None,
    raw_rulebook: list[dict[str, Any]],
    violations: list[dict[str, Any]] | None = None,
    workspace_issues: list[dict[str, Any]] | None = None,
    manual_issues: list[dict[str, Any]] | None = None,
    page_mode: PageMode = "issues_only",
    store: Any = None,
    lock_timeout_seconds: float = 5.0,
) -> tuple[bytes, str]:
    """Generate (or return cached) dense annotated PDF bytes and download filename for a paper version."""
    digest, cached_path, export_name, cached_bytes = prepare_annotated_export(
        version_id=version_id,
        version_no=version_no,
        run_id=run_id,
        file_name=file_name,
        file_ext=file_ext,
        paper_sha256=paper_sha256,
        storage_path=storage_path,
        raw_rulebook=raw_rulebook,
        violations=violations,
        workspace_issues=workspace_issues,
        manual_issues=manual_issues,
        page_mode=page_mode,
    )
    if cached_bytes is not None:
        return cached_bytes, export_name

    issue_rows = list(workspace_issues if workspace_issues is not None else (manual_issues or []))
    violation_rows = list(violations or [])
    cache_dir = _annotated_cache_dir()
    pdf_cache = _pdf_cache_dir()

    with acquire_compile_lock(timeout_seconds=lock_timeout_seconds):
        # Re-check cache after acquiring lock in case another worker just built it
        if cached_path.is_file():
            try:
                if cached_path.stat().st_size > 0:
                    os.utime(cached_path, None)
                    return cached_path.read_bytes(), export_name
            except OSError:
                pass

        if file_ext == "docx":
            source_pdf = convert_docx_to_pdf(storage_path, pdf_cache)
        else:
            source_pdf = storage_path

        auto_entries = _enrich_dense_auto_entries(raw_rulebook, violation_rows)
        human_entries = (
            _human_issue_entries(issue_rows, version_id, _page_rects(source_pdf))
            if issue_rows
            else []
        )
        combined_rulebook = [*human_entries, *auto_entries]

        needs_paragraphs = any(
            anchor.bbox is None and anchor.paragraph_index is not None
            for entry in combined_rulebook
            for anchor in entry.representative_anchors
        )
        paragraphs = (
            _load_paragraphs(
                store=store,
                ir_doc_id=ir_doc_id,
                parsed_ir=parsed_ir,
                storage_path=storage_path,
                file_name=file_name,
                file_ext=file_ext,
            )
            if needs_paragraphs
            else []
        )

        cache_dir.mkdir(parents=True, exist_ok=True)
        enforce_cache_lru(
            (cache_dir, pdf_cache),
            max_bytes=CACHE_MAX_BYTES,
            keep_paths={source_pdf} if file_ext == "docx" else None,
        )

        tmp_target = cache_dir / f"{digest}-{uuid4().hex}.tmp.pdf"
        try:
            compile_annotated_pdf(
                source_pdf,
                tmp_target,
                combined_rulebook,
                file_name=f"{file_name}（v{version_no}）",
                page_mode=page_mode,
                paragraphs=paragraphs,
                dense=True,
            )
            tmp_target.replace(cached_path)
            enforce_cache_lru(
                (cache_dir, pdf_cache),
                max_bytes=CACHE_MAX_BYTES,
                keep_paths={cached_path},
            )
        except ExportError:
            tmp_target.unlink(missing_ok=True)
            raise
        except Exception:
            tmp_target.unlink(missing_ok=True)
            raise

    return cached_path.read_bytes(), export_name


def submit_annotated_export_job(
    *,
    workspace_id: UUID,
    export_args: dict[str, Any],
    digest: str,
    export_name: str,
) -> dict[str, Any]:
    """Queue a background single-concurrency annotated PDF export job and return initial job metadata."""
    _prune_old_jobs(_jobs_dir())
    job_id = uuid4().hex
    now = time.time()
    initial_state: dict[str, Any] = {
        "job_id": job_id,
        "workspace_id": str(workspace_id),
        "version_id": str(export_args["version_id"]),
        "digest": digest,
        "export_name": export_name,
        "status": "queued",
        "error": None,
        "created_at": now,
        "updated_at": now,
    }
    _write_job_state(job_id, initial_state)

    def _worker() -> None:
        state = dict(initial_state)
        state["status"] = "running"
        state["updated_at"] = time.time()
        _write_job_state(job_id, state)
        try:
            build_version_annotated_pdf(**export_args, lock_timeout_seconds=120.0)
            state["status"] = "completed"
            state["error"] = None
        except Exception as exc:
            state["status"] = "failed"
            state["error"] = str(exc) or "批注版 PDF 生成失败"
        state["updated_at"] = time.time()
        _write_job_state(job_id, state)

    _EXPORT_EXECUTOR.submit(_worker)
    return initial_state
