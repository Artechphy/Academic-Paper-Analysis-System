"""Extract PDF text and estimate layout from observed page geometry."""
from collections import Counter, defaultdict
from dataclasses import dataclass, field
import re
from statistics import median

import pymupdf

from app.parsers.utils import (
    FONT_FAMILIES, HAN, chapter_number, heading_key, heading_level, mm_to_pt, normalize_font_name, page_number_format,
    pdf_page_parities, pt_to_mm,
)
from app.parsers.base import (
    BaseParser, CAPABILITIES, COVER_LABEL, DocumentSource, FORMULA_NUMBER, ParseError, bilingual_captions,
    caption_parts, classify_document, dominant_run, pdf_caption_details, read_source, summarize_document,
)
from app.schemas.ir import DocumentIR, HeaderItemIR, LineSpacingSampleIR, PageNumberIR, PageSetupIR, ParagraphIR, TextRunIR


@dataclass
class _Line:
    box: pymupdf.Rect
    baseline: float
    paragraph: ParagraphIR
    content_x0: float | None = None
    content_x1: float | None = None
    run_baselines: list[float] = field(default_factory=list)
    glyphs: list[tuple[str, pymupdf.Rect | None]] = field(default_factory=list)
    inner_texts: list[str] = field(default_factory=list)
    columns: tuple[float, ...] = ()
    table_cells: tuple[pymupdf.Rect, ...] = ()
    subfigure_count: int = 1
    is_continuation: bool = False
    vector: bool = False
    figure_owner: "_Line | None" = field(default=None, repr=False)

    region_owner: str | None = None
    def __post_init__(self):
        self.content_x0 = self.box.x0 if self.content_x0 is None else self.content_x0
        self.content_x1 = self.box.x1 if self.content_x1 is None else self.content_x1


_SUBSET_PREFIX = re.compile(r"^[A-Z]{6}\+")
_MAIN_SECTIONS = {"introduction", "body", "conclusion"}
_REFERENCE_START = re.compile(r"^\s*(?:[\[［]\s*\d+\s*[\]］]|\d{1,4}[)）、]|\d{1,3}\.\s+)")
_AUTHOR_START = re.compile(r"^(?:[A-Z][A-Za-z'-]+,\s+[A-Z]|[\u3400-\u9fff]{2,5}[.,．，、].*(?:\d{4}|\[[A-Z]))")
_TYPE_MARKER = re.compile(r"\[[A-Z]+(?:/[A-Z]+)?\]")
_TOC_LEADERS = re.compile(r"(?:[.．…·]\s*){3,}(?:\d+|[IVXLCDMⅠ-ⅿ]+)?\s*$", re.I)
_SCRIPT_MARK = re.compile(r"(?:\[\s*\d+(?:\s*[-–,，]\s*\d+)*\s*\]|[①-⑳])")
_UNDERLINE = re.compile(r"[_＿]{2,}")
_FORM_SECTIONS = {"declaration", "defense_signature"}
_MATH_FONTS = {"symbol", "symbolmt", "symboltigerexpert", "mt_extra", "cambriamath"}
_MATH_FACE = re.compile(r"(?:(?:cmmi|cmsy|cmex|msam|msbm|txmi|txsy)\d*(?:identity[hv])?"
                        r"|newtxmath\w*|texgyretermes(?:x)?math\w*|latinmodernmath\w*)$")
_LATEX_ROMAN_FACE = re.compile(r"(?:cmr|lmr)\d*(?:identity[hv])?$")
_REFERENCE_LABEL = re.compile(r"[\[［]\s*\d+\s*[\]］]")
_NONWHITE_SAMPLE = bytes(int(value < 245) for value in range(256))
_SENTENCE_END = re.compile(r"[。！？!?；;.]\s*[”’」』）)]*$")
_PROSE_SENTENCE_END = re.compile(r"[。．.!?！？][”’」』）)\s]*$")
_FIGURE_SIDE_TOP_TOLERANCE = 30
_NEW_PARAGRAPH = re.compile(r"^(?:此外|其次|综上|总之|另一方面|本文|本节|Moreover\b|In conclusion\b)", re.I)
_LIST_START = re.compile(r"^(?:[（(][一二三四五六七八九十\d]+[）)]|[一二三四五六七八九十]+、|\d+[.)、]\s*|[•●▪])")
_SIGNATURE_LABEL = re.compile(r"[^。；：:_＿]{0,28}?(?:签\s*名|签\s*字)[）)]?\s*[:：]?")
_ALGORITHM_TITLE = re.compile(r"^(?:算法|Algorithm)\s*[\dA-Za-z.-]+", re.I)
_ALGORITHM_STEP = re.compile(r"^(?:输入|输出|(?:Input|Output)\b|\d+\s*[:：])", re.I)


def _font_aliases(page, cache):
    aliases = {}
    for xref, _, _, base_name, *_ in page.get_fonts():
        name = _SUBSET_PREFIX.sub("", base_name)
        if not xref or normalize_font_name(name) in FONT_FAMILIES:
            continue
        if xref not in cache:
            pdf = page.parent
            kind, descendants = pdf.xref_get_key(xref, "DescendantFonts")
            descendant = re.match(r"\[\s*(\d+)\s+\d+\s+R", descendants) if kind == "array" else None
            font_xref = int(descendant[1]) if descendant else xref
            kind, descriptor = pdf.xref_get_key(font_xref, "FontDescriptor")
            descriptor_xref = int(descriptor.split()[0]) if kind == "xref" else None
            # xref_get_key decodes PDF strings and name escapes.
            fields = [pdf.xref_get_key(descriptor_xref, key)[1] if descriptor_xref else
                      pdf.xref_get_key(font_xref, f"FontDescriptor/{key}")[1]
                      for key in ("FontName", "FontFamily")]
            cache[xref] = next((family for field in fields
                                if (family := normalize_font_name(field.removeprefix("/"))) in FONT_FAMILIES), None)
        if cache[xref]:
            aliases[name] = cache[xref]
    return aliases


def _alignment(box, width, *, center=None, tolerance=None):
    center = width / 2 if center is None else center
    tolerance = max(7, width * .017) if tolerance is None else tolerance
    middle = (box.x0 + box.x1) / 2
    if abs(middle - center) <= tolerance or (
        abs(center - width / 2) <= width * .05 and abs(middle - width / 2) <= tolerance
    ):
        return "center"
    if box.x0 > width * .55 and box.x1 > width * .8:
        return "right"
    return "left"


def _stroke_origins(page):
    painted = set()
    stroked = set()
    for trace in page.get_texttrace():
        if trace["type"] not in {0, 1} or not trace["chars"]:
            continue
        key = (trace["font"], *(round(value, 1) for value in trace["chars"][0][2]))
        if trace["type"] == 0:
            painted.add(key)
        elif trace["linewidth"] and trace["linewidth"] >= .12:
            stroked.add(key)
    return painted & stroked


def _set_line_style(paragraph):
    runs = [run for run in paragraph.runs if not run.is_script] or paragraph.runs
    main = dominant_run([run for run in runs if HAN.search(run.text)] or runs)
    latin = dominant_run([run for run in runs if run.font_name_latin and not HAN.search(run.text)])
    paragraph.font_name = main.font_name
    paragraph.font_size_pt = main.font_size_pt
    paragraph.bold = main.bold
    paragraph.font_name_latin = latin.font_name_latin if latin else main.font_name_latin


def _bbox(box):
    return tuple(round(value, 2) for value in box)


def _join_lines(anchor, line, *, separator=" "):
    first, second = anchor.paragraph, line.paragraph
    first.text += separator + second.text
    first.runs.extend(second.runs)
    anchor.box |= line.box
    anchor.content_x0 = min(anchor.content_x0, line.content_x0)
    anchor.content_x1 = max(anchor.content_x1, line.content_x1)
    anchor.glyphs.extend((char, None) for char in separator)
    anchor.glyphs.extend(line.glyphs)
    anchor.run_baselines.extend(line.run_baselines)
    first.bbox = _bbox(anchor.box)
    _set_line_style(first)


def _span_box(boxes):
    bounds = pymupdf.Rect(boxes[0])
    for box in boxes[1:]:
        bounds |= box
    return bounds


def _flag_scripts(line):
    p = line.paragraph
    if len(p.runs) < 2:
        return
    main = max((i for i, run in enumerate(p.runs) if not run.is_script and not _SCRIPT_MARK.fullmatch(run.text.strip())),
               key=lambda i: p.runs[i].font_size_pt, default=0)
    main_size, baseline = p.runs[main].font_size_pt, line.run_baselines[main]
    for run, y in zip(p.runs, line.run_baselines, strict=True):
        small_shifted = run.font_size_pt <= main_size * .78 and abs(y - baseline) >= main_size * .10
        run.is_script |= small_shifted or bool(_SCRIPT_MARK.fullmatch(run.text.strip()))
    line.baseline = baseline
    _set_line_style(p)


def _math_font(name):
    return name in _MATH_FONTS or bool(_MATH_FACE.fullmatch((name or "").replace("_", "")))


def _lines(page, aliases=None):
    width = page.rect.width
    # MuPDF text/graphics coordinates are in the unrotated page coordinate system.
    rotation = page.rotation_matrix
    strokes = _stroke_origins(page)
    fonts = {}
    result = []
    blocks = page.get_text("rawdict", flags=pymupdf.TEXTFLAGS_RAWDICT & ~pymupdf.TEXT_PRESERVE_IMAGES)["blocks"]
    for block in blocks:
        for line in block.get("lines", ()):
            runs, glyphs, baselines = [], [], []
            for span in line["spans"]:
                characters = span["chars"]
                text = "".join(char["c"] for char in characters)
                span_glyphs = [(char["c"], pymupdf.Rect(char["bbox"]) * rotation if not char["c"].isspace() else None)
                               for char in characters]
                glyphs.extend(span_glyphs)
                if not text.strip():
                    if runs:
                        runs[-1].text += text
                    continue
                name = _SUBSET_PREFIX.sub("", span["font"])
                if name not in fonts:
                    fonts[name] = (aliases or {}).get(name) or normalize_font_name(name)
                font = fonts[name]
                key = (span["font"], *(round(value, 1) for value in span["origin"]))
                bold = bool(span["flags"] & pymupdf.TEXT_FONT_BOLD
                            or re.search(r"bold|heavy|black|demi", span["font"], re.I) or key in strokes)
                run_boxes = [box for _, box in span_glyphs if box is not None and not box.is_empty]
                runs.append(TextRunIR(
                    text=text, font_name=font, font_name_latin=font if re.search(r"[A-Za-z]", text) else None,
                    font_size_pt=span["size"], bold=bold,
                    is_script=_math_font(font) or bool(span["flags"] & pymupdf.TEXT_FONT_SUPERSCRIPT),
                    page_no=page.number + 1, bbox=_bbox(_span_box(run_boxes)) if run_boxes else None,
                ))
                baselines.append((pymupdf.Point(span["origin"]) * rotation).y)
            boxes = [box for _, box in glyphs if box is not None and not box.is_empty]
            if not runs or not boxes:
                continue
            box = _span_box(boxes)
            trim = len(glyphs)
            first = next(i for i, (char, _) in enumerate(glyphs) if not char.isspace())
            while trim and glyphs[trim - 1][0].isspace():
                trim -= 1
            glyphs = glyphs[first:trim]
            text = "".join(char for char, _ in glyphs)
            number = FORMULA_NUMBER.search(text)
            formula = number and re.search(r"[=∑∫≈≤≥]", text[:number.start()])
            paragraph = ParagraphIR(
                index=0, page_no=page.number + 1, text=text, bbox=_bbox(box), alignment=_alignment(box, width),
                runs=runs, object_kind="formula" if formula else None,
            )
            _set_line_style(paragraph)
            unit = _Line(box, baselines[0], paragraph, run_baselines=baselines, glyphs=glyphs)
            _flag_scripts(unit)
            result.append(unit)
    return _join_line_fragments(result, width)


def _rows(lines, tolerance):
    rows = []
    for line in sorted(lines, key=lambda item: item.baseline):
        if rows and line.baseline - rows[-1][0].baseline <= tolerance:
            rows[-1].append(line)
        else:
            rows.append([line])
    return [sorted(row, key=lambda item: item.content_x0) for row in rows]


def _reading_order(lines):
    return [line for row in _rows(lines, tolerance=4.0) for line in row]


def _join_line_fragments(lines, width):
    result = []
    for row in _rows(lines, 1):
        previous = None
        for line in row:
            if previous:
                first, second = previous.paragraph, line.paragraph
                gap = line.content_x0 - previous.content_x1
                if first.text == second.text and abs(line.content_x0 - previous.content_x0) < 1:
                    continue
                if -1 <= gap <= max(first.font_size_pt, second.font_size_pt) * 1.05 and not (
                    first.object_kind or second.object_kind
                ):
                    _join_lines(previous, line, separator=" " if gap > 1 else "")
                    previous.paragraph.alignment = _alignment(previous.box, width)
                    continue
            result.append(line)
            previous = line

    # MuPDF can emit a raised or lowered inline run in its own line/block.
    removed = set()
    for line in result:
        p = line.paragraph
        if p.object_kind or len(p.text) > 15 or p.font_size_pt > 10.5 or p.text[0] in "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳":
            continue
        candidates = [other for other in result if (
            other is not line and not other.paragraph.object_kind and len(other.paragraph.text) >= 4
            and p.font_size_pt <= other.paragraph.font_size_pt * .78
            and 1.3 <= abs(other.baseline - line.baseline) <= other.paragraph.font_size_pt * .70
            and min(abs(other.content_x0 - line.content_x1), abs(other.content_x1 - line.content_x0)) <= 9
        )]
        if not candidates:
            continue
        anchor = min(candidates, key=lambda other: min(abs(other.content_x0 - line.content_x1),
                                                       abs(other.content_x1 - line.content_x0)))
        for run in p.runs:
            run.is_script = True
        if line.content_x0 < anchor.content_x0:
            anchor.paragraph.runs[:0] = p.runs
            anchor.paragraph.text = p.text + anchor.paragraph.text
            anchor.glyphs[:0] = line.glyphs
            anchor.run_baselines[:0] = line.run_baselines
            anchor.box |= line.box
            anchor.content_x0 = min(anchor.content_x0, line.content_x0)
            anchor.paragraph.bbox = _bbox(anchor.box)
        else:
            _join_lines(anchor, line, separator="")
        removed.add(id(line))
    return _reading_order(line for line in result if id(line) not in removed)


def _frame(lines, width, height):
    prose = [line for line in lines if (width * .55 <= line.content_x1 - line.content_x0 <= width * .88
             and height * .094 <= line.baseline <= height * .90 and 10.5 <= line.paragraph.font_size_pt <= 16
             and not caption_parts(line.paragraph.text, pdf=True))]
    if not prose:
        return (width * .14, width * .86), width / 2
    left = sorted(line.content_x0 for line in prose)
    right = sorted(line.content_x1 for line in prose)
    offset = len(prose) // 10
    frame = (left[offset], right[-1 - offset])
    return frame, sum(frame) / 2 if len(prose) >= 2 else width / 2


def _body_graphics(box, width, height):
    is_page_frame = (box.width >= width * .84 and box.height >= height * .72
                     and box.y0 <= height * .12 and box.y1 >= height * .88)
    return box.y1 > height * .083 and box.y0 < height * .92 and not is_page_frame


def _drawing_paths(page, drawings):
    width, height = page.rect.width, page.rect.height
    for path in drawings:
        box = path["rect"] * page.rotation_matrix
        if not _body_graphics(box, width, height):
            continue
        fill = path.get("fill")
        if path["type"] == "f" and fill is not None and min(fill) >= .98:
            # Word/PDF converters often paint a white box behind every text line.
            continue
        yield path


def _horizontal_rules(page, paths):
    rows = defaultdict(list)
    for path in paths:
        box = path["rect"] * page.rotation_matrix
        if box.height <= 2:
            boxes = [box]
        else:
            boxes = [rect * page.rotation_matrix for item in path["items"] if (rect := _rule_rectangle(item)) is not None]
        for box in boxes:
            if box.height <= 2 and box.width >= 4:
                rows[round((box.y0 + box.y1) / 2)].append(box)
    # Some producers emit a separate filled strip for each cell in the same horizontal rule.
    return [
        (y, min(box.x0 for box in boxes), max(box.x1 for box in boxes))
        for y, boxes in sorted(rows.items())
        if sum(box.width for box in boxes) >= page.rect.width * .32
    ]


def _algorithm_blocks(lines, rules):
    blocks = []
    for index, (top, left, right) in enumerate(rules):
        if any(box.y0 <= top <= box.y1 and box.x0 <= left + 9 and right <= box.x1 + 9 for box in blocks):
            continue
        in_columns = [line for line in lines if line.baseline > top and line.paragraph.text
                      and left - 5 <= line.box.x0 and line.box.x1 <= right + 5]
        if not in_columns:
            continue
        title = in_columns[0]
        if title.baseline - top > 32 or not _ALGORITHM_TITLE.match(title.paragraph.text):
            continue
        end, contents = None, []
        for bottom, x0, x1 in rules[index + 1:]:
            if max(abs(x0 - left), abs(x1 - right)) > 9 or bottom <= title.baseline:
                continue
            content = [line for line in in_columns[1:] if line.baseline < bottom
                       and (end is None or line.baseline > end)]
            if any(_ALGORITHM_TITLE.match(line.paragraph.text) or caption_parts(line.paragraph.text, pdf=True)
                   for line in content):
                break
            has_steps = any(_ALGORITHM_STEP.match(line.paragraph.text) for line in content)
            if end is not None:
                if not has_steps or min(line.baseline for line in content) - end > 30:
                    break
            elif not has_steps:
                continue
            end = bottom
            contents.extend(content)
        if end is not None:
            blocks.append(pymupdf.Rect(left, top, right, end))
            for line in (title, *contents):
                line.paragraph.in_table = True
    return blocks


def _captioned_ruled_tables(lines, rules):
    captions = [
        line for line in lines if (parts := caption_parts(line.paragraph.text, pdf=True)) and parts[0] == "table"
    ]
    groups = []
    for caption in captions:
        if (groups and 0 <= caption.baseline - groups[-1][-1].baseline <= 36
                and bilingual_captions(groups[-1][-1].paragraph.text, caption.paragraph.text, pdf=True)):
            groups[-1].append(caption)
        else:
            groups.append([caption])
    used = []
    for index, group in enumerate(groups):
        above_edge, below_edge = group[0].box.y0, group[-1].baseline
        lower_limit = groups[index + 1][0].box.y0 if index + 1 < len(groups) else float("inf")
        upper_limit = groups[index - 1][-1].box.y1 if index > 0 else float("-inf")
        below = [rule for rule in rules if below_edge < rule[0] < lower_limit]
        above = [rule for rule in reversed(rules) if upper_limit < rule[0] <= above_edge + 2.0]
        for available, edge in ((below, below_edge), (above, above_edge)):
            available = [(y, x0, x1) for y, x0, x1 in available if not any(
                box.y0 <= y <= box.y1 and max(abs(x0 - box.x0), abs(x1 - box.x1)) <= 9 for box in used
            )]
            if len(available) < 2 or abs(available[0][0] - edge) > 55:
                continue
            boundary, left, right = available[0]
            matching = [y for y, x0, x1 in available if max(abs(x0 - left), abs(x1 - right)) <= 9]
            # An empty band between widely spaced rules separates same-width tables.
            for gap_index, (a, b) in enumerate(zip(matching, matching[1:]), 1):
                if abs(b - a) >= 28 and not any(
                    min(a, b) < line.baseline < max(a, b) and left <= line.box.x0 < right and line.paragraph.text
                    for line in lines
                ):
                    matching = matching[:gap_index]
                    break
            if len(matching) < 2:
                continue
            top, bottom = sorted((boundary, matching[-1]))
            box = pymupdf.Rect(left, top, right, bottom)
            columns = _ruled_table_columns(lines, box)
            if len(columns) >= 2:
                used.append(box)
                yield box, columns
                break


def _ruled_table_columns(lines, box):
    inside = [line for line in lines if (box & line.box).get_area() >= line.box.get_area() * .8]
    rows = _rows(inside, tolerance=4.5)

    def starts(row_lines):
        intervals = sorted((line.content_x0, line.content_x1) for line in row_lines)
        columns = []
        edge = float("-inf")
        for x0, x1 in intervals:
            if x0 - edge >= 7:
                columns.append(x0)
            edge = max(edge, x1)
        return tuple(columns)

    columns = starts(line for row in rows for line in row)
    if len(columns) >= 2:
        return columns
    # A spanning heading may obscure the inter-column whitespace.
    repeated = Counter(tuple(round(x / 5) * 5 for x in starts(row)) for row in rows)
    return next((cols for cols, count in repeated.most_common() if len(cols) >= 2 and count >= 2), ())


def _object_line(page_no, kind, box, width, *, text="", has_image=False):
    return _Line(box, box.y0, ParagraphIR(
        index=0, page_no=page_no, text=text, bbox=_bbox(box), has_image=has_image, object_kind=kind,
        alignment=_alignment(box, width),
    ))




def _rule_rectangle(item):
    if item[0] == "l":
        start, end = item[1:]
        return pymupdf.Rect(start.x, start.y, end.x, end.y).normalize()
    if item[0] == "re":
        return item[1]
    return None


