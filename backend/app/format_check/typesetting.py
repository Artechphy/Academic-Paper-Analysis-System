"""F-1 and F-2, and what the other checks of the format share: does the text look the way the rules ask? Only what is certainly body text or a title is compared (D-204, D-220)."""
from collections import defaultdict
from dataclasses import dataclass
import re

from app.format_check.paper import CN, around, part_key, plain
from app.format_check.result import unread

SONG, HEI, FANG, TIMES, ARIAL = "宋体", "黑体", "仿宋", "Times New Roman", "Arial"
# Names of one kind of font from different makers, without spaces and in lower case.
FAMILIES = {
    SONG: r"宋体|simsun|新宋体|nsimsun|中易宋体|华文宋体|stsong|宋体-?简|songtisc|songti|方正书宋.*|fzshusong.*|思源宋体.*|sourcehanserif.*|notoserifcjk.*",
    HEI: r"黑体|simhei|中易黑体|华文黑体|stheiti|黑体-?简|heitisc|heiti|方正黑体.*|fzhei.*|思源黑体.*|sourcehansans.*|notosanscjk.*",
    FANG: r"仿宋(?:体|gb2312)?|中易仿宋|华文仿宋|simfang|fangsong(?:gb2312)?|stfangsong|方正仿宋.*|fzfangsong.*",
    TIMES: r"timesnewroman.*|times",
    ARIAL: r"arial(?:mt|regular)?",
}
# Letters in these fonts are symbols, formulas or code, not English words.
NOT_ENGLISH = re.compile(r"symbol|wingdings|webdings|mtextra|math|euclid|courier|consol|mono|menlo|monaco|code", re.I)
SIZES = {42: "初号", 36: "小初", 26: "一号", 24: "小一号", 22: "二号", 18: "小二号", 16: "三号", 15: "小三号", 14: "四号", 12: "小四号",
         10.5: "五号", 9: "小五号", 7.5: "六号"}
ALIGNS = {"left": "左对齐", "center": "居中", "right": "右对齐", "distribute": "分散对齐", "both": "两端对齐"}
CLOSE = 0.5  # Points. A smaller difference comes from rounding.
CLOSE_CHARS = 0.25


@dataclass(frozen=True)
class Rule:
    name: str
    han: str | None
    latin: tuple[str, ...] | None  # None when the rules do not say.
    size: float
    align: tuple[str, ...] | None  # The first one is what the rules say.
    line: tuple[str, float]
    before: float
    after: float


BODY = Rule("正文", SONG, (TIMES,), 12, ("both",), ("exact", 20), 0, 0)
CHAPTER = Rule("章标题和同级标题", HEI, (HEI, TIMES), 16, ("center",), ("auto", 1), 24, 18)
# The template's own style for 2.1.1 is justified although its text asks for left. On one line they look the same.
SECTIONS = {
    2: Rule("一级节标题", HEI, (HEI, TIMES), 14, ("left", "both"), ("exact", 20), 24, 6),
    3: Rule("二级节标题", HEI, (HEI, TIMES), 13, ("left", "both"), ("exact", 20), 12, 6),
    4: Rule("三级节标题", HEI, (HEI, TIMES), 12, ("left", "both"), ("exact", 20), 12, 6),
}

OTHER_STYLE = re.compile(
    r"list|列表|列出|项目|quot|引用|引文|摘录|code|代码|程序|算法|源码|preformatted|algorithm|plain text|纯文本|caption|题注|图|表|公式|equation|formula"
    r"|title|标题|heading|toc|目录|footnote|脚注|尾注|endnote|bibliography|文献", re.I)
LIST_START = re.compile(
    rf"\s*(?:\(\s*(?:\d{{1,2}}|[A-Za-z]|[ivxIVX]+|[{CN}]+)\s*\)|\d{{1,2}}\s*(?:[.、)](?!\d))|[A-Za-z]\s*[.、)]|[{CN}]+\s*、"
    rf"|[\u2460-\u24ff\u2776-\u2793]|[•·●○■□◆◇▪▫►▶➢➤✓√*\uf000-\uf0ff]|[-–—]\s|(?:步骤|第)\s*[{CN}\d]+\s*步?\s*[:.]|step\s*\d)", re.I)
STATEMENT = re.compile(
    rf"\s*(?:定理|引理|定义|命题|推论|公理|性质|假设|猜想|例|例题|证明|证|解|注|备注|说明|算法|问题|资料来源|数据来源|来源|note|source)\s*(?:[\d{CN}]|[:.(])", re.I)
SENTENCE = re.compile(r"[。！？]|[\u4e00-\u9fff）)\]][；：;:.]\s*$")
HAN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
LATIN = re.compile(r"[A-Za-z0-9]")
TYPED_NUMBER = re.compile(rf"\s*(第\s*[{CN}\d]+\s*章|附\s*录\s*[A-Z](?![A-Za-z])|\d+(?:\s*\.\s*\d+)+)(\s*)([^\s.、:]?)")


def family(name):
    """The name the rules use for this font, or its own name."""
    key = re.sub(r"[\s_]", "", re.split(r"[;,]", name)[0]).lstrip("@").lower()
    return next((known for known, pattern in FAMILIES.items() if re.fullmatch(pattern, key)), name)


def shown_size(points):
    return f"{SIZES[points]}（{points:g} 磅）" if points in SIZES else f"{points:g} 磅"


def shown_line(line):
    rule, value = line
    if rule == "auto":
        return "单倍" if abs(value - 1) < 0.005 else f"{value:.2f}".rstrip("0").rstrip(".") + " 倍"
    return f"{'最小值' if rule == 'atLeast' else '固定值'} {value:g} 磅"


def _spaced(text):
    """With a space in front of a number, as in 行距是 1.5 倍."""
    return f" {text}" if text[0].isascii() else text


def _names(values):
    return "、".join(dict.fromkeys(values))


class Typesetting:
    """The part of the checker that looks at format. `spot`, `paper` and `partly` belong to the checker."""

    # Which paragraphs are body text

    def _body_text(self, part="body"):
        """(paragraph, the block before it) for each paragraph that is body text beyond doubt, in the chapters or in another part."""
        paper, before = self.paper, None
        titles = {id(heading.para) for heading in paper.headings}
        for para in paper.paras:
            if para.source == "textbox" or para.blank and not para.picture:
                continue
            if (para.source == "body" and not para.toc and para.outline is None and not para.listed and id(para) not in titles
                    and id(para) not in paper.caption_paras and paper.part_of(para) == part and self._is_prose(para, before)):
                yield para, before
            before = para

    def _is_prose(self, para, before):
        text, layout = para.text.strip(), para.layout
        if not HAN.search(text) or not SENTENCE.search(text) or OTHER_STYLE.search(" ".join(para.styles)):
            return False
        simple = plain(text)
        if LIST_START.match(simple) or STATEMENT.match(simple):
            return False
        if (layout.first or 0) < 0 or (layout.first_chars or 0) < 0 or (layout.left or 0) > 12 or (layout.left_chars or 0) > 1:
            return False  # A hanging or indented block is a list or a quotation.
        if re.fullmatch(r"[“\"「『][^“「『]*[”\"」』][。.]?\s*(?:\[[\d,，\-–]+\])?", text):
            return False
        faces = [face for char, face in zip(para.text, para.faces, strict=True) if face and HAN.match(char)]
        if before is not None and before.text.rstrip().endswith(("：", ":")) and not any(
                face.han is None or family(face.han) == SONG for face in faces):
            return False  # A quotation announced by the paragraph before it, in a font of its own.
        beside = before is not None and (before.source == "table" or before.picture or id(before) in self.paper.caption_paras)
        return not (beside and all(face.size is not None and face.size <= BODY.size - CLOSE for face in faces))

    # Comparing

    def _characters(self, para, rule):
        """(position, script, font, whether the font is right, size) of each letter, digit and Chinese character."""
        for place, (char, face) in enumerate(zip(para.text, para.faces, strict=True)):
            if face is None:
                continue
            if HAN.match(char):
                right = True if rule.han is None else None if face.han is None else family(face.han) == rule.han
                yield place, "han", face.han, right, None if face.shifted else face.size
            elif LATIN.match(char) and not NOT_ENGLISH.search(face.latin or ""):
                right = True if rule.latin is None else None if face.latin is None else family(face.latin) in rule.latin
                yield place, "latin", face.latin, right, None if face.shifted else face.size

    def _words(self, para, places, compared):
        """The wrong words themselves, or the beginning of the paragraph when all of it is wrong."""
        if len(places) == len(compared):
            return [around(para.text)]
        wrong, runs, last = set(places), [], None
        for place in compared:
            if place in wrong:
                if last is None:
                    runs.append([place, place])
                runs[-1][1] = last = place
            else:
                last = None
        words = []
        for start, end in runs[:3]:
            exact = para.text[start:end + 1].strip()
            words.append(around(exact) if 4 <= len(exact) else around(para.text, start, end + 1, width=8))
        return words

    def _fonts(self, para, rule):
        """(message, evidence) when a font is wrong, and whether some font could not be worked out."""
        characters = list(self._characters(para, rule))
        said, places, compared = [], [], []
        for script, name, unit, wanted in (("han", "汉字", "个汉字", rule.han or ""), ("latin", "英文和数字", "个字母或数字", "或 ".join(rule.latin or ()))):
            mine = [item for item in characters if item[1] == script]
            wrong = [item for item in mine if item[3] is False]
            if wrong:
                subject = name if len(wrong) == len(mine) else f"有 {len(wrong)} {unit}"
                said.append(f"{subject}是{_spaced(_names(item[2] for item in wrong))}，应为{_spaced(wanted)}")
                places += [item[0] for item in wrong]
                compared += [item[0] for item in mine]
        found = ("；".join(said), self._words(para, sorted(places), sorted(compared))) if said else None
        return found, any(item[3] is None for item in characters)

    def _sizes(self, para, rule):
        sized = [(place, size) for place, _, _, _, size in self._characters(para, rule) if size is not None]
        wrong = [(place, size) for place, size in sized if abs(size - rule.size) >= CLOSE]
        if not wrong:
            return None
        subject = "字号" if len(wrong) == len(sized) else f"有 {len(wrong)} 个字符"
        return (f"{subject}是{_spaced(_names(shown_size(size) for _, size in wrong))}，应为{_spaced(shown_size(rule.size))}",
                self._words(para, [place for place, _ in wrong], [place for place, _ in sized]))

    @staticmethod
    def _lines(line, rule):
        kind, value = rule.line
        right = line[0] == kind and abs(line[1] - value) < (CLOSE if kind == "exact" else 0.02)
        return None if right else f"行距是{_spaced(shown_line(line))}，应为{shown_line(rule.line)}"

    @staticmethod
    def _gaps(layout, rule):
        said = [f"{name}是 {value:g} 磅，应为 {wanted:g} 磅" for name, value, wanted in (
            ("段前", layout.before, rule.before), ("段后", layout.after, rule.after)) if value is not None and abs(value - wanted) >= CLOSE]
        return "；".join(said) or None

    def _compare(self, para, rule, *, spacing=True):
        """(aspect, message, evidence) for each aspect that is wrong. An aspect without a message could not be read."""
        layout, start = para.layout, [around(para.text)]
        fonts, unknown = self._fonts(para, rule)
        if fonts:
            yield "字体", *fonts
        elif unknown:
            yield "字体", None, "算不出实际字体"
        if sizes := self._sizes(para, rule):
            yield "字号", *sizes
        align = layout.align if layout.align in ALIGNS else "both"
        if rule.align and align not in rule.align:
            if rule.align[0] == "center" and para.text[:1].isspace():
                yield "对齐", None, "用空格顶到中间"
            else:
                yield "对齐", f"{ALIGNS[align]}，应为{ALIGNS[rule.align[0]]}", start
        if spacing:
            yield from self._spacing(para, rule)

    def _spacing(self, para, rule):
        """The same for the space between the lines and around the paragraph."""
        layout, start = para.layout, [around(para.text)]
        if layout.line is None:
            yield "行距", None, "算不出实际行距"
        elif message := self._lines(layout.line, rule):
            yield "行距", message, start
        if message := self._gaps(layout, rule):
            yield "段距", message, start
        elif layout.before is None or layout.after is None:
            yield "段距", None, "按行或自动设置，算不出磅值"

    def _first_line(self, para, before):
        """The same for the first line of a body paragraph, which begins two characters in."""
        layout = para.layout
        if para.text[:1].isspace():
            return "缩进", None, "首行用空格或制表符顶出"
        if layout.first is None and layout.first_chars is None:
            return "缩进", None, "算不出实际缩进"
        sizes = [size for *_, size in self._characters(para, BODY) if size]
        size = max(set(sizes), key=sizes.count) if sizes else BODY.size
        chars = layout.first_chars if layout.first is None else layout.first / size
        if abs(chars - 2) < CLOSE_CHARS or layout.first is not None and abs(layout.first / BODY.size - 2) < CLOSE_CHARS:
            return None
        if chars < CLOSE_CHARS and before is not None and (
                before.formula and not SENTENCE.search(before.text) or re.search(r"[，、；,;]\s*$", before.text)):
            return "缩进", None, "可能接着上一段的话"
        shown = "首行没有缩进" if abs(chars) < 0.01 else f"首行缩进 {chars:.2f}".rstrip("0").rstrip(".") + " 字"
        return "缩进", f"{shown}，应为 2 字", [around(para.text)]

    def _report(self, subject, para, found, unknown):
        for aspect, message, evidence in found:
            if message is None:
                unknown[aspect, evidence].append(para)
            else:
                yield self.spot(f"{subject}{aspect}不对", message, para, *evidence)

    def _tell_unknown(self, check, unit, unknown, others=()):
        """Which places were not read, and why. The others are judged all the same (D-205)."""
        said = [f"{len(paras)} {unit}的{aspect}没有核对，{why}，在{self._where(self.paper.place(para) for para in paras)}"
                for (aspect, why), paras in unknown.items()]
        said += others
        if said:
            self.partly[check] = "；".join(said)

    @staticmethod
    def _where(names):
        names = list(dict.fromkeys(names))
        return "、".join(f"“{name}”" for name in names[:3]) + (f"等 {len(names)} 节" if len(names) > 3 else "")

    def _prose(self, part, subject, rule, unknown):
        """What is wrong with the body text of one part. Returns how many paragraphs were read."""
        read = 0
        for para, before in self._body_text(part):
            read += 1
            # A formula or a picture in the line may need more room (3.7.2).
            found = list(self._compare(para, rule, spacing=not (para.formula or para.picture)))
            if first := self._first_line(para, before):
                found.append(first)
            yield from self._report(subject, para, found, unknown)
        return read

    # The checks

    def f1(self):
        """Body text."""
        unknown = defaultdict(list)
        if not (yield from self._prose("body", "正文", BODY, unknown)):
            unread("没有读到能确认是正文的段落")
        self._tell_unknown("F-1", "段", unknown)

    def _title_rule(self, heading):
        """How this title must look, or None when the rules do not say or its level is not certain."""
        para, key = heading.para, part_key(heading.para.text)
        if key in ("copyright", "declaration", "defense_signature", "abstract_en") or not heading.certain:
            return None
        if key:
            sure = para.outline == 0 or para.outline is None and key not in ("resume", "achievements")
            return CHAPTER if sure else None
        if heading.letter:
            return CHAPTER if len(heading.path) == 1 else None
        if heading.part != "body" or heading.unclear:
            return None
        if heading.path is None:  # 结论 and the like, without a number
            return CHAPTER if para.outline == 0 and heading.local is None and not SENTENCE.search(para.text) else None
        if heading.flagged and heading.meant and len(heading.meant) != len(heading.path):
            return None
        if len(heading.path) == 1:
            return CHAPTER if heading.level == 0 or "章" in heading.number else None
        return SECTIONS.get(len(heading.path))

    def _numbers(self, heading, arabic):
        """How the number is written, and the space after it."""
        para = heading.para
        written = re.sub(r"\s", "", heading.number)
        if re.fullmatch(r"第\d+章", written) or arabic and heading.part == "body" and re.fullmatch(r"\d+", written):
            yield self.spot("章号写法不对", f"章号写成“{written}”，应该用汉字，如“第一章”", para, around(para.text))
        if para.label is not None:
            return  # Word puts in the number and the space.
        match = TYPED_NUMBER.match(plain(para.text))
        if not match:
            return
        if "．" in para.text[:match.end(1)]:
            yield self.spot("节号写法不对", "节号里是全角的“．”，应该用半角小数点", para, around(para.text))
        gap = para.text[match.end(1):match.end(2)]
        if match[3] and gap in ("", " ", "\xa0"):
            yield self.spot("标题编号后空格不对", f"编号后{'只有一个半角空格' if gap else '没有空格'}，应空一个汉字，或两个半角空格",
                            para, around(para.text))

    def f2(self):
        """Titles."""
        headings = [heading for heading in self.paper.headings if self._title_rule(heading)]
        if not headings:
            unread("没有认出标题")
        unknown = defaultdict(list)
        chapters = [heading for heading in headings if heading.part == "body" and heading.path and len(heading.path) == 1]
        arabic = bool(chapters) and all(re.fullmatch(r"\d+", heading.number) for heading in chapters)
        for heading in headings:
            found = list(self._compare(heading.para, rule := self._title_rule(heading), spacing=not heading.second_line))
            found = [(aspect, message and f"{rule.name}的{message}" if aspect in ("字体", "字号") else message, evidence)
                     for aspect, message, evidence in found]
            yield from self._report("标题", heading.para, found, unknown)
            yield from self._numbers(heading, arabic)
        self._tell_unknown("F-2", "个标题", unknown)
