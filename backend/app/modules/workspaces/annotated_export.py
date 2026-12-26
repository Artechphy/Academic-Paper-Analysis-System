"""Annotated PDF export of one version: mentor opinions, student questions and their latest replies."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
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
from app.modules.issues.locate import Paragraphs, locate
from app.parsers.docx_parser import parse_docx
from app.parsers.latex_annotator import acquire_compile_lock, compile_annotated_pdf, convert_docx_to_pdf
from app.schemas.annotations import AnchorLocation, MarginNote, PageMode
from app.schemas.ir import DocumentIR, ParagraphIR

_CACHE_SCHEMA_VERSION = "v5_spans"
CACHE_MAX_BYTES = 512 * 1024 * 1024  # 512 MiB combined LRU cap
_JOB_TTL_SECONDS = 3600.0
_EXPORT_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="annotated-export")


def _annotated_cache_dir() -> Path:
    return settings.revisions_dir.resolve() / "version-annotated-cache"


def _pdf_cache_dir() -> Path:
    return settings.revisions_dir.resolve() / "pdf-cache"


def _jobs_dir() -> Path:
    return _annotated_cache_dir() / "jobs"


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
    box = anchor.get("bbox")
    if page_no in page_rects and isinstance(box, dict):
        width, height = page_rects[page_no]
        try:
            x0, y0 = float(box["x0"]) * width, float(box["y0"]) * height
            x1, y1 = float(box["x1"]) * width, float(box["y1"]) * height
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


def _margin_notes(
    workspace_issues: list[dict[str, Any]],
    version_id: UUID,
    page_rects: dict[int, tuple[float, float]],
    paragraphs: list[ParagraphIR],
) -> list[MarginNote]:
    """Opinions anchored to this version or discussed on it, each with its latest reply."""
    notes: list[MarginNote] = []
    version_str = str(version_id)
    texts = Paragraphs((p.index, {"text": p.text, "page": p.page_no}) for p in paragraphs)
    for item in workspace_issues:
        anchor = item.get("anchor") or {}
        events = item.get("events") or []
        if anchor.get("version_id") != version_str and not any(e.get("version_id") == version_str for e in events):
            continue
        if anchor.get("version_id") != version_str:
            # Its paragraph and page belong to an older version, so find the quoted text in this one.
            index = locate(texts, anchor, same_version=False).paragraph_index
            anchor = {"authored_by_role": anchor.get("authored_by_role"), "paragraph_index": index,
                      "page": None if index is None else texts[index]["page"],
                      "excerpt": None if index is None else anchor.get("excerpt")}
        author = "student" if "student" in (events[0].get("role") if events else None, anchor.get("authored_by_role")) else "mentor"
        title = str(item.get("title") or "").strip()
        body = str(item.get("body") or "").strip()
        text = body or title
        replies = [e for e in events if e.get("action") != "create" and str(e.get("message") or "").strip()]
        if replies:
            last = replies[-1]
            name = {"student": "学生", "mentor": "导师"}.get(last.get("role"), str(last.get("author") or ""))
            text = f"{body[:24]} | {name}:{str(last['message']).strip()}" if body else f"{name}:{str(last['message']).strip()}"
        status = item.get("status")
        notes.append(MarginNote(
            author=author,
            status=status if status in {"closed", "awaiting_review"} else "open",
            title=f"{item.get('category') or '其他'}·{title}"[:60],
            text=text[:60],
            anchor=_resolve_anchor_location(anchor, page_rects),
        ))
    return notes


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
    paper_sha256: str,
    page_mode: PageMode,
    workspace_issues: list[dict[str, Any]],
) -> str:
    payload = {
        "schema": _CACHE_SCHEMA_VERSION,
        "version_id": str(version_id),
        "paper_sha256": paper_sha256,
        "page_mode": page_mode,
        "workspace_issues": workspace_issues,
    }
    return sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def prepare_annotated_export(
    *,
    version_id: UUID,
    version_no: int,
    file_name: str,
    file_ext: str,
    paper_sha256: str,
    storage_path: Path,
    workspace_issues: list[dict[str, Any]],
    page_mode: PageMode = "issues_only",
) -> tuple[str, Path, str, bytes | None]:
    """Validate inputs, compute cache digest/path, and return cached bytes if present."""
    if page_mode not in {"issues_only", "full"}:
        raise ValueError("不支持的批注版导出模式")
    if file_ext not in {"docx", "pdf"}:
        raise ValueError("当前文件格式不支持导出批注版 PDF")

    _verify_source_file(storage_path, paper_sha256)
    export_name = f"{Path(file_name).stem}_v{version_no}_批注版.pdf"

    cache_dir = _annotated_cache_dir()
    digest = _cache_digest(
        version_id=version_id,
        paper_sha256=paper_sha256,
        page_mode=page_mode,
        workspace_issues=workspace_issues,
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
    file_name: str,
    file_ext: str,
    paper_sha256: str,
    storage_path: Path,
    ir_doc_id: str | None,
    parsed_ir: dict[str, Any] | None,
    workspace_issues: list[dict[str, Any]],
    page_mode: PageMode = "issues_only",
    store: Any = None,
    lock_timeout_seconds: float = 5.0,
) -> tuple[bytes, str]:
    """Generate (or return cached) annotated PDF bytes and download filename for a paper version."""
    digest, cached_path, export_name, cached_bytes = prepare_annotated_export(
        version_id=version_id,
        version_no=version_no,
        file_name=file_name,
        file_ext=file_ext,
        paper_sha256=paper_sha256,
        storage_path=storage_path,
        workspace_issues=workspace_issues,
        page_mode=page_mode,
    )
    if cached_bytes is not None:
        return cached_bytes, export_name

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

        needs_paragraphs = any(
            (item.get("anchor") or {}).get("version_id") != str(version_id)
            or (not item["anchor"].get("bbox") and item["anchor"].get("paragraph_index") is not None)
            for item in workspace_issues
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
        notes = (_margin_notes(workspace_issues, version_id, _page_rects(source_pdf), paragraphs)
                 if workspace_issues else [])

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
                notes,
                file_name=f"{file_name}（v{version_no}）",
                page_mode=page_mode,
                paragraphs=paragraphs,
            )
            tmp_target.replace(cached_path)
            enforce_cache_lru(
                (cache_dir, pdf_cache),
                max_bytes=CACHE_MAX_BYTES,
                keep_paths={cached_path},
            )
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
