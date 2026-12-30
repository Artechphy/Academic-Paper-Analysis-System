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

from app.format_check.word import read_word
from app.modules.format_check.service import Mode, percent, scope_note, summarize
from app.modules.workspaces.annotated_export import CACHE_MAX_BYTES, _annotated_cache_dir, _pdf_cache_dir, enforce_cache_lru
from app.parsers.base import pdf_lock
from app.parsers.latex_annotator import (
    _normalized, acquire_compile_lock, compile_annotated_pdf, convert_docx_to_pdf, latex_escape, preamble, run_xelatex,
)
from app.parsers.preview_pdf import has_preview_pdf, preview_pdf_path
from app.schemas.annotations import AnchorLocation, MarginNote

logger = logging.getLogger(__name__)
LAYOUT_VERSION = "3"  # Change it with the layout, so that older cached files are not used.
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

class _Pages:
    """All words of the PDF as one text, so that every match gives a page and a box."""

    def __init__(self, pdf):
        parts, self.ends, self.words, length = [], [], [], 0
        for number, page in enumerate(pdf, 1):
            for *points, word, _, _, _ in page.get_text("words", sort=True):
                if text := _normalized(word):
                    parts.append(text)
                    length += len(text)
                    self.ends.append(length)
                    self.words.append((number, pymupdf.Rect(points) * page.rotation_matrix))
        self.text = "".join(parts)

    def box(self, start, stop):
        """Page and box of a match. When it runs over a page break, the part on the first page counts."""
        words = self.words[bisect_right(self.ends, start):bisect_right(self.ends, stop - 1) + 1]
        page, box = words[0][0], pymupdf.Rect(words[0][1])
        for number, other in words[1:]:
            if number == page:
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


def _header_place(pdf, headers, texts, page_of, finding):
    """The first page that shows a wrong header, looked for only in the part of the paper that has it.

    The same words can be right in one chapter and wrong in the next, so the part named by the finding must hold them.
    """
    wanted = _normalized(finding["evidence"][0].removeprefix("页眉：")) if finding["evidence"] else ""
    same = [indexes for text, indexes in headers if wanted and _normalized(text) == wanted]
    parts = same
    if finding.get("section"):
        parts = [indexes for indexes in same if _normalized(finding["section"]) in {texts.get(index) for index in indexes}]
    elif len(same) > 1:
        return None
    if not parts or not parts[0]:
        return None
    if len(same) > 1:  # Only pages that surely belong to this part.
        numbers = sorted({page_of[index] for index in parts[0] if index in page_of})
    else:
        first = max((page for index, page in page_of.items() if index < min(parts[0])), default=1)
        last = min((page for index, page in page_of.items() if index > max(parts[0])), default=pdf.page_count)
        numbers = range(first, last + 1)
    for number in numbers:
        if box := _header_on(pdf[number - 1], wanted):
            return number, box
    return None


def locate(pdf, paragraphs: dict[int, str], findings, headers=()) -> list[tuple[int, list[float]] | None]:
    """Where each finding is, or None when its place is not certain.

    A heading also stands in the table of contents, and a phrase can occur many times. So paragraphs that occur
    exactly once are fixed first, and a finding is only searched between its fixed neighbours.
    `headers` holds the text of each page header with the indexes of the paragraphs in its part of the paper.
    """
    pages = _Pages(pdf)
    texts = {index: _normalized(text) for index, text in paragraphs.items()}
    fixed = []
    for index in sorted(texts):
        start = texts[index][:60]
        if len(start) >= 12:
            position = pages.text.find(start)
            if position >= 0 and pages.text.find(start, position + 1) < 0:
                fixed.append((index, position))
    fixed = _rising(fixed)
    order = [index for index, _ in fixed]
    page_of = {index: pages.box(position, position + 1)[0] for index, position in fixed}

    def search(finding):
        index = finding["paragraph_index"]
        if index is None:
            return _header_place(pdf, headers, texts, page_of, finding)
        body = texts.get(index)
        if not body:
            return None
        place = bisect_right(order, index)
        known = place > 0 and order[place - 1] == index
        low = fixed[place - 1][1] if place else 0
        high = fixed[place][1] if place < len(fixed) else len(pages.text)
        window = pages.text[low:high]
        quote = finding["evidence"][0].strip("…") if finding["evidence"] else ""
        quotes = [_normalized(words) for words in (quote, quote.partition("：")[2])]  # Some begin with 目录： or 正文：
        for words in [words for words in quotes if len(words) >= 4 and words in body] + [body[:60], body[:24]]:
            at = window.find(words)
            if at >= 0 and (known or window.find(words, at + 1) < 0):
                return pages.box(low + at, low + at + len(words))
        return None

    return [search(finding) for finding in findings]


def _word_texts(data: bytes):
    """What `locate` needs from the Word file: the text of each paragraph, and each header with its paragraphs."""
    paragraphs: dict[int, str] = {}
    word = read_word(data)
    for para in word.paras:  # A text box shares the number of the paragraph it hangs on.
        if para.index is not None:
            paragraphs.setdefault(para.index, para.text)
    headers = [(header.text, {para.index for para in word.paras if para.section == header.section}) for header in word.headers]
    return paragraphs, headers


def with_places(items: list[dict], path: Path, digest: str) -> list[dict]:
    """The items with the place of every issue in the preview PDF, as shares of the page. None when it is not certain.

    The annotated PDF marks the same places, so the page and the file cannot disagree.
    """
    issues = [issue for item in items for issue in item["issues"]]
    places = [None] * len(issues)
    if issues and has_preview_pdf(digest):
        try:
            paragraphs, headers = _word_texts(path.read_bytes())
            with pdf_lock, pymupdf.open(preview_pdf_path(digest), filetype="pdf") as pdf:
                sizes = [page.rect for page in pdf]
                for index, found in enumerate(locate(pdf, paragraphs, issues, headers)):
                    if found:
                        page, (x0, y0, x1, y1) = found
                        width, height = sizes[page - 1].width, sizes[page - 1].height
                        places[index] = {"page_no": page, "bbox": {
                            "x0": x0 / width, "y0": y0 / height, "x1": x1 / width, "y1": y1 / height}}
        except Exception:  # The result itself is still worth showing.
            logger.exception("Could not locate the findings of %s", digest[:12])
    placed = iter(places)
    return [item | {"issues": [issue | {"place": next(placed)} for issue in item["issues"]]} for item in items]


# Annotated PDF

def _cut(text, limit):
    return text if len(text) <= limit else text[:limit - 1] + "…"


def _quotes(finding):
    return "；".join(finding["evidence"])


def _findings(items):
    return [finding | {"check": item["check"], "title": item["title"]} for item in items for finding in item["issues"]]


def _finding_lines(number, finding, place=""):
    where = f"（{latex_escape(finding['section'])}）" if finding["section"] else ""
    lines = [rf"\hangindent=7mm {number}. \textbf{{{finding['check']} {latex_escape(finding['title'])}}}："
             + latex_escape(finding["message"]) + where + place + r"\par"]
    if finding["evidence"]:
        lines.append(r"{\small\color{darkgray}\leftskip=7mm 原文：" + latex_escape(_quotes(finding)) + r"\par}")
    lines.append(r"\vspace{1.5mm}")
    return lines


def _cover(paper: CheckedPaper, summary, findings):
    # Accuracy is for what was formally submitted. A draft only gets its problems.
    share = rf"\qquad 格式正确率 {latex_escape(accuracy(summary))}" if paper.mode == "final" else ""

    def lines(notes, selected):
        drawn = {id(note) for note in selected}
        out = [
            r"\sloppy{\Huge 格式检查批注版}\par\vspace{7mm}",
            r"{\Large " + latex_escape(" ".join(filter(None, (paper.student_name, paper.student_no)))) + r"}\par\vspace{2mm}",
            latex_escape(f"{paper.file_name}（v{paper.version_no}，按{MODE_LABEL[paper.mode]}检查）") + r"\par",
            latex_escape(f"检查时间 {shown_time(paper.finished_at)}，检查项版本 {paper.checker_version}") + r"\par\vspace{5mm}",
            rf"{{\Large\textbf{{剩余问题 {summary['remaining']} 条}}{share}}}\par\vspace{{2mm}}",
            latex_escape(scope_note(paper.mode)) + r"\par",
            r"这份 PDF 由 Word 稿转换而来，分页和字体可能与 Word 里不同，只用来查看，不能当作最终论文上传。\par\vspace{6mm}",
            r"{\large\textbf{全部问题}}\par\vspace{2mm}",
        ]
        for number, (finding, note) in enumerate(zip(findings, notes), 1):
            # The box keeps its width between the two passes, so page numbers cannot shift.
            place = (rf"（本文件第 \makebox[2.2em]{{\pageref{{source-{note.anchor.page}}}}} 页）" if id(note) in drawn
                     else "（未标在页边）")
            out += _finding_lines(number, finding, place)
        if not findings:
            out.append(r"没有发现问题。\par")
        passed = [f"{item['check']} {item['title']}" for item in summary["items"] if item["status"] == "passed"]
        out += [r"\vspace{4mm}{\large\textbf{已核对，没有问题}}\par\vspace{2mm}", latex_escape("；".join(passed) or "无") + r"\par",
                r"\vspace{4mm}{\large\textbf{没有核对}}\par\vspace{2mm}"]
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
    paragraphs, headers = _word_texts(data)

    with acquire_compile_lock(timeout_seconds=lock_timeout):
        ready = has_preview_pdf(paper.sha256)
        source = preview_pdf_path(paper.sha256) if ready else convert_docx_to_pdf(paper.path, _pdf_cache_dir())
        with pdf_lock, pymupdf.open(source, filetype="pdf") as pdf:
            places = locate(pdf, paragraphs, findings, headers)
        notes = [MarginNote(author="check", label=finding["title"], status="open", title=_cut(finding["message"], 32),
                            text=_cut(_quotes(finding), 60),
                            anchor=AnchorLocation(page=place[0], bbox=place[1]) if place else AnchorLocation())
                 for finding, place in zip(findings, places)]
        target = _annotated_cache_dir() / f"{paper.digest}.pdf"
        temporary = target.with_name(f"{paper.digest}-{uuid4().hex}.tmp.pdf")
        try:
            compile_annotated_pdf(source, temporary, notes, page_mode="full", cover=_cover(paper, summary, findings))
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
        r">{\raggedright\arraybackslash}p{38mm}>{\raggedright\arraybackslash}p{40mm}>{\raggedleft\arraybackslash}p{18mm}"
        r">{\raggedright\arraybackslash}p{26mm}>{\raggedright\arraybackslash}p{52mm}@{}}",
        r"\hline 学号 & 姓名 & 班级 & 提交 & 剩余问题 & 格式正确率 & 没有核对 \\ \hline\endhead\hline\endfoot",
    ]
    for row in rows:
        if row.summary:
            skipped = "；".join(f"{item['check']} {item['reason']}" for item in row.summary["not_checked"])
            cells = [row.submission, str(row.summary["remaining"]), accuracy(row.summary), skipped or "无"]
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
        out.append(rf"\vspace{{5mm}}{{\large\textbf{{{latex_escape(name)}}}（剩余问题 {row.summary['remaining']} 条）}}\par\nopagebreak\vspace{{2mm}}")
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
