"""F-5, F-10 and F-12: page setup, page headers and numbers, the abstracts, the table of contents, and the order of the parts (D-222)."""
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
import re

from app.format_check.objects import Objects
from app.format_check.paper import TOC_PAGE, Heading, around, part_key, plain, read_number, same
from app.format_check.result import Spot, skip, unread
from app.format_check.typesetting import ALIGNS, ARIAL, BODY, HAN, HEI, OTHER_STYLE, SENTENCE, SONG, TIMES, Rule
from app.format_check.word import Header, Para, Section
from app.parsers.utils import heading_key

CM = 72 / 2.54
CLOSE_CM = 0.1
PAPER = 21.0, 29.7
MARGINS = {"top": ("上", 3.0), "bottom": ("下", 2.5), "left": ("左", 2.6), "right": ("右", 2.6)}
EDGES = {"header": ("页眉", 2.0), "footer": ("页脚", 1.75)}
HEADER = Rule("页眉", SONG, None, 10.5, ("center",), ("auto", 1), 0, 0)
NUMBER = Rule("页码", None, (TIMES,), 10.5, ("center",), ("auto", 1), 0, 0)
SMALLER = 9  # The template's own footers, and its header over the resume, are one size smaller than its text asks for.
ABSTRACT = replace(BODY, name="中文摘要", latin=(TIMES, SONG))  # Its own chapter in the rules only speaks of 宋体.
ENGLISH_TITLE = Rule("ABSTRACT", None, (ARIAL,), 16, ("center",), ("auto", 1), 24, 18)
ENGLISH = replace(BODY, name="英文摘要", han=None)
TOC_CHAPTER = Rule("目录章标题", HEI, (HEI, TIMES), 12, None, ("exact", 20), 6, 0)
TOC_OTHER = Rule("目录节标题", SONG, (SONG, TIMES), 12, None, ("exact", 20), 0, 0)

OFFICIAL = {"copyright", "declaration", "defense_signature"}  # The university's own pages
OFFICIAL_TITLE = re.compile(r"版权声明|原创性声明|使用授权|授权使用")
FULL_PAGE = 3000  # More Chinese characters than two pages of body text hold, so there are surely two pages.
PAGE_FIELD = re.compile(r"PAGE\b", re.I)
WORKED_OUT = re.compile(r"\s*(?:=|IF\b)", re.I)  # A number that is calculated, for example the page minus four
FORMS = {"decimal": "阿拉伯数字", "numberInDash": "阿拉伯数字", "upperRoman": "大写罗马数字", "lowerRoman": "小写罗马数字",
         "upperLetter": "大写字母", "lowerLetter": "小写字母"}
DASH = r"[-‐‑–—―−~～|│]"
DECORATED = re.compile(rf"{DASH}\s*(?:\d+|[IVXLC]+)\s*{DASH}", re.I)
KEYWORDS = re.compile(r"\s*(?:关键[词字]|key\s*words?\b)", re.I)
RANKS = {name: rank for rank, name in enumerate((
    "copyright", "abstract_cn", "abstract_en", "toc", "symbols", "body", "references", "appendix", "resume", "acknowledgements", "declaration"))}


@dataclass(eq=False)
class Stretch:
    """What one section of the Word file holds that needs a header and a page number."""
    number: int
    section: Section
    paras: list[Para]
    headers: dict[str, Header]
    footers: dict[str, Header]
    later: bool  # Something else stands before it in the section.
    kinds: set[str]  # default, even, first
    pages: list[set[str]]  # For each page that surely exists, the kinds of header it can have.


class Pages(Objects):
    # Where a page begins

    def _chapters(self):
        """The chapters of the body that are beyond doubt."""
        return [item for item in self.paper.headings if item.part == "body" and item.certain and not item.letter and part_key(item.para.text) is None
                and (item.path is not None and len(item.path) == 1 and (item.level == 0 or "章" in item.number)
                     or item.level == 0 and heading_key(item.para.text) in ("introduction", "conclusion"))]

    def _on_new_page(self, heading):
        """True, False, or None when only empty lines or a picture stand before it, which can fill the page."""
        paper, para, empty = self.paper, heading.para, False
        if para.new_page or para.break_first:
            return True
        # The title of the thesis and its author can stand above the word 摘要.
        above = 10 if part_key(para.text) in ("abstract_cn", "abstract_en") else 0
        titles = {item.position for item in paper.headings}
        after = para.section
        for place in range(heading.position - 1, -1, -1):
            para = paper.paras[place]
            if any(paper.word.sections[number].start != "continuous" for number in range(para.section + 1, after + 1)):
                return True
            after = para.section
            if para.source == "textbox":
                continue
            if para.break_last:
                return True
            if para.blank and not para.picture:
                if para.new_page:
                    return True
                empty = True
                continue
            if para.blank:
                return None
            if not above or place in titles or para.table is not None or SENTENCE.search(para.text):
                return None if empty else False
            if para.new_page or para.break_first:
                return True
            above -= 1
            if not above:
                return None
        return True

    # F-5

    def _section_spot(self, kind, message, number, part, *evidence):
        """A place that is a whole section of the Word file."""
        paper = self.paper
        first = next((item for item in paper.headings if item.para.section == number), None)
        start = next((para for para in paper.paras if para.section == number and not para.blank), None)
        return kind, Spot(message, evidence, first.text if first else paper.place(start) if start else "", None, number, part)

    @staticmethod
    def _holds(header):
        return header is not None and bool(header.text.strip() or header.fields or header.drawn)

    def _kinds(self, section):
        return {"default"} | ({"even"} if self.paper.word.even_pages else set()) | ({"first"} if section.first_page else set())

    def _pages(self, number, section, paras, later):
        """For each page that surely exists, the kinds of header it can have.

        Where a page ends is only known after layout. Only a page break, or more text than two pages hold, proves a further page.
        """
        while paras and paras[-1].blank and not paras[-1].picture:
            paras = paras[:-1]
        breaks = sum(para.page_breaks for para in paras) - (paras[-1].page_breaks if paras[-1].break_last else 0)
        breaks += sum(para.new_page and not before.break_last for before, para in zip(paras, paras[1:]))
        length = sum(1 if HAN.match(char) else 0.5 for para in paras for char in para.text if not char.isspace())
        count = min(3, 1 + max(breaks, int(length // FULL_PAGE)))
        plain_kinds = self._kinds(section) - {"first"}
        odd = None  # Whether the first page has an odd number
        if not later:
            told = {value for value in ({"oddPage": True, "evenPage": False}.get(section.start),
                                        None if section.first_number is None else section.first_number % 2 == 1,
                                        True if number == 0 and section.first_number is None else None) if value is not None}
            odd = told.pop() if len(told) == 1 else None
        pages = []
        for place in range(count):
            if odd is None or len(plain_kinds) == 1:
                pages.append(set(plain_kinds))
            else:
                pages.append({"default" if odd == (place % 2 == 0) else "even"})
        own = place = 0
        if section.first_page:
            pages[0] = pages[0] | {"first"} if later else {"first"}
            own = 1
        if odd is None and len(plain_kinds) == 2 and count - own >= 2:  # Two pages in a row are one odd and one even.
            pages[own:own + 2] = [{"default"}, {"even"}]
        return pages

    def _stretch(self, number, paras, later=False):
        word = self.paper.word
        section = word.sections[number]
        mine = lambda items: {item.kind: item for item in items if item.section == number}
        return Stretch(number, section, paras, mine(word.headers), mine(word.footers), later, self._kinds(section),
                       self._pages(number, section, paras, later))

    def _kind_name(self, kind):
        return {"first": "首页", "even": "偶数页", "default": "奇数页" if self.paper.word.even_pages else ""}[kind]

    def _judge(self, stretch, kind, part, wrong):
        """One place for the section when a page that surely exists shows it. `wrong` is {kind of page: (message, header)}."""
        sure = [page for page in stretch.pages if page <= set(wrong)]
        if not sure:
            if wrong:
                self._not_sure[f"{'、'.join(filter(None, map(self._kind_name, sorted(wrong)))) or '其他页'}的{'页眉' if part == 'header' else '页码'}可能有问题，"
                               "但看不出这一节有没有这种页，没有核对"].append(stretch.number)
            return
        shown = [name for name in ("default", "even", "first") if name in wrong]
        messages = defaultdict(list)
        for name in shown:
            messages[wrong[name][0]].append(name)
        whole = set(wrong) >= stretch.kinds
        said = "；".join((("" if whole and len(messages) == 1 else "、".join(filter(None, map(self._kind_name, names)))) + message)
                        for message, names in messages.items())
        texts = [re.sub(r"\s+", " ", header.text).strip() for name in shown if (header := wrong[name][1]) is not None]
        yield self._section_spot(kind, said, stretch.number, part, *(
            f"{'页眉' if part == 'header' else '页脚'}：{text}" for text in dict.fromkeys(texts) if text))

    def _in_middle(self, para):
        """Whether a line of a header or footer stands in the middle. None when it cannot be told."""
        layout, text = para.layout, para.text
        points = [value if value is not None else chars and chars * HEADER.size
                  for value, chars in ((layout.left, layout.left_chars), (layout.first, layout.first_chars))]
        if para.placed or None in points:
            return None
        if text.startswith("\t") and not text[1:2].isspace():
            return True if layout.align in ("left", "both") and self._middle_tab(layout, sum(points)) else None
        if text[:1].isspace() or "\t" in text.strip():
            return None
        if layout.align == "center":
            return True
        return False if abs(sum(points)) < 3 else None

    def _line_look(self, para, rule, smaller):
        """(aspect, message) of what is wrong with a line of a header or footer. Without a message it could not be read."""
        fonts, unknown = self._fonts(para, rule)
        if fonts:
            yield "字体", fonts[0]
        elif unknown:
            yield "字体", None
        if (sizes := self._sizes(para, rule)) and not (smaller and not self._sizes(para, replace(rule, size=SMALLER))):
            yield "字号", sizes[0]
        middle = self._in_middle(para)
        if middle is None:
            yield "对齐", None
        elif not middle:
            yield "对齐", f"{ALIGNS.get(para.layout.align, '左对齐')}，应为居中"

    def _looks(self, stretch, part, name, rule, smaller, lines):
        """`lines` is {kind of page: (header, its lines to compare)}."""
        wrong = defaultdict(dict)
        for kind, (header, paras) in lines.items():
            for para in paras:
                for aspect, message in self._line_look(para, rule, smaller):
                    if message is None:
                        self._not_sure[f"{name}的{aspect}读不出，没有核对"].append(stretch.number)
                    else:
                        wrong[aspect].setdefault(kind, (message, header))
        for aspect, found in wrong.items():
            yield from self._judge(stretch, f"{name}{aspect}不对", part, found)

    def _page_header(self, stretch):
        missing = {kind: ("没有页眉，从摘要起每页都应该有", None) for kind in stretch.kinds if not self._holds(stretch.headers.get(kind))}
        yield from self._judge(stretch, "没有页眉", "header", missing)
        resume = any(self.paper.part_of(para) in ("resume", "achievements") for para in stretch.paras)
        lines = {}
        for kind in stretch.kinds - set(missing):
            header = stretch.headers[kind]
            words = [para for para in header.paras if not para.blank and not re.fullmatch(rf"(?:[\s\d]|{DASH})*", para.text)]
            if words:
                lines[kind] = header, words
            elif header.drawn:
                self._not_sure["页眉是图片，没有核对"].append(stretch.number)
        yield from self._looks(stretch, "header", "页眉", HEADER, resume, lines)
        if not stretch.section.border:
            yield from self._judge(stretch, "页眉横线不对", "header", {
                kind: ("页眉下面没有横线", header) for kind, (header, _) in lines.items() if not header.line})

    @staticmethod
    def _counts(header):
        return header is not None and any(PAGE_FIELD.match(item) for item in header.fields)

    def _page_number(self, stretch):
        """How the page number is shown. Returns the footers (or headers) that hold it."""
        missing, above, lines, plain_kinds = {}, {}, {}, stretch.kinds
        for kind in plain_kinds:
            header, footer = stretch.headers.get(kind), stretch.footers.get(kind)
            if self._counts(footer):
                holders = [para for para in footer.paras if any(PAGE_FIELD.match(item) for item in para.fields)]
                lines[kind] = footer, [para for para in holders if not para.blank]
                if not lines[kind][1]:
                    self._not_sure["文件里没有存页码显示的样子，字体和字号没有核对"].append(stretch.number)
            elif self._counts(header):
                above[kind] = "页码在页眉里，应在页脚中间", header
            elif footer is not None and (footer.drawn or footer.fields or re.search(r"\d", footer.text)):
                self._not_sure["页脚里有数字、图片或别的域，看不出是不是页码，没有核对"].append(stretch.number)
            else:
                missing[kind] = "没有页码，从摘要起每页都应该有", None
        yield from self._judge(stretch, "没有页码", "footer", missing)
        yield from self._judge(stretch, "页码位置不对", "header", above)
        yield from self._looks(stretch, "footer", "页码", NUMBER, True, lines)
        yield from self._judge(stretch, "页码有修饰线", "footer", {
            kind: ("页码两侧有修饰线，应该只写数字", footer) for kind, (footer, paras) in lines.items()
            if stretch.section.numbering == "numberInDash" or any(DECORATED.search(plain(para.text)) for para in paras)})
        return {kind: footer for kind, (footer, _) in lines.items()} | {kind: header for kind, (_, header) in above.items()}

    @staticmethod
    def _form(section, header):
        """The form of the numbers. A switch in the field itself wins over the section."""
        field = next(item for item in header.fields if PAGE_FIELD.match(item))
        switch = re.search(r"\\\*\s*(roman|arabic|alphabetic|arabicdash)\b", field, re.I)
        if switch is None:
            return section.numbering
        name = switch[1].lower()
        if name.startswith("arabic"):
            return "decimal"
        return ("upper" if switch[1][0].isupper() else "lower") + ("Roman" if name == "roman" else "Letter")

    def _numbering(self, stretch, holders, chapter):
        """Roman numbers up to the table of contents, then Arabic ones from 1."""
        if not holders:
            return
        if any(WORKED_OUT.match(item) for header in holders.values() for item in header.fields):
            self._not_sure["页码是用公式算出来的，样式和起点没有核对"].append(stretch.number)
            return
        before = [para for para in stretch.paras if self.paper.position[id(para)] < chapter.position]
        front, both = bool(before), 0 < len(before) < len(stretch.paras)
        titles = {id(item.para) for item in self.paper.headings if part_key(item.para.text)}
        self._stranger |= front and not any(para.toc or id(para) in titles for para in before)
        if self._stranger and stretch.number <= chapter.para.section:
            self._not_sure["第一章前面有认不出的内容，可能是没有编号的绪论，页码样式和起点没有核对"].append(stretch.number)
            return
        wrong = {}
        for kind, header in holders.items():
            form = self._form(stretch.section, header)
            name = FORMS.get(form, "别的样式")
            if both:
                wrong[kind] = f"摘要到目录和第一章在同一节，页码都用{name}，应该前面用大写罗马数字，从第一章起用阿拉伯数字", header
            elif front and form != "upperRoman":
                wrong[kind] = f"页码用{name}，摘要到目录应为大写罗马数字", header
            elif not front and FORMS.get(form) != FORMS["decimal"]:
                wrong[kind] = f"页码用{name}，从第一章起应为阿拉伯数字", header
        yield from self._judge(stretch, "页码样式不对", "footer", wrong)
        if front:
            return
        first, sections = stretch.section.first_number, self.paper.word.sections
        if stretch.number == chapter.para.section:
            if first is None and any(item.first_number == 0 for item in sections[:stretch.number]):
                self._not_sure["前面有一节的页码从 0 开始，第一章的起点没有核对"].append(stretch.number)
            elif first is None and stretch.number:
                yield self._section_spot("页码起点不对", "第一章的页码接着前面的往下排，应该从 1 开始", stretch.number, "footer")
            elif first not in (None, 1):
                yield self._section_spot("页码起点不对", f"第一章的页码从 {first} 开始，应该从 1 开始", stretch.number, "footer")
        elif first == 1:
            yield self._section_spot("页码起点不对", "页码又从 1 开始，应该接着前面的往下排", stretch.number, "footer")
        elif first is not None:
            self._not_sure["另外设了起始页码，看不出能不能接上，没有核对"].append(stretch.number)

    def _setup(self, number, section):
        """Paper, margins, and how far the header and footer are from the edge."""
        word = self.paper.word
        width, height = (value and value / CM for value in section.size)
        if width and height and width > height:
            return  # Turned for a wide table
        if None in (width, height, *(section.margins[name] for name in (*MARGINS, *EDGES))):
            self._not_sure["文件里没有写全纸张大小或边距，没有核对"].append(number)
        if width and height and (abs(width - PAPER[0]) > CLOSE_CM or abs(height - PAPER[1]) > CLOSE_CM):
            yield self._section_spot("纸张不对", f"纸张是 {width:.1f}×{height:.1f} 厘米，应为 A4（21.0×29.7 厘米）", number, "page")
        for kind, names, unit in (("页边距不对", MARGINS, "边距"), ("页眉页脚位置不对", EDGES, "距边界")):
            said = []
            for name, (shown, wanted) in names.items():
                shows = any(item.section == number and self._holds(item) for item in (word.headers if name == "header" else word.footers))
                if (value := section.margins[name]) is None or names is EDGES and not shows:
                    continue
                value = abs(value) / CM
                binding = (section.margins["gutter"] or 0) / CM if name == "left" else 0
                if min(abs(value - wanted), abs(value + binding - wanted)) >= CLOSE_CM:
                    said.append(f"{shown}{unit} {value:.2f} 厘米，应为 {wanted:g} 厘米" if names is EDGES
                                else f"{shown}{unit}是 {value:.2f} 厘米，应为 {wanted:.1f} 厘米")
            if said:
                yield self._section_spot(kind, "；".join(said), number, "page")

    def _same_as_before(self, number):
        """Whether a section that goes on in the same page changes nothing that is checked here."""
        word = self.paper.word
        look = lambda place: ([(item.kind, item.text, item.fields, item.line) for items in (word.headers, word.footers)
                               for item in items if item.section == place], word.sections[place].size, word.sections[place].margins,
                              word.sections[place].numbering, word.sections[place].first_page)
        return word.sections[number].first_number is None and look(number) == look(number - 1)

    def _official(self, paras):
        """A page of the university itself. Its heading may not be recognized as one."""
        paper, mine = self.paper, {id(para) for para in paras}
        if all(paper.part_of(para) in OFFICIAL for para in paras):
            return True
        titled = any(id(item.para) in mine for item in paper.headings)
        return not titled and any(len(same(para.text)) <= 40 and OFFICIAL_TITLE.search(same(para.text)) for para in paras)

    def f5(self):
        """Page setup, headers and page numbers, one section of the Word file at a time (D-216)."""
        paper, self._not_sure = self.paper, defaultdict(list)
        self._stranger = False  # Something before the first chapter that no title explains
        content = defaultdict(list)
        for para in paper.paras:
            if not para.blank or para.picture or para.page_breaks:
                content[para.section].append(para)
        content = {number: paras for number, paras in content.items() if any(not para.blank or para.picture for para in paras)}
        chapter = next(iter(self._chapters()), None)
        begins = [item for item in paper.headings if part_key(item.para.text) in ("abstract_cn", "abstract_en", "toc")] + [chapter] * bool(chapter)
        begin = min(begins, key=lambda item: item.position) if begins else None
        for number, paras in content.items():
            section = paper.word.sections[number]
            if self._official(paras):
                continue
            if number and section.start in ("continuous", "nextColumn"):
                if not self._same_as_before(number):
                    self._not_sure["和前一节排在同一页上，页面设置、页眉和页码没有核对"].append(number)
                continue
            yield from self._setup(number, section)
            if begin is None:
                continue
            if paper.part_of(paras[0]) == "cover":
                yield from self._cover_number(number, paras)
            stretch = self._wanted(number, paras, begin)
            if stretch is None:
                continue
            yield from self._page_header(stretch)
            holders = yield from self._page_number(stretch)
            if chapter is None:
                self._not_sure["没有认出第一章，页码的样式和起点没有核对"].append(number)
            else:
                yield from self._numbering(stretch, holders, chapter)
        if begin is None:
            self.partly["F-5"] = "没有认出摘要和章节，分不清从哪一页起要有页眉和页码，页眉和页码没有核对"
            return
        name = lambda number: self._section_spot("", "", number, "")[1].section
        said = [f"{why}，在{self._where(map(name, numbers))}" for why, numbers in self._not_sure.items()]
        if said:
            self.partly["F-5"] = "；".join(said)

    def _wanted(self, number, paras, begin):
        """What in this section needs a header and a page number: from the abstract on, without the university's own pages."""
        position, titles = self.paper.position, {id(item.para) for item in self.paper.headings}
        start = 0
        if number <= begin.para.section:
            start = next((place for place, para in enumerate(paras) if position[id(para)] >= begin.position), len(paras))
            lead = paras[:start]
            if start < len(paras) and len(lead) <= 10 and not any(
                    id(para) in titles or para.page_breaks or para.table is not None or SENTENCE.search(para.text) for para in lead) and (
                    position[id(paras[start])] - position[id(paras[0])] <= start + 2):
                start = 0  # The title and the author above the abstract
        wanted = paras[start:]
        while wanted and self.paper.part_of(wanted[0]) in OFFICIAL and start:
            start, wanted = start + 1, wanted[1:]
        end = next((place for place, para in enumerate(wanted) if place and self.paper.part_of(para) in OFFICIAL and id(para) in titles), len(wanted))
        wanted = wanted[:end]
        return self._stretch(number, wanted, start > 0) if any(not para.blank or para.picture for para in wanted) else None

    def _cover_number(self, number, paras):
        """The cover has no page number."""
        paper = self.paper
        after = next((item for item in paper.headings if item.para.section == number), None)
        if after is not None:
            if not self._on_new_page(after):
                return
            paras = [para for para in paras if paper.part_of(para) == "cover"][:1]  # Only its first page is surely the cover.
        stretch = self._stretch(number, paras)
        yield from self._judge(stretch, "封面有页码", "footer", {
            kind: ("封面有页码，应该没有", holder) for kind in stretch.kinds
            for holder in (stretch.footers.get(kind), stretch.headers.get(kind)) if self._counts(holder)})

    # F-10

    def f10(self):
        """The abstracts and the table of contents."""
        paper, unknown, notes = self.paper, defaultdict(list), []
        headings = {key: [item for item in paper.headings if part_key(item.para.text) == key] for key in ("abstract_cn", "abstract_en", "toc")}
        if not any(headings.values()) and not paper.toc:
            skip("没有摘要和目录")
        read = yield from self._prose("abstract_cn", "中文摘要", ABSTRACT, unknown)
        if headings["abstract_cn"] and not read:
            notes.append("没有读到中文摘要的正文")
        for heading in headings["abstract_en"]:
            yield from self._report("ABSTRACT ", heading.para, self._compare(heading.para, ENGLISH_TITLE), unknown)
        english = list(self._english_text())
        for para in english:
            yield from self._report("英文摘要", para, self._compare(para, ENGLISH, spacing=not (para.formula or para.picture)), unknown)
        if headings["abstract_en"] and not english:
            notes.append("没有读到英文摘要的正文")
        if paper.toc:
            yield from self._contents(unknown, notes)
        elif headings["toc"]:
            notes.append("没有读到目录里的条目")
        if not read and not english and not paper.toc and not headings["abstract_en"]:
            unread("；".join(notes))
        self._tell_unknown("F-10", "处", unknown, notes)

    def _english_text(self):
        """The paragraphs of the English abstract that are whole sentences."""
        titles = {id(item.para) for item in self.paper.headings}
        for para in self.paper.paras:
            text = para.text.strip()
            if (para.source == "body" and self.paper.part_of(para) == "abstract_en" and id(para) not in titles and para.outline is None
                    and not para.toc and not para.listed and not HAN.search(text) and not KEYWORDS.match(text) and not OTHER_STYLE.search(para.style)
                    and len(re.findall(r"[A-Za-z]{2,}", text)) >= 8 and re.search(r"[.!?][\"”’')\]]*$", text)
                    and (para.layout.first or 0) >= 0 and (para.layout.first_chars or 0) >= 0
                    and (para.layout.left or 0) <= 12 and (para.layout.left_chars or 0) <= 1):
                yield para

    def _entry(self, para, text):
        """What a line of the table of contents stands for: front, chapter, section, either, or None when it is not certain."""
        key = part_key(text)
        if key in ("copyright", "abstract_cn", "abstract_en", "toc") or same(text) in ("封面", "中文封面", "英文封面"):
            return "front" if TOC_PAGE.search(plain(para.text)) else None
        if key:
            return None if key == "lists" else "either"
        item = Heading(para, 0)
        read_number(item, text)
        if item.unclear or not item.path:
            return None
        if item.letter:
            return "either"
        if len(item.path) > 1:
            return "section"
        arabic = item.number.isdecimal() and any(chapter.number.isdecimal() for chapter in self._chapters())
        return "chapter" if "章" in item.number or arabic or re.match(r"chapter", item.number, re.I) else None

    def _contents(self, unknown, notes):
        paper = self.paper
        lines = Counter(id(para) for para, _ in paper.toc)
        for para, text in paper.toc:
            level = self._entry(para, text)
            if level == "front":
                yield self.spot("目录列了摘要等前面的部分", f"目录里有“{text}”，应该从第一章开始", para, around(para.text))
            elif level and lines[id(para)] == 1:
                rule = TOC_OTHER if level == "section" else TOC_CHAPTER
                found = list(self._compare(para, rule))
                if level == "either":  # The rules only speak of chapters, so both ways are right.
                    others = {aspect: message for aspect, message, _ in self._compare(para, TOC_OTHER)}
                    found = [item for item in found if item[0] in others and (item[1] is None) == (others[item[0]] is None)]
                yield from self._report(rule.name, para, found, unknown)
        chapters = [item for item in self._chapters() if item.path and item.title.strip()]
        if paper.toc_unclear or paper.headings_unclear:
            notes.append("算不出标题编号，有没有漏列章标题没有核对")
        elif chapters:
            listed = {self._split(text)[0] for _, text in paper.toc}
            texts = [same(para.text) for para in paper.paras[:chapters[0].position]]
            for item in chapters:
                if self._split(item.text)[0] not in listed and not any(same(item.title) in text for text in texts):
                    yield self.spot("目录漏列章标题", "目录里没有这一章", item.para, around(item.text))

    # F-12

    def _parts(self):
        """(rank, heading) of each part and chapter in reading order, and the titles that may not be titles."""
        found, doubtful = [(RANKS["body"], item) for item in self._chapters()], []
        for item in self.paper.headings:
            key = part_key(item.para.text)
            if item.letter and len(item.path) == 1 and item.part == "appendix":
                key = "appendix"
            if key == "lists":
                key = "symbols" if re.search(r"符号|缩略|缩写", item.para.text) else None
            key = "resume" if key == "achievements" else key
            if key not in RANKS or item.para.outline:
                continue
            if item.certain and (item.para.outline == 0 or item.para.centered):
                found.append((RANKS[key], item))
            else:
                doubtful.append(item)
        count = Counter(rank for rank, _ in found)
        several = {RANKS[key] for key in ("body", "appendix", "resume")}
        found = [(rank, item) for rank, item in found if rank in several or count[rank] == 1]  # References after each chapter
        return sorted(found, key=lambda pair: pair[1].position), doubtful

    @staticmethod
    def _in_order(parts):
        """The places of the parts to keep, so that as few as possible stand in the wrong place. Chapters always stay."""
        best = []
        for place, (rank, _) in enumerate(parts):
            before = max((best[other] for other in range(place) if parts[other][0] <= rank), key=lambda run: run[0], default=(0, ()))
            best.append((before[0] + (1000 if rank == RANKS["body"] else 1), (*before[1], place)))
        return set(max(best, key=lambda run: run[0])[1])

    def f12(self):
        """The parts stand in the order the rules give, and each begins on a new page."""
        parts, doubtful = self._parts()
        if len(parts) < 2:
            unread("没有认出各部分和各章的标题")
        kept = self._in_order(parts)
        for place, (rank, item) in enumerate(parts):
            if place in kept:
                continue
            later = [other for number, (theirs, other) in enumerate(parts) if number in kept and number > place and theirs < rank]
            earlier = [other for number, (theirs, other) in enumerate(parts) if number in kept and number < place and theirs > rank]
            near, side, back = (later[0], "前面", "后面") if later else (earlier[-1], "后面", "前面")
            yield self.spot("顺序不对", f"“{item.text}”放在“{near.text}”{side}，应该在它{back}", item.para, around(item.text))
        empty, begun = [], set()
        for rank, item in parts:
            # Several appendices, or a resume and a list of papers, are one part.
            if rank != RANKS["body"] and rank in begun:
                continue
            begun.add(rank)
            fresh = self._on_new_page(item)
            if fresh is None:
                empty.append(item.text)
            elif not fresh:
                yield self.spot("没有另起页", "标题前没有分节、分页符，也没有设“段前分页”", item.para, around(item.text))
        said = [f"{len(empty)} 个标题前只有空行或图片，看不出有没有另起一页，没有核对，是{self._where(empty)}"] if empty else []
        if doubtful:
            said.append(f"不能确认是标题，顺序和另起页没有核对，是{self._where(item.text for item in doubtful)}")
        if said:
            self.partly["F-12"] = "；".join(said)
