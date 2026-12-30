"""F-4, F-9, F-11 and F-16: the list of references, the marks that point to it, and footnotes (D-223)."""
from collections import defaultdict
from dataclasses import replace
import re

from app.format_check.pages import Pages
from app.format_check.paper import ANY_BRACKET_NUMBER, around, plain
from app.format_check.result import skip, unread
from app.format_check.typesetting import CLOSE, SONG, TIMES, Rule
from app.format_check.word import OBJECT

ENTRY = Rule("文献", SONG, (TIMES,), 10.5, None, ("exact", 16), 3, 0)
NOTE = Rule("脚注", SONG, (SONG, TIMES), 9, ("both",), ("auto", 1), 0, 0)
NOTE_LINE = "exact", 20  # One of the template's own footnotes has this instead.
CIRCLED = {"decimalEnclosedCircle", "decimalEnclosedCircleChinese"}
NOTE_FORMS = {"decimal": "1、2、3", "decimalFullWidth": "１、２、３", "upperRoman": "I、II、III", "lowerRoman": "i、ii、iii", "upperLetter": "A、B、C",
              "lowerLetter": "a、b、c", "chicago": "*、†、‡", "chineseCounting": "一、二、三", "chineseCountingThousand": "一、二、三",
              "japaneseCounting": "一、二、三", "decimalEnclosedParen": "⑴、⑵、⑶", "decimalEnclosedFullstop": "⒈、⒉、⒊"}
YEAR = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")
# [J], [EB/ OL], 【M】. A bracket left open or never opened is a slip of the pen, not a missing mark.
SOURCE_TYPE = re.compile(r"[\[【〔]\s*[A-Z]{1,3}\s*(?:[/|,;.\-]\s*[A-Z]{1,4}\s*)?(?![A-Z./])|(?<![A-Z\[])[A-Z]{1,2}(?:\s*/\s*[A-Z]{2})?\s*[\]】〕]", re.I)

IN_SENTENCE = re.compile(r"(?:文献|参考|参阅|(?<![意常偏预])见|\brefs?\.?|\breferences?)$", re.I)
# After these words a bracket can also be a label, an index or an interval. Longer words that only end like them, such as 数据 and 应用, do not count.
UNSURE_AFTER = re.compile(
    r"(?:报告|标准|规范|编号|序号|下标|数组|向量|矩阵|集合|区间|范围|取值|序列|元素|步骤|选项|附件|附录|(?<![课主话议])题|图|(?<![代发])表"
    r"|(?<![方模形样格])式|(?<!关)注|条|(?<!文)章|(?<![环调情])节|项|号|列|(?<![执运进银])行|第|如|(?<![理自])由|(?<![数证])据|按|照|与|和|及|或|对"
    r"|(?<!存)在|从|(?<![应作费效])用|于|(?<!行)为|是|到|至|即|(?<!提)取|有|含|令|(?<![建假])设)$")
MARKED_WORD = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff”’》」』]$")


class Sources(Pages):
    # The list of references

    def _entries(self):
        """The entries that were surely recognized. Without numbers, a paragraph with a year is taken as one."""
        paper = self.paper
        if not paper.reference_lists:
            unread("没有找到参考文献表")
        entries = [item for item in paper.references if item.number is not None or YEAR.search(item.text)]
        if not entries:
            unread("参考文献标题下没有读到文献")
        return entries

    def f4(self):
        """How the list of references looks."""
        entries, unknown, others = self._entries(), defaultdict(list), []
        paras = {id(item.para): item.para for item in entries}
        for para in paras.values():
            if para.source != "body":
                unknown["排版", "放在表格或文本框里"].append(para)
                continue
            found = list(self._compare(para, ENTRY, spacing=not (para.formula or para.picture)))
            if indent := self._hanging(para, sum(item.para is para for item in entries)):
                found.append(indent)
            yield from self._report("文献", para, found, unknown)
        for item in entries:
            if item.number is not None and (match := re.match(r"\(\s*\d+\s*\)|\d+\s*[.、]", plain(item.shown).strip())):
                yield self.spot("文献序号写法不对", f"序号写成“{match[0]}”，应放在方括号里，如“[{item.number}]”", item.para, around(item.shown))
        if any(item.number is None for item in entries):
            others.append("没有读到文献的序号，序号写法没有核对")
        self._tell_unknown("F-4", "条文献", unknown, others)

    @staticmethod
    def _hanging(para, entries):
        layout = para.layout
        if entries > 1:
            return "缩进", None, "一段里写了几条"
        if (layout.first or 0) < 0 or (layout.first_chars or 0) < 0 or para.list_hangs:
            return None
        if layout.first is None and layout.first_chars is None or para.listed and para.list_hangs is None:
            return "缩进", None, "算不出实际缩进"
        return "缩进", "没有悬挂缩进", [around(para.text)]

    def f16(self):
        """Every entry says what kind of source it is, such as [J]."""
        entries, unknown = self._entries(), defaultdict(list)
        numbered = entries[0].number is not None
        some = any(SOURCE_TYPE.search(plain(item.text + item.more)) for item in self.paper.references)
        read = 0
        for item in entries:
            whole = plain(item.text + item.more)
            if SOURCE_TYPE.search(whole):
                read += 1
            elif OBJECT in whole or len(whole) < 8:
                unknown["类型标志", "没有读全"].append(item.para)
            elif not numbered and some:
                unknown["类型标志", "文献没有序号，分不清是不是另一条的续行"].append(item.para)
            else:
                read += 1
                yield self.spot("文献缺类型标志", "没有方括号标出的类型标志，如 [J]、[M]", item.para, around(item.shown, width=80))
        if not read:
            unread("没有读全文献")
        self._tell_unknown("F-16", "条文献", unknown)

    # Citations

    def _named_only(self):
        """Citations by author and year in sentences that do not also give a number."""
        named = []
        for para, start, end in self._author_years():
            text = self.paper.plain[id(para)]
            left = max(text.rfind(mark, 0, start) for mark in "。;!?") + 1
            right = min((place for mark in "。;!?" if (place := text.find(mark, end)) >= 0), default=len(text))
            raised = any(up and char.isdigit() for char, up in zip(text[left:right], para.raised[left:right], strict=True))
            if not raised and not ANY_BRACKET_NUMBER.search(text, left, right):
                named.append((para, start, end))
        return named

    def f9(self):
        """Numbers in raised brackets. Which numbers they are is not looked at here."""
        paper, unknown, read = self.paper, defaultdict(list), 0
        if not any(item.sure for item in paper.citations):
            for para, start, end in self._named_only():
                read += 1
                yield self.spot("引用方式不对", "用了著者-出版年，应该用方括号里的上标序号", para, around(para.text, start, end))
        listed, before = {item.number for item in paper.references} - {None}, None
        for item in paper.citations:
            if paper.part_of(item.para) != "body":
                continue
            if any(item.para.raised[item.start:item.end]):
                verdict = "right"
            else:
                verdict = self._flat(item, listed, before)
            before = item, verdict
            read += verdict in ("right", "wrong", "word")
            if verdict == "wrong":
                yield self.spot("引用序号没用上标", f"“{item.para.text[item.start:item.end]}”没有用上标", item.para,
                                around(item.para.text, item.start, item.end))
            elif verdict == "unsure":
                unknown["上标", "说不准是不是引用标注"].append(item.para)
        if not read:
            unread("正文里没有认出引用")
        self._tell_unknown("F-9", "个方括号", unknown)

    def _flat(self, item, listed, before):
        """What a bracket on the line is: wrong, a word of the sentence, unsure, or None when it does not point to the list."""
        para, text = item.para, self.paper.plain[id(item.para)]
        if not set(item.numbers) <= listed:
            return None
        if before and before[0].para is para and not text[before[0].end:item.start].strip(" \t、,;和与及"):
            return "unsure" if before[1] == "right" else before[1] or "unsure"  # [3]、[4] are of one kind.
        lead = text[:item.start].rstrip()
        if IN_SENTENCE.search(lead):
            return "word"
        if (para.source != "body" or para.outline is not None or id(para) in self.paper.caption_paras or UNSURE_AFTER.search(lead)
                or re.fullmatch(r"[\[〔]\s*\d+\s*,\s*\d+\s*[\]〕]", text[item.start:item.end])):
            return "unsure"
        return "wrong" if MARKED_WORD.search(lead) or lead.endswith("。") and not text[item.end:].strip() else "unsure"

    # Footnotes

    def f11(self):
        """The footnotes of the chapters. The one that names a fund on the page of the abstract has a form of its own."""
        paper, notes, unknown, others = self.paper, defaultdict(list), defaultdict(list), []
        for para in paper.word.notes:
            if para.source == "footnote" and not para.blank:
                notes[para.note].append(para)
        mine = [paras for paras in notes.values() if paper.part_of(paras[0]) == "body"]
        if not mine:
            skip("正文里没有脚注")
        for paras in mine:
            wrong = defaultdict(list)
            for para in paras:
                for aspect, message, evidence in self._compare(para, NOTE, spacing=not (para.formula or para.picture)):
                    if message is None:
                        if paras[0] not in unknown[aspect, evidence]:
                            unknown[aspect, evidence].append(paras[0])
                    elif aspect != "行距" or para.layout.line[0] != NOTE_LINE[0] or abs(para.layout.line[1] - NOTE_LINE[1]) >= CLOSE:
                        wrong[aspect].append((message, evidence))
            for aspect, places in wrong.items():
                yield self._note_spot(f"脚注{aspect}不对", "；".join(dict.fromkeys(message for message, _ in places)), paras[0], *places[0][1])
        yield from self._note_numbers(mine, notes, others)
        self._tell_unknown("F-11", "条脚注", unknown, others)

    def _note_spot(self, kind, message, para, *evidence):
        kind, spot = self.spot(kind, message, para, *evidence)
        return kind, replace(spot, part="footnote")

    def _note_numbers(self, mine, notes, others):
        """The form of the numbers, and whether they begin again on each page. Both are settings of the whole paper: one place."""
        paper, hosts = self.paper, {}
        for number, para in enumerate(paper.paras):
            hosts.setdefault(para.index, number)
        by_hand = [paras[0] for paras in mine if paras[0].note_mark is not None and not re.fullmatch(r"\s*[\u2460-\u2473]\s*", paras[0].note_mark)]
        if by_hand:
            others.append(f"{len(by_hand)} 条脚注的编号是手工打的，没有核对")
        placed = sorted(((hosts[paras[0].index], paras[0]) for paras in notes.values()
                         if paras[0].note_mark is None and paras[0].index in hosts), key=lambda item: item[0])
        chapters = {id(paras[0]) for paras in mine}
        section = lambda place: paper.word.sections[paper.paras[place].section]
        forms = [(para, section(place).note_form) for place, para in placed if id(para) in chapters]
        if wrong := next(((para, form) for para, form in forms if form in NOTE_FORMS), None):
            para, form = wrong
            yield self._note_spot("脚注编号样式不对", f"脚注用 {NOTE_FORMS[form]} 编号，应该用①②③", para, around(para.text))
        elif any(form not in CIRCLED for _, form in forms):
            others.append("算不出脚注的编号样式")
        unsure = False
        for (before, _), (place, para) in zip(placed, placed[1:]):
            restart = section(place).note_restart
            if id(para) not in chapters or restart == "eachPage" or restart == "eachSect" and paper.paras[before].section != paper.paras[place].section:
                continue
            if self._page_between(before, place):
                yield self._note_spot("脚注没有每页重编号", "脚注的编号接着前面一页往下排，应该每页重新编号", para, around(para.text))
                return
            unsure = True
        if unsure:
            others.append("脚注没有设成每页重新编号，看不出这些脚注是不是在同一页，没有核对")

    def _page_between(self, before, place):
        """Whether a page surely ends between two paragraphs."""
        paras, sections = self.paper.paras, self.paper.word.sections
        if any(sections[number].start in ("nextPage", "oddPage", "evenPage") for number in range(paras[before].section + 1, paras[place].section + 1)):
            return True
        if paras[before].page_breaks and paras[before].break_last or any(item.page_breaks for item in paras[before + 1:place]):
            return True
        return bool(paras[place].page_breaks and paras[place].break_first) or any(
            item.new_page and item.source == "body" for item in paras[before + 1:place + 1])
