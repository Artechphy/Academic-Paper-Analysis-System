"""The 13 checks. Each one reports only what the text itself proves, and says so when it could not tell (ADR-010)."""
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from enum import StrEnum
from itertools import groupby
import re

from app.format_check.numbering import chinese_number
from app.format_check.paper import (
    ANY_BRACKET_NUMBER, FRONT, MARK, Paper, around, part_key, plain, same, shown_number,
)
from app.format_check.word import Header, Para, read_word
from app.parsers.utils import chapter_number

# Change this whenever a check is changed, paused or resumed. Older results are kept but count as out of date.
CHECKER_VERSION = "2026-12-29.1"
# A check that reported something wrong goes here until it is fixed, for example {"C-5"}.
PAUSED: frozenset[str] = frozenset()

TITLES = {
    "C-1": "引用的文献序号存在", "C-2": "列出的文献都被引用", "C-3": "文献没有重复", "C-4": "文献编号和顺序",
    "C-5": "图、表、公式编号", "C-6": "提到的图、表、公式存在", "C-7": "标题编号", "C-8": "目录与正文标题一致",
    "C-9": "没有残留文字", "C-10": "中英文关键词数量", "C-11": "只用一种引用方式", "C-12": "页眉与论文一致",
    "C-13": "必备部分和封面项目",
}


class Status(StrEnum):
    PASSED = "passed"
    ISSUES = "issues"
    NOT_APPLICABLE = "not_applicable"
    UNREADABLE = "unreadable"


@dataclass(frozen=True)
class Issue:
    check: str
    message: str
    evidence: tuple[str, ...]  # Words from the paper that prove it.
    section: str  # The nearest heading.
    paragraph_index: int | None  # None when it is not about one paragraph, such as a page header.


@dataclass
class CheckResult:
    check: str
    title: str
    status: Status
    reason: str | None = None  # Why it was not checked, or which part was not.
    issues: list[Issue] = field(default_factory=list)


class NotChecked(Exception):
    def __init__(self, status, reason):
        super().__init__(reason)
        self.status, self.reason = status, reason


def _skip(reason):
    raise NotChecked(Status.NOT_APPLICABLE, reason)


def _unread(reason):
    raise NotChecked(Status.UNREADABLE, reason)


class _Checker:
    def __init__(self, paper: Paper):
        self.paper = paper
        self.explained_references = set()  # Reference numbers whose absence C-4 already explains.
        self.explained_captions = set()  # (kind, chapter, number) whose absence C-5 already explains.
        self.repeated_references = set()  # Entries C-3 already reports.
        self.partly = {}

    def issue(self, check, message, para: Para | None, *evidence):
        return Issue(check, message, tuple(item for item in evidence if item),
                     self.paper.place(para) if para is not None else "", para.index if para is not None else None)

    # References and citations

    def _numbered_references(self):
        paper = self.paper
        if not paper.reference_lists:
            _unread("没有找到参考文献表")
        if paper.reference_lists > 1:
            _unread("有多个参考文献表，不能确定引用的是哪一个")
        if paper.references_unclear:
            _unread("算不出参考文献的自动编号")
        if not paper.references:
            _unread("参考文献标题下没有读到文献")
        if paper.references[0].number is None:
            if self._author_years():
                _skip("引用采用著者-出版年方式")
            _unread("参考文献没有序号")
        return paper.references

    def c1(self):
        """A cited number has no entry."""
        references = self._numbered_references()
        numbers = {item.number for item in references}
        if not self.paper.citations:
            _unread("正文里没有认出方括号引用")
        wrong = {}
        for citation in self.paper.citations:
            for number in citation.numbers:
                if citation.sure and number not in numbers | self.explained_references:
                    wrong.setdefault(number, []).append(citation)
        for number, places in wrong.items():
            first = places[0]
            more = f"，全文共 {len(places)} 处" if len(places) > 1 else ""
            yield self.issue("C-1", f"引用了 [{number}]，参考文献里没有这一条{more}", first.para,
                             around(first.para.text, first.start, first.end), f"参考文献共 {len(references)} 条")

    def c2(self):
        """An entry is never cited."""
        references = self._numbered_references()
        if not self.paper.citations:
            _unread("正文里没有认出方括号引用")
        unused = [item for item in references if item.number not in self.paper.loosely_cited]
        if len(unused) > 1 and len(unused) * 2 > len(references):
            _unread("一半以上的文献没有找到方括号引用，正文可能用了别的引用方式")
        for item in unused:
            if id(item) not in self.repeated_references:
                yield self.issue("C-2", f"第 {item.number} 条文献在正文里没有引用", item.para, around(item.shown, width=80))

    def c3(self):
        """The same source is listed twice."""
        if not self.paper.reference_lists or not self.paper.references:
            _unread("没有读到参考文献")
        if self.paper.reference_lists > 1:
            _unread("有多个参考文献表，不同章可以列同一条文献")
        first = {}
        for order, item in enumerate(self.paper.references, 1):
            text = re.sub(r"[\W_]+", "", re.sub(r"\[\d{4}-\d{1,2}-\d{1,2}\]", "", same(item.text)))
            if len(text) < 12:
                continue
            if text in first:
                earlier, place = first[text]
                self.repeated_references.add(id(item))
                yield self.issue("C-3", f"第 {item.number or order} 条与第 {earlier.number or place} 条是同一篇文献", item.para,
                                 around(earlier.shown, width=80), around(item.shown, width=80))
            else:
                first[text] = item, order

    def c4(self):
        """Entry numbers repeat or skip, or do not follow the order in which they are first cited."""
        references = self._numbered_references()
        numbers = [item.number for item in references]
        self.explained_references |= set(range(1, max(numbers))) - set(numbers)
        previous = None
        for item in references:
            expected = previous.number + 1 if previous else 1
            if item.number != expected:
                before = f"第 {previous.number} 条之后是第 {item.number} 条" if previous else f"参考文献从第 {item.number} 条开始"
                yield self.issue("C-4", before, item.para, previous and around(previous.shown), around(item.shown))
                return
            previous = item
        if not self.paper.citations:
            _unread("正文里没有认出方括号引用，没有核对首次引用的顺序")
        main, first = [], {}
        elsewhere = set()
        for citation in self.paper.citations:
            para = citation.para
            in_text = (para.source == "body" and self.paper.part_of(para) == "body"
                       and id(para) not in self.paper.caption_paras)
            if in_text and citation.sure:
                for number in citation.numbers:
                    if number not in first and number in numbers:
                        first[number] = citation
                        main.append(number)
            else:  # Where a table, a note or an unclear bracket falls in the reading order is open to argument.
                elsewhere.update(citation.numbers)
        for place, number in enumerate(main):
            later = [other for other in main[place + 1:] if other < number and other not in elsewhere]
            later = [other for other in later if first[other] is not first[number]]  # [3, 1] is one citation.
            if later:
                early, late = first[number], first[min(later)]
                yield self.issue("C-4", f"[{number}] 比 [{min(later)}] 先引用，文献没有按首次引用的顺序编号", early.para,
                                 around(early.para.text, early.start, early.end), around(late.para.text, late.start, late.end))
                return

    AUTHOR_YEAR = re.compile(
        r"(?P<author>[A-Z][A-Za-z'’\-]+|[\u4e00-\u9fff]{2,4}?)(?:\s*(?:et al\.?|等人?|(?:and|&|和|与)\s*[A-Z\u4e00-\u9fff][A-Za-z\u4e00-\u9fff'’\-]{1,15}))?"
        r"\s*(?:[,，]\s*|\s*[(（]\s*|\s+)(?P<year>(?:19|20)\d{2})[a-z]?(?!\d|-\d|年)")

    def _author_years(self):
        """Citations by author and year, each confirmed by an entry with that author and year."""
        if not hasattr(self, "_found_author_years"):
            entries = [item.text for item in self.paper.references]
            found = []
            for para in self.paper.everything:
                if para.toc or self.paper.part_of(para) != "body":
                    continue
                text = self.paper.plain[id(para)]
                for match in self.AUTHOR_YEAR.finditer(text):
                    opened = text.rfind("(", 0, match.end())
                    if opened < 0 or ")" in text[opened:match.start("year")] or not re.match(r"[^()]*\)", text[match.end():]):
                        continue
                    # The author must open the entry. Any two words found somewhere in it prove nothing.
                    if any(entry.lstrip().startswith(match["author"]) and match["year"] in entry for entry in entries):
                        found.append((para, match.start(), match.end()))
            self._found_author_years = found
        return self._found_author_years

    def c11(self):
        """Numbers in one place, author and year in another."""
        numbered = [item for item in self.paper.citations if item.sure]
        named = []
        for para, start, end in self._author_years():
            text = self.paper.plain[id(para)]
            left = max(text.rfind(mark, 0, start) for mark in "。;!?") + 1
            right = min((place for mark in "。;!?" if (place := text.find(mark, end)) >= 0), default=len(text))
            if not ANY_BRACKET_NUMBER.search(text, left, right):
                named.append((para, start, end))
        if not numbered and not self._author_years():
            _skip("正文里没有认出引用")
        if numbered and named:
            number, name = numbered[0], named[0]
            shown = around(number.para.text, number.start, number.end), around(name[0].text, name[1], name[2])
            fewer = name[0] if len(named) <= len(numbered) else number.para
            yield self.issue("C-11", f"顺序编号（{len(numbered)} 处）和著者-出版年（{len(named)} 处）两种引用方式混用", fewer, *shown)

    # Captions

    def c5(self):
        """Figure, table and formula numbers repeat, skip, or belong to another chapter."""
        paper = self.paper
        if not paper.captions:
            if paper.captions_unclear:
                _unread("读不出图题或表题的编号")
            if self._mentions():
                _unread("正文提到了图、表或公式，但没有认出带编号的题注")
            _skip("没有带编号的图、表或公式")
        by_chapter = any(item.chapter is not None for item in paper.captions)
        if by_chapter and paper.headings_unclear:
            _unread("算不出标题编号，不能确定图表属于哪一章")
        for kind in ("图", "表", "式"):
            items = [item for item in paper.captions if item.kind == kind]
            straight = [item for item in items if item.chapter is None]
            if len(straight) * 2 > len(items):
                yield from self._sequence([item for item in straight if paper.part_of(item.para) == "body"], None)
                continue
            groups = defaultdict(list)
            for item in items:
                if item.chapter is not None and (item.letter or paper.part_of(item.para) == "body"):
                    groups[id(item.heading)].append(item)
            for group in groups.values():
                yield from self._sequence(group, group[0].heading)
        if paper.captions_unclear:
            _unread("有图题或表题的编号读不出，跳号和中英文题注是否一致没有核对")
        yield from self._two_languages()

    def _sequence(self, items, heading):
        """One chapter, or the whole paper when it is numbered straight through."""
        if not items:
            return
        paper, kind = self.paper, items[0].kind
        homes = {heading.path[0], (heading.meant or heading.path)[0]} if heading is not None and heading.path else set()
        if homes:
            chapters = {item.path[0] for item in paper.headings if item.path and item.letter == heading.letter}
            strange = [item for item in items if item.chapter not in homes | chapters]
            # Several captions of a chapter that was not found: more likely its title was missed than all of them are wrong.
            if len(strange) > 1 or strange and paper.starts_with(self._chapter_line(strange[0].chapter, strange[0].letter), 0, None):
                paper.mentioned_numbers.update((kind, item.chapter, item.number, item.letter) for item in strange)
                items = [item for item in items if item not in strange]
                if not items:
                    return
        home = heading.path[0] if homes else items[0].chapter
        if heading is not None and heading.path and heading.letter != items[0].letter:
            return
        foreign = [item for item in items if homes and item.chapter not in homes]
        for place, item in enumerate(items, 1):
            if item in foreign:
                self.explained_captions.update({(kind, home, place, item.letter), (kind, home, item.number, item.letter)})
        for chapter, run in groupby(items, key=lambda item: item.chapter if item in foreign else None):
            run = list(run)
            if chapter is not None:
                more = f"，这一章共 {len(run)} 处" if len(run) > 1 else ""
                yield self.issue("C-5", f"{run[0].shown} 在{self._chapter_name(heading)}，章号不符{more}",
                                 run[0].para, around(run[0].para.text), heading.text)
        own = [item for item in items if item not in foreign]
        numbers = Counter(item.number for item in own)
        taken = set(numbers) | {item.number for item in foreign} | {
            number for other, chapter, number, _ in paper.mentioned_numbers if other == kind and chapter == items[0].chapter}
        missing = [number for number in range(1, max(numbers, default=0)) if number not in taken]
        repeated = []
        earlier = {}
        for item in own:
            if item.number in earlier:
                # The same words twice are more likely one table continued on the next page.
                if same(item.title) != same(earlier[item.number].title) or kind == "式":
                    repeated.append((earlier[item.number], item))
            else:
                earlier[item.number] = item
        if paper.captions_unclear:
            # The caption that could not be read may explain a gap, but not a number that stands there twice.
            for first, item in repeated:
                yield self.issue("C-5", f"{item.shown} 重复", item.para, around(first.para.text), around(item.para.text))
            return
        for first, item in repeated:
            # The number this one should have had is missing for the same reason.
            gap = next((number for number in missing if number > item.number), None)
            place = items.index(item) + 1
            self.explained_captions.update((kind, item.chapter, number, item.letter) for number in (gap, place, item.number + 1) if number)
            if gap is not None:
                missing.remove(gap)
            yield self.issue("C-5", f"{item.shown} 重复", item.para, around(first.para.text), around(item.para.text))
        for number in missing:
            self.explained_captions.add((kind, items[0].chapter, number, items[0].letter))
        for _, run in groupby(enumerate(missing), key=lambda pair: pair[1] - pair[0]):
            run = [number for _, number in run]
            after = min((item for item in own if item.number > run[-1]), key=lambda item: item.number)
            before = max((item for item in own if item.number < run[0]), key=lambda item: item.number, default=None)
            message = f"{before.shown} 之后是 {after.shown}" if before else f"{after.shown} 之前没有更小的编号"
            yield self.issue("C-5", message, after.para, before and around(before.para.text), around(after.para.text))

    @staticmethod
    def _chapter_name(heading):
        return f"附录 {chr(64 + heading.path[0])}" if heading.letter else f"第 {heading.path[0]} 章"

    def _two_languages(self):
        for english in self.paper.english_captions:
            pair = next((item for item in self.paper.captions if item.kind == english.kind
                         and 0 < abs(item.position - english.position) <= 1), None)
            if pair and (pair.chapter, pair.number) != (english.chapter, english.number):
                self.explained_captions.add((english.kind, english.chapter, english.number, english.letter))
                yield self.issue("C-5", "中英文题注的编号不同", english.para, around(pair.para.text), around(english.para.text))

    MENTIONS = (
        ("图", re.compile(r"(?<![地试企意版蓝截贴视附拼草构])图\s*(?:(\d+|[A-Z])\s*(" + MARK + r")\s*)?(\d+)")),
        ("表", re.compile(r"(?<![代发外仪手钟报填电年量附一])表\s*(?:(\d+|[A-Z])\s*(" + MARK + r")\s*)?(\d+)")),
        ("式", re.compile(r"(?:公式|(?<=[如由见据将按入和与及用对在从把、，,。（(])式|^式)\s*\(?\s*(?:(\d+|[A-Z])\s*(" + MARK + r")\s*)?(\d+)\s*\)?")),
        ("图", re.compile(r"\b(?:Figure|Fig\.?)\s*(?:(\d+|[A-Z])\s*(" + MARK + r")\s*)?(\d+)")),
        ("表", re.compile(r"\bTable\s*(?:(\d+|[A-Z])\s*(" + MARK + r")\s*)?(\d+)")),
    )
    ELSEWHERE = re.compile(r"文献|原文|原著|原书|原论文|该书|该文|论文|书中|教材|报告|手册|标准|等人?|et al|[\]〕》]", re.I)

    def _mentions(self):
        """(kind, chapter, number, letter, separator, paragraph, start, end) for every figure, table or formula named in the text."""
        if hasattr(self, "_found_mentions"):
            return self._found_mentions
        paper, found = self.paper, []
        for para in paper.everything:
            if para.toc or para.outline is not None or id(para) in paper.caption_paras or paper.part_of(para) not in ("body", "appendix"):
                continue
            text = paper.level_text(para)
            for kind, pattern in self.MENTIONS:
                for match in pattern.finditer(text):
                    if re.match(r"\d|\s*[.．]\s*\d|\s*[%％‰倍万亿个项篇人元次种位年月日]", text[match.end():]):
                        continue  # 占代表 3.5%, 图 3.1.2 and the like
                    if self.ELSEWHERE.search(re.split(r"[。；;]", text[max(0, match.start() - 24):match.start()])[-1]):
                        continue  # A figure in someone else's work
                    chapter, letter = paper._chapter_value(match[1])
                    found.append((kind, chapter, int(match[3]), letter, match[2], para, match.start(), match.end()))
        self._found_mentions = found
        return found

    def c6(self):
        """The text names a figure, table or formula that is not there."""
        paper, mentions = self.paper, self._mentions()
        if not mentions:
            _skip("正文没有提到带编号的图、表或公式")
        if paper.captions_unclear:
            _unread("读不出图题或表题的编号")
        if paper.headings_unclear:
            _unread("算不出标题编号")
        known = {(item.kind, item.chapter, item.number, item.letter) for item in paper.captions + paper.english_captions}
        lost, unread = {}, []
        for kind, chapter, number, letter, mark, para, start, end in mentions:
            own = [item for item in paper.captions if item.kind == kind and (item.chapter is None) == (chapter is None)]
            if not own:
                if not any(item.kind == kind for item in paper.captions):
                    unread.append(kind)
                continue
            entry = kind, chapter, number, letter
            if entry in known or entry in paper.mentioned_numbers or entry in self.explained_captions:
                continue
            if letter and not any(item.letter for item in own):
                continue
            # 图 3-5 may mean figures 3 to 5 when captions are written 图 3.5.
            marks = {found[1] for item in own if (found := re.search(rf"(?:\d|[A-Z])\s*({MARK})\s*\d", paper.plain[id(item.para)]))}
            if mark and marks and mark not in marks:
                continue
            lost.setdefault(entry, []).append((para, start, end))
        for (kind, chapter, number, letter), places in lost.items():
            para, start, end = places[0]
            name = shown_number(paper.plain[id(para)][start:end])
            have = [item.shown for item in paper.captions if item.kind == kind and item.chapter == chapter and item.letter == letter]
            scope = "全文" if chapter is None else f"附录 {chr(64 + chapter)}" if letter else f"第 {chapter} 章"
            listed = "、".join(have[:3] + ["…"] * (len(have) > 6) + have[max(3, len(have) - 3):]) if have else "无"
            more = f"，全文共提到 {len(places)} 处" if len(places) > 1 else ""
            yield self.issue("C-6", f"提到了{name}，论文里没有这个编号{more}", para, around(para.text, start, end), f"{scope}已有的编号：{listed}")
        if unread:
            self.partly["C-6"] = f"没有认出带编号的{'、'.join('公式' if kind == '式' else kind for kind in dict.fromkeys(unread))}，提到它们的地方没有核对"

    # Headings

    def c7(self):
        """Heading numbers repeat, skip, or do not match the heading above."""
        paper = self.paper
        headings = [item for item in paper.headings if item.part in ("body", "appendix")]
        if not headings:
            _unread("没有认出正文标题")
        if paper.headings_unclear:
            _unread("算不出标题编号")
        if not any(item.path or item.local for item in headings):
            _skip("标题没有编号")
        body = [item for item in headings if item.part == "body"]
        yield from self._paths([item for item in body if item.path or item.level == 0])
        yield from self._locals(body)
        yield from self._appendices([item for item in headings if item.part == "appendix"])

    def _paths(self, headings):
        states, before, seen = [()], None, {}
        for item in headings:
            if not item.path:  # A chapter without a number, such as 绪论. What follows it cannot be judged.
                states, before = None, None
                continue
            if states is not None and not any(self._follows(state, item.path) for state in states):
                state = states[0]
                depth = min(len(item.path) - 1, len(state))
                beside = seen.get(state[:len(item.path)], before)  # The heading this one should follow
                item.meant = (*state[:depth], state[depth] + 1) if depth < len(state) else (*state, 1)
                parent = state[:len(item.path) - 1]
                repeated = seen.get(item.path)
                if repeated:
                    message, first = f"{item.number} 重复", repeated.text
                elif item.path[:-1] != parent:
                    message, first = f"{item.number} 与上级标题不符", before and before.text
                    if self._parent_written(before, item):
                        message = None
                else:
                    message = f"{beside.number} 之后是 {item.number}" if beside else f"标题从 {item.number} 开始"
                    first = beside and beside.text
                    if self._written_elsewhere(beside, item):
                        message = None
                if message:
                    item.flagged = True
                    yield self.issue("C-7", message, item.para, first, item.text)
                states = [item.path, item.meant]
            else:
                states = [item.path]
            seen.setdefault(item.path, item)
            before = item

    @staticmethod
    def _follows(state, path):
        if not state:
            return path in ((1,), (0,))
        depth = len(path) - 1
        if depth < len(state):
            return path == (*state[:depth], state[depth] + 1)
        return path == (*state, 1)

    @staticmethod
    def _chapter_line(number, letter):
        """How the title of a chapter or an appendix starts."""
        if letter:
            return rf"附\s*录\s*{chr(64 + number)}[^。；;]{{0,60}}$"
        return rf"(?:第\s*(?:{number}|{chinese_number(number) or number})\s*章|{number}[\s.、](?!\d))[^。；;]{{0,60}}$"

    def _parent_written(self, before, item):
        """The heading above this one is there, but was laid out so differently that it was not recognised."""
        start = before.position + 1 if before else 0
        if len(item.path) == 2:
            return self.paper.starts_with(self._chapter_line(item.path[0], item.letter), start, item.position)
        first, *rest = item.path[:-1]
        number = re.escape(".".join([chr(64 + first) if item.letter else str(first), *map(str, rest)]))
        return self.paper.starts_with(rf"{number}(?![\d.])", start, item.position)

    def _written_elsewhere(self, before, item):
        """The number that seems to be skipped starts a paragraph in between, so that heading was only laid out differently."""
        first, *rest = item.meant
        pattern = self._chapter_line(first, item.letter)
        if rest:
            number = re.escape(".".join([chr(64 + first) if item.letter else str(first), *map(str, rest)]))
            pattern = rf"{number}(?![\d.])"
        return self.paper.starts_with(pattern, before.position + 1 if before else 0, item.position)

    def _locals(self, headings):
        """第一节, 一、, （一）: start again under each parent, or run on through the paper. Both are fine."""
        last, group = {}, {}
        for item in headings:
            for key in [key for key in group if key[0] > item.level]:
                del group[key]
            if not item.local:
                continue
            form, number = item.local
            key = item.level, form
            before, running = group.get(key), last.get(key)
            allowed = {before.local[1] + 1} if before else {1} | ({running.local[1] + 1} if running else set())
            if number not in allowed:
                missing = range(before.local[1] + 1 if before else 1, number)  # Empty when the number goes back.
                if before and number == before.local[1]:
                    item.flagged = True
                    yield self.issue("C-7", f"{item.number} 重复", item.para, before.text, item.text)
                elif missing and not self._local_written(before, item, missing[0]):
                    item.flagged = True
                    message = f"{before.number} 之后是 {item.number}" if before else f"{item.number} 之前没有更小的编号"
                    yield self.issue("C-7", message, item.para, before and before.text, item.text)
                elif not missing:
                    item.flagged = True
                    yield self.issue("C-7", f"{before.number} 之后是 {item.number}" if before else f"从 {item.number} 开始",
                                     item.para, before and before.text, item.text)
            last[key] = group[key] = item

    def _local_written(self, before, item, number):
        forms = f"(?:{number}|{chinese_number(number) or number})"
        pattern = {"1": rf"第\s*{forms}\s*节", "2": rf"{forms}\s*、", "3": rf"\({forms}\)", "4": rf"\({forms}\)",
                   "5": rf"{forms}\)"}.get(item.local[0], rf"{forms}\s*[.、\s]")
        return self.paper.starts_with(pattern, before.position + 1 if before else 0, item.position)

    def _appendices(self, headings):
        tops = [item for item in headings if part_key(item.para.text) == "appendix"]
        if not tops:
            return
        lettered = [item for item in headings if item.letter]
        for item in tops:
            if not item.letter and not (item is tops[0] and lettered):  # A cover page that only says 附录 is fine.
                item.flagged = True
                yield self.issue("C-7", "附录没有按 A、B、C 编号", item.para, item.text)
        yield from self._paths(lettered)

    def c8(self):
        """A line in the table of contents differs from the heading."""
        paper = self.paper
        if not paper.toc:
            _skip("没有目录")
        if paper.toc_unclear or paper.headings_unclear:
            _unread("算不出标题编号")
        if not any(item.part == "body" for item in paper.headings):
            _unread("没有认出正文标题")
        texts = {self._split(item.text) for item in paper.headings}
        paragraphs = {same(para.text) for para in paper.paras if not para.toc}
        listed = {self._split(entry) for _, entry in paper.toc}
        free = [item for item in paper.headings if self._split(item.text) not in listed]
        for para, entry in paper.toc:
            if self._split(entry) in texts or same(entry) in paragraphs:
                continue
            number, title = self._split(entry)
            match = next((item for item in free if number and self._split(item.text)[0] == number), None) or next(
                (item for item in free if title and self._split(item.text)[1] == title), None)
            if match is not None:
                free.remove(match)
                if match.flagged and self._split(match.text)[1] == title:
                    continue  # Only the heading's number is wrong, and C-7 reports that.
                yield self.issue("C-8", "目录和正文标题不同", para, f"目录：{entry}", f"正文：{match.text}")
            elif title and not any(title in text for text in paragraphs):
                yield self.issue("C-8", "目录里的标题在正文里找不到", para, f"目录：{entry}")

    @staticmethod
    def _split(text):
        """(number, title) in a form that can be compared. 第1章 and 第一章 count as the same number."""
        text = re.sub(r"\s+", " ", plain(text)).strip()
        if (value := chapter_number(text)) is not None:
            return (value,), same(re.sub(r"^(?:第.*?章|chapter\s+\w+)[\s、.:]*", "", text, flags=re.I))
        if match := re.match(r"(\d+(?:\s*\.\s*\d+)*)[.、]?(?=\D)", text):
            return tuple(int(part) for part in match[1].split(".")), same(text[match.end():])
        return None, same(text)

    # Text

    LEFTOVERS = (
        (re.compile(r"错误\s*!\s*(?:未找到引用源|未定义书签|文档中没有指定样式的文字|未指定书签|超链接引用无效|未知的?文档属性名称|没有找到)[^，,;；)）]{0,12}?[。.]?|"
                    r"Error!\s*(?:Reference source not found|Bookmark not defined|No text of specified style|Hyperlink reference not valid)", re.I),
         " Word 的报错文字"),
        (re.compile(r"[(\[【〔<][^()\[\]【】〔〕<>]{0,20}(?:待补充|待完善|待补|待定|待更新|待修改|待添加|待填写|待核实|TODO|TBD)[^()\[\]【】〔〕<>]{0,12}[)\]】〕>]"),
         "没有写完的提示"),
        (re.compile(r"^\s*(?:此处|这里|该处|本节|内容|数据)?\s*(?:待补充|待完善|待补|待更新|待修改|待添加|TODO|TBD)\s*[。.:：…!]*\s*$"), "没有写完的提示"),
        (re.compile(r"(?<![A-Za-z0-9.\-_/:@“\"'‘《×])(?:X{3,}|x{3,}|×{3,})(?![A-Za-z0-9.\-_/:@”\"'’》×])"), "占位符"),
        (re.compile(r"(?<![正诚恰亦也果])(?:如|见)\s*[图表式]?\s*[.．\-]\s*所示|(?<![正诚恰亦也果])如所示"), "引用处缺少编号"),
        (re.compile(r"单击或点击此处输入文字|单击此处输入文字|Click or tap here to enter text", re.I), "模板提示文字"),
    )
    DISCUSSING = re.compile(r"(?:表示|代表|占位|形如|替换|替代|代替|标记为|记为|显示|提示|格式|字样|关键字|字符串)")

    def c9(self):
        """Text that was meant to be replaced before handing in."""
        for para in self.paper.everything:
            if para.toc:
                continue
            text = self.paper.plain[id(para)]
            taken = []
            for pattern, name in self.LEFTOVERS:
                for match in pattern.finditer(text):
                    if any(start < match.end() and match.start() < end for start, end in taken):
                        continue
                    quoted = re.search(r"[“\"'‘《`]\s*$", text[:match.start()]) and re.match(r"\s*[”\"'’》`]", text[match.end():])
                    near = text[max(0, match.start() - 8):match.start()] + "|" + text[match.end():match.end() + 8]
                    if quoted or self.DISCUSSING.search(near) and name != "引用处缺少编号":
                        continue
                    taken.append(match.span())
                    yield self.issue("C-9", f"残留{name}" if name != "引用处缺少编号" else name,
                                     para, around(para.text, *match.span()))
        for header in self._unique_headers():
            if match := self.LEFTOVERS[0][0].search(plain(header.text)):
                yield self.issue("C-9", "页眉残留 Word 的报错文字", None, header.text.strip())

    def c10(self):
        """The numbers of Chinese and English keywords differ."""
        chinese = self._keywords(r"\s*关\s*键\s*[词字]\s*[:：]?\s*", "abstract_cn")
        english = self._keywords(r"\s*key\s*-?\s*words?\s*[:：]?\s*", "abstract_en")
        if chinese is None or english is None:
            missing = "中文" if chinese is None else "英文"
            _unread(f"没有找到{missing if chinese or english else '中英文'}关键词")
        left, right = self._keyword_counts(chinese[1]), self._keyword_counts(english[1])
        if not left or not right:
            _unread("分不清关键词之间的间隔")
        if not left & right:
            yield self.issue("C-10", f"中文关键词 {min(left)} 个，英文 {min(right)} 个", english[0],
                             around(chinese[1], width=100), around(english[1], width=100))

    def _keywords(self, pattern, part):
        for place, para in enumerate(self.paper.paras):
            match = re.match(pattern, self.paper.plain[id(para)], re.I)
            if para.toc or not match or self.paper.part_of(para) not in FRONT | {"front", "cover"}:
                continue
            words = para.text[match.end():].strip()
            for following in self.paper.paras[place + 1:place + 3]:  # Keywords may start or go on in the next paragraph.
                if words and not re.search(r"[,，;；、]\s*$", words) or following.outline is not None or part_key(following.text):
                    break
                words = f"{words} {following.text.strip()}".strip()
            if words:
                return para, words
        return None

    @staticmethod
    def _keyword_counts(words):
        """Every count the separators allow. Empty when there is nothing to tell the words apart."""
        words = re.sub(r"\([^()]*\)", "", plain(words)).strip(" \t\n.。;；,，、")
        counts = set()
        for marks in (r";", r",", r"、", r";,", r",、", r";、", r";,、"):
            present = [mark for mark in marks if mark in words]
            if len(present) == len(marks):
                counts.add(len([item for item in re.split(f"[{marks}]", words) if item.strip()]))
        if counts:
            return counts
        if re.search(r"\s{2,}|\t", words):
            return {len(re.split(r"\s{2,}|\t", words))}
        return set() if re.search(r"\s", words) else {1}

    # Page headers

    def _unique_headers(self):
        seen = set()
        for header in self.paper.word.headers:
            if header.text.strip() and same(header.text) not in seen:
                seen.add(same(header.text))
                yield header

    DEGREE = re.compile(r"(硕士|博士)\s*(?:专业学位|研究生)?\s*(?:学位)?\s*论\s*文")

    def c12(self):
        """The page header names another chapter, or another degree."""
        paper = self.paper
        headers = [header for header in paper.word.headers if header.text.strip()]
        used = {para.section for para in paper.paras if not para.blank}
        headers = [header for header in headers if header.section in used]
        if not headers:
            _skip("没有页眉")
        cover = " ".join(re.sub(r"\s+", "", para.text) for para in self._cover())
        stated = self.DEGREE.search(cover)
        degrees = [(header, match[1]) for header in headers if (match := self.DEGREE.search(re.sub(r"\s+", "", header.text)))]
        count = Counter(degree for _, degree in degrees)
        right = stated[1] if stated else count.most_common(1)[0][0] if degrees else None
        reported = set()
        for header, degree in degrees:
            if degree != right and same(header.text) not in reported:
                reported.add(same(header.text))
                other = stated[0] if stated else next(item.text.strip() for item, value in degrees if value == right)
                yield self._header_issue(f"页眉写“{degree}”，{'封面' if stated else '其他页眉'}写“{right}”", header,
                                         f"{'封面' if stated else '其他页眉'}：{other}")
        for header in headers:
            if same(header.text) in reported or any(re.match(r"STYLEREF", item, re.I) for item in header.fields):
                continue  # STYLEREF copies the heading, so it always agrees.
            if issue := self._wrong_chapter(header):
                reported.add(same(header.text))
                yield issue

    def _header_issue(self, message, header: Header, *evidence):
        first = next((item for item in self.paper.headings if item.para.section == header.section), None)
        section = first.text if first else ""
        return Issue("C-12", message, (f"页眉：{re.sub(chr(10), ' ', header.text).strip()}", *evidence), section, None)

    def _wrong_chapter(self, header: Header):
        paper = self.paper
        inside = [item for item in paper.headings if item.para.section == header.section]
        first = next((place for place, para in enumerate(paper.paras) if para.section == header.section and not para.blank), None)
        if first is None:
            return None
        if not inside or inside[0].position > first:  # The section starts in the middle of an earlier part.
            inside = [item for item in [paper.heading_of(paper.paras[first])] if item] + inside
        lines = [line.strip() for line in header.text.split("\n") if line.strip()]
        for line in lines:
            line = re.sub(r"\s*[-—]?\s*\d*\s*[-—]?\s*$", "", line)
            value, title = self._split(line)
            chapters = [item for item in inside if item.level == 0 and item.path]
            if chapter_number(line) is not None:
                if not chapters:
                    chapters = [chapter for item in inside if (chapter := paper.chapter_of(item.para)) and chapter.path]
                if not chapters:
                    continue
                wrong = next((item for item in chapters if not self._short_for(value, title, item)), None)
                if wrong is not None:
                    return self._header_issue("页眉与章名不同", header, f"正文：{wrong.text}")
            elif (key := part_key(line)) and inside:
                keys = {part_key(item.para.text) for item in inside}
                if key not in keys and None not in keys:
                    return self._header_issue("页眉与所在部分不同", header, f"正文：{inside[-1].text}")
        return None

    def _short_for(self, value, title, heading):
        """Whether the header is this chapter's name, perhaps shortened."""
        number, full = self._split(heading.text)
        if value != number:
            return False
        letters = iter(full)
        return all(char in letters for char in re.sub(r"[.…·]+", "", title))

    # Parts of the thesis

    COVER_ITEMS = (
        ("姓名", r"(?:作者)?姓名|作者|(?:学生|研究生)姓名"), ("学号", r"学号"), ("院系", r"院系|学院|培养单位|所在单位|系所"),
        ("专业", r"(?:学科)?专业(?:名称)?|专业学位类别|专业学位领域"), ("研究方向", r"研究方向"),
        ("导师", r"(?:指导)?(?:导师|教师)(?:姓名)?"),
    )
    TEMPLATE = re.compile(r"[Xx×＊*]{2,}|_{2,}|＿{2,}|[□○◯〇]{2,}|某某|请填写|请输入|在此(?:处)?(?:填写|输入)|此处(?:填写|输入)|单击|点击")

    def _cover(self):
        """Everything before the first fixed part."""
        end = next((item.position for item in self.paper.headings if part_key(item.para.text) or item.path), len(self.paper.paras))
        toc = next((place for place, para in enumerate(self.paper.paras) if para.toc), end)
        return [para for para in self.paper.paras[:min(end, toc)] if not para.blank or para.picture]

    def c13(self):
        """A required part is missing, or an item on the cover is empty or still holds the template's words."""
        paper = self.paper
        cover = self._cover()
        keys = {part_key(item.para.text) for item in paper.headings}
        texts = [same(para.text) for para in paper.paras if not para.toc]
        lines = [same(para.text) for para in cover if para.text.replace("\ufffc", "").strip()]
        if not lines:
            if any(para.picture for para in cover):
                self.partly["C-13"] = "封面是图片，封面项目没有核对"
            else:
                yield Issue("C-13", "缺少封面", (), "", None)
        else:
            yield from self._cover_items(cover)
            if not self._english_cover():
                if self._picture_after_cover_items():
                    self.partly["C-13"] = "没有读到英文封面的文字，它可能是图片，没有核对"
                else:
                    yield Issue("C-13", "缺少英文封面", (), "", None)
        found = {
            "版权声明": "copyright" in keys or any("版权声明" in text for text in texts),
            "中文摘要": "abstract_cn" in keys or any(re.match(r"(?:中文)?摘要[:：]?", text) for text in texts),
            "英文摘要": "abstract_en" in keys or any(re.match(r"abstract\b", text) for text in texts),
            "目录": "toc" in keys or bool(paper.toc),
            "参考文献": bool(paper.reference_lists) or any(text == "参考文献" for text in texts),
        }
        for name, present in found.items():
            if not present:
                yield Issue("C-13", f"缺少{name}", (), "", None)

    ENGLISH_LINE = re.compile(r"[A-Za-z]{3,}[^A-Za-z\u4e00-\u9fff]+[A-Za-z]{2,}")
    ENGLISH_COVER = re.compile(r"peking university|candidate|thesis|dissertation|submitted|fulfil", re.I)

    def _before_body(self):
        end = next((item.position for item in self.paper.headings if item.part == "body"), len(self.paper.paras))
        return [para for para in self.paper.paras[:end] if not para.toc]

    def _english_cover(self):
        """Whether anything before the first chapter can be the English cover.

        One line in English is enough, wherever it stands. A title in two languages on the Chinese cover therefore hides a
        missing English cover, but a cover laid out in an unusual way is never called missing. Only the English abstract
        has lines of its own: there, and in the few lines above it, the words of a cover are needed.
        """
        above = self._above_english_abstract()
        for para in self._before_body():
            of_abstract = id(para) in above or self.paper.part_of(para) == "abstract_en"
            for line in self.paper.plain[id(para)].split("\n"):
                if re.search(r"[\u4e00-\u9fff]", line) or not self.ENGLISH_LINE.search(line):
                    continue
                if not of_abstract or len(line) <= 120 and self.ENGLISH_COVER.search(line):
                    return True
        return False

    def _above_english_abstract(self):
        """Title, author and "Directed by" between the Chinese abstract and the word ABSTRACT. More lines may be a cover."""
        heading = next((item for item in self.paper.headings if item.part == "abstract_en"), None)
        found = set()
        for para in reversed(self.paper.paras[:heading.position] if heading else []):
            text = self.paper.plain[id(para)]
            if re.search(r"[\u4e00-\u9fff]", text) or self.paper.part_of(para) != "abstract_cn":
                break
            if text.strip():
                found.add(id(para))
        return found if len(found) <= 5 else set()

    def _picture_after_cover_items(self):
        """A picture above the author's name is the emblem of the university. One further down may be a scanned cover."""
        started = False
        for para in self._before_body():
            started |= re.search(r"姓名|作者|学号", re.sub(r"\s", "", para.text)) is not None
            if started and para.picture:
                return True
        return False

    def _cover_items(self, cover):
        lines = []  # A label and what is filled in may be in one line, two cells or two paragraphs.
        for para in cover:
            lines += [(para, line.strip()) for line in plain(para.text).replace("\ufffc", " ").split("\n") if line.strip()]
        labels = {}
        for place, (_, line) in enumerate(lines):
            compact = re.sub(r"[\s()/、]+", "", line)  # 院（系）, 姓　名
            for name, pattern in self.COVER_ITEMS:
                if match := re.match(rf"(?:{pattern})(?=[:：]|$|_|[^\u4e00-\u9fff])[:：]?", compact):
                    labels.setdefault(place, (name, compact[match.end():]))
                    break
                if name not in ("姓名", "专业") and (match := re.match(rf"(?:{pattern})", line)) and re.match(r"\s", line[match.end():]):
                    labels.setdefault(place, (name, compact[len(match[0]):]))
                    break
        names = {name for name, _ in labels.values()}
        written = "".join(re.sub(r"[\s()/、]+", "", line) for _, line in lines)
        for name, pattern in self.COVER_ITEMS:
            if name not in names and not re.search(pattern, written):  # Otherwise it is there, only laid out differently.
                yield self.issue("C-13", f"封面没有“{name}”", cover[0])
        for place, (name, value) in labels.items():
            para, line = lines[place]
            if not value and place + 1 < len(lines) and place + 1 not in labels:
                value = lines[place + 1][1]
            if not value.strip("_＿:： "):
                yield self.issue("C-13", f"封面的“{name}”空着", para, line)
            elif self.TEMPLATE.search(value):
                yield self.issue("C-13", f"封面的“{name}”还是模板文字", para, around(value))


# C-7 comes before C-5 and C-8, C-5 before C-6, C-4 before C-1 and C-3 before C-2: the cause is reported, not what follows from it.
ORDER = ("C-7", "C-5", "C-6", "C-8", "C-4", "C-3", "C-1", "C-2", "C-9", "C-10", "C-11", "C-12", "C-13")


def check_docx(content: bytes) -> list[CheckResult]:
    """All 13 results, C-1 first. Raises ParseError when the file cannot be read as a Word document."""
    checker = _Checker(Paper(read_word(content)))
    results = {}
    for check in ORDER:
        result = CheckResult(check, TITLES[check], Status.PASSED)
        try:
            for issue in getattr(checker, f"c{check[2:]}")():
                result.issues.append(issue)
        except NotChecked as stopped:
            result.status, result.reason = stopped.status, stopped.reason
        if result.issues:
            result.status = Status.ISSUES
        elif check in checker.partly:
            result.status = Status.UNREADABLE
        result.reason = checker.partly.get(check, result.reason)
        if check in PAUSED:
            result = CheckResult(check, TITLES[check], Status.NOT_APPLICABLE, "暂停检查")
        results[check] = result
    return [results[check] for check in TITLES]
