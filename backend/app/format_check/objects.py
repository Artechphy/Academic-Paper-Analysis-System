"""F-3, F-7, F-13 and F-15: captions, tables, empty lines and formulas in the chapters (D-221)."""
from collections import defaultdict
from dataclasses import replace
import re

from app.format_check.paper import FORMULA, MARK, Caption, around, plain, shown_number
from app.format_check.result import skip, unread
from app.format_check.typesetting import BODY, CLOSE, HAN, SENTENCE, SONG, STATEMENT, Rule, Typesetting
from app.format_check.word import OBJECT

FIGURE = Rule("图题", SONG, None, 11, ("center",), ("auto", 1), 6, 12)
TABLE = Rule("表题", SONG, None, 11, ("center",), ("auto", 1), 12, 6)
CELL = Rule("表内文字", SONG, None, 11, None, ("auto", 1), 3, 3)
FORMULA_LINE = replace(BODY, name="公式", line=("auto", 1), before=6, after=6)
TWO_CHARS = 24  # Points, at the size of body text
FULL_STOP = re.compile(r"[。．]$|(?<=[\u4e00-\u9fff）)])\.$")
UNREAD_CAPTION = "有图题或表题的编号读不出，没有核对"
NOUNS = {"图": "图", "表": "表", "式": "公式"}


class Objects(Typesetting):
    # What stands where

    def _in_chapters(self):
        return [para for para in self.paper.paras if self.paper.part_of(para) == "body" and not para.toc]

    @staticmethod
    def _empty(para):
        return para.blank and not para.picture and not para.formula and not para.parts

    @staticmethod
    def _formula_text(para):
        """What a paragraph holds beside its formula: nothing or a number. None when there is more."""
        rest = plain(para.text).replace(OBJECT, "").strip(" \t\n。.,，;；")
        return rest if not rest or FORMULA.fullmatch(rest) else None

    def _formulas(self, paras):
        """(those that can be read, those that are pictures) among paragraphs with nothing but a formula and its number."""
        alone = [para for para in paras if para.source in ("body", "table") and self._formula_text(para) is not None]
        return ([para for para in alone if para.equation],
                [para for para in alone if not para.equation and para.picture and para.source == "body" and self._formula_text(para)])

    def _row(self, kind):
        """The figures (or tables) and their captions in reading order, as (mark, paragraph).

        P is the figure or table, C its caption, | anything that surely belongs to neither, ? what could belong to either.
        """
        paper, row, tables = self.paper, [], defaultdict(list)
        for para in self._in_chapters():
            if para.table is not None:
                tables[para.table].append(para)
        done = set()
        pictures = {id(para) for para in self._formulas(paper.paras)[1]}
        for para in self._in_chapters():
            name, role = paper.caption_kinds.get(id(para), (None, None))
            if para.source == "textbox" or para.blank and not para.picture or role == "english":
                continue
            if para.table is not None:
                if para.table in done:
                    continue
                done.add(para.table)
                inside = tables[para.table]
                drawn, titled = any(item.drawn for item in inside), any(id(item) in paper.caption_kinds for item in inside)
                if titled:
                    mark = "?"
                elif kind == "图":
                    mark = "P" if drawn else "?"
                else:
                    mark = "P" if para.ruled else "?"
            elif name == kind and not para.drawn:
                sub = role == "more" and re.search(r"[a-z]\s*\)?\s*$", para.text[:12]) and "续" not in para.text
                mark = "?" if sub else "C"
            elif name:
                mark = "?" if para.drawn else "|"
            elif para.drawn and id(para) not in pictures:
                mark = "P" if kind == "图" or row and row[-1][0] == "C" else "?"  # A table can be put in as a picture.
            elif para.picture and not para.drawn:
                continue  # Only the frame of a text box
            elif para.outline is not None or para.formula or SENTENCE.search(para.text) and not STATEMENT.match(plain(para.text)):
                mark = "|"
            else:
                mark = "?"
            if not (mark == "P" and row and row[-1][0] == "P"):
                row.append((mark, para))
        return row

    def _sides(self, kind):
        """The captions that stand on the wrong side, and those of which the side is not certain."""
        row, wrong, unsure = [("|", None), *self._row(kind), ("|", None)], [], []
        start = 1
        while start < len(row) - 1:
            if row[start][0] not in "PC":
                start += 1
                continue
            end = start + 1
            while row[end][0] in "PC" and row[end][0] != row[end - 1][0]:
                end += 1
            marks = "".join(mark for mark, _ in row[start:end])
            captions = [para for mark, para in row[start:end] if mark == "C"]
            right, turned = ("PC", "CP") if kind == "图" else ("CP", "PC")
            if marks == turned * (len(marks) // 2) and row[start - 1][0] != "?" and row[end][0] != "?":
                wrong += captions
            elif marks != right * (len(marks) // 2):
                unsure += captions
            start = end
        own = [id(para) for para, (name, role) in self._captions() if name == kind and role == "own"]
        return [para for para in wrong if id(para) in own], [para for para in unsure if id(para) in own]

    def _captions(self):
        return [(para, self.paper.caption_kinds[id(para)]) for para in self.paper.paras if id(para) in self.paper.caption_kinds]

    # The checks

    def f3(self):
        """Captions, and the text in tables that have one."""
        paper, unknown = self.paper, defaultdict(list)
        own = [(para, name) for para, (name, role) in self._captions() if role == "own"]
        if not own:
            if paper.captions_unclear:
                unread("读不出图题或表题的编号")
            skip("没有带编号的图题或表题")
        for para, name in own:
            if paper.part_of(para) != "body":
                continue
            rule = FIGURE if name == "图" else TABLE
            found = list(self._compare(para, rule, spacing=para.source == "body" and not para.picture))
            if name == "图" and (para.layout.before or 0) < CLOSE and (para.layout.after or 0) < CLOSE:
                # The template's own example has no space here and gives it to the picture.
                found = [item for item in found if item[0] != "段距" or item[1] is None]
            yield from self._report(rule.name, para, found, unknown)
        for name, side, other in (("图", "下方", "上方"), ("表", "上方", "下方")):
            wrong, unsure = self._sides(name)
            for para in wrong:
                yield self.spot(f"{name}题位置不对", f"{name}题在{name}的{other}，应在{side}", para, around(para.text))
            for para in unsure:
                unknown["位置", f"分不清它属于哪个{name}"].append(para)
        yield from self._full_stops([para for para, _ in own])
        yield from self._cells(unknown)
        self._tell_unknown("F-3", "处", unknown)
        if paper.captions_unclear:
            self.partly["F-3"] = "；".join(filter(None, (UNREAD_CAPTION, self.partly.get("F-3"))))

    def _full_stops(self, captions):
        """All captions end with a full stop, or none does. The smaller group is listed (D-216)."""
        groups = {True: [], False: []}
        for para in captions:
            text = re.sub(r"\s*\[[\d,，\-–\s]+\]\s*$", "", para.text.strip())
            if "。" not in text[:-1]:  # A legend of several sentences ends like one.
                groups[FULL_STOP.search(text) is not None].append(para)
        few, most = self._fewer(groups[True], groups[False])
        for para in few:
            with_stop = few is groups[True]
            yield self.spot("题注句号不统一", f"结尾{'有' if with_stop else '没有'}句号，其余 {len(most)} 条{'没有' if with_stop else '有'}",
                            para, around(para.text))

    def _fewer(self, one, other):
        """The smaller group first. Of two equal groups, the one that begins later."""
        order = self.paper.position
        if len(one) == len(other) and one:
            return (one, other) if order[id(one[0])] > order[id(other[0])] else (other, one)
        return (one, other) if len(one) < len(other) else (other, one)

    def _cells(self, unknown):
        """The text in each table under a caption. One table is one place for each aspect."""
        tables, titles, last = defaultdict(list), {}, None
        for mark, para in self._row("表"):
            if mark == "P" and para.table is not None and last is not None:
                titles[para.table] = last
            last = para if mark == "C" else None
        for para in self._in_chapters():
            if (para.table in titles and para.source == "table" and para.ruled and not para.blank and not para.drawn and not para.formula
                    and not STATEMENT.match(plain(para.text))):
                tables[para.table].append(para)
        for number, paras in tables.items():
            wrong = defaultdict(list)
            for para in paras:
                for aspect, message, evidence in self._compare(para, CELL):
                    if message is None:
                        if paras[0] not in unknown[aspect, evidence]:
                            unknown[aspect, evidence].append(paras[0])
                    else:
                        wrong[aspect].append((para, message, evidence))
            for aspect, places in wrong.items():
                said = "；".join(dict.fromkeys(message for _, message, _ in places))
                part = f"有 {len(places)} 段文字：" if len(places) < len(paras) else ""
                yield self.spot(f"表内{aspect}不对", part + said, places[0][0], *places[0][2], around(titles[number].text))

    def f7(self):
        """An empty line after a formula, or between two figures."""
        paper = self.paper
        paras = [para for para in self._in_chapters() if para.source != "textbox"]
        formulas = {id(para) for group in self._formulas(paras) for para in group if para.source == "body"}
        figures = pairs = 0
        below = False  # Whether this caption, or the one it translates, stands under a figure.
        for number, para in enumerate(paras):
            if para.blank and not para.drawn or para.source != "body":
                if para.drawn:
                    below = True  # Figures side by side in a table
                continue
            titled = paper.caption_kinds.get(id(para), ("",))[0] == "图"
            below = para.drawn or titled and below
            after = number + 1
            while after < len(paras) and self._empty(paras[after]) and paras[after].source == "body":
                after += 1
            follower = paras[after] if after < len(paras) else None
            if id(para) in formulas:
                figures += 1
                if after > number + 1:
                    yield self.spot("公式后空行", "公式后面有空行，不应该有", para, around(self._shown(para)))
            elif (follower is not None and follower.drawn and id(follower) not in formulas and follower.source == "body"
                  and below):
                pairs += 1
                if after > number + 1:
                    yield self.spot("相邻两图间空行", "这幅图和下一幅图之间有空行，不应该有", para, around(para.text))
        if not figures and not pairs:
            skip("没有独立成行的公式，也没有相邻的两幅图")

    @staticmethod
    def _shown(para):
        """The text of a formula, for the evidence."""
        return " ".join(filter(None, (para.math_text, para.text.replace(OBJECT, "").strip())))

    def f13(self):
        """Formulas on lines of their own."""
        paras = [para for para in self._in_chapters() if para.source != "textbox" and (not para.blank or para.picture)]
        formulas, pictures = self._formulas(paras)
        if not formulas:
            if pictures:
                unread(f"{len(pictures)} 个公式都是图片")
            skip("没有独立成行的公式")
        unknown, places = defaultdict(list), {True: [], False: []}
        every = {id(para) for para in formulas + pictures}
        place = {id(para): number for number, para in enumerate(paras)}
        for para in formulas:
            shown = around(self._shown(para))
            near = [paras[number] if 0 <= number < len(paras) else None for number in (place[id(para)] - 1, place[id(para)] + 1)]
            numbered = self._formula_text(para) or re.search(rf"{FORMULA.pattern}\s*$", plain(para.math_text))
            if para.source == "body" and not numbered and para.math_lines == 1 and all(self._is_text(item, every) for item in near):
                yield self.spot("公式缺编号", "独立成行的公式没有编号", para, shown)
            for aspect, message, _ in self._spacing(para, FORMULA_LINE):
                if message is None:
                    unknown[aspect, "算不出实际的值"].append(para)
                else:
                    yield self.spot(f"公式{aspect}不对", message, para, shown)
            centered = self._centered(para)
            if centered is None:
                unknown["排列", "放在表格里，或用空格、制表符顶出"].append(para)
            elif centered == "neither":
                yield self.spot("公式没有居中或缩进", "既没有居中，也没有缩进 2 字", para, shown)
            else:
                places[centered].append(para)
        few, most = self._fewer(places[True], places[False])
        for para in few:
            mine, others = ("居中", "缩进 2 字") if few is places[True] else ("缩进 2 字", "居中")
            yield self.spot("公式排列不统一", f"这个公式{mine}，其余 {len(most)} 个{others}", para, around(self._shown(para)))
        self._tell_unknown("F-13", "个公式", unknown)
        if pictures:
            names = "、".join(self._formula_text(para) for para in pictures[:3]) + (" 等" if len(pictures) > 3 else "")
            self.partly["F-13"] = "；".join(filter(None, (f"{len(pictures)} 个公式是图片，没有读到：{names}", self.partly.get("F-13"))))

    def _is_text(self, para, formulas):
        """A paragraph of words: not another formula, a title or a caption."""
        return (para is not None and para.source == "body" and id(para) not in formulas and not para.drawn and para.outline is None
                and id(para) not in self.paper.caption_paras and HAN.search(para.text) is not None and self._formula_text(para) is None)

    @staticmethod
    def _middle_tab(layout, indent):
        """Whether the first tab leads to a stop that centers the text on the page."""
        stop = next((stop for stop in layout.tabs if stop[1] > indent), None)
        return stop is not None and stop[0] == "center" and bool(layout.width) and abs(stop[1] - layout.width / 2) < 12

    def _centered(self, para):
        """True, False for two characters in, "neither", or None when it cannot be told."""
        layout, text = para.layout, para.text
        if para.source != "body":
            return None
        if para.math_centered is not None and not text.replace(OBJECT, "").strip():
            return True if para.math_centered else None
        points = [value if value is not None else chars and chars * BODY.size
                  for value, chars in ((layout.left, layout.left_chars), (layout.first, layout.first_chars))]
        if None in points:
            return None
        indent = sum(points)
        if text.startswith("\t") and not text[1:2].isspace():
            return True if self._middle_tab(layout, indent) else None
        if text[:1].isspace():
            return None
        if layout.align == "center":
            return True if abs(indent) < 3 and "\t" not in text else None
        if layout.align not in ("left", "both"):
            return None
        return False if abs(indent - TWO_CHARS) < 3 else "neither" if abs(indent) < 3 else None

    def f15(self):
        """Numbers go by chapter, with a dot in the middle."""
        paper = self.paper
        captions = [item for item in paper.captions if item.para.source != "textbox" or item.kind != "式"]
        captions += self._numbered_pictures()
        captions = sorted((item for item in captions if paper.part_of(item.para) == "body" and not item.letter),
                          key=lambda item: item.position)
        if not captions:
            if paper.captions_unclear:
                unread("读不出图题或表题的编号")
            skip("没有带编号的图、表或公式")
        for item in captions:
            text = item.para.text
            if item.kind == "式" and not FORMULA.search(plain(text)):
                text = item.para.math_text.rsplit("#")[-1]  # Not the formula: it can hold 2-4 itself.
            evidence = around(self._shown(item.para)) if item.kind == "式" else around(item.para.text)
            if item.chapter is None:
                yield self.spot("没有按章编号", f"{item.shown} 没有写章号，应该像“{self._example(item)}”", item.para, evidence)
                continue
            mark = re.search(rf"(?<=\d)\s*({MARK})\s*(?=\d)", text)
            if mark and mark[1] != ".":
                yield self.spot("编号分隔符不对", f"{item.shown} 中间是“{mark[1]}”，应该用半角小数点", item.para, evidence)
        if paper.captions_unclear:
            self.partly["F-15"] = UNREAD_CAPTION

    def _numbered_pictures(self):
        """Formulas put in as pictures. The number has to follow or precede that of a formula that can be read."""
        paper, found = self.paper, []
        known = {(item.chapter, item.number) for item in paper.captions if item.kind == "式"}
        for para in self._formulas(self._in_chapters())[1]:
            match = FORMULA.fullmatch(self._formula_text(para))
            chapter, letter = paper._chapter_value(match["chapter"])
            number = int(match["number"])
            if not match["sub"] and known & {(chapter, number - 1), (chapter, number + 1)}:
                found.append(Caption(para, "式", chapter, number, letter, "", paper.position[id(para)], paper.chapter_of(para),
                                     shown_number(f"式{match[0]}")))
        return found

    @staticmethod
    def _example(item):
        chapter = item.heading.path[0] if item.heading is not None and item.heading.path else 1
        return f"（{chapter}.1）" if item.kind == "式" else f"{NOUNS[item.kind]} {chapter}.1"
