"""Render source PDF pages with a XeLaTeX annotation margin."""
from bisect import bisect_right
from collections import defaultdict
from contextlib import contextmanager
import fcntl
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import time
import unicodedata

import pymupdf

from app.config import settings
from app.parsers.base import pdf_lock
from app.parsers.utils import mm_to_pt, pt_to_mm

_PAPER_MM = 297
_SOURCE_MM = 210
_CARD_LEFT = 215
_CARD_GAP = 46
_MAX_PER_PAGE = 8
_MAX_NOTES = 240
_CONTROL = {"Cc", "Cf", "Cs"}
_ESCAPES = {
    "\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "$": r"\$", "&": r"\&",
    "#": r"\#", "%": r"\%", "^": r"\textasciicircum{}", "~": r"\textasciitilde{}", "_": r"\_",
}


class ExportError(RuntimeError):
    pass


class ExportBusyError(RuntimeError):
    """Raised when the cross-worker compile lock cannot be acquired within timeout."""


@contextmanager
def acquire_compile_lock(timeout_seconds: float = 5.0):
    """Cross-worker exclusive file lock ensuring at most 1 LibreOffice/XeLaTeX process at a time."""
    lock_path = settings.revisions_dir.resolve() / "compile.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+b") as lock_file:
        deadline = time.monotonic() + max(0.0, timeout_seconds)
        while True:
            try:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise ExportBusyError("当前正在生成其他批注文档，请稍后重试")
                time.sleep(0.1)
        try:
            yield
        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


def latex_escape(value):
    return "".join(_ESCAPES.get(char, char) for char in str(value)
                   if unicodedata.category(char) not in _CONTROL or char in "\t\r\n").replace(
                       "\t", " ").replace("\r", " ").replace("\n", " ")


def _execute(command, directory, label, timeout):
    try:
        return subprocess.run(command, cwd=directory, capture_output=True, check=True, timeout=timeout)
    except (FileNotFoundError, PermissionError) as exc:
        raise ExportError(f"无法执行 {label}。请检查服务端工具路径。") from exc
    except subprocess.TimeoutExpired as exc:
        raise ExportError(f"{label} 运行超时。") from exc
    except subprocess.CalledProcessError as exc:
        output = (exc.stdout + b"\n" + exc.stderr).decode(errors="replace")
        lines = output.splitlines()
        useful = next((line for line in lines if line.startswith(("!", "Error"))), "")
        raise ExportError(f"{label} 未成功生成 PDF。{useful[:230]}") from exc


def _pdf_page_count(path):
    try:
        with pymupdf.open(path, filetype="pdf") as pdf:
            if pdf.needs_pass or not pdf.page_count:
                raise ExportError("PDF 无法打开或没有页面。")
            return pdf.page_count
    except (RuntimeError, ValueError, OSError) as exc:
        raise ExportError("输出文件无法作为 PDF 打开。") from exc


def convert_docx_to_pdf(docx_path: Path, cache_dir: Path) -> Path:
    data = docx_path.read_bytes()
    digest = sha256(data).hexdigest()
    cache_dir.mkdir(parents=True, exist_ok=True)
    cached = cache_dir / f"{digest}.pdf"
    if cached.is_file():
        return cached
    with TemporaryDirectory(prefix="office-", dir=cache_dir) as temporary:
        working = Path(temporary).resolve()
        source = working / "source.docx"
        source.write_bytes(data)
        profile = (working / "profile").as_uri()
        _execute([settings.soffice_bin, f"-env:UserInstallation={profile}", "--headless", "--convert-to", "pdf",
                  "--outdir", str(working), str(source)], working, "LibreOffice", 120)
        rendered = working / "source.pdf"
        _pdf_page_count(rendered)
        rendered.replace(cached)
    return cached


def _normalized(value):
    return "".join(char for char in unicodedata.normalize("NFKC", value).casefold() if not char.isspace())


class _TextIndex:
    def __init__(self, pdf):
        self.pages = []
        for page in pdf:
            parts, ends, boxes = [], [], []
            length = 0
            for *points, word, _, _, _ in page.get_text("words", sort=True):
                text = _normalized(word)
                if not text:
                    continue
                parts.append(text)
                length += len(text)
                ends.append(length)
                boxes.append(pymupdf.Rect(points) * page.rotation_matrix)
            self.pages.append(("".join(parts), ends, boxes))

    def find(self, text, hinted_page=None, minimum_page=1):
        text = _normalized(text)[:92]
        if not text:
            return None
        order = list(range(minimum_page, len(self.pages) + 1)) + list(range(1, minimum_page))
        if hinted_page in order:
            order.remove(hinted_page)
            order.insert(0, hinted_page)
        lengths = list(dict.fromkeys((len(text), min(len(text), 35), min(len(text), 15))))
        for length in lengths:
            if length < 3 and hinted_page is None:
                continue
            needle = text[:length]
            for page in order:
                body, ends, boxes = self.pages[page - 1]
                start = body.find(needle)
                if start < 0:
                    continue
                first, stop = bisect_right(ends, start), bisect_right(ends, start + length - 1) + 1
                box = pymupdf.Rect(boxes[first])
                for other in boxes[first + 1:stop]:
                    box |= other
                return page, list(box)
        return None


def _locate(notes, pdf, paragraphs):
    """Give every note a box when its text can be found. A note without any position keeps no page."""
    page_count = pdf.page_count
    by_index = {p.index: p for p in paragraphs}
    index = None
    located = []
    for note in notes:
        anchor = note.anchor
        page = anchor.page if anchor.page and 1 <= anchor.page <= page_count else None
        bbox = anchor.bbox if page else None
        paragraph = by_index.get(anchor.paragraph_index)
        excerpt = (paragraph.text if paragraph else None) or anchor.excerpt
        if bbox is None and excerpt:
            index = index or _TextIndex(pdf)
            found = index.find(excerpt, page)
            if found:
                page, bbox = found
        located.append(note.model_copy(update={
            "anchor": anchor.model_copy(update={"page": page, "bbox": bbox}),
        }))
    return located


def select_notes(notes, *, max_per_page=_MAX_PER_PAGE, max_total=_MAX_NOTES):
    """Bound the cards on each page. Unresolved opinions with a known position come first.

    Opinions without a page are only listed on the cover, since any spot on a page would be a guess.
    """
    rank = {"open": 0, "awaiting_review": 1, "closed": 2}
    per_page = defaultdict(int)
    selected = []
    for note in sorted(notes, key=lambda n: (rank[n.status], n.anchor.bbox is None)):
        if note.anchor.page and per_page[note.anchor.page] < max_per_page and len(selected) < max_total:
            per_page[note.anchor.page] += 1
            selected.append(note)
    return selected


def _picture_layout(rect):
    scale = min(mm_to_pt(_SOURCE_MM) / rect.width, mm_to_pt(_PAPER_MM) / rect.height)
    width, height = pt_to_mm(rect.width * scale), pt_to_mm(rect.height * scale)
    return scale, (_SOURCE_MM - width) / 2, (_PAPER_MM - height) / 2, width, height


def _page_overlay(notes, layout):
    if not notes:
        return ""
    scale, left, top, width, height = layout
    count = len(notes)
    if count <= 4:
        gap, min_h, font_cmd, title_limit, note_limit, inner_sep = _CARD_GAP, 19, r"\small", 32, 60, "2mm"
    elif count <= 6:
        gap, min_h, font_cmd, title_limit, note_limit, inner_sep = 38, 14, r"\footnotesize", 26, 52, "1.6mm"
    else:
        gap, min_h, font_cmd, title_limit, note_limit, inner_sep = 30, 11, r"\scriptsize", 24, 46, "1.3mm"

    targets = []
    for slot, item in enumerate(notes):
        bbox = item.anchor.bbox
        if bbox:
            x = left + min(width, max(0, pt_to_mm(bbox[2] * scale)))
            y = top + min(height, max(0, pt_to_mm((bbox[1] + bbox[3]) / 2 * scale)))
        else:
            x, y = left + width - 1, 22 + slot * gap
        targets.append((y, x, item))
    targets.sort(key=lambda target: target[0])
    cards, leaders = [], []
    last = 10 - gap
    for i, (y, x, item) in enumerate(targets):
        upper = _PAPER_MM - 14 - (count - 1 - i) * gap
        center = min(upper, max(last + gap, y))
        last = center
        if item.author == "check":
            label, color = latex_escape(item.label), "orange!75!black"
        elif item.author == "student":
            label, color = ("已解答", "green!55!black") if item.status == "closed" else ("学生提问", "violet!80!black")
        else:
            label, color = ("已处理", "green!55!black") if item.status == "closed" else ("导师批注", "teal!80!black")
        cards.append(
            rf"\node[anchor=west,align=left,text width=71mm,minimum height={min_h}mm,inner sep={inner_sep},"
            rf"rounded corners=1.8mm,draw={color},fill=white,text=black,font={font_cmd}] "
            rf"at ({_CARD_LEFT},{center:.2f}) {{\textcolor{{{color}}}{{\textbf{{{label}}}}} "
            + latex_escape(item.title[:title_limit]) + r"\\{} " + latex_escape(item.text[:note_limit]) + "};"
        )
        for x0, y0, x1, y1 in item.boxes:
            corners = [f"({left + pt_to_mm(x * scale) + dx:.2f},{top + pt_to_mm(y * scale) + dy:.2f})"
                       for x, y, dx, dy in ((x0, y0, -.4, -.3), (x1, y1, .4, .3))]
            leaders.append(rf"\draw[thin,{color}] {corners[0]} rectangle {corners[1]};")
        leaders.append(
            rf"\draw[-{{Stealth[length=1.8mm]}},semithick,{color}] "
            rf"({_CARD_LEFT},{center:.2f}) -- (212,{center:.2f}) -- ({x:.2f},{y:.2f});"
        )
    return (r"\begin{tikzpicture}[remember picture,overlay,x=1mm,y=-1mm]"
            r"\begin{scope}[shift={(current page.north west)}]"
            + "\n".join(leaders + cards) + r"\end{scope}\end{tikzpicture}")


def preamble(geometry, packages):
    """The start of every generated document, up to the first page."""
    return [
        r"\documentclass[11pt]{article}",
        rf"\usepackage[{geometry}]{{geometry}}",
        rf"\usepackage{{fontspec,xeCJK,{packages}}}",
        r"\IfFontExistsTF{Songti SC}{\setCJKmainfont{Songti SC}}{"
        r"\IfFontExistsTF{Noto Serif CJK SC}{\setCJKmainfont{Noto Serif CJK SC}}{"
        r"\IfFontExistsTF{FandolSong}{\setCJKmainfont{FandolSong}}{\setCJKmainfont{STSong}}}}",
        r'\xeCJKDeclareCharClass{CJK}{"2460->"2473}',  # ① to ⑳. The Latin font does not have them.
        r"\XeTeXgenerateactualtext=1",  # Preserve Unicode when the font shares glyphs, e.g. ① and ➀.
        r"\pagestyle{empty}\parindent=0pt",
        r"\begin{document}",
    ]


def _opinion_cover(pdf, notes, selected, source_pages, file_name):
    mentor_notes = [note for note in notes if note.author == "mentor"]
    student_notes = [note for note in notes if note.author == "student"]
    summary_line = (
        f"原文 {pdf.page_count} 页，附录 {len(source_pages)} 页，标注 {len(selected)} 处。"
        f"导师批注 {len(mentor_notes)} 条，学生提问 {len(student_notes)} 条。"
    )
    text = [
        r"{\Huge 论文修订批注}\par\vspace{8mm}",
        r"{\Large " + latex_escape(file_name[:190]) + r"}\par\vspace{4mm}",
        summary_line + r"\par\vspace{6mm}",
    ]
    if notes:
        text.append(r"{\large\textbf{人工批注与师生问答摘要}}\par\vspace{2mm}")
        # Opinions that are not drawn on any page come first, since the cover is the only place they appear.
        for note in sorted(mentor_notes + student_notes, key=lambda n: n.anchor.page is not None)[:12]:
            tag = "导师批注" if note.author == "mentor" else "学生提问"
            text.append(
                r"\textbf{[" + tag + "] " + latex_escape(note.title[:42])
                + (f"（P{note.anchor.page}）" if note.anchor.page else "（未标在页面上）") + r"}："
                + latex_escape(note.text[:70]) + r"\par"
            )
        text.append(r"\vspace{4mm}")
    else:
        text.append(r"当前版本没有批注或提问。\par")
    return text


def _tex(pdf, notes, selected, file_name, page_mode, cover=None):
    by_page = defaultdict(list)
    for item in selected:
        by_page[item.anchor.page].append(item)
    source_pages = sorted(by_page) if page_mode == "issues_only" else range(1, pdf.page_count + 1)
    text = preamble("paperwidth=297mm,paperheight=297mm,margin=18mm", "pdfpages,tikz")
    text.insert(-1, r"\usetikzlibrary{arrows.meta}")
    text += cover(notes, selected) if cover else _opinion_cover(pdf, notes, selected, source_pages, file_name)
    text.append(r"\clearpage")
    for page in source_pages:
        rect = pdf[page - 1].rect
        layout = _picture_layout(rect)
        scale, left, _, width, _ = layout
        horizontal_offset = left + width / 2 - _PAPER_MM / 2
        overlay = _page_overlay(by_page[page], layout)
        if overlay:
            overlay = rf"\label{{source-{page}}}" + overlay  # Lets the cover say where this page ended up.
        text.append(
            rf"\includepdf[pages={{{page}}},noautoscale,scale={scale:.7f},"
            rf"offset={{{horizontal_offset:.4f}mm 0mm}},pagecommand={{{overlay}}}]{{source.pdf}}"
        )
    text.append(r"\end{document}")
    return "\n".join(text), len(source_pages) + 1


def run_xelatex(template, working, passes):
    """Typeset one document in a directory of its own and return the PDF."""
    (working / "annotation.tex").write_text(template, encoding="utf-8")
    command = [settings.xelatex_bin, "-interaction=nonstopmode", "-halt-on-error",
               "-no-shell-escape", "annotation.tex"]
    for _ in range(passes):
        _execute(command, working, "XeLaTeX", 120)
    return working / "annotation.pdf"


def compile_annotated_pdf(source_pdf, output_path, notes, *, file_name="", page_mode="issues_only", paragraphs=(),
                          cover=None):
    """`cover(notes, selected)` returns the lines of a cover of any length. Without it, the cover sums up the opinions."""
    if page_mode not in {"issues_only", "full"}:
        raise ValueError("不支持的 PDF 导出模式。")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="xelatex-", dir=output_path.parent) as temporary:
        working = Path(temporary).resolve()
        source = working / "source.pdf"
        shutil.copyfile(source_pdf, source)
        with pdf_lock, pymupdf.open(source, filetype="pdf") as pdf:
            # xdvipdfmx requires a content stream even on a genuinely blank included page.
            blank = [page.number for page in pdf if not page.get_contents()]
            for page_index in blank:
                pdf[page_index].draw_rect((0, 0, 1, 1), color=None, fill=(1, 1, 1), fill_opacity=0)
            if blank:
                pdf.saveIncr()
            located = _locate(notes, pdf, paragraphs)
            selected = select_notes(located)
            template, expected = _tex(pdf, located, selected, file_name, page_mode, cover)
        # TikZ resolves remembered page coordinates from the previous pass.
        compiled = run_xelatex(template, working, 2 if selected else 1)
        count = _pdf_page_count(compiled)
        if count < expected if cover else count != expected:
            raise ExportError(f"批注 PDF 页数不符（预期 {expected}，实际 {count}）。")
        compiled.replace(output_path)
    return count
