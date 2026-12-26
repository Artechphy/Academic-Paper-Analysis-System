"""Logical document structure: footnotes, headings, typography stats, paragraph/reference merging, headers."""
from collections import Counter, defaultdict
import re
from statistics import median
import pymupdf

from app.parsers.utils import (
    FONT_FAMILIES, HAN, chapter_number, heading_key, heading_level, mm_to_pt, pdf_page_parities, pt_to_mm,
)
from app.parsers.base import CAPABILITIES, COVER_LABEL, FORMULA_NUMBER, caption_parts, dominant_run
from app.parsers.pdf.extract import (
    _AUTHOR_START,
    _LATEX_ROMAN_FACE,
    _LIST_START,
    _MAIN_SECTIONS,
    _NEW_PARAGRAPH,
    _PROSE_SENTENCE_END,
    _REFERENCE_LABEL,
    _REFERENCE_START,
    _SENTENCE_END,
    _TOC_LEADERS,
    _TYPE_MARKER,
    _Line,
    _alignment,
    _bbox,
    _join_lines,
    _math_font,
    _rows,
    _set_line_style,
)
from app.parsers.pdf.regions import _table_continues
from app.schemas.ir import HeaderItemIR, LineSpacingSampleIR


def _mark_footnotes(page, lines, drawings):
    width, height = page.rect.width, page.rect.height
    for drawing in drawings:
        box = drawing["rect"] * page.rotation_matrix
        if (box.height <= 1 and width * .07 <= box.width <= width * .32
                and width * .08 <= box.x0 <= width * .2 and height * .5 <= box.y0 < height * .9):
            following = [line for line in lines if line.box.y0 >= box.y0]
            if (following and following[0].box.y0 - box.y0 <= 18
                    and all(line.paragraph.font_size_pt <= 10.5 for line in following)):
                for line in following:
                    line.paragraph.role = "footnote"
    for row in lines:
        p = row.paragraph
        if p.text and row.box.y0 >= height * .65 and (p.font_size_pt or 0) <= 10.5 and re.match(r"^[①-⑳]", p.text):
            p.role = "footnote"


def _mark_math_fragments(lines):
    # TOC pages use dot leaders (often in Symbol/math fonts) next to section/page numbers; never mark as equations.
    if sum(1 for line in lines if _TOC_LEADERS.search(line.paragraph.text)) >= 2:
        return
    math_lines = [
        line for line in lines
        if not line.paragraph.in_table
        and not _TOC_LEADERS.search(line.paragraph.text)
        and not re.fullmatch(r"[.．…·•\s]+", line.paragraph.text)
        and any(_math_font(run.font_name) for run in line.paragraph.runs)
    ]
    for line in lines:
        p = line.paragraph
        if p.in_table:
            continue
        math_context = any(_math_font(run.font_name) for run in p.runs)
        symbols = re.search(r"[=∑∫≈≤≥×÷±√∞∏∂]", p.text)
        if math_context or symbols:
            for run in p.runs:
                if (_LATEX_ROMAN_FACE.fullmatch((run.font_name or "").replace("_", ""))
                        and not HAN.search(run.text) and not re.search(r"[A-Za-z]{3,}", run.text)):
                    run.is_script = True
            _set_line_style(p)
        # Equation editors can draw each numerator, operator and subscript as a separate PDF line.
        if (p.role == "other" and not p.object_kind and not HAN.search(p.text) and len(p.text) <= 35
                and not (_REFERENCE_LABEL.fullmatch(p.text) or FORMULA_NUMBER.fullmatch(p.text))
                and not re.search(r"[A-Za-z]{5,}", p.text)
                and (symbols and any(_LATEX_ROMAN_FACE.fullmatch((run.font_name or "").replace("_", ""))
                                     for run in p.runs)
                     or any(abs(line.baseline - other.baseline) <= p.font_size_pt * 1.4
                        and max(line.box.x0 - other.box.x1, other.box.x0 - line.box.x1) <= 24
                        for other in math_lines))):
            p.role = "equation_fragment"


def _heading_evidence(lines_by_page):
    headings, toc_entries = set(), set()
    for lines in lines_by_page:
        text_lines = [line for line in lines
                      if line.paragraph.text and line.paragraph.role == "other" and not line.paragraph.in_table
                      and not line.paragraph.in_figure and not line.paragraph.object_kind]
        leader_lines = [i for i, line in enumerate(text_lines) if _TOC_LEADERS.search(line.paragraph.text)]
        if len(leader_lines) >= 2:
            # Long TOC titles can occupy a line by themselves before the dotted continuation.
            toc_entries.update(line.paragraph.index for line in text_lines[:leader_lines[-1] + 1]
                               if heading_key(line.paragraph.text) != "toc")
        for i, line in enumerate(text_lines):
            p = line.paragraph
            if p.font_size_pt < 11.5:
                continue
            if len(p.text) >= 24 and re.search(r"[：:。！？!?]", p.text):
                continue
            level = heading_level(p.text)
            if level and level >= 3 and not p.bold and p.font_size_pt < 13.5 and len(p.text) >= 24:
                continue
            if i == 0 or p.font_size_pt >= 15 and (p.bold or p.alignment == "center"):
                headings.add(p.index)
            elif level and level > 1 and (p.bold or p.alignment == "center" or p.font_size_pt >= 13.5):
                headings.add(p.index)
    return headings, toc_entries


def _measure(result, lines_by_page):
    candidates = {}
    for setup, lines in zip(result.page_setups, lines_by_page, strict=True):
        body = [line for line in lines if line.paragraph.role == "body_text"
                and line.paragraph.section_key in _MAIN_SECTIONS and not line.paragraph.object_kind]
        width, height = mm_to_pt(setup.width_mm), mm_to_pt(setup.height_mm)
        prose = [line for line in body if line.box.width >= width * .55]
        if len(prose) < 8 or prose[-1].baseline - prose[0].baseline < height * .45:
            continue
        main_lines = [line for line in lines if line.paragraph.section_key in _MAIN_SECTIONS
                      and line.paragraph.text and not line.paragraph.in_table
                      and line.paragraph.role not in {"footnote", "equation_fragment"}
                      and not line.paragraph.object_kind]
        opener = any(line.paragraph.role in {"section_heading", "chapter_heading"} for line in main_lines)
        if any(line.paragraph.object_kind in {"figure", "table"} and line.box.y0 < main_lines[0].box.y0
               for line in lines):
            continue
        geometry = (round(setup.width_mm), round(setup.height_mm))
        candidates.setdefault(geometry, []).append((setup, prose, main_lines, opener))

    for pages in candidates.values():
        representative = [page for page in pages if not page[3]] or pages
        bottoms = []
        usual_top = median(min(line.box.y0 for line in lines) for _, _, lines, _ in representative)
        for setup, prose, lines, _ in representative:
            top = min(line.box.y0 for line in lines)
            if top <= usual_top + 42:
                setup.top_margin_mm = pt_to_mm(top)
            setup.left_margin_mm = pt_to_mm(sorted(line.content_x0 for line in prose)[len(prose) // 10])
            right_edges = sorted(line.content_x1 for line in prose)
            setup.right_margin_mm = setup.width_mm - pt_to_mm(right_edges[-1 - len(prose) // 10])
            bottom = setup.height_mm - pt_to_mm(max(line.box.y1 for line in lines))
            if bottom <= setup.height_mm * .20:
                bottoms.append((setup, bottom))
        # Use several full text pages as witnesses, so one low annotation cannot set the limit.
        if bottoms:
            bottom_edge = sorted(bottom for _, bottom in bottoms)[len(bottoms) // 10]
            for setup, bottom in bottoms:
                if bottom <= bottom_edge + 4:
                    setup.bottom_margin_mm = bottom


def _append_unit(anchor, line, *, previous_line=None, separator=None):
    first, other = anchor.paragraph, line.paragraph
    if separator is None:
        separator = "" if HAN.search(first.text[-1:]) or HAN.match(other.text) else " "
    first.text += separator + other.text
    first.runs.extend(other.runs)
    first.line_count += other.line_count
    first.page_end = other.page_end or other.page_no
    if previous_line is not None and previous_line.paragraph.page_no == other.page_no:
        spacing = line.baseline - previous_line.baseline
        first.line_spacings_pt.append(spacing)
        first.line_spacing_samples.append(LineSpacingSampleIR(
            spacing_pt=spacing, page_no=other.page_no, bbox=_bbox(previous_line.box | line.box),
        ))
    if first.page_no == other.page_no:
        first.bbox = _bbox(pymupdf.Rect(first.bbox) | line.box)
    if first.runs:
        _set_line_style(first)


def _adjust_pdf_subheadings(lines_by_page):
    chapter = []
    for line in (line for lines in lines_by_page for line in lines):
        p = line.paragraph
        if p.role in {"chapter_heading", "section_heading"}:
            _use_chinese_heading_levels(chapter)
            chapter = []
        chapter.append(p)
    _use_chinese_heading_levels(chapter)


def _use_chinese_heading_levels(chapter):
    if any(p.role == "section_l2_heading" for p in chapter):
        return
    for p in chapter:
        if p.role == "section_l3_heading" and re.match(r"^[一二三四五六七八九十]+、", p.text):
            p.role = "section_l2_heading"
        if p.role == "section_l4_heading" and re.match(r"^[（(][一二三四五六七八九十]+[）)]", p.text):
            p.role = "section_l3_heading"


def _merge_cover_titles(lines):
    anchor = previous = english = None
    for line in lines:
        p = line.paragraph
        if p.section_key != "cover" or not p.text or p.object_kind:
            continue
        if p.role == "cover_title" and anchor is None:
            anchor = previous = line
            continue
        if not anchor:
            continue
        if p.field_label and p.role != "cover_title_en":
            if line.baseline > anchor.baseline:
                break
            continue
        size = p.font_size_pt or 0
        gap = line.baseline - previous.baseline
        if (p.alignment != "center" and p.role != "cover_title_en" or size < 16
                or not 0 < gap <= 2.2 * (previous.paragraph.font_size_pt or size)):
            break
        if english is None and HAN.search(p.text) and abs(size - anchor.paragraph.font_size_pt) < 2:
            original = anchor.paragraph
            if original.field_label == "title_cn":
                original.field_value = (original.field_value or "") + p.text
            _append_unit(anchor, line)
        elif re.search(r"[A-Za-z]", p.text) and not HAN.search(p.text):
            if english is None:
                english = line
                p.role = "cover_title_en"
            else:
                if english.paragraph.field_label == "title_en":
                    english.paragraph.field_value = (english.paragraph.field_value or "") + " " + p.text
                _append_unit(english, line, separator=" ")
        else:
            break
        if line is not english:
            p.text, p.runs = "", []
        previous = line


def _same_body_type(previous, current):
    return (previous.font_name == current.font_name and previous.bold == current.bold
            and abs(previous.font_size_pt - current.font_size_pt) <= .6)


def _body_line_gap(lines):
    gaps = Counter()
    for previous, line in zip(lines, lines[1:]):
        p, q = previous.paragraph, line.paragraph
        if (p.role != q.role or p.role != "body_text" or p.in_table or q.in_table
                or not _same_body_type(p, q)):
            continue
        gap = line.baseline - previous.baseline
        if q.font_size_pt * .9 <= gap <= q.font_size_pt * 2.15:
            gaps[round(gap * 2) / 2] += 1
    return gaps.most_common(1)[0][0] if gaps and max(gaps.values()) >= 2 else None


def _wide_wrap(previous, line, frame, previous_frame, *, normal_gap, same_page):
    p, q = previous.paragraph, line.paragraph
    left, right = frame
    prev_left, prev_right = previous_frame
    size = q.font_size_pt
    if previous.content_x1 - previous.content_x0 < (prev_right - prev_left) * .73:
        return False
    left_offset = line.content_x0 - left
    previous_offset = previous.content_x0 - prev_left
    hanging = (left_offset <= size * 3 and (
        previous_offset > size * .75 and abs(left_offset - previous_offset) <= size * .5
        or _LIST_START.match(p.text) and left_offset > previous_offset
    ))
    if (previous.content_x1 < prev_right - size * 1.55
            or left_offset > size * .75 and not hanging
            or abs(left_offset - previous_offset) > size * 2.9
            or abs(p.font_size_pt - size) > 2.3 or q.alignment == "right"):
        return False
    if _LIST_START.match(q.text):
        return False
    if _PROSE_SENTENCE_END.search(p.text):
        return (same_page and previous.content_x1 >= prev_right - size * .6
                and left_offset <= previous_offset + size * .6 and _same_body_type(p, q)
                and normal_gap is not None and line.baseline - previous.baseline <= normal_gap + max(1.5, size * .12))
    return True


def _display_wrap(anchor, previous, line, frame):
    p, q = previous.paragraph, line.paragraph
    width = frame[1] - frame[0]
    size = p.font_size_pt
    role = anchor.paragraph.role
    caption = role.endswith("_caption")
    if q.role != "body_text" and not (caption and q.in_figure):
        return False
    if not size or not q.font_size_pt or abs(q.font_size_pt - size) > .6:
        return False
    gap = line.baseline - previous.baseline
    max_gap = max(size * 2.35, 25.0) if caption else size * 2.05
    if not size * .8 <= gap <= max_gap or heading_key(q.text):
        return False
    same_left_band = previous.box.width >= width * .55 and abs(line.content_x0 - previous.content_x0) <= size
    centered = p.alignment == q.alignment == "center"
    if caption:
        return (centered or same_left_band) and not (_SENTENCE_END.search(p.text) and _NEW_PARAGRAPH.match(q.text))
    centered_chapter = centered and role == "chapter_heading"
    heading_width = max(anchor.box.width, previous.box.width) if centered_chapter else previous.box.width
    return (not q.in_figure and (centered_chapter or q.bold == p.bold) and (centered or same_left_band)
            and heading_width >= width * (.55 if centered_chapter else .70) and not heading_key(p.text)
            and not (_SENTENCE_END.search(p.text) or _SENTENCE_END.search(q.text)
                     or _NEW_PARAGRAPH.match(q.text) or _LIST_START.match(q.text)))


def _merge_logical_units(result, lines_by_page, frames):
    output = []
    previous = anchor = None
    previous_index = None
    for page_index, (setup, lines, frame) in enumerate(zip(result.page_setups, lines_by_page, frames, strict=True)):
        height = mm_to_pt(setup.height_mm)
        page_gap = _body_line_gap(lines)
        for line in lines:
            p = line.paragraph
            if not p.text and not p.object_kind and p.role != "scanned_page":
                continue
            p.page_end = p.page_end or p.page_no
            if p.role == "footnote":
                output.append(line)
                continue
            if previous is not None and anchor is not None and p.section_key == anchor.paragraph.section_key:
                role = anchor.paragraph.role
                same_page = page_index == previous_index
                distance = line.baseline - previous.baseline
                if same_page and (role.endswith("_heading") or role.endswith("_caption")) and _display_wrap(
                    anchor, previous, line, frame
                ) and not p.object_kind and not p.in_table:
                    _append_unit(anchor, line)
                    p.in_figure = False
                    previous = line
                    continue
                if (role == p.role == "body_text" and not p.object_kind and not p.in_table
                        and not anchor.paragraph.object_kind and not anchor.paragraph.in_table):
                    cross_page = (page_index == previous_index + 1 and line.baseline <= height * .24
                                  and previous.baseline >= mm_to_pt(result.page_setups[previous_index].height_mm) * .79)
                    valid_gap = same_page and p.font_size_pt * .72 <= distance <= p.font_size_pt * 2.55
                    samples = anchor.paragraph.line_spacing_samples
                    recent_gap = samples[-1].spacing_pt if samples and samples[-1].page_no == p.page_no else page_gap
                    if (valid_gap or cross_page) and _wide_wrap(
                        previous, line, frame, frames[previous_index], normal_gap=recent_gap, same_page=same_page,
                    ):
                        _append_unit(anchor, line, previous_line=previous)
                        previous, previous_index = line, page_index
                        continue
            if p.in_figure:
                previous = anchor = None
                continue
            output.append(line)
            previous = anchor = line
            previous_index = page_index

    for index, line in enumerate(output):
        p = line.paragraph
        p.index = index
        if p.line_spacings_pt:
            p.line_spacing_pt = median(p.line_spacings_pt)
            p.line_spacing_rule = "estimated"
    return output


def _mark_table_continuations(result, lines_by_page):
    previous = []
    for setup, lines in zip(result.page_setups, lines_by_page, strict=True):
        height = mm_to_pt(setup.height_mm)
        tables = [line for line in lines if line.paragraph.object_kind == "table"]
        captions = [line for line in lines if line.paragraph.role == "table_caption"]
        for table in tables:
            table.is_continuation = _table_continues(table.box, height, previous, captions)
        previous = [table for table in tables if table.box.y1 >= height * .72]


def _merge_keyword_lines(lines, width):
    for index, line in enumerate(lines):
        anchor = line.paragraph
        if anchor.role not in {"keywords_cn", "keywords_en"}:
            continue
        previous = line
        for continuation in lines[index + 1:]:
            p = continuation.paragraph
            if (p.section_key != anchor.section_key or p.role != "body_text"
                    or previous.box.x1 < width * .78 or previous.box.width < width * .55
                    or not 0 < continuation.baseline - previous.baseline <= 32
                    or not -36 <= continuation.box.x0 - previous.box.x0 <= 6):
                break
            _append_unit(line, continuation)
            p.text, p.runs, p.role = "", [], "other"
            previous = continuation


def _merge_reference_lines(result, lines_by_page):
    anchor = previous = None
    right = 0
    for setup, lines in zip(result.page_setups, lines_by_page, strict=True):
        for row in _rows(lines, tolerance=2.5):
            for label, entry in zip(row, row[1:]):
                p, q = label.paragraph, entry.paragraph
                gap = entry.content_x0 - label.content_x1
                if (p.role == q.role == "reference_entry" and _REFERENCE_LABEL.fullmatch(p.text)
                        and not _REFERENCE_START.match(q.text) and 0 <= gap <= p.font_size_pt * 3.5):
                    _join_lines(label, entry)
                    q.text, q.runs, q.role = "", [], "other"
        widths = [line.box.x1 for line in lines if line.paragraph.role == "reference_entry"]
        if not widths:
            anchor = previous = None
            continue
        width = mm_to_pt(setup.width_mm)
        page_right = max(widths)
        for line_index, line in enumerate(lines):
            p = line.paragraph
            if not p.text and not p.object_kind:
                continue
            if p.role != "reference_entry":
                anchor = previous = None
                continue
            if previous is not None and not _REFERENCE_START.match(p.text):
                first = anchor.paragraph
                size = p.font_size_pt
                indent = line.box.x0 >= anchor.box.x0 + 4
                same_column = abs(line.box.x0 - anchor.box.x0) <= size * 5
                full_line = previous.box.width >= width * .55 and previous.box.x1 >= right - size * 1.5
                cross_page = p.page_no == previous.paragraph.page_no + 1 and line_index == 0
                close = 0 < line.baseline - previous.baseline <= max(29, size * 2.5)
                separate_entry = not indent and (_AUTHOR_START.match(p.text)
                                                   or _TYPE_MARKER.search(p.text) and _TYPE_MARKER.search(first.text))
                if same_column and (cross_page or close) and not separate_entry and (indent or full_line):
                    # Keep the first source line as the reference's location.
                    url_wrap = full_line and re.search(r"(?:https?://|www\.)\S+$", first.text)
                    separator = "" if url_wrap or HAN.search(first.text[-1:]) and HAN.match(p.text) else " "
                    _append_unit(anchor, line, previous_line=previous if close and not cross_page else None,
                                 separator=separator)
                    p.text, p.runs, p.role = "", [], "other"
                    previous, right = line, page_right
                    continue
            anchor = previous = line
            right = page_right


def _assign_headers(result):
    headers = result.headers_footers
    pending, headers.default_headers = headers.default_headers, []
    parities = dict(pdf_page_parities(range(1, result.page_count + 1), headers.page_numbers))
    for item in pending:
        (headers.odd_headers if parities[item.page_no] else headers.even_headers).append(item)


