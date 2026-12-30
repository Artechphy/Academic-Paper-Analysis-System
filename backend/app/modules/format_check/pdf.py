"""The annotated PDF of one checked version, and the report on a whole batch."""
from bisect import bisect_right
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import logging
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from uuid import UUID, uuid4

import pymupdf

from app.format_check.paper import TOC_PAGE
from app.format_check.word import OBJECT, read_word
from app.modules.format_check.service import Mode, count_note, percent, scope_note, summarize
from app.modules.workspaces.annotated_export import CACHE_MAX_BYTES, _annotated_cache_dir, _pdf_cache_dir, enforce_cache_lru
from app.parsers.base import pdf_lock
from app.parsers.latex_annotator import (
    _normalized, acquire_compile_lock, compile_annotated_pdf, convert_docx_to_pdf, latex_escape, preamble, run_xelatex,
)
from app.parsers.preview_pdf import has_preview_pdf, preview_pdf_path
from app.schemas.annotations import AnchorLocation, MarginNote

logger = logging.getLogger(__name__)
HEADER_ZONE = 70  # Points at the top and the bottom of a page where headers and page numbers stand
LAYOUT_VERSION = "10"  # Change it with the layout, so that older cached files are not used.
BEIJING = timezone(timedelta(hours=8))
MODE_LABEL = {"draft": "草稿", "final": "正式稿"}


def shown_time(value: datetime) -> str:
    return value.astimezone(BEIJING).strftime("%Y-%m-%d %H:%M")


def accuracy(summary) -> str:
    share = percent(summary["passed"], summary["checked"])
    return "没有可以计算的检查项" if share is None else f"{summary['passed']}/{summary['checked']}，{share}%"


@dataclass(frozen=True)
class CheckedPaper:
    """One version with its result, read from the database before any slow work starts."""
    student_name: str
    student_no: str | None
    version_no: int
    file_name: str
    sha256: str
    path: Path
    mode: Mode
    result_id: UUID
    checker_version: str
    finished_at: datetime
    items: list[dict]

    @property
    def digest(self):
        payload = [LAYOUT_VERSION, str(self.result_id), self.mode, self.student_name, self.student_no, self.file_name]
        return sha256(json.dumps(payload, ensure_ascii=False).encode()).hexdigest()


# Finding a paragraph on the page

HEADER_LINE = 0.1  # Words that end above this share of the page belong to its header. Body text starts at 3.0 cm, or 10.1%.


class _Pages:
    """All words of the PDF as one text, so that every match gives a page and a box."""

    def __init__(self, pdf):
        parts, self.ends, self.words, self.tops, length = [], [], [], {}, 0
        for number, page in enumerate(pdf, 1):
            for *points, word, _, _, _ in page.get_text("words", sort=True):
                if text := _normalized(word):
                    parts.append(text)
                    length += len(text)
                    self.ends.append(length)
                    self.words.append((number, pymupdf.Rect(points) * page.rotation_matrix))
            self.tops[number] = page.rect.y0 + page.rect.height * HEADER_LINE
        self.text = "".join(parts)

    def hits(self, words, low, high):
        """Every place of these words, and the same without those in a page header."""
        found, at = [], self.text.find(words, low, high)
        while at >= 0:
            found.append(at)
            at = self.text.find(words, at + 1, high)
        places = [(at, self.words[bisect_right(self.ends, at)]) for at in found]
        return found, [at for at, (page, box) in places if box.y1 > self.tops[page]]

    def box(self, start, stop):
        """Page and box of a match. When it runs over a page break, the part on the first page counts."""
        words = self.words[bisect_right(self.ends, start):bisect_right(self.ends, stop - 1) + 1]
        page, box = words[0][0], pymupdf.Rect(words[0][1])
        for number, other in words[1:]:
            if number == page:
                box |= other
        return page, list(box)

    def line(self, place):
        """The box made as wide as everything that stands beside it, such as the formula left of its number."""
        page, points = place
        box = pymupdf.Rect(points)
        for number, other in self.words:
            if number == page and min(other.y1, points[3]) - max(other.y0, points[1]) > (points[3] - points[1]) / 2:
                box |= other
        return page, list(box)


def _rising(points):
    """The longest run of (paragraph, position) pairs in which both only go up."""
    tails, tops, before = [], [], {}
    for point in points:
        place = bisect_right(tops, point[1])
        before[point] = tails[place - 1] if place else None
        tails[place:place + 1], tops[place:place + 1] = [point], [point[1]]
    chain, point = [], tails[-1] if tails else None
    while point:
        chain.append(point)
        point = before[point]
    return chain[::-1]


HEADER_STRIP = 0.12  # The part of a page, from the top, that can hold its header.


CM = 72 / 2.54
FOOTER_STRIP = 0.92  # Words that begin below this share of the page belong to its footer.


def _edge(page, part):
    """Where to mark a whole section on its first page: its header, its footer, or only the corner, never the text."""
    left, top, right, bottom = page.rect
    if part == "page":
        return [left + 0.5 * CM, top + 0.5 * CM, left + 2 * CM, top + 1.2 * CM]
    middle = (left + right) / 2
    box = (pymupdf.Rect(left + 2.6 * CM, top + 1.9 * CM, right - 2.6 * CM, top + 2.6 * CM) if part == "header"
           else pymupdf.Rect(middle - 1.5 * CM, bottom - 2.4 * CM, middle + 1.5 * CM, bottom - 1.6 * CM))
    height = page.rect.height
    words = [words for item in page.get_text("words") if (words := pymupdf.Rect(item[:4]) * page.rotation_matrix)
             and (words.y1 <= top + height * HEADER_LINE if part == "header" else words.y0 >= top + height * FOOTER_STRIP)]
    for number, other in enumerate(words):
        box = other if not number else box | other
    return list(box)


def _header_on(page, wanted):
    """The box of the page header, if it holds this text."""
    limit = page.rect.y0 + page.rect.height * HEADER_STRIP
    words = [(pymupdf.Rect(item[:4]) * page.rotation_matrix, _normalized(item[4])) for item in page.get_text("words", sort=True)]
    words = [(box, text) for box, text in words if text and box.y1 <= limit]
    # LibreOffice prints the code of some fields in front of their value.
    if wanted not in re.sub(r'styleref"[^"]*"', "", "".join(text for _, text in words)):
        return None
    box = words[0][0]
    for other, _ in words[1:]:
        box |= other
    return list(box)


def _header_place(pdf, headers, page_of, spot):
    """The first page that shows a wrong header, looked for only in the section of the Word file that has it.

    The same words can be right in one chapter and wrong in the next.
    """
    wanted = _normalized(spot["evidence"][0].removeprefix("页眉：")) if spot["evidence"] else ""
    same = {section: indexes for section, text, indexes in headers if wanted and _normalized(text) == wanted}
    part = same.get(spot.get("word_section"))
    if not part:
        return None
    if len(same) > 1:  # Only pages that surely belong to this section.
        numbers = sorted({page_of[index] for index in part if index in page_of})
    else:
        first = max((page for index, page in page_of.items() if index < min(part)), default=1)
        last = min((page for index, page in page_of.items() if index > max(part)), default=pdf.page_count)
        numbers = range(first, last + 1)
    for number in numbers:
        if box := _header_on(pdf[number - 1], wanted):
            return number, box
    return None


def locate(pdf, paragraphs: dict[int, str], spots, headers=(), sections=None) -> list[tuple[int, list[float]] | None]:
    """Page and box of each spot, or None when its place is not certain.

    A heading also stands in the table of contents, and a phrase can occur many times. So paragraphs that occur
    exactly once are fixed first, and a spot is only searched between its fixed neighbours. Words that still occur
    several times there are told apart by their order, if the pages show them as often as the paragraphs do.
    `headers` holds the section and text of each page header with the indexes of the paragraphs in that section, and
    `sections` the index of the first paragraph with words in each section.
    """
    pages = _Pages(pdf)
    texts = {index: _normalized(text.replace(OBJECT, "")) for index, text in paragraphs.items()}
    holds_formula = {index for index, text in paragraphs.items() if OBJECT in text and len(texts[index]) < 12}
    fixed = []
    for index in sorted(texts):
        start = texts[index][:60]
        if len(start) >= 12:
            position = pages.text.find(start)
            if position >= 0 and pages.text.find(start, position + 1) < 0:
                fixed.append((index, position))
    fixed = _rising(fixed)
    order, indexes = [index for index, _ in fixed], sorted(texts)
    page_of = {index: pages.box(position, position + 1)[0] for index, position in fixed}

    def search(spot):
        index = spot["paragraph_index"]
        if index is None:
            return section_place(spot)
        if spot.get("part") == "footnote":
            return note_place(spot) or search(spot | {"part": None, "evidence": []})
        body = texts.get(index)
        if not body:
            return between(index) if index in holds_formula else None
        place = bisect_right(order, index)
        known = place > 0 and order[place - 1] == index
        low = fixed[place - 1][1] if place else 0
        high = fixed[place][1] if place < len(fixed) else len(pages.text)
        window = pages.text[low:high]
        near = near_to(index)
        quote = spot["evidence"][0].strip("…") if spot["evidence"] else ""
        quotes = [_normalized(words) for words in (quote, quote.partition("：")[2])]  # Some begin with 目录： or 正文：
        quotes = [words for words in quotes if len(words) >= 4 and words in body]
        # Note marks are not in the text, and a raised citation can come out before its line. Look for a part without them.
        pieces = [body[start:start + 12] for start in range(0, min(len(body), 160) - 11, 4)]
        for words in [*quotes, body[:60], body[:24], *pieces]:
            if known and window.find(words) >= 0:
                at = low + window.find(words)
            else:
                at = only(index, words, low, high, near)
            if at is not None:
                found = pages.box(at, at + len(words))
                return pages.line(found) if index in holds_formula else found
        return None

    def section_place(spot):
        """A header by its words. Everything else about a section on the page where the section begins."""
        part, words = spot.get("part") or "header", spot["evidence"][0] if spot["evidence"] else ""
        if part == "header" and re.search(r"[^\W\d_]{2}", words.removeprefix("页眉：")):
            shown = [item for item in spot["evidence"] if item.startswith("页眉：")]  # On odd pages and on even ones
            return next(filter(None, (_header_place(pdf, headers, page_of, spot | {"evidence": [item]}) for item in shown)), None)
        first = (sections or {}).get(spot.get("word_section"))
        found = search({"paragraph_index": first, "evidence": []}) if first is not None else None
        return (found[0], _edge(pdf[found[0] - 1], part)) if found else None

    def note_place(spot):
        """The words of a footnote, which stand at the foot of the page, if they occur only once."""
        words = _normalized(spot["evidence"][0].strip("…")) if spot["evidence"] else ""
        at = pages.text.find(words) if len(words) >= 4 else -1
        return pages.box(at, at + len(words)) if at >= 0 and pages.text.find(words, at + 1) < 0 else None

    def near_to(index):
        """The paragraphs between the fixed ones around this one."""
        place = bisect_right(order, index)
        return [number for number in indexes if (not place or number >= order[place - 1]) and (place == len(fixed) or number < order[place])]

    def only(index, words, low, high, near):
        """Where these words of a paragraph stand, if that is certain."""
        at = pages.text.find(words, low, high)
        if at < 0 or pages.text.find(words, at + 1, high) < 0:
            return at if at >= 0 else None
        earlier = sum(texts[number].count(words) for number in near if number < index)
        total = sum(texts[number].count(words) for number in near)
        for hits in pages.hits(words, low, high):
            if len(hits) == total:
                return hits[earlier]
        return None

    def between(index):
        """The place of a formula without a number, or of a picture: what stands between the words before it and after it."""
        ends = []
        for step in (-1, 1):
            number = index + step
            while number in texts and not texts[number] and number not in holds_formula:
                number += step  # An empty line
            words = texts.get(number, "")[-24:] if step < 0 else texts.get(number, "")[:24]
            if len(words) < 6 or number in holds_formula:
                return None
            place = bisect_right(order, number)
            low = fixed[place - 1][1] if place else 0
            high = fixed[place][1] if place < len(fixed) else len(pages.text)
            at = only(number, words, low, high, near_to(number))
            if at is None:
                return None
            ends.append(at + len(words) if step < 0 else at)
        above, below = pages.box(ends[0] - 1, ends[0]), pages.box(ends[1], ends[1] + 1)
        if ends[0] == ends[1] or below[0] == above[0] + 1:
            return picture(above, below)
        if not 0 < ends[1] - ends[0] <= 200 or pages.box(ends[0], ends[0] + 1)[0] != pages.box(ends[1] - 1, ends[1])[0]:
            return None
        return pages.box(*ends)

    def picture(above, below):
        """The only picture between two lines of one page or of two pages in a row. A mark in a page header is not one."""
        if not 0 <= below[0] - above[0] <= 1:
            return None
        found = []
        for number in range(above[0], below[0] + 1):
            page = pdf[number - 1]
            top = above[1][3] - 3 if number == above[0] else HEADER_ZONE
            bottom = below[1][1] + 3 if number == below[0] else page.rect.height - HEADER_ZONE
            boxes = [pymupdf.Rect(item["bbox"]) for item in page.get_image_info()]
            found += [(number, tuple(box)) for box in boxes if box.y0 >= top and box.y1 <= bottom and box in page.rect]
        return found[0] if len(found) == 1 else None

    return [search(spot) for spot in spots]


def _word_texts(data: bytes):
    """What `locate` needs from the Word file: the text of each paragraph, each header with its section and paragraphs,
    and the first paragraph with words in each section."""
    paragraphs: dict[int, str] = {}
    word = read_word(data)
    for para in word.paras:  # A text box shares the number of the paragraph it hangs on.
        if para.index is not None:
            listed = para.toc or re.match(r"toc\s*\d", para.style, re.I)
            # The preview puts dots between a line of the table of contents and its page number.
            paragraphs.setdefault(para.index, TOC_PAGE.sub("", para.text) if listed else para.text)
    headers = [(header.section, header.text, {para.index for para in word.paras if para.section == header.section})
               for header in word.headers]
    sections = {}
    for para in word.paras:
        if para.index is not None and para.text.replace(OBJECT, "").strip():
            sections.setdefault(para.section, para.index)
    return paragraphs, headers, sections


def with_places(items: list[dict], path: Path, digest: str) -> list[dict]:
    """The items with the place of every spot in the preview PDF, as shares of the page. None when it is not certain.

    The annotated PDF marks the same places, so the page and the file cannot disagree.
    """
    spots = [spot for item in items for issue in item["issues"] for spot in issue["spots"]]
    places = [None] * len(spots)
    if spots and has_preview_pdf(digest):
        try:
            paragraphs, headers, sections = _word_texts(path.read_bytes())
            with pdf_lock, pymupdf.open(preview_pdf_path(digest), filetype="pdf") as pdf:
                sizes = [page.rect for page in pdf]
                for index, found in enumerate(locate(pdf, paragraphs, spots, headers, sections)):
                    if found:
                        page, (x0, y0, x1, y1) = found
                        width, height = sizes[page - 1].width, sizes[page - 1].height
                        places[index] = {"page_no": page, "bbox": {
                            "x0": x0 / width, "y0": y0 / height, "x1": x1 / width, "y1": y1 / height}}
        except Exception:  # The result itself is still worth showing.
            logger.exception("Could not locate the findings of %s", digest[:12])
    placed = iter(places)
    return [item | {"issues": [issue | {"spots": [spot | {"place": next(placed)} for spot in issue["spots"]]}
                               for issue in item["issues"]]} for item in items]


# Annotated PDF

def _cut(text, limit):
    return text if len(text) <= limit else text[:limit - 1] + "…"


def _quotes(spot):
    """The quotes in one line. The mark between them takes the place of the one a quote ends with."""
    *others, last = spot["evidence"] or [""]
    return "；".join([*(re.sub(r"[。；;，,、]+$", "", text) for text in others), last])


def _findings(items):
    return [finding | {"check": item["check"], "title": item["title"]} for item in items for finding in item["issues"]]


def _finding_lines(number, finding, places=None):
    """One problem with all its places. `places` says for each where it is marked."""
    spots = finding["spots"]
    lines = [rf"\hangindent=7mm {number}. \textbf{{{finding['check']} {latex_escape(finding['title'])}}}："
             + latex_escape(f"{finding['kind']}，共 {len(spots)} 处") + r"\par\nopagebreak"]
    for order, spot in enumerate(spots):  # A color set before the paragraph begins would allow a page break there.
        text = [spot["message"]] if spot["message"] != finding["kind"] else []
        text += [f"原文：{_quotes(spot)}"] if spot["evidence"] else []
        where = f"（{latex_escape(spot['section'])}）" if spot["section"] else ""
        lines.append(rf"{{\small\leftskip=7mm\leavevmode\color{{darkgray}}（{order + 1}）" + latex_escape("。".join(text)) + where
                     + (places[order] if places else "") + r"\par}")
    lines.append(r"\vspace{1.5mm}")
    return lines


def _notes(findings, places):
    """One card for each problem on each page, framing all its places there. Also the card of every spot, or None."""
    notes, cards, places = [], [], iter(places)
    for finding in findings:
        on_page = {}
        for spot in finding["spots"]:
            place = next(places)
            if place:
                on_page.setdefault(place[0], []).append((spot, place[1]))
            cards.append(place and (len(notes) + list(on_page).index(place[0])))
        for page, found in on_page.items():
            first = found[0][0]
            here = f"本页 {len(found)} 处。" if len(finding["spots"]) > 1 else ""
            # For the format, what it is and what it should be. The frame already shows the words.
            said = ("；".join(dict.fromkeys(spot["message"] for spot, _ in found)) if finding.get("check", "").startswith("F-")
                    else _quotes(first) or first["message"])
            notes.append(MarginNote(
                author="check", label=finding["title"], status="open", title=_cut(finding["kind"], 32),
                text=_cut(here + said, 60), anchor=AnchorLocation(page=page, bbox=found[0][1]),
                boxes=[box for _, box in found]))
    return notes, cards


def _cover(paper: CheckedPaper, summary, findings, cards):
    # Accuracy is for what was formally submitted. A draft only gets its problems.
    share = rf"\qquad 格式正确率 {latex_escape(accuracy(summary))}" if paper.mode == "final" else ""

    def lines(notes, selected):
        drawn = {id(note) for note in selected}
        out = [
            r"\sloppy{\Huge 格式检查批注版}\par\vspace{7mm}",
            r"{\Large " + latex_escape(" ".join(filter(None, (paper.student_name, paper.student_no)))) + r"}\par\vspace{2mm}",
            latex_escape(f"{paper.file_name}（v{paper.version_no}，按{MODE_LABEL[paper.mode]}检查）") + r"\par",
            latex_escape(f"检查时间 {shown_time(paper.finished_at)}，检查项版本 {paper.checker_version}") + r"\par\vspace{5mm}",
            rf"{{\Large\textbf{{剩余问题 {count_note(summary)}}}{share}}}\par\vspace{{2mm}}",
            latex_escape(scope_note(paper.mode)) + r"\par",
            r"这份 PDF 由 Word 稿转换而来，分页和字体可能与 Word 里不同，只用来查看，不能当作最终论文上传。\par\vspace{6mm}",
            r"{\large\textbf{全部问题}}\par\nopagebreak\vspace{2mm}",
        ]
        # The box keeps its width between the two passes, so page numbers cannot shift.
        places = iter([rf"（本文件第 \makebox[2.2em]{{\pageref{{source-{notes[card].anchor.page}}}}} 页）"
                       if card is not None and id(notes[card]) in drawn else "（未标在页边）" for card in cards])
        for number, finding in enumerate(findings, 1):
            out += _finding_lines(number, finding, [next(places) for _ in finding["spots"]])
        if not findings:
            out.append(r"没有发现问题。\par")
        passed = [f"{item['check']} {item['title']}" for item in summary["items"] if item["status"] == "passed"]
        out += [r"\vspace{4mm}{\large\textbf{已核对，没有问题}}\par\nopagebreak\vspace{2mm}", latex_escape("；".join(passed) or "无") + r"\par",
                r"\vspace{4mm}{\large\textbf{没有核对}}\par\nopagebreak\vspace{2mm}"]
        out += [latex_escape(f"{item['check']} {item['title']}：{item['reason']}") + r"\par"
                for item in summary["not_checked"]] or [r"无\par"]
        return out
    return lines


def cached_pdf(paper: CheckedPaper) -> Path | None:
    path = _annotated_cache_dir() / f"{paper.digest}.pdf"
    try:
        if path.stat().st_size > 0:
            os.utime(path)
            return path
    except OSError:
        pass
    return None


def build_annotated_pdf(paper: CheckedPaper, *, lock_timeout=120.0) -> bytes:
    if path := cached_pdf(paper):
        return path.read_bytes()
    data = paper.path.read_bytes()
    if sha256(data).hexdigest() != paper.sha256:
        raise ValueError("论文原件校验失败")
    summary = summarize(paper.items, paper.mode)
    findings = _findings(summary["items"])
    paragraphs, headers, sections = _word_texts(data)

    with acquire_compile_lock(timeout_seconds=lock_timeout):
        ready = has_preview_pdf(paper.sha256)
        source = preview_pdf_path(paper.sha256) if ready else convert_docx_to_pdf(paper.path, _pdf_cache_dir())
        with pdf_lock, pymupdf.open(source, filetype="pdf") as pdf:
            places = locate(pdf, paragraphs, [spot for finding in findings for spot in finding["spots"]], headers, sections)
        notes, cards = _notes(findings, places)
        target = _annotated_cache_dir() / f"{paper.digest}.pdf"
        temporary = target.with_name(f"{paper.digest}-{uuid4().hex}.tmp.pdf")
        try:
            compile_annotated_pdf(source, temporary, notes, page_mode="full", cover=_cover(paper, summary, findings, cards))
            built = temporary.read_bytes()
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
        enforce_cache_lru((_annotated_cache_dir(), _pdf_cache_dir()), max_bytes=CACHE_MAX_BYTES, keep_paths={target})
    return built


# Report

@dataclass(frozen=True)
class ReportRow:
    student_name: str
    student_no: str | None
    class_name: str
    submission: str | None = None  # None when the student has not formally submitted.
    reason: str | None = None  # Why the paper could not be checked.
    summary: dict | None = None


def _report_tex(title, mentor, as_of, checked_at, checker_version, rows: list[ReportRow]):
    submitted = [row for row in rows if row.submission]
    problems = [row for row in submitted if row.summary and row.summary["remaining"]]
    out = preamble("a4paper,landscape,margin=16mm", "longtable,array,xcolor")
    out += [
        r"\sloppy\pagestyle{plain}{\LARGE 论文格式检查报告}\par\vspace{4mm}",
        r"{\large " + latex_escape(title) + r"}\par\vspace{2mm}",
        latex_escape(f"导师：{mentor}。以 {shown_time(as_of)} 的正式提交为准，检查于 {shown_time(checked_at)}，检查项版本 {checker_version}。") + r"\par",
        latex_escape(f"共 {len(rows)} 名学生，已正式提交 {len(submitted)} 名，其中查到问题 {len(problems)} 篇，"
                     f"没能检查 {sum(row.summary is None for row in submitted)} 篇。") + r"\par",
        latex_escape(scope_note("final") + "本报告不判定论文是否合格。") + r"\par\vspace{3mm}",
        r"\renewcommand{\arraystretch}{1.35}\small",
        r"\begin{longtable}{@{}>{\raggedright\arraybackslash}p{30mm}>{\raggedright\arraybackslash}p{26mm}"
        r">{\raggedright\arraybackslash}p{38mm}>{\raggedright\arraybackslash}p{40mm}>{\raggedright\arraybackslash}p{26mm}"
        r">{\raggedright\arraybackslash}p{26mm}>{\raggedright\arraybackslash}p{44mm}@{}}",
        r"\hline 学号 & 姓名 & 班级 & 提交 & 剩余问题 & 格式正确率 & 没有核对 \\ \hline\endhead\hline\endfoot",
    ]
    for row in rows:
        if row.summary:
            skipped = "；".join(f"{item['check']} {item['reason']}" for item in row.summary["not_checked"])
            cells = [row.submission, count_note(row.summary), accuracy(row.summary), skipped or "无"]
        elif row.submission:
            cells = [row.submission, "—", "—", f"没能检查：{row.reason}"]
        else:
            cells = ["未正式提交", "—", "—", "—"]
        out.append(" & ".join(latex_escape(cell) for cell in (row.student_no or "—", row.student_name, row.class_name, *cells)) + r" \tabularnewline")
    out.append(r"\end{longtable}\normalsize")
    if problems:
        out.append(r"\clearpage{\Large 问题明细}\par\vspace{2mm}只写章节和原文，页码以各自的 Word 稿为准。\par")
    for row in problems:
        name = " ".join(filter(None, (row.student_no, row.student_name)))
        out.append(rf"\vspace{{5mm}}{{\large\textbf{{{latex_escape(name)}}}（剩余问题 {count_note(row.summary)}）}}\par\nopagebreak\vspace{{2mm}}")
        for number, finding in enumerate(_findings(row.summary["items"]), 1):
            out += _finding_lines(number, finding)
    out.append(r"\end{document}")
    return "\n".join(out)


def build_report(*, lock_timeout=120.0, **content) -> bytes:
    folder = _annotated_cache_dir()
    folder.mkdir(parents=True, exist_ok=True)
    with acquire_compile_lock(timeout_seconds=lock_timeout), TemporaryDirectory(prefix="report-", dir=folder) as temporary:
        return run_xelatex(_report_tex(**content), Path(temporary).resolve(), 2).read_bytes()


def safe_name(text: str) -> str:
    """Characters that Windows does not allow in file names would stop the package from being unpacked there."""
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", text).strip(" .") or "未命名"
