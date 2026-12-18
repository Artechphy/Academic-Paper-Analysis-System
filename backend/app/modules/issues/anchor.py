"""Dual-mode issue anchor validation and PDF normalized bounding-box projection."""
from __future__ import annotations

import math
from typing import Any

MAX_EXCERPT_LEN = 120
MAX_QUADS = 64
PT_PER_MM = 72.0 / 25.4


class AnchorValidationError(ValueError):
    """Domain error mapped to HTTP 409/422 by the issue router."""

    def __init__(self, status_code: int, code: str, detail: str):
        self.status_code = status_code
        self.code = code
        self.detail = detail
        super().__init__(detail)


def _finite_float(value: Any, *, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise AnchorValidationError(422, "INVALID_BBOX_COORDS", f"{field_name} 必须为有限数值")
    number = float(value)
    if not math.isfinite(number):
        raise AnchorValidationError(422, "INVALID_BBOX_COORDS", f"{field_name} 必须为有限数值")
    return number


def _validate_box(x0: Any, y0: Any, x1: Any, y1: Any, *, field_name: str) -> tuple[float, float, float, float]:
    fx0 = _finite_float(x0, field_name=f"{field_name}.x0")
    fy0 = _finite_float(y0, field_name=f"{field_name}.y0")
    fx1 = _finite_float(x1, field_name=f"{field_name}.x1")
    fy1 = _finite_float(y1, field_name=f"{field_name}.y1")
    if not (0.0 <= fx0 < fx1 <= 1.0 and 0.0 <= fy0 < fy1 <= 1.0):
        raise AnchorValidationError(422, "INVALID_BBOX_COORDS", f"{field_name} 须满足 0 <= x0 < x1 <= 1 且 0 <= y0 < y1 <= 1")
    return round(fx0, 6), round(fy0, 6), round(fx1, 6), round(fy1, 6)


def normalize_pt_bbox(
    bbox_pt: Any,
    width_pt: float | None,
    height_pt: float | None,
) -> dict[str, float] | None:
    """Project a top-left rotated PDF point bbox [x0, y0, x1, y1] into [0, 1] space."""
    if not bbox_pt or len(bbox_pt) != 4 or not width_pt or not height_pt:
        return None
    if width_pt <= 0 or height_pt <= 0 or not (math.isfinite(width_pt) and math.isfinite(height_pt)):
        return None
    try:
        vals = [float(v) for v in bbox_pt]
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(v) for v in vals):
        return None
    raw_x0, raw_y0, raw_x1, raw_y1 = vals
    x0 = round(min(1.0, max(0.0, raw_x0 / width_pt)), 6)
    y0 = round(min(1.0, max(0.0, raw_y0 / height_pt)), 6)
    x1 = round(min(1.0, max(0.0, raw_x1 / width_pt)), 6)
    y1 = round(min(1.0, max(0.0, raw_y1 / height_pt)), 6)
    if not (0.0 <= x0 < x1 <= 1.0 and 0.0 <= y0 < y1 <= 1.0):
        return None
    return {"x0": x0, "y0": y0, "x1": x1, "y1": y1}


def page_dimensions_pt(page_setups: Any) -> dict[int, tuple[float, float]]:
    """Return {page_no: (width_pt, height_pt)} from DocumentIR.page_setups."""
    dims: dict[int, tuple[float, float]] = {}
    for setup in page_setups or ():
        page_no = setup.get("page_no") if isinstance(setup, dict) else getattr(setup, "page_no", None)
        width_mm = setup.get("width_mm") if isinstance(setup, dict) else getattr(setup, "width_mm", None)
        height_mm = setup.get("height_mm") if isinstance(setup, dict) else getattr(setup, "height_mm", None)
        if page_no and width_mm and height_mm and width_mm > 0 and height_mm > 0:
            dims[int(page_no)] = (float(width_mm) * PT_PER_MM, float(height_mm) * PT_PER_MM)
    return dims


def enrich_auto_anchor(
    anchor: dict[str, Any],
    page_dims: dict[int, tuple[float, float]],
    paragraph_bboxes: dict[int, tuple[int | None, tuple[float, float, float, float]]] | None = None,
) -> dict[str, Any]:
    """Attach normalized_bbox to an automatic PDF issue anchor when valid geometry exists."""
    if not page_dims or anchor.get("normalized_bbox"):
        return anchor
    page = anchor.get("page")
    bbox_pt = anchor.get("bbox")
    if (bbox_pt is None or page is None) and paragraph_bboxes:
        p_idx = anchor.get("paragraph_index")
        if p_idx is not None and p_idx in paragraph_bboxes:
            p_page, p_bbox = paragraph_bboxes[p_idx]
            page = page or p_page
            bbox_pt = bbox_pt or p_bbox
            if page is not None and anchor.get("page") is None:
                anchor["page"] = page
    if page is None or bbox_pt is None:
        return anchor
    dim = page_dims.get(int(page))
    if dim is None:
        return anchor
    normalized = normalize_pt_bbox(bbox_pt, dim[0], dim[1])
    if normalized is not None:
        anchor["normalized_bbox"] = normalized
    return anchor


def validate_and_normalize_anchor(
    *,
    anchor_kind: str,
    version_id: Any,
    run_id: Any,
    file_ext: str,
    page_count: int | None,
    paragraphs: list[dict[str, Any]],
    paragraph_index: int | None = None,
    page: int | None = None,
    bbox: dict[str, Any] | None = None,
    quads: list[Any] | None = None,
    excerpt: str | None = None,
    preview_pdf_ready: bool = False,
    preview_page_count: int | None = None,
) -> dict[str, Any]:
    """Validate and normalize a manual issue anchor (paragraph or pdf_bbox)."""
    if anchor_kind not in {"paragraph", "pdf_bbox"}:
        raise AnchorValidationError(422, "INVALID_ANCHOR_KIND", "不支持的批注锚点类型")

    paragraphs_by_index = {p["index"]: p for p in paragraphs}

    if anchor_kind == "paragraph":
        if isinstance(paragraph_index, bool) or not isinstance(paragraph_index, int):
            raise AnchorValidationError(422, "PARAGRAPH_NOT_FOUND", "段落批注须指定有效段落编号")
        paragraph = paragraphs_by_index.get(paragraph_index)
        if paragraph is None:
            raise AnchorValidationError(422, "PARAGRAPH_NOT_FOUND", "段落不在所选版本中")
        return {
            "anchor_kind": "paragraph",
            "version_id": str(version_id),
            "run_id": str(run_id),
            "paragraph_index": paragraph["index"],
            "page": paragraph.get("page_no"),
            "section": paragraph.get("section_key"),
            "excerpt": (paragraph.get("text") or "")[:MAX_EXCERPT_LEN],
        }

    # anchor_kind == "pdf_bbox"
    ext_lower = (file_ext or "").lower()
    if ext_lower == "pdf":
        coord_space = "source_pdf"
        max_page = int(page_count or 0)
    elif ext_lower == "docx" and preview_pdf_ready:
        coord_space = "docx_preview_pdf"
        max_page = int(preview_page_count or page_count or 0)
    else:
        raise AnchorValidationError(409, "NON_PDF_BBOX", "仅 PDF 或具备预览 PDF 的 DOCX 版本支持页面坐标批注")

    if isinstance(page, bool) or not isinstance(page, int) or max_page < 1 or not (1 <= page <= max_page):
        raise AnchorValidationError(422, "INVALID_PAGE_RANGE", "页码超出所选 PDF 页数范围")

    if not isinstance(bbox, dict) or set(bbox.keys()) != {"x0", "y0", "x1", "y1"}:
        raise AnchorValidationError(422, "INVALID_BBOX_COORDS", "bbox 必须包含 x0、y0、x1、y1 四个归一化坐标")
    bx0, by0, bx1, by1 = _validate_box(bbox["x0"], bbox["y0"], bbox["x1"], bbox["y1"], field_name="bbox")

    normalized_quads: list[list[float]] = []
    if quads is not None:
        if not isinstance(quads, list) or len(quads) > MAX_QUADS:
            raise AnchorValidationError(422, "INVALID_BBOX_COORDS", f"quads 须为不超过 {MAX_QUADS} 条的坐标列表")
        for idx, quad in enumerate(quads):
            if not isinstance(quad, (list, tuple)) or len(quad) != 4:
                raise AnchorValidationError(422, "INVALID_BBOX_COORDS", f"quads[{idx}] 须为 4 元归一化坐标")
            qx0, qy0, qx1, qy1 = _validate_box(quad[0], quad[1], quad[2], quad[3], field_name=f"quads[{idx}]")
            normalized_quads.append([qx0, qy0, qx1, qy1])

    excerpt_text = ""
    if excerpt is not None:
        if not isinstance(excerpt, str) or "\x00" in excerpt:
            raise AnchorValidationError(422, "INVALID_EXCERPT", "摘录内容含非法空字符或类型错误")
        excerpt_text = excerpt.strip()
        if len(excerpt_text) > MAX_EXCERPT_LEN:
            raise AnchorValidationError(422, "INVALID_EXCERPT", f"摘录长度不能超过 {MAX_EXCERPT_LEN} 个字符")

    section: str | None = None
    resolved_paragraph_index: int | None = None
    if paragraph_index is not None:
        if isinstance(paragraph_index, bool) or not isinstance(paragraph_index, int):
            raise AnchorValidationError(422, "PARAGRAPH_NOT_FOUND", "段落索引无效")
        paragraph = paragraphs_by_index.get(paragraph_index)
        if paragraph is None:
            raise AnchorValidationError(422, "PARAGRAPH_NOT_FOUND", "段落不在所选版本中")
        resolved_paragraph_index = paragraph["index"]
        section = paragraph.get("section_key")
        if not excerpt_text:
            excerpt_text = (paragraph.get("text") or "")[:MAX_EXCERPT_LEN]

    return {
        "anchor_kind": "pdf_bbox",
        "coord_space": coord_space,
        "version_id": str(version_id),
        "run_id": str(run_id),
        "page": page,
        "bbox": {"x0": bx0, "y0": by0, "x1": bx1, "y1": by1},
        "quads": normalized_quads,
        "excerpt": excerpt_text,
        "paragraph_index": resolved_paragraph_index,
        "section": section,
    }
