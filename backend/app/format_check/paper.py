"""Find the parts of a thesis: headings and their numbers, table of contents, captions, references, citations."""
from bisect import bisect_right
from dataclasses import dataclass, field
import re
import unicodedata

from app.format_check.word import OBJECT, Para, WordFile
from app.parsers.utils import chapter_number, heading_key, squash

CN = "一二三四五六七八九十百零〇两"
FRONT = {"copyright", "declaration", "defense_signature", "abstract_cn", "abstract_en", "toc", "lists", "resume", "achievements"}
PARTS = FRONT | {"references", "appendix", "acknowledgements"}
EXTRA_PARTS = (
    ("copyright", r"版权声明|版权说明"),
    ("lists", r"(?:插?图|表格?|插图和附表|插图与附表|图表)(?:目录|清单|索引)|(?:主要)?(?:符号|缩略语|缩写)(?:和缩略语)?(?:对照|说明|注释)?表"
              r"|listoffigures|listoftables"),
    ("declaration", r"(?:北京大学)?(?:学位论文)?原创性声明(?:和|与|及)(?:学位论文)?(?:使用授权|授权使用)(?:书|声明|说明)"),
)


HALF_WIDTH = {code: code - 0xFEE0 for code in range(0xFF01, 0xFF5F)} | {0x3000: " "}


def plain(text):
    """Full-width digits, letters and brackets become half-width. Length does not change, so positions stay valid."""
    return text.translate(HALF_WIDTH)


def same(text):
    """What is left to compare: no spaces, one form for each letter and digit."""
    return squash(unicodedata.normalize("NFKC", text)).casefold()


def around(text, start=0, end=None, width=36):
    """The words around a place in a paragraph."""
    end = start if end is None else end
    left, right = max(0, start - width), min(len(text), end + width)
    shown = re.sub(r"\s+", " ", text[left:right].replace(OBJECT, " ")).strip()
    return ("…" if left else "") + shown + ("…" if right < len(text) else "")


@dataclass(eq=False)
class Heading:
    para: Para
    level: int  # 0 for a chapter
    path: tuple[int, ...] | None = None  # 3.2.1 is (3, 2, 1)
    local: tuple[str, int] | None = None  # Numbers that start again under each parent, such as 第一节 or （一）
    letter: bool = False  # Appendix numbers. A.1 is (1, 1).
    number: str = ""
    title: str = ""
    unclear: bool = False
    part: str = "body"
    position: int = 0
    flagged: bool = False  # C-7 already reports this one.
    meant: tuple[int, ...] | None = None  # What the number would be if it followed the one before.
    certain: bool = True  # False when only its number, not its title, agrees with the table of contents.
    second_line: str = ""  # The title, when it stands in a paragraph of its own under 第一章.

    @property
    def text(self):
        return re.sub(r"\s+", " ", f"{self.para.text} {self.second_line}").strip()


@dataclass(eq=False)
class Reference:
    para: Para
    number: int | None
    text: str
    shown: str
    more: str = ""  # Lines without a number that follow: the rest of the entry, or a subtitle.


@dataclass(eq=False)
class Citation:
    para: Para
    start: int
    end: int
    numbers: list[int]
    sure: bool  # Certainly a citation, not an array index or an interval.
    order: int


@dataclass(eq=False)
class Caption:
    para: Para
    kind: str  # 图, 表, 式
    chapter: int | None  # None when the paper is numbered straight through.
    number: int
    letter: bool
    title: str
    position: int
    heading: Heading | None
    shown: str  # As the author wrote it, such as 图 3-1.


def part_key(text):
    """Which fixed part of the thesis a heading opens, if any."""
    short = same(text)
    if not short or len(short) > 40:
        return None
    for key, pattern in EXTRA_PARTS:
        if re.fullmatch(pattern, short):
            return key
    key = heading_key(text)
    return key if key in PARTS else None


def read_number(heading, text):
    """Fill in the number of a heading from its text."""
    text = plain(text).strip()
    if match := re.match(rf"第\s*([{CN}\d]+)\s*章[\s、.:]*", text) or re.match(r"chapter\s+(\w+)[\s.:]*", text, re.I):
        value = chapter_number(f"{match[0].strip()} x")
        heading.number, heading.title = match[0].strip(" \t\n、.:"), text[match.end():]
        if value is None:
            heading.unclear = True
        else:
            heading.path = (value,)
    elif match := re.match(r"(\d+(?:\s*[.．]\s*\d+)+)([.、]?)(\s*)", text):
        heading.number, heading.title = re.sub(r"\s", "", match[1]), text[match.end():]
        heading.path = tuple(int(part) for part in heading.number.split("."))
        # In "3.25G" nobody can tell whether the section is 3.2 or 3.25.
        heading.unclear = not match[2] and not match[3] and re.match(r"[A-Za-z0-9%]", heading.title) is not None
    elif match := re.match(r"附\s*录\s*([A-Z])(?![A-Za-z])[\s、.:]*", text):
        heading.number, heading.title, heading.letter = f"附录 {match[1]}", text[match.end():], True
        heading.path = (ord(match[1]) - 64,)
    elif match := re.match(r"([A-Z])((?:\s*\.\s*\d+)+)[.、]?\s*", text):
        heading.number, heading.title, heading.letter = re.sub(r"\s", "", match[1] + match[2]), text[match.end():], True
        heading.path = (ord(match[1]) - 64, *(int(part) for part in re.findall(r"\d+", match[2])))
    elif match := re.match(rf"第\s*([{CN}\d]+)\s*节\s*|([{CN}]+)\s*、\s*|\(([{CN}]+)\)\s*|\((\d+)\)\s*|(\d+)\)\s*", text):
        form = match.lastindex
        value = chapter_number(f"第{match[form]}章x")
        heading.number, heading.title = match[0].strip(), text[match.end():]
        if value is None:
            heading.unclear = True
        elif heading.level == 0:
            heading.path = (value,)
        else:
            heading.local = (str(form), value)
    elif match := re.match(r"(\d{1,2})(?:\s*[.、]\s*|\s+)(?=\D)", text):
        heading.number, heading.title = match[1], text[match.end():]
        if heading.level == 0:
            heading.path = (int(match[1]),)
        else:
            heading.local = ("0", int(match[1]))
    else:
        heading.title = text


SENTENCE_END = re.compile(r"[。；;，,：:！!？?]\s*$")
TYPED_HEADING = re.compile(rf"\s*(?:第\s*[{CN}\d]+\s*章(?=\s|$)|\d+(?:\.\d+)+(?=[\s\u4e00-\u9fff]))")
TOC_PAGE = re.compile(r"[\s.．…·⋯_\-]*(?:[\t.．…·⋯]|\s{2,}|(?<=\D)\s|(?<=[\u4e00-\u9fff）)]))\s*(?:[-—]\s*)?(\d+|[ivxlcIVXLC]+)(?:\s*[-—])?\s*$")
BRACKET = re.compile(r"[\[〔]\s*(\d+(?:\s*[,，、;；\-–—‐‑~～]\s*\d+)*)\s*[\]〕]")
BRACKET_RANGE = re.compile(r"\[\s*(\d+)\s*\]\s*[-–—‐‑~～]\s*\[\s*(\d+)\s*\]")
ANY_BRACKET_NUMBER = re.compile(r"[\[〔][^\]〕]{0,40}[\]〕]")
CITED_WORD = re.compile(r"(?:文献|参考|参见|见|[Rr]efs?\.?|et al\.?|等人?)\s*$")
MARK = r"[.．\-–—‐‑·]"
KINDS = {"图": "图", "表": "表", "figure": "图", "fig": "图", "fig.": "图", "table": "表"}
CAPTION = re.compile(
    rf"\s*(?P<more>续)?\s*(?P<kind>图|表|Figure|Fig\.?|Table)\s*(?:(?P<chapter>\d+|[A-Z])\s*{MARK}\s*)?(?P<number>\d+)"
    r"(?P<sub>\s*\(\s*[a-z]\s*\)|[a-z](?![A-Za-z]))?", re.I)
CAPTION_STYLE = re.compile(r"caption|题注|图题|表题|图名|表名|图标题|表标题", re.I)
FORMULA = re.compile(rf"\(\s*(?:式\s*)?(?:(?P<chapter>\d+|[A-Z])\s*{MARK}\s*)?(?P<number>\d+)\s*(?P<sub>[a-z])?\s*\)")
NOT_CAPTION = re.compile(r"\s*(?:所|中|展|给|为|是|显|描|说|表|列|和|与|及|、|至|到|可|的|将|对|则|由|从|反|呈|以|汇|总)")


class Paper:
    def __init__(self, word: WordFile):
        self.word = word
        self.paras = word.paras
        self.everything = word.paras + word.notes
        self.plain = {id(para): plain(para.text) for para in self.everything}
        self.position = {id(para): number for number, para in enumerate(self.paras)}
        self._find_toc()
        self._find_headings()
        self._find_references()
        self._find_citations()
        self._find_captions()

    # Table of contents
    def _find_toc(self):
        inside = False
        self.toc = []
        self.toc_unclear = False
        for para in self.paras:
            key = part_key(para.text) if para.source != "textbox" else None
            styled = any(re.match(r"(?:toc|目录)\s*[1-9]", name, re.I) for name in para.styles)
            if para.toc or styled:
                para.toc = True
            elif key in ("toc", "lists"):
                inside = key
                continue
            elif inside and not para.blank and (para.outline is not None or key or not TOC_PAGE.search(para.text)):
                inside = False
            elif inside and not para.blank:
                para.toc = True
            if para.toc and not para.blank:
                text = plain(para.text)
                if inside == "lists" or re.match(CAPTION, text) and not TYPED_HEADING.match(text):
                    continue  # A list of figures or tables
                self.toc_unclear |= para.label_unknown
                for line in text.split("\n"):
                    if entry := re.sub(r"\s*[.．…·⋯\s]{3,}$", "", TOC_PAGE.sub("", line)).strip():
                        self.toc.append((para, entry))

    # Headings
    def _find_headings(self):
        entries = {same(text) for _, text in self.toc}
        numbers = {self._numbered(text) for _, text in self.toc} - {None}
        self.headings, self.headings_unclear = [], False
        typed, part = [], "cover"
        for position, para in enumerate(self.paras):
            if para.toc or para.blank or para.source != "body":
                continue
            text = self.plain[id(para)]
            if (para.outline or 0) >= 4 and (para.drawn or CAPTION.match(text) or re.match(r"\s*\[\s*\d+\s*\]", text)):
                continue  # The template keeps the styles of headings 5, 7 and 8 for figures, tables and references.
            key = part_key(text)
            if key == "appendix" and para.outline is None and not para.centered and same(text) not in entries:
                key = None
            by_hand = False
            if para.outline is None and key is None:
                if (not TYPED_HEADING.match(text) or len(text.strip()) > 60 or SENTENCE_END.search(text)
                        or same(text) not in entries and self._numbered(text) not in numbers):
                    continue
                by_hand = True
            level = para.outline
            if level is None:
                level = max(0, len(re.findall(r"\d+", TYPED_HEADING.match(text)[0])) - 1) if by_hand else 0
                if by_hand and "章" in TYPED_HEADING.match(text)[0]:
                    level = 0
            heading = Heading(para, level, position=position)
            read_number(heading, text)
            heading.unclear |= para.label_unknown
            heading.certain = not by_hand or same(text) in entries
            if by_hand:
                typed.append(heading)
            self.headings.append(heading)
        self._join_titles()
        styled = {(heading.letter, heading.path) for heading in self.headings if heading not in typed and heading.path}
        # A list of chapters inside the introduction can look like headings typed by hand.
        self.headings = [heading for heading in self.headings if heading not in typed or (heading.letter, heading.path) not in styled]
        seen = [heading.path for heading in self.headings if heading in typed]
        self.headings_unclear = len(seen) != len(set(seen))
        for heading in self.headings:
            key = part_key(heading.para.text)
            if key:
                part = key
            elif heading.level == 0 and (part != "appendix" or not heading.letter):
                named = heading_key(heading.para.text) in ("introduction", "body", "conclusion")
                part = "body" if heading.path or named or part == "body" else "front" if part in FRONT | {"cover", "front"} else "back"
            elif heading.path and part in FRONT | {"cover", "front"}:
                part = "body"
            heading.part = part
        self.headings_unclear |= any(heading.unclear for heading in self.headings if heading.part in ("body", "appendix"))
        self._starts = [heading.position for heading in self.headings]
        self._chapters = [heading for heading in self.headings if heading.level == 0 or heading.part != "body" or len(heading.path or ()) == 1]

    def _join_titles(self):
        """第一章 in one paragraph and its title in the next are one heading."""
        opened = {heading.position: heading for heading in self.headings}
        for heading in list(self.headings):
            if heading.level or not heading.path or heading.title.strip():
                continue
            place = next((number for number in range(heading.position + 1, len(self.paras)) if not self.paras[number].blank), None)
            if place is None:
                continue
            para, title = self.paras[place], opened.get(place)
            if title is not None and not title.path and not title.level:
                self.headings.remove(title)
            elif title is not None or para.source != "body" or len(para.text) > 40 or SENTENCE_END.search(para.text):
                continue
            heading.title = heading.second_line = para.text.strip()

    @staticmethod
    def _numbered(text):
        match = TYPED_HEADING.match(plain(text))
        return same(match[0]) if match else None

    def level_text(self, para):
        """Without raised characters: a note mark after 图 2.1 is not part of the number."""
        return "".join(OBJECT if raised else char for char, raised in zip(self.plain[id(para)], para.raised, strict=True))

    def heading_of(self, para):
        position = self.position.get(id(para))
        if position is None:  # A note belongs where its mark is.
            position = next((number for number, host in enumerate(self.paras) if host.index == para.index), 0)
        number = bisect_right(self._starts, position)
        return self.headings[number - 1] if number else None

    def part_of(self, para):
        heading = self.heading_of(para)
        return heading.part if heading else "cover"

    def chapter_of(self, para):
        heading = self.heading_of(para)
        if heading is None:
            return None
        return next((chapter for chapter in reversed(self._chapters) if chapter.position <= heading.position), None)

    def place(self, para):
        """The nearest heading, to tell the reader where to look."""
        heading = self.heading_of(para)
        return around(heading.text, width=40) if heading else "封面"

    def starts_with(self, pattern, start, end):
        """Whether a paragraph between two places starts this way. Then a number is not missing, only laid out unusually."""
        return any(re.match(pattern, self.plain[id(para)].lstrip()) for para in self.paras[start:end] if not para.toc)

    # References
    def _find_references(self):
        opens = [heading for heading in self.headings if heading.part == "references" and part_key(heading.para.text) == "references"]
        self.reference_lists = len(opens)
        self.references, self.references_unclear = [], False
        # Lines such as "10. 16504/..." are broken pieces of an entry when the entries themselves are numbered [1].
        form = 1 if any(re.match(r"\s*[\[〔]\s*\d+\s*[\]〕]", self.plain[id(para)]) for para in self.paras
                        if not para.toc and self.part_of(para) == "references") else None
        for para in self.paras:
            if para.toc or para.blank or self.part_of(para) != "references" or self.heading_of(para).para is para:
                continue
            self.references_unclear |= para.label_unknown
            for line in para.text.split("\n"):
                text = plain(line).strip()
                match = re.match(r"[\[〔]\s*(\d+)\s*[\]〕]\s*|\(\s*(\d+)\s*\)\s*|(\d{1,3})\s*[.、](?!\s*\d)\s*", text)
                # Every entry is numbered the way the first one is. Other numbers belong to a list or a broken line.
                if match and form in (None, match.lastindex):
                    form = match.lastindex
                    self.references.append(Reference(para, int(match[form]), text[match.end():], line.strip()))
                elif self.references and self.references[-1].number is not None and (para.table is not None or "\n" in para.text):
                    self.references[-1].text += text
                    self.references[-1].shown += line.strip()
                elif text:
                    self.references.append(Reference(para, None, text, line.strip()))
        if any(item.number is not None for item in self.references):  # The rest are subtitles or wrapped lines.
            entry = None
            for item in self.references:
                if item.number is not None:
                    entry = item
                elif entry is not None:
                    entry.more += " " + item.text
            self.references = [item for item in self.references if item.number is not None]

    # Citations
    def _find_citations(self):
        self.citations, self.loosely_cited = [], set()
        found = []
        for order, para in enumerate(self.everything):
            if para.toc or self.part_of(para) == "references":
                continue
            text = self.plain[id(para)]
            for match in ANY_BRACKET_NUMBER.finditer(text):
                self.loosely_cited.update(int(value) for value in re.findall(r"\d{1,4}", match[0]))
            self.loosely_cited.update(int(value) for value in re.findall(r"文献\s*(\d{1,3})(?!\d)", text))
            above = "".join(char if raised else " " for char, raised in zip(text, para.raised, strict=True))
            for match in re.finditer(r"\d[\d,，\-–—~～]*", above):  # Raised numbers without brackets
                self.loosely_cited.update(_expand(match[0]))
            ranges = [(match, _expand(f"{match[1]}-{match[2]}")) for match in BRACKET_RANGE.finditer(text)]
            inside = [match.span() for match, _ in ranges]
            singles = [(match, _expand(match[1])) for match in BRACKET.finditer(text)
                       if not any(start <= match.start() < end for start, end in inside)]
            for match, numbers in sorted(ranges + singles, key=lambda pair: pair[0].start()):
                self.loosely_cited.update(numbers)
                if numbers and min(numbers) > 0:
                    found.append((para, match, numbers, any(para.raised[match.start():match.end()]), order))
        mostly_raised = sum(raised for *_, raised, _ in found) * 2 > len(found)
        for para, match, numbers, raised, order in found:
            before = self.plain[id(para)][:match.start()]
            sure = raised or CITED_WORD.search(before) is not None
            if not sure and not mostly_raised:
                interval = re.fullmatch(r"\d+\s*[,，]\s*\d+", match[1]) is not None
                sure = not interval and not re.search(r"[A-Za-z0-9_)\]=]\s*$", before) and max(numbers) < 1000
            self.citations.append(Citation(para, match.start(), match.end(), numbers, sure, order))

    # Captions
    def _find_captions(self):
        self.captions, self.english_captions = [], []
        self.mentioned_numbers = set()  # (kind, chapter, number) of lines that might be captions. Never reported as missing.
        self.captions_unclear = False
        self.caption_paras = set()
        self.caption_kinds = {}  # id of the paragraph: (图 or 表, "own", "more" for 续表 and 图 2.1(a), or "english")
        blocks = [para for para in self.paras if not para.blank or para.picture]
        for number, para in enumerate(blocks):
            part = self.part_of(para)
            if para.toc or part not in ("body", "appendix") or para.outline is not None and para.outline < 4:
                continue
            text = self.level_text(para)
            near = blocks[max(0, number - 2):number] + blocks[number + 1:number + 3]
            self._formula(para, text)
            styled = CAPTION_STYLE.search(" ".join(para.styles[:1])) is not None
            if para.label_unknown and styled:
                self.captions_unclear = True
            match = CAPTION.match(text)
            if not match:
                # 图 三-1, which Word writes when the chapter number is in Chinese, is not read as a number here.
                self.captions_unclear |= re.match(rf"\s*[图表]\s*[{CN}]+\s*{MARK}\s*\d", text) is not None
                continue
            kind = KINDS[match["kind"].lower()]
            counted = any(re.match(r"SEQ\s", item, re.I) for item in para.fields)
            rest = text[match.end():]
            clean = len(text) <= 120 and not SENTENCE_END.search(text) and "。" not in text
            spaced = not rest.strip() or re.match(r"\s|[:.、]", rest) is not None
            if kind == "图":
                beside = para.picture or para.source == "textbox" or any(item.picture for item in near) or (
                    para.table is not None and any(item.picture and item.table == para.table for item in blocks))
            else:
                beside = para.source == "textbox" or any(
                    item.table is not None and item.table != para.table for item in near)
            sure = para.label is not None or counted or styled or (
                clean and beside and (spaced or para.centered) and not NOT_CAPTION.match(rest))
            chapter, letter = self._chapter_value(match["chapter"])
            entry = kind, chapter, int(match["number"]), letter
            more = match["more"] or match["sub"] or re.search(r"续|continued", rest, re.I)
            if sure:
                self.caption_paras.add(id(para))
                self.caption_kinds[id(para)] = kind, "english" if match["kind"] not in "图表" else "more" if more else "own"
            if not sure or more:
                sentence = NOT_CAPTION.match(rest) and re.search(r"[。;；]\s*$", text) and len(text) > 15
                if sure or not sentence:
                    self.mentioned_numbers.add(entry)
                continue
            caption = Caption(para, kind, chapter, int(match["number"]), letter, rest.strip(" \t\n:.、"),
                              self.position[id(para)], self.chapter_of(para), shown_number(match[0]))
            (self.captions if match["kind"] in "图表" else self.english_captions).append(caption)
        if not any(item.kind != "式" for item in self.captions):  # A thesis written in English
            self.captions += self.english_captions
            self.captions.sort(key=lambda item: item.position)
            self.english_captions = []

    @staticmethod
    def _chapter_value(value):
        if value is None:
            return None, False
        return (int(value), False) if value.isdecimal() else (ord(value.upper()) - 64, True)

    def _formula(self, para, text):
        numbers = list(FORMULA.finditer(text))
        if numbers and not text[numbers[-1].end():].strip(" \t\n。.,，;；"):
            chapter, letter = self._chapter_value(numbers[-1]["chapter"])
            self.mentioned_numbers.add(("式", chapter, int(numbers[-1]["number"]), letter))
        rest = text.replace(OBJECT, "").strip(" \t\n。.,，;；")
        match = FORMULA.fullmatch(rest)
        if not match and para.formula:
            match = re.search(rf"#\s*{FORMULA.pattern}\s*$", plain(para.math_text))
        beside = para.formula or para.row is not None and any(
            item.formula and item.row == para.row for item in self.paras)
        if match and beside:
            chapter, letter = self._chapter_value(match["chapter"])
            entry = "式", chapter, int(match["number"]), letter
            if match["sub"]:
                self.mentioned_numbers.add(entry)
            else:
                self.captions.append(Caption(para, *entry, "", self.position[id(para)], self.chapter_of(para),
                                             shown_number("式" + match[0].lstrip("# "))))
            self.caption_paras.add(id(para))


def shown_number(text):
    return re.sub(r"(?<=[图表])(?=[\dA-Z])", " ", re.sub(r"\s+", "", text))


def _expand(text):
    """1, 3-5 becomes 1, 3, 4, 5."""
    numbers = []
    for piece in re.split(r"[,，、;；]", text):
        ends = [int(value) for value in re.findall(r"\d{1,6}", piece)]
        if len(ends) == 2 and 0 < ends[1] - ends[0] < 200:
            numbers += range(ends[0], ends[1] + 1)
        else:
            numbers += ends
    return numbers
