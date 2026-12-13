"""Extract independent rendering blocks from a parsed thesis and its source bytes."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import re
import struct

import pymupdf as fitz
from docx import Document
from docx.image.exceptions import InvalidImageStreamError, UnexpectedEndOfFileError, UnrecognizedImageError
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph

from app.engine.docx_drawing import render_drawings
from app.parsers.docx_visuals import content_nodes
from app.engine.subsystem import _pdf_parse_lock
from app.parsers.base import FORMULA_NUMBER, caption_parts
from app.parsers.docx_parser import TRANSPARENT_WRAPPERS, _walk
from app.schemas.ir import DocumentIR


@dataclass(frozen=True)
class RenderExtractionResult:
    blocks: list[dict]
    assets: dict[str, bytes]
    page_count: int
    pages: list[int]
    block_counts: dict[str, int]


@dataclass(frozen=True)
class _Asset:
    data: bytes
    mime: str
    width: int
    height: int

    @property
    def sha256(self):
        return sha256(self.data).hexdigest()


def _normalize_box(bbox, width: float | None, height: float | None):
    if not bbox or len(bbox) != 4 or not width or not height or width <= 0 or height <= 0:
        return None
    x0 = round(min(1.0, max(0.0, float(bbox[0]) / width)), 6)
    y0 = round(min(1.0, max(0.0, float(bbox[1]) / height)), 6)
    x1 = round(min(1.0, max(0.0, float(bbox[2]) / width)), 6)
    y1 = round(min(1.0, max(0.0, float(bbox[3]) / height)), 6)
    if not (0.0 <= x0 < x1 <= 1.0 and 0.0 <= y0 < y1 <= 1.0):
        return None
    return {"x0": x0, "y0": y0, "x1": x1, "y1": y1}


def _block(paragraph, page, order, *, kind="paragraph", detail=None, text=None, page_size=None):
    level = re.fullmatch(r"section_l(\d+)_heading", paragraph.role)
    heading = int(level[1]) if level else 1 if paragraph.role in {
        "section_heading", "chapter_heading", "cover_title", "cover_title_en",
    } else None
    fields = dict(detail or {})
    caption = fields.pop("caption", None)
    if caption:
        fields["caption_paragraph_index"] = caption["paragraph_index"]
        fields["caption_bbox"] = caption["bbox"]
        fields["caption_page_no"] = caption["page_no"]
        fields["caption_number"] = caption["number"]
    width, height = page_size if page_size else (None, None)
    return {
        "kind": kind, "order": order, "page_no": page, "paragraph_index": paragraph.index,
        "section_key": paragraph.section_key, "text": paragraph.text if text is None else text,
        "is_heading": heading is not None, "heading_level": heading, "role": paragraph.role,
        "alignment": paragraph.alignment, "bbox": list(paragraph.bbox) if paragraph.bbox else None,
        "normalized_bbox": _normalize_box(paragraph.bbox, width, height),
        "caption": caption["text"] if caption else None,
        "table": fields if kind == "table" else None,
        "figure": fields if kind == "figure" else None,
        "formula": fields if kind == "formula" else None,
    }


def _docx_asset(part):
    if part.content_type in {"image/png", "image/jpeg"}:
        try:
            image = part.image
        except (InvalidImageStreamError, UnexpectedEndOfFileError, UnrecognizedImageError, ValueError):
            return None
        return _Asset(part.blob, part.content_type, image.px_width, image.px_height)
    try:
        with _pdf_parse_lock:
            pixmap = fitz.Pixmap(part.blob)
            return _Asset(pixmap.tobytes("png"), "image/png", pixmap.width, pixmap.height)
    except (ValueError, RuntimeError):
        return None


def cell(text, row, col, *, rowspan=1, colspan=1, header=False):
    return {"text": text or "", "row_index": row, "col_index": col,
            "rowspan": rowspan, "colspan": colspan, "is_header": header}


def _cell_content(tc, elements, images, depth):
    content = []
    for child in _walk(tc, {qn("w:p"), qn("w:tbl")}, TRANSPARENT_WRAPPERS):
        if child.tag == qn("w:tbl"):
            if depth >= 12:
                raise ValueError("Nested table too deep for a single render block")
            rows, _, _ = docx_grid(child, elements, images, depth + 1)
            content.append({"rows": rows})
        else:
            paragraph = elements[child]
            pics = images(paragraph)
            if paragraph.text or pics:
                content.append({"text": paragraph.text, "images": pics})
    return content


def docx_grid(tbl, elements, images, depth=0):
    """Return anchor cells, with vertical continuation slots covered by their original anchor."""
    rows, active = [], {}
    column_count = len(tbl.findall("w:tblGrid/w:gridCol", namespaces=tbl.nsmap))
    for row_no, tr in enumerate(_walk(tbl, {qn("w:tr")}, TRANSPARENT_WRAPPERS)):
        before = tr.find("w:trPr/w:gridBefore", namespaces=tr.nsmap)
        col = int(before.get(qn("w:val"))) if before is not None else 0
        header = tr.find("w:trPr/w:tblHeader", namespaces=tr.nsmap)
        is_header = header is not None and header.get(qn("w:val")) not in {"false", "off", "0"}
        row, continuing = [], {}
        for tc in _walk(tr, {qn("w:tc")}, TRANSPARENT_WRAPPERS):
            span = tc.find("w:tcPr/w:gridSpan", namespaces=tc.nsmap)
            colspan = int(span.get(qn("w:val"))) if span is not None else 1
            merge = tc.find("w:tcPr/w:vMerge", namespaces=tc.nsmap)
            if merge is not None and merge.get(qn("w:val")) != "restart":
                anchor = active.get((col, colspan))
                if anchor is None:
                    raise ValueError(f"DOCX has a vMerge continuation without the same-span anchor at {row_no}:{col}")
                anchor["rowspan"] += 1
                continuing[col, colspan] = anchor
            else:
                content = _cell_content(tc, elements, images, depth)
                text = "\n".join(c["text"] for c in content if "text" in c)
                anchor = cell(text, row_no, col, colspan=colspan, header=is_header)
                if any("rows" in c or c.get("images") for c in content):
                    anchor["content"] = content
                row.append(anchor)
                if merge is not None:
                    continuing[col, colspan] = anchor
            col += colspan
        rows.append(row)
        active = continuing
        column_count = max(column_count, col)
    return rows, len(rows), column_count


def caption(p, *, pdf=False):
    parts = caption_parts(p.text, pdf=pdf)
    return {"text": p.text, "number": parts[1] if parts else "", "paragraph_index": p.index,
            "page_no": p.page_no, "bbox": list(p.bbox) if p.bbox else None}


def asset_fields(asset, assets, *, clip=None):
    if asset is None:
        return {}
    key = asset.sha256
    if key not in assets:
        assets[key] = asset
    return {"asset_sha256": key, "asset_mime": asset.mime, "asset_width": asset.width, "asset_height": asset.height,
            "asset_bbox": clip}


def formula_details(p):
    match = FORMULA_NUMBER.search(p.text)
    return {"number": match[1] if match else "", "ocr_text": None}


def _docx_media(document, elements, assets):
    requests, media = {}, {}
    by_relationship = {}
    for el, p in elements.items():
        if not p.docx or not p.docx.visuals:
            continue
        nodes = [n for n in content_nodes(el) if n.tag != qn("w:t")]
        for i, visual in enumerate(p.docx.visuals):
            key, rid = visual.occurrence_id, visual.relationship_id
            item = {"source_type": visual.source_type, "occurrence_id": key}
            media[key] = item
            if rid and visual.source_type in {"raster", "vml", "embedded"}:
                part = document.part.related_parts.get(rid)
                if part is not None and part.content_type.startswith("image/"):
                    if rid not in by_relationship:
                        try:
                            by_relationship[rid] = _docx_asset(part)
                        except (AttributeError, ValueError, RuntimeError, OSError, IndexError, struct.error):
                            by_relationship[rid] = None
                    item.update(asset_fields(by_relationship[rid], assets))
                    item["extraction_method"] = "docx_media"
            if (not item.get("asset_sha256") or visual.transformed) and i < len(nodes):
                requests[key] = nodes[i]
                item["fallback_reason"] = ("未能还原原文裁剪或旋转，显示原图" if "asset_sha256" in item
                                           else "无法生成图形预览，请查看原件")
    for key, (data, width, height) in render_drawings(document, requests).items():
        item = media[key]
        item.update(asset_fields(_Asset(data, "image/png", width, height), assets))
        item["extraction_method"] = "docx_drawing_pdf"
        item.pop("fallback_reason", None)
    return media


def _docx_blocks(data, ir):
    document = Document(BytesIO(data))
    paragraphs = {p.index: p for p in ir.paragraphs}
    elements = {}
    for el in _walk(document.element.body, {qn("w:p"), qn("w:tbl")}, TRANSPARENT_WRAPPERS):
        elements[el] = paragraphs[len(elements)]
        if el.tag == qn("w:tbl"):
            for child in el.iter(qn("w:p")):
                elements[child] = paragraphs[len(elements)]
    if len(elements) != len(paragraphs):
        raise ValueError("DOCX body traversal diverged from the parser's paragraph indexing")

    assets, blocks = {}, []
    media = _docx_media(document, elements, assets)
    groups, consumed = {}, set()
    for item in ir.figures_tables:
        link = item.docx
        if link and link.object_indices:
            groups[link.object_indices[0]] = item
            consumed.update(link.caption_indices)

    def images(p):
        return [media[v.occurrence_id] for v in p.docx.visuals] if p.docx else []

    page = 1
    layout_cell = False
    for el, p in elements.items():
        page = p.page_no or page
        item = groups.get(p.index)
        if el.tag == qn("w:tbl"):
            layout_cell = not item
            if layout_cell:
                continue  # Its member paragraphs are visited below.
        if item:
            link = item.docx
            detail = {"object_id": link.object_id, "association_status": link.status,
                      "paragraph_indices": link.object_indices + link.caption_indices,
                      "caption_position": item.relative_position}
            if link.caption_indices:
                title = caption(paragraphs[link.caption_indices[0]])
                detail["caption"] = dict(title, text="\n".join(paragraphs[i].text for i in link.caption_indices),
                                         number=item.number_raw)
            if item.kind == "table":
                detail.update(extraction_method="docx_ooxml", is_continuation=item.is_continuation)
                try:
                    rows, nrows, ncols = docx_grid(el, elements, images)
                except (ValueError, TypeError, IndexError):
                    rows = [[cell(Paragraph(n, document).text, i, 0) | {"images": images(elements[n])}]
                            for i, n in enumerate(el.iter(qn("w:p")))]
                    nrows, ncols = len(rows), 1
                    detail.update(extraction_method="docx_linear", fallback_reason="表格结构异常，按段落显示")
                detail.update(rows=rows, row_count=nrows, col_count=ncols)
                detail["paragraph_indices"].extend(elements[n].index for n in el.iter(qn("w:p")))
            else:
                members = [pic for index in link.object_indices for pic in images(paragraphs[index])]
                if members:
                    detail.update(members[0])
                detail.update(members=members, subfigure_count=len(members))
            blocks.append(_block(p, page, len(blocks), kind=item.kind, detail=detail, text=""))
        if p.index not in consumed and (not p.in_table or layout_cell) and el.tag != qn("w:tbl"):
            if p.object_kind == "formula":
                text = p.text or "".join(n.text or "" for n in el.iter(qn("m:t")))
                blocks.append(_block(p, page, len(blocks), kind="formula", detail=formula_details(p), text=text))
            elif p.text or (not p.has_image and not p.in_table):
                blocks.append(_block(p, page, len(blocks)))
        if p.page_no is None and p.docx and not p.in_table:
            page += p.docx.page_breaks
    # Cropped originals and ignored compatibility branches are not part of the reader's asset set.
    referenced = {item.get("asset_sha256") for item in media.values()}
    return blocks, {key: value for key, value in assets.items() if key in referenced}


def rect_list(rect):
    return [float(v) for v in rect]


def area(rect):
    return max(0.0, rect.get_area())


def intersection_ratio(box, target):
    return area(box & target) / area(box) if area(box) else 0.0


def display_rect(page, bbox):
    return fitz.Rect(bbox) * page.rotation_matrix


def crop(page, bbox, *, dpi=150, padding=3):
    if bbox is None:
        return None, None
    rect = (fitz.Rect(bbox) + (-padding, -padding, padding, padding)) & page.rect
    if not area(rect):
        return None, None
    pix = page.get_pixmap(clip=rect, dpi=dpi, alpha=False)
    return _Asset(pix.tobytes("png"), "image/png", pix.width, pix.height), rect_list(rect)


def drawing_box(page, path):
    rect = fitz.Rect(path["rect"])
    pad = max(.5, (path.get("width") or 0) / 2)
    return display_rect(page, rect + (-pad, -pad, pad, pad))


def page_visuals(page):
    paths = page.get_drawings()
    return ([display_rect(page, image["bbox"]) for image in page.get_image_info()],
            [drawing_box(page, path) for path in paths], paths)


def figure_source(box, images, drawing_boxes, page_area):
    raster_count = sum(intersection_ratio(r, box) >= .5 for r in images)
    vector_count = sum(area(r) < page_area * .85 and intersection_ratio(r, box) >= .5 for r in drawing_boxes)
    source = "hybrid" if raster_count and vector_count else "raster" if raster_count else "vector" if vector_count else "unknown"
    return source, raster_count, vector_count


def _anchors(values, tolerance):
    clusters = []
    for v in sorted(values):
        if clusters and v - clusters[-1][0] <= tolerance:
            clusters[-1].append(v)
        else:
            clusters.append([v])
    return clusters


def native_table(table):
    """Use physical cell rectangles as span evidence and extracted text as cell payload."""
    values = table.extract()
    rows = [list(row.cells) for row in table.rows]
    rectangles = [fitz.Rect(rect) for row in rows for rect in row if rect is not None]
    if not rectangles or not any(value and value.strip() for row in values for value in row):
        return None
    xs = _anchors([x for r in rectangles for x in (r.x0, r.x1)], 1.5)
    ys = _anchors([y for r in rectangles for y in (r.y0, r.y1)], 1.5)
    if len(ys) != table.row_count + 1 or len(xs) != table.col_count + 1:
        return None
    grid = [[] for _ in range(table.row_count)]
    occupied = set()
    header_count = 1 if getattr(table, "header", None) and not table.header.external else 0
    for r_index, row in enumerate(rows):
        for c_index, coords in enumerate(row):
            if coords is None:
                continue
            x0, y0, x1, y1 = coords
            left, right = [min(range(len(xs)), key=lambda i: abs(xs[i][0] - x)) for x in (x0, x1)]
            top, bottom = [min(range(len(ys)), key=lambda i: abs(ys[i][0] - y)) for y in (y0, y1)]
            if top != r_index or right <= left or bottom <= top or (top, left) in occupied:
                return None
            slots = {(y, x) for y in range(top, bottom) for x in range(left, right)}
            if slots & occupied:
                return None
            occupied.update(slots)
            grid[top].append(cell(values[r_index][c_index], top, left, rowspan=bottom-top, colspan=right-left,
                                  header=top < header_count))
    return grid, table.row_count, table.col_count


def line_grid_fallback(page, box):
    # Group actual PDF words by visual row and contiguous runs, then infer recurring column anchors.
    words = [(display_rect(page, w[:4]), w[4]) for w in page.get_text("words")]
    words = sorted(((r, t) for r, t in words if intersection_ratio(r, box) >= .7), key=lambda item: item[0].y0)
    rows = []
    for rect, text in words:
        if not rows or abs(rect.y0 - rows[-1][0][0].y0) > 4:
            rows.append([])
        rows[-1].append((rect, text))
    spans = []
    for row in rows:
        groups = []
        for rect, text in sorted(row, key=lambda item: item[0].x0):
            if groups and rect.x0 - groups[-1][0].x1 <= max(8, rect.height * .6):
                old, label = groups[-1]
                groups[-1] = (old | rect, f"{label} {text}")
            else:
                groups.append((rect, text))
        spans.append(groups)
    if len(spans) < 2 or sum(len(row) >= 2 for row in spans) < 2:
        return None
    starts = _anchors([r.x0 for row in spans for r, _ in row], 11)
    anchors = [sum(cluster) / len(cluster) for cluster in starts if len(cluster) >= 2]
    if not 2 <= len(anchors) <= 20:
        return None
    result = []
    for row_no, row in enumerate(spans):
        recorded = {}
        for rect, text in row:
            col = min(range(len(anchors)), key=lambda j: abs(anchors[j] - rect.x0))
            if abs(anchors[col] - rect.x0) > 16 or col in recorded:
                return None
            recorded[col] = cell(text, row_no, col, header=False)
        result.append([recorded.get(col, cell("", row_no, col)) for col in range(len(anchors))])
    return result, len(spans), len(anchors)


def pdf_tables(page, paths):
    if not paths:
        return []
    return [(display_rect(page, tbl.bbox), tbl) for tbl in page.find_tables(paths=paths, use_layout=False).tables]


def _pdf_blocks(data, ir):
    by_page = defaultdict(list)
    for p in ir.paragraphs:
        if p.page_no is not None:
            by_page[p.page_no].append(p)
    paragraphs = {p.index: p for p in ir.paragraphs}
    object_refs = {(item.object_page_no, item.kind, item.object_bbox): item for item in ir.figures_tables
                   if item.object_bbox is not None and item.kind != "formula"}
    blocks, assets = [], {}
    with fitz.open(stream=data, filetype="pdf") as pdf:
        for page in pdf:
            page_no = page.number + 1
            # PyMuPDF table objects stay on the page where they were constructed.
            objects = by_page[page_no]
            images, vector_boxes, paths = page_visuals(page) if any(
                p.object_kind in {"figure", "table"} for p in objects
            ) else ([], [], [])
            tables = pdf_tables(page, paths) if any(p.object_kind == "table" for p in objects) else []
            for p in objects:
                kind = p.object_kind or "paragraph"
                detail = {}
                item = object_refs.get((page_no, kind, p.bbox))
                if item and item.caption_text:
                    detail["caption"] = caption(paragraphs[item.paragraph_index], pdf=True)
                if kind == "table":
                    detail["caption"] = detail.get("caption")
                    target = fitz.Rect(p.bbox) if p.bbox else fitz.Rect()
                    matches = [(area(box & target) / max(area(box | target), 1), table) for box, table in tables]
                    score, table = max(matches, key=lambda x: x[0], default=(0, None))
                    grid = native_table(table) if score >= .5 else None
                    method = "pymupdf_find_tables"
                    if grid is None:
                        grid = line_grid_fallback(page, target) if area(target) else None
                        method = "line_grid_fallback"
                    if grid is None:
                        asset, clip = crop(page, p.bbox)
                        detail.update(asset_fields(asset, assets, clip=clip))
                        grid, method = ([], 0, 0), "bbox_crop_fallback"
                    rows, nrows, ncols = grid
                    detail.update(rows=rows, row_count=nrows, col_count=ncols, extraction_method=method)
                elif kind == "figure":
                    target = fitz.Rect(p.bbox) if p.bbox else fitz.Rect()
                    source, raster_count, vector_count = figure_source(target, images, vector_boxes, area(page.rect))
                    asset, clip = crop(page, p.bbox)
                    detail.update(caption=detail.get("caption"), source_type=source, extraction_method="pdf_bbox_crop",
                                  raster_image_count=raster_count, vector_path_count=vector_count,
                                  inner_text_line_count=len(item.inner_texts) if item else None,
                                  subfigure_count=item.subfigure_count if item else 1)
                    detail.update(asset_fields(asset, assets, clip=clip))
                elif kind == "formula":
                    detail.update(formula_details(p))
                    asset, clip = crop(page, p.bbox, padding=2)
                    detail.update(asset_fields(asset, assets, clip=clip))
                elif p.in_table or p.in_figure:
                    continue
                blocks.append(_block(p, page_no, len(blocks), kind=kind, detail=detail,
                                     page_size=(page.rect.width, page.rect.height)))
    return blocks, assets


def _result(blocks, assets, page_count):
    page_count = max(page_count, max((block["page_no"] for block in blocks), default=0))
    return RenderExtractionResult(blocks, {key: asset.data for key, asset in assets.items()}, page_count,
                                  list(range(1, page_count + 1)), dict(Counter(block["kind"] for block in blocks)))


def extract_render_blocks(file_bytes: bytes, file_ext: str, document: DocumentIR) -> RenderExtractionResult:
    """Return blocks and assets without persistence or domain side effects."""
    ext = file_ext.lower().removeprefix(".")
    if ext != document.file_ext:
        raise ValueError("文档解析快照与渲染文件格式不一致")
    if ext == "pdf":
        with _pdf_parse_lock:
            blocks, assets = _pdf_blocks(file_bytes, document)
    elif ext == "docx":
        blocks, assets = _docx_blocks(file_bytes, document)
    else:
        raise ValueError("不支持的渲染文件格式")
    return _result(blocks, assets, document.page_count if ext == "pdf" else 0)


def legacy_render_blocks(document: DocumentIR | None) -> RenderExtractionResult:
    if document is None:
        return _result([], {}, 0)
    return _result([_block(p, p.page_no or 1, order) for order, p in enumerate(document.paragraphs)
                    if not p.in_table and not p.in_figure], {}, document.page_count)
