"""Content-addressed DOCX -> preview PDF conversion and paragraph bbox alignment."""
from __future__ import annotations

import logging
import os
from pathlib import Path
import shutil
from typing import Any
from uuid import uuid4

import pymupdf

from app.config import settings
from app.modules.workspaces.annotated_export import ExportBusyError, acquire_compile_lock
from app.revisions.latex_annotator import ExportError, _TextIndex, convert_docx_to_pdf
from app.schemas.ir import ParagraphIR

logger = logging.getLogger(__name__)


def preview_pdf_dir() -> Path:
    return settings.render_assets_dir.resolve() / "preview"


def preview_pdf_path(paper_sha256: str) -> Path:
    return preview_pdf_dir() / f"{paper_sha256}.pdf"


def has_preview_pdf(paper_sha256: str) -> bool:
    path = preview_pdf_path(paper_sha256)
    try:
        return path.is_file() and path.stat().st_size > 0
    except OSError:
        return False


def get_preview_pdf_page_count(paper_sha256: str) -> int | None:
    path = preview_pdf_path(paper_sha256)
    if not path.is_file():
        return None
    try:
        with pymupdf.open(path, filetype="pdf") as pdf:
            return int(pdf.page_count)
    except (RuntimeError, ValueError, OSError):
        return None


def align_paragraphs_to_preview_pdf(
    pdf_path: Path,
    paragraphs: list[ParagraphIR],
) -> tuple[int, dict[str, dict[str, Any]]]:
    """Map DOCX paragraphs to (page_no, normalized_bbox) on the rendered preview PDF using _TextIndex."""
    with pymupdf.open(pdf_path, filetype="pdf") as pdf:
        page_count = int(pdf.page_count)
        if page_count <= 0 or not paragraphs:
            return page_count, {}
        page_dims = {
            idx: (float(page.rect.width), float(page.rect.height))
            for idx, page in enumerate(pdf, start=1)
        }
        text_index = _TextIndex(pdf)

    mapped: dict[str, dict[str, Any]] = {}
    minimum_page = 1
    for para in paragraphs:
        text = (para.text or "").strip()
        if len(text) < 2:
            continue
        found = text_index.find(text, hinted_page=para.page_no, minimum_page=minimum_page)
        if not found:
            continue
        page_no, bbox_pt = found
        dims = page_dims.get(page_no)
        if not dims or dims[0] <= 0 or dims[1] <= 0:
            continue
        width, height = dims
        x0 = max(0.0, min(1.0, float(bbox_pt[0]) / width))
        y0 = max(0.0, min(1.0, float(bbox_pt[1]) / height))
        x1 = max(0.0, min(1.0, float(bbox_pt[2]) / width))
        y1 = max(0.0, min(1.0, float(bbox_pt[3]) / height))
        if x1 <= x0 or y1 <= y0:
            continue
        minimum_page = max(minimum_page, page_no)
        mapped[str(para.index)] = {
            "page_no": page_no,
            "normalized_bbox": {
                "x0": round(x0, 5),
                "y0": round(y0, 5),
                "x1": round(x1, 5),
                "y1": round(y1, 5),
            },
        }
    return page_count, mapped


def ensure_docx_preview_pdf(
    docx_path: Path,
    paper_sha256: str,
    paragraphs: list[ParagraphIR] | None = None,
    *,
    lock_timeout_seconds: float = 60.0,
) -> tuple[Path | None, int | None, dict[str, dict[str, Any]]]:
    """Idempotently generate render_assets/preview/{sha256}.pdf and paragraph bbox map.

    Never raises on missing/failed LibreOffice; returns (None, None, {}) for graceful degradation.
    """
    target = preview_pdf_path(paper_sha256)
    if not has_preview_pdf(paper_sha256):
        try:
            with acquire_compile_lock(timeout_seconds=lock_timeout_seconds):
                if not has_preview_pdf(paper_sha256):
                    pdf_cache = settings.revisions_dir.resolve() / "pdf-cache"
                    converted = convert_docx_to_pdf(docx_path, pdf_cache)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    tmp = target.parent / f".{paper_sha256}.{uuid4().hex}.tmp.pdf"
                    try:
                        shutil.copyfile(converted, tmp)
                        os.replace(tmp, target)
                    finally:
                        tmp.unlink(missing_ok=True)
        except (ExportError, ExportBusyError, FileNotFoundError, OSError, RuntimeError, ValueError) as exc:
            logger.warning("DOCX preview PDF unavailable for %s (graceful fallback): %s", paper_sha256[:12], exc)
            return None, None, {}

    try:
        page_count, boxes = align_paragraphs_to_preview_pdf(target, list(paragraphs or []))
        return target, page_count, boxes
    except (RuntimeError, ValueError, OSError) as exc:
        logger.warning("DOCX preview PDF alignment failed for %s: %s", paper_sha256[:12], exc)
        return target, get_preview_pdf_page_count(paper_sha256), {}
