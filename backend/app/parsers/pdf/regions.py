"""Exclusive page region adjudication (Header/Footer -> TOC -> Figure/Algorithm -> Table -> Formula -> Body)."""
import re
from statistics import median
import pymupdf

from app.parsers.utils import HAN, heading_key
from app.parsers.base import FORMULA_NUMBER, caption_parts, pdf_caption_details
from app.parsers.pdf.extract import (
    _FIGURE_SIDE_TOP_TOLERANCE,
    _SENTENCE_END,
    _TOC_LEADERS,
    _Line,
    _algorithm_blocks,
    _alignment,
    _bbox,
    _body_graphics,
    _captioned_ruled_tables,
    _horizontal_rules,
    _object_line,
    _reading_order,
    _rows,
    _set_line_style,
    _span_box,
)

REGION_PRIORITY: dict[str, int] = {
    "header_footer": 1,
    "toc": 2,
    "algorithm": 3,
    "figure": 4,
    "table": 5,
    "formula": 6,
    "body": 7,
}


def lock_region_owner(line: _Line, owner: str) -> bool:
    """Assign exclusive region_owner if unassigned or higher priority; never downgrade."""
    current = line.region_owner
    if current is not None and REGION_PRIORITY.get(current, 99) <= REGION_PRIORITY.get(owner, 99):
        return False
    line.region_owner = owner
    return True


def is_locked_by_higher_region(line: _Line, candidate_owner: str) -> bool:
    current = line.region_owner
    if current is None:
        return False
    return REGION_PRIORITY.get(current, 99) < REGION_PRIORITY.get(candidate_owner, 99)


def _formula_units(lines, image_boxes, page_no, width):
    labels = [line for line in lines if not line.paragraph.in_table and FORMULA_NUMBER.fullmatch(line.paragraph.text)]
    fragments = [line for line in lines if line.paragraph.role == "equation_fragment"]
    used_lines, used_images, formulas = set(), set(), []

    def nearby(a, b):
        return max(a.y0 - b.y1, b.y0 - a.y1, 0)

    for label in labels:
        images = [i for i, box in enumerate(image_boxes) if (
            i not in used_images and 8 <= box.width <= width * .68 and 4 <= box.height <= 65
            and nearby(box, label.box) <= 19 and box.x0 <= label.box.x0 + 8
        )]
        parts = [line for line in fragments if id(line) not in used_lines and nearby(line.box, label.box) <= 15]
        if not (images or parts or re.search(r"[.．—–-]", label.paragraph.text)):
            continue
        boxes = [label.box, *(image_boxes[i] for i in images), *(line.box for line in parts)]
        formulas.append(_object_line(page_no, "formula", _span_box(boxes), width,
                                     text=label.paragraph.text, has_image=bool(images)))
        used_images.update(images)
        used_lines.update(id(line) for line in [label, *parts])

    group = []
    for line in lines:
        if id(line) in used_lines:
            continue
        if line.paragraph.role == "equation_fragment":
            if group and (nearby(group[-1].box, line.box) > 12
                          or line.baseline - group[0].baseline > 39):
                formulas.append(_fragment_formula(group, page_no, width))
                group = []
            group.append(line)
            used_lines.add(id(line))
        elif group and line.baseline - group[-1].baseline > 10:
            formulas.append(_fragment_formula(group, page_no, width))
            group = []
    if group:
        formulas.append(_fragment_formula(group, page_no, width))
    return ([line for line in lines if id(line) not in used_lines] + formulas,
            [box for i, box in enumerate(image_boxes) if i not in used_images])


def _fragment_formula(lines, page_no, width):
    ordered = _reading_order(lines)
    unit = _object_line(page_no, "formula", _span_box([line.box for line in ordered]), width,
                        text=" ".join(line.paragraph.text for line in ordered))
    unit.paragraph.runs = [run for line in ordered for run in line.paragraph.runs]
    return unit


def _caption_near(box, caption, *, below, max_gap):
    gap = caption.baseline - box.y1 if below else box.y0 - caption.box.y1
    return (-12 <= gap <= max_gap
            and max(box.x0 - caption.box.x1, caption.box.x0 - box.x1, 0) <= 15)


def _prose_between(lines, start, end, width, *, exclude=None):
    return any(start < line.baseline < end and line.box.width >= width * .50
               and line.paragraph.font_size_pt > 10.5 and not line.paragraph.in_table
               and (exclude is None or not exclude.contains(line.box))
               and not caption_parts(line.paragraph.text, pdf=True) for line in lines if line.paragraph.text)


def _contains_vector_candidate(outer, inner):
    area = inner.box.get_area()
    return ((outer.vector or inner.vector) and outer.box.get_area() >= area
            and (outer.box & inner.box).get_area() >= area * .85)


def _combine_subfigures(figures, lines, width):
    captions = [(line, details[1]) for line in lines
                if not line.paragraph.in_table
                and (details := pdf_caption_details(line.paragraph.text)) and details[0] == "figure"]
    remaining = sorted(figures, key=lambda item: (item.box.y0, item.box.x0))
    combined = []
    while remaining:
        first = remaining.pop(0)
        for second in remaining[:]:
            if _contains_vector_candidate(first, second) or _contains_vector_candidate(second, first):
                continue
            a, b = first.box, second.box
            vertical = min(a.y1, b.y1) - max(a.y0, b.y0)
            gap = max(a.x0 - b.x1, b.x0 - a.x1)
            upper, lower = sorted((a, b), key=lambda box: box.y0)
            vertical_gap = lower.y0 - upper.y1
            separates = (_prose_between(lines, upper.y1, lower.y0, width)
                         or any(upper.y1 - 10 <= caption.baseline < lower.y0 for caption, _ in captions))
            sliced = (max(abs(a.x0 - b.x0), abs(a.x1 - b.x1)) <= 8 and -3 <= vertical_gap <= 5
                      and not separates)
            horizontal = vertical >= min(a.height, b.height) * .58 and -4 <= gap <= width * .17
            area = a | b
            labels = {number for caption, number in captions if (
                _caption_near(area, caption, below=True, max_gap=75)
                and area.x0 - 12 <= (caption.box.x0 + caption.box.x1) / 2 <= area.x1 + 12
            )}
            vector_blocks = (
                first.vector and second.vector and gap <= width * .10 and vertical_gap <= 105
                and not separates
            )
            if not (sliced or (len(labels) == 1 and (horizontal or vector_blocks))):
                continue
            first.box = area
            first.content_x0, first.content_x1 = area.x0, area.x1
            first.paragraph.bbox = _bbox(area)
            first.subfigure_count += second.subfigure_count
            first.vector = first.vector and second.vector
            remaining.remove(second)
        combined.append(first)
    kept = []
    for figure in sorted(combined, key=lambda item: item.box.get_area(), reverse=True):
        if not any(_contains_vector_candidate(parent, figure) for parent in kept):
            kept.append(figure)
    return _reading_order(kept)


def _is_drawing_container(page, box, paths, lines, tables, images):
    """Recognize enclosing strokes on a page layout, including broken-up PDF paths."""
    contains_table = any((box & table.box).get_area() >= table.box.get_area() * .5 for table in tables)
    if not contains_table and (box.width < page.rect.width * .35 or box.height < page.rect.height * .15):
        return False
    edges = [0.0] * 4
    for path in paths:
        if path["type"] != "s" and not (path["type"] == "fs" and min(path.get("fill") or (0,)) >= .98):
            continue
        for item in path["items"]:
            if item[0] == "re":
                rect = item[1] * page.rotation_matrix
                if all(abs(a - b) <= 3 for a, b in zip(rect, box)):
                    edges = [box.width, box.width, box.height, box.height]
                    break
            if item[0] != "l":
                continue
            start, end = (point * page.rotation_matrix for point in item[1:])
            if abs(start.y - end.y) <= 2:
                extent = max(0, min(max(start.x, end.x), box.x1) - max(min(start.x, end.x), box.x0))
                for index, y in enumerate((box.y0, box.y1)):
                    if abs(start.y - y) <= 3:
                        edges[index] += extent
            if abs(start.x - end.x) <= 2:
                extent = max(0, min(max(start.y, end.y), box.y1) - max(min(start.y, end.y), box.y0))
                for index, x in enumerate((box.x0, box.x1), start=2):
                    if abs(start.x - x) <= 3:
                        edges[index] += extent
        if all(edge >= extent * .62 for edge, extent in zip(edges, (box.width, box.width, box.height, box.height))):
            break
    else:
        return False

    if contains_table:
        return True
    if any((box & image.box).get_area() >= image.box.get_area() * .9
           and image.box.get_area() <= box.get_area() * .75 for image in images):
        return True
    prose = [line for line in lines if not line.paragraph.object_kind and len(line.paragraph.text) >= 12
             and (line.box & box).get_area() >= line.box.get_area() * .75]
    if sum(line.box.width >= box.width * .38 for line in prose) >= 4:
        return True
    # A form can be laid out as several narrow fields on each row.
    return sum(len(row) >= 2 for row in _rows(prose, 4.5)) >= 4


def _table_continues(box, height, previous, captions):
    return (box.y0 <= height * .26 and not any(_caption_near(box, line, below=False, max_gap=65) for line in captions)
            and any(max(abs(box.x0 - other.box.x0), abs(box.x1 - other.box.x1)) <= 10 for other in previous))


def _grid_is_table(page, unit, paths, clusters, lines, table_captions, figure_captions):
    box = unit.box
    anchored = any(_caption_near(box, line, below=False, max_gap=65) for line in table_captions)
    if anchored:
        return True
    if any(_caption_near(box, line, below=True, max_gap=58) for line in figure_captions):
        return False
    contents = [line for line in lines if box.contains((line.box.tl + line.box.br) * .5)]
    filled = [line.box for line in contents if len(re.sub(r"[^\w]|_", "", line.paragraph.text)) >= 2]
    populated = sum(any((cell & text).get_area() >= text.get_area() * .5 for text in filled)
                    for cell in unit.table_cells)
    if populated * 2 < len(unit.table_cells):
        if box.width < page.rect.width * .55:
            return False
        # Wide questionnaires can have one phrase and several single-digit cells in each row.
        phrases = [line.box for line in contents if len(HAN.findall(line.paragraph.text)) >= 4
                   or len(re.findall(r"[A-Za-z]{2,}", line.paragraph.text)) >= 3]
        phrase_rows = {round(cell.y0) for cell in unit.table_cells
                       if any((cell & text).get_area() >= text.get_area() * .5 for text in phrases)}
        if len(phrase_rows) < 2:
            return False
    graphic_points = []
    for path in paths:
        for item in path["items"]:
            if item[0] not in {"l", "c"}:
                continue
            points = [point * page.rotation_matrix for point in item[1:]]
            xs, ys = [p.x for p in points], [p.y for p in points]
            if max(xs) - min(xs) >= 2 and max(ys) - min(ys) >= 2:
                graphic_points.append(pymupdf.Point(sum(xs) / len(xs), sum(ys) / len(ys)))
    if any(box.contains(point) for point in graphic_points):
        return False
    return not any(
        cluster.get_area() >= box.get_area() * 1.55
        and (cluster & box).get_area() >= box.get_area() * .9
        and (any(cluster.contains(point) for point in graphic_points)
             or not _is_drawing_container(page, cluster, paths, lines, [unit], []))
        for cluster in clusters
    )


def _inline_formula(box, lines, figure_captions):
    if (box.height > 36 or box.width > 120
            or any(_caption_near(box, caption, below=True, max_gap=42) for caption in figure_captions)):
        return False
    neighbors = [line for line in lines if len(line.paragraph.text) >= 5 and not line.paragraph.object_kind
                 and not line.paragraph.in_table
                 and line.paragraph.font_size_pt >= 10.5 and not caption_parts(line.paragraph.text, pdf=True)]
    if any(box.y0 - 4 <= line.baseline <= box.y1 + 5
           and 0 <= max(line.box.x0 - box.x1, box.x0 - line.box.x1) <= line.paragraph.font_size_pt * 1.7
           for line in neighbors):
        return True
    above = any(0 <= box.y0 - line.baseline <= 35 and line.box.x0 - 8 <= box.x0 <= line.box.x1
                for line in neighbors)
    below = any(0 <= line.baseline - box.y1 <= 35 and line.box.x0 - 8 <= box.x0 <= line.box.x1
                for line in neighbors)
    return above and below


def _detect_tables(page, lines, paths, clusters, previous_tables):
    # Recognize table cells before grouping equations; data cells may use LaTeX math fonts.
    width, height = page.rect.width, page.rect.height
    page_no = page.number + 1
    table_captions, figure_captions = [], []
    for line in lines:
        if parts := caption_parts(line.paragraph.text, pdf=True):
            (table_captions if parts[0] == "table" else figure_captions).append(line)
    tables = []
    algorithms = []
    if paths:
        rules = [path for path in paths if path["type"] != "f"
                 or min(path["rect"].width, path["rect"].height) <= 2]
        horizontal_rules = _horizontal_rules(page, rules)
        algorithms = _algorithm_blocks(lines, horizontal_rules)
        horizontal_rules = [(y, left, right) for y, left, right in horizontal_rules
                            if not any(box.y0 <= y <= box.y1 and box.x0 <= left + 9 and right <= box.x1 + 9
                                       for box in algorithms)]
        if rules:
            for table in page.find_tables(paths=rules, use_layout=False).tables:
                if table.col_count >= 2:
                    box = pymupdf.Rect(table.bbox) * page.rotation_matrix
                    if _inside_algorithms(box, algorithms):
                        continue
                    continued = _table_continues(box, height, previous_tables, table_captions)
                    if table.row_count < 2 and not continued:
                        continue
                    unit = _object_line(page_no, "table", box, width)
                    unit.table_cells = tuple(pymupdf.Rect(cell) * page.rotation_matrix
                                             for cell in table.cells if cell)
                    unit.columns = tuple(sorted({round(cell.x0) for cell in unit.table_cells}))
                    if continued or _grid_is_table(page, unit, paths, clusters, lines, table_captions, figure_captions):
                        unit.is_continuation = continued
                        tables.append(unit)
        for box, columns in _captioned_ruled_tables(lines, horizontal_rules):
            if not any((other.box & box).get_area() >= box.get_area() * .5 for other in tables):
                unit = _object_line(page_no, "table", box, width)
                unit.columns = columns
                tables.append(unit)
    for line in lines:
        area = line.box.get_area()
        if not area or line.paragraph.object_kind or line.paragraph.unit_kind == "underline_row":
            continue
        caption = caption_parts(line.paragraph.text, pdf=True)
        table = next((table for table in tables if (
            (table.box.contains(line.box) and (
                table.box.y0 + 1 < line.baseline < table.box.y1 - 1
                or any(cell.contains(line.box) for cell in table.table_cells)
            ))
            or (not caption and (table.box & line.box).get_area() >= area * .75)
        )), None)
        if table:
            line.paragraph.in_table = True
            table.inner_texts.append(line.paragraph.text)

    return tables, algorithms


def _inside_algorithms(box, algorithms):
    return any((box & block).get_area() >= box.get_area() * .85 for block in algorithms)


def _side_label_gap(line, figure):
    p = line.paragraph
    box = figure.box
    gap = max(box.x0 - line.box.x1, line.box.x0 - box.x1)
    if (0 <= gap <= 75 and box.y0 - _FIGURE_SIDE_TOP_TOLERANCE <= line.baseline <= box.y1 + 15
            and p.role == "other" and p.font_size_pt <= 10.5 and line.box.width < 150
            and not _SENTENCE_END.search(p.text) and not heading_key(p.text)):
        return gap
    return None


def _top_label_gap(line, figure, page_width):
    if not figure.vector:
        return None
    p = line.paragraph
    box = figure.box
    vgap = box.y0 - line.box.y1
    if (0 <= vgap <= 22 and line.box.x0 >= page_width * .22
            and line.box.x1 >= box.x0 - 12 and line.box.x0 <= box.x1 + 12
            and p.role == "other" and p.font_size_pt <= 10.0 and line.box.width < 150
            and len(p.text) <= 24 and not _SENTENCE_END.search(p.text)
            and not heading_key(p.text) and not caption_parts(p.text, pdf=True)):
        return vgap
    return None


def _objects(page, lines, image_boxes, paths, clusters, tables, algorithms):
    width, height = page.rect.width, page.rect.height
    page_no = page.number + 1
    figures = []
    figure_captions = [line for line in lines if not line.paragraph.in_table
                       and (parts := caption_parts(line.paragraph.text, pdf=True)) and parts[0] == "figure"]
    inline = []
    for box in image_boxes:
        if not (22 <= box.width < width * .98 and 22 <= box.height < height * .9 and _body_graphics(box, width, height)):
            continue
        if any((other.box & box).get_area() >= max(other.box.get_area(), box.get_area()) * .85 for other in figures):
            continue
        if _inline_formula(box, lines, figure_captions):
            inline.append(_object_line(page_no, "formula", box, width, has_image=True))
            continue
        figures.append(_object_line(page_no, "figure", box, width, has_image=True))
    formulas = [line.box for line in lines if line.paragraph.object_kind == "formula"]
    for box in clusters:
        if (box.width >= 28 and box.height >= 28 and _body_graphics(box, width, height)
                and not _inside_algorithms(box, algorithms)
                and not any((image & box).get_area() >= box.get_area() * .8 for image in image_boxes)
                and not any((formula & box).get_area() >= box.get_area() * .75 for formula in formulas)
                and not any((table.box & box).get_area() >= box.get_area() * .5 for table in tables)
                and not _is_drawing_container(page, box, paths, lines, tables,
                                              [figure for figure in figures if not figure.vector])):
            unit = _object_line(page_no, "figure", box, width, has_image=True)
            unit.vector = True
            figures.append(unit)
    possible_inner_text = [line for line in lines if line.box.get_area() and not (
        line.paragraph.in_table or line.paragraph.object_kind or line.paragraph.unit_kind == "underline_row"
        or caption_parts(line.paragraph.text, pdf=True)
    )]
    figures = _combine_subfigures(figures, lines, width)
    # Exclusive detection: any formula/inline-formula inside a figure or table belongs to that container, not as a standalone formula.
    def _contained_in_object(box):
        area = box.get_area()
        if area <= 0:
            return False
        for fig in figures:
            padded = pymupdf.Rect(fig.box.x0 - 6, fig.box.y0 - 6, fig.box.x1 + 6, fig.box.y1 + 6)
            if (padded & box).get_area() >= area * 0.4:
                return True
        for tbl in tables:
            padded = pymupdf.Rect(tbl.box.x0 - 3, tbl.box.y0 - 3, tbl.box.x1 + 3, tbl.box.y1 + 3)
            if (padded & box).get_area() >= area * 0.4:
                return True
        return False

    for fig in figures:
        lock_region_owner(fig, "figure")
    for tbl in tables:
        lock_region_owner(tbl, "table")
    lines = [line for line in lines if not (line.paragraph.object_kind == "formula" and (is_locked_by_higher_region(line, "formula") or _contained_in_object(line.box)))]
    inline = [line for line in inline if not _contained_in_object(line.box)]
    prose_nearby = {}
    for line in possible_inner_text:
        area = line.box.get_area()
        p = line.paragraph
        figure = next((fig for fig in figures if (
            (pymupdf.Rect(fig.box.x0 - 3, fig.box.y0 - 3, fig.box.x1 + 3, fig.box.y1 + 3) & line.box)
            .get_area() >= area * .5
            or fig.vector and p.font_size_pt <= 10.5 and len(p.text) <= 36 and not _SENTENCE_END.search(p.text)
            and (pymupdf.Rect(fig.box.x0 - 14, fig.box.y0 - 14, fig.box.x1 + 14, fig.box.y1 + 14) & line.box)
            .get_area() >= area * .65
        )), None)
        if figure is None:
            candidates = []
            for candidate in figures:
                gap = _side_label_gap(line, candidate)
                if gap is None:
                    gap = _top_label_gap(line, candidate, width)
                if gap is None:
                    continue
                key = id(candidate)
                box = candidate.box
                if key not in prose_nearby:
                    prose_nearby[key] = _prose_between(lines, box.y0 - _FIGURE_SIDE_TOP_TOLERANCE,
                                                      box.y1 + 15, width, exclude=box)
                if not prose_nearby[key]:
                    candidates.append((gap, abs(line.baseline - (box.y0 + box.y1) / 2), candidate))
            if candidates:
                figure = min(candidates, key=lambda item: item[:2])[2]
        if figure:
            lock_region_owner(line, "figure")
            line.paragraph.in_figure = True
            line.figure_owner = figure
    return _reading_order(lines + tables + figures + inline)


