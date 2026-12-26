"""PDF parser orchestration entry point (4-stage pipeline: extract -> regions -> structure -> DocumentIR)."""
from collections import Counter, defaultdict
import re
import pymupdf

from app.parsers.utils import HAN, heading_key, mm_to_pt, page_number_format, pdf_page_parities, pt_to_mm
from app.parsers.base import (
    BaseParser, CAPABILITIES, COVER_LABEL, DocumentSource, ParseError, bilingual_captions,
    caption_parts, classify_document, pdf_caption_details, read_source, summarize_document,
)
from app.parsers.pdf.extract import (
    _FORM_SECTIONS,
    _NONWHITE_SAMPLE,
    _SIGNATURE_LABEL,
    _TOC_LEADERS,
    _UNDERLINE,
    _Line,
    _algorithm_blocks,
    _alignment,
    _bbox,
    _drawing_paths,
    _font_aliases,
    _frame,
    _horizontal_rules,
    _join_line_fragments,
    _join_lines,
    _lines,
    _object_line,
    _reading_order,
    _rows,
    _rule_rectangle,
    _set_line_style,
    _span_box,
)
from app.parsers.pdf.regions import _detect_tables, _formula_units, _fragment_formula, _objects, lock_region_owner
from app.parsers.pdf.structure import (
    _adjust_pdf_subheadings,
    _assign_headers,
    _heading_evidence,
    _mark_footnotes,
    _mark_math_fragments,
    _mark_table_continuations,
    _measure,
    _merge_cover_titles,
    _merge_keyword_lines,
    _merge_logical_units,
    _merge_reference_lines,
)
from app.schemas.ir import DocumentIR, HeaderItemIR, PageNumberIR, PageSetupIR, ParagraphIR


def _form_glyphs(row):
    glyphs, origins = [], []
    for line in row:
        if glyphs and glyphs[-1][1] and line.content_x0 - glyphs[-1][1].x1 > 2:
            glyphs.append((" ", None))
            origins.append(None)
        glyphs.extend(line.glyphs)
        origins.extend([id(line)] * len(line.glyphs))
    return glyphs, origins




def _form_rules(page, drawings):
    for path in drawings:
        for item in path["items"]:
            box = _rule_rectangle(item)
            if box is None:
                continue
            box = box * page.rotation_matrix
            if box.height <= 2.5 and 18 <= box.width <= page.rect.width * .75:
                yield box


def _signature_slots(text, glyphs, rules, baseline):
    if heading_key(text):
        return []
    if _UNDERLINE.fullmatch(text.replace(" ", "")):
        return [("signature", 0, 0)]
    gaps = []
    previous = None
    for index, (_, box) in enumerate(glyphs):
        if box is None:
            continue
        if previous is not None and box.x0 - previous.x1 >= 18:
            gaps.append(index)
        previous = box
    slots = []
    start = 0
    for end in [*gaps, len(text)]:
        sign = _SIGNATURE_LABEL.match(text, start, end)
        if sign:
            boxes = [box for _, box in glyphs[start:sign.end()] if box is not None]
            if boxes and (re.search(r"[:：]", sign[0]) or _UNDERLINE.search(text[sign.end():end])
                          or any(-2 <= rule.y0 - baseline <= 8 and boxes[0].x0 - 5 <= rule.x0 <= boxes[-1].x1 + 95
                                 for rule in rules)):
                slots.append(("signature", start, sign.end()))
        if sign or slots:
            start = end
    return slots


def _form_rows(lines, image_boxes, drawings, page, *, signature_page):
    width = page.rect.width
    rules = list(_form_rules(page, drawings))
    claimed = set()
    consumed = set()
    rows = _rows(lines, 4.5)
    label_fragments = set()
    if not signature_page:
        for row in rows:
            glyphs, origins = _form_glyphs(row)
            text = "".join(char for char, _ in glyphs)
            for match in COVER_LABEL.finditer(text):
                label_fragments.update(origins[match.start():match.end()])
    result = []
    for row in rows:
        row = [line for line in row if id(line) not in consumed]
        glyphs, _ = _form_glyphs(row)
        if not glyphs:
            result.extend(row)
            continue
        text = "".join(char for char, _ in glyphs)
        matches = _signature_slots(text, glyphs, rules, row[0].baseline) if signature_page else [
            (match.lastgroup, match.start(), match.end()) for match in COVER_LABEL.finditer(text)
        ]
        if not matches or matches[0][1] > 0:
            result.extend(row)
            continue

        for index, (label, start, value_start) in enumerate(matches):
            end = matches[index + 1][1] if index + 1 < len(matches) else len(text)
            boxes = [box for _, box in glyphs[start:end] if box is not None and not box.is_empty]
            if not boxes:
                continue
            box = _span_box(boxes)
            next_left = next((rect.x0 for _, rect in glyphs[end:] if rect is not None), width)
            supports = [rule for rule in rules if (
                -2 <= rule.y0 - row[0].baseline <= 8
                and rule.x0 > box.x0 - 5 and rule.x1 <= next_left + 3 and rule.x0 <= box.x1 + 95
            )]
            raw = text[start:end].strip()
            value = _UNDERLINE.sub("", text[value_start:end]).strip(" \t_＿：:")
            underline = bool(supports or _UNDERLINE.search(raw))
            continuation = None
            if not value and supports:
                above = [item for item in lines if id(item) not in consumed and (
                    4.5 < row[0].baseline - item.baseline <= 15 and id(item) not in label_fragments
                    and any(rule.x0 - 5 <= item.content_x0 <= item.content_x1 <= rule.x1 + 5 for rule in supports)
                )]
                if above:
                    value = " ".join(item.paragraph.text for item in above)
                    raw += " " + value
                    consumed.update(id(item) for item in above)
                    box |= _span_box([item.box for item in above])
            if not value and not signature_page and not _UNDERLINE.search(raw):
                below = [item for item in lines if id(item) not in consumed and id(item) not in label_fragments
                         and 4.5 < item.baseline - row[0].baseline <= 32
                         and box.x0 - 5 <= item.content_x0 <= min(next_left - 2, box.x1 + 12)
                         and item.content_x1 <= next_left + 3
                         and not (heading_key(item.paragraph.text) or caption_parts(item.paragraph.text, pdf=True)
                                  or item.paragraph.object_kind)]
                if below:
                    continuation = min(below, key=lambda item: (item.baseline, abs(item.content_x0 - box.x0)))
                    value = continuation.paragraph.text
                    raw += " " + value
                    consumed.add(id(continuation))
                    box |= continuation.box
            for rule in supports:
                box.include_point((rule.x0, rule.y0))
                box.include_point((rule.x1, rule.y1))
            images = [i for i, image in enumerate(image_boxes) if (
                signature_page and i not in claimed and image.height <= 65 and image.width <= width * .40
                and row[0].baseline - 45 <= image.y1 <= row[0].baseline + 8
                and image.x0 >= box.x0 - 25 and image.x1 <= next_left + 3 and image.x0 <= box.x1 + 45
                and (not supports or any(
                    rule.x0 - 3 <= (image.x0 + image.x1) / 2 <= rule.x1 + 3
                    and min(image.x1, rule.x1) - max(image.x0, rule.x0) >= image.width * .5
                    for rule in supports
                ))
            )]
            claimed.update(images)
            for image_index in images:
                box |= image_boxes[image_index]
            style = (continuation or max((item for item in row if item.content_x0 <= box.x1
                                          and item.content_x1 >= box.x0),
                                         key=lambda item: len(item.paragraph.text))).paragraph
            paragraph = ParagraphIR(
                index=0, page_no=page.number + 1, text=raw, bbox=_bbox(box), unit_kind="underline_row",
                role="underline_row", field_label=label, field_value=value, has_underline=underline or bool(images),
                has_signature_image=bool(images), alignment=_alignment(box, width),
                font_name=style.font_name, font_size_pt=style.font_size_pt, bold=style.bold,
                runs=style.runs if label == "title_cn" else [],
            )
            if label in {"title_cn", "title_en"} and value and not underline:
                paragraph.role = "cover_title" if label == "title_cn" else "cover_title_en"
                paragraph.unit_kind = "heading"
            result.append(_Line(box, row[0].baseline, paragraph))
    return ([line for line in result if id(line) not in consumed],
            [box for i, box in enumerate(image_boxes) if i not in claimed])




def _page_number(line, position):
    p = line.paragraph
    return PageNumberIR(
        page_no=p.page_no, num_format=page_number_format(p.text), raw_text=p.text,
        position=position, alignment=p.alignment, bbox=p.bbox,
    )


def _image_union_area(boxes, page_rect):
    events = defaultdict(list)
    for box in boxes:
        clipped = box & page_rect
        if not clipped.is_empty:
            interval = (clipped.y0, clipped.y1)
            events[clipped.x0].append((interval, 1))
            events[clipped.x1].append((interval, -1))
    active = defaultdict(int)
    previous_x = area = 0.0
    for x, changes in sorted(events.items()):
        if active:
            covered = end = 0.0
            for y0, y1 in sorted(active):
                covered += max(0, y1 - max(y0, end))
                end = max(end, y1)
            area += (x - previous_x) * covered
        for interval, delta in changes:
            active[interval] += delta
            if not active[interval]:
                del active[interval]
        previous_x = x
    return area


def _is_visually_blank(page):
    pixmap = page.get_pixmap(dpi=36, colorspace=pymupdf.csGRAY, alpha=False, annots=False)
    samples = pixmap.samples
    return samples.translate(_NONWHITE_SAMPLE).count(b"\x01") <= len(samples) * .0003


def _add_page(page, result, font_cache, previous_tables):
    width, height = page.rect.width, page.rect.height
    page_no = page.number + 1
    rotation = page.rotation_matrix
    lines = _lines(page, _font_aliases(page, font_cache))
    image_boxes = [pymupdf.Rect(image["bbox"]) * rotation for image in page.get_image_info()]
    image_coverage = _image_union_area(image_boxes, page.rect) / page.rect.get_area()
    useful_chars = sum(sum(character.isalnum() for character in line.paragraph.text) for line in lines)
    scanned = image_coverage >= .5 and useful_chars < 25
    blank = (not useful_chars or scanned) and _is_visually_blank(page)
    scanned = scanned and not blank
    (left, right), center = _frame(lines, width, height)
    for line in lines:
        p = line.paragraph
        number = page_number_format(p.text) != "none"
        band = line.baseline > height * .92 or line.baseline < height * .083
        tolerance = max(15, width * .025) if number and band else (
            max(15, width * .025) if page_no == 1 and p.font_size_pt >= 16
            else max(12, width * .020) if caption_parts(p.text, pdf=True) else None
        )
        p.alignment = _alignment(line.box, width, center=center, tolerance=tolerance)
        if number and band and _alignment(line.box, width, tolerance=tolerance) == "center":
            # Running numbers may use the physical page center on inset or table-heavy pages.
            p.alignment = "center"
    header_candidates = []
    body = []
    numbers = []
    body_end = max((line.box.y1 for line in lines if line.baseline <= height * .92), default=0)
    for line in lines:
        p = line.paragraph
        if line.baseline > height * .92 and page_number_format(p.text) != "none":
            numbers.append(_page_number(line, "footer"))
        elif line.baseline < height * .083 and page_number_format(p.text) != "none":
            numbers.append(_page_number(line, "header"))
        elif line.baseline < height * .083 and len(p.text) <= 100:
            header_candidates.append(line)
        elif line.baseline > height * .92 and line.box.y0 - body_end >= 8 and len(p.text) <= 95:
            continue
        else:
            body.append(line)

    headers = result.headers_footers
    # A running head sits above the body with a clear gap, including on otherwise blank pages.
    for line in header_candidates:
        p = line.paragraph
        if ((p.font_size_pt or 0) > 15
                or (not scanned and (not body and not numbers or body and body[0].box.y0 - line.box.y1 < 8))):
            body.append(line)
            continue
        headers.default_headers.append(HeaderItemIR(
            text=p.text, font_name=p.font_name, font_size_pt=p.font_size_pt, bold=p.bold,
            alignment=p.alignment, page_no=page_no, runs=p.runs, bbox=p.bbox,
        ))

    headers.page_numbers.extend(numbers or [PageNumberIR(page_no=page_no)])
    result.page_setups.append(PageSetupIR(page_no=page_no, width_mm=pt_to_mm(width), height_mm=pt_to_mm(height),
                                          is_blank=blank))
    if blank:
        return [], False, False, (left, right)
    body = _reading_order(body)
    if scanned:
        placeholder = ParagraphIR(index=0, page_no=page_no, page_end=page_no, text="", bbox=_bbox(page.rect),
                                  role="scanned_page", unit_kind="scanned_page", has_image=True)
        return [_Line(page.rect, 0, placeholder)], True, False, (left, right)

    drawings = page.get_drawings()
    signature_page = any(heading_key(line.paragraph.text) in _FORM_SECTIONS
                         and (line.paragraph.font_size_pt or 0) >= 14 for line in body[:8])
    if page_no == 1 or signature_page:
        body, image_boxes = _form_rows(body, image_boxes, drawings, page, signature_page=signature_page)
    paths = list(_drawing_paths(page, drawings))
    clusters = [pymupdf.Rect(coords) * rotation for coords in page.cluster_drawings(drawings=paths)] if paths else []
    tables, algorithms = _detect_tables(page, body, paths, clusters, previous_tables)
    _mark_footnotes(page, body, drawings)
    _mark_math_fragments(body)
    body, image_boxes = _formula_units(body, image_boxes, page_no, width)
    page_lines = _objects(page, body, image_boxes, paths, clusters, tables, algorithms)
    for line in page_lines:
        line.glyphs.clear()
        line.run_baselines.clear()
    body_characters = sum(sum(char.isalnum() for char in line.paragraph.text) for line in body)
    return page_lines, False, body_characters >= 4, (left, right)




class PdfParser(BaseParser):
    def parse(self, source: DocumentSource, file_name: str | None = None) -> DocumentIR:
        try:
            data, name = read_source(source, file_name, "pdf")
            with pymupdf.open(stream=data, filetype="pdf") as pdf:
                if not pdf.is_pdf or pdf.needs_pass or pdf.page_count == 0 or pdf.is_repaired:
                    raise ValueError("PDF 为空、已加密或结构损坏")
                capabilities = dict.fromkeys(CAPABILITIES, False)
                capabilities["exact_font_runs"] = True
                result = DocumentIR(file_name=name, file_ext="pdf", page_count=pdf.page_count,
                                    capabilities=capabilities)
                lines_by_page, frames = [], []
                scanned_pages, text_pages = set(), set()
                font_cache = {}
                previous_tables = []
                for page in pdf:
                    lines, scanned, text_page, frame = _add_page(page, result, font_cache, previous_tables)
                    previous_tables = [line for line in lines if line.paragraph.object_kind == "table"
                                       and line.box.y1 >= page.rect.height * .72]
                    frames.append(frame)
                    page_no = page.number + 1
                    lines_by_page.append(lines)
                    if scanned:
                        scanned_pages.add(page_no)
                    if text_page:
                        text_pages.add(page_no)
                    for line in lines:
                        line.paragraph.index = len(result.paragraphs)
                        result.paragraphs.append(line.paragraph)
                headings, toc_entries = _heading_evidence(lines_by_page)
                classify_document(result, pdf_headings=headings, pdf_toc_entries=toc_entries)
                _assign_headers(result)
                content_pages = {
                    p.page_no for p in result.paragraphs
                    if p.section_key in {"introduction", "body", "conclusion", "references"}
                }
                if content_pages:
                    # Include intervening image pages, which have no paragraphs to classify.
                    first, last = min(content_pages), max(content_pages)
                    content_pages = set(range(first, last + 1))
                else:
                    content_pages = set(range(1, pdf.page_count + 1))
                result.is_image_only_pdf = (
                    not (content_pages & text_pages) or len(content_pages & scanned_pages) > len(content_pages) / 2
                    or len(scanned_pages) > pdf.page_count / 2
                )
                _adjust_pdf_subheadings(lines_by_page)
                _measure(result, lines_by_page)
                _mark_table_continuations(result, lines_by_page)
                _merge_reference_lines(result, lines_by_page)
                for setup, lines in zip(result.page_setups, lines_by_page, strict=True):
                    _merge_keyword_lines(lines, mm_to_pt(setup.width_mm))
                    _merge_cover_titles(lines)
                units = _merge_logical_units(result, lines_by_page, frames)
                result.paragraphs = [unit.paragraph for unit in units]
                objects = {unit.paragraph.index: {"inner_texts": unit.inner_texts, "subfigure_count": unit.subfigure_count,
                                                  "is_continuation": unit.is_continuation}
                           for unit in units if unit.paragraph.object_kind in {"figure", "table"}}
                summarize_document(result, text_page_ratio=len(text_pages) / pdf.page_count, pdf_objects=objects)
                figures = {(unit.paragraph.page_no, unit.paragraph.bbox): unit
                           for unit in units if unit.paragraph.object_kind == "figure"}
                for lines in lines_by_page:
                    for line in lines:
                        if line.figure_owner and line.paragraph.in_figure:
                            line.figure_owner.inner_texts.append(line.paragraph.text)
                for item in result.figures_tables:
                    page_no = item.object_page_no or result.paragraphs[item.paragraph_index].page_no
                    if item.kind == "figure" and (owner := figures.get((page_no, item.object_bbox))):
                        item.inner_texts = owner.inner_texts
                return result
        except (OSError, RuntimeError, ValueError, TypeError, IndexError, KeyError) as exc:
            raise ParseError(f"无法解析 PDF 文件：{exc}") from exc


def parse_pdf(source: DocumentSource, file_name: str | None = None) -> DocumentIR:
    return PdfParser().parse(source, file_name)
