"""Work out the numbers Word generates. The file stores only the rules, not the numbers themselves."""
from typing import NamedTuple

from docx.opc.constants import RELATIONSHIP_TYPE
from docx.oxml.ns import qn

DIGITS = "〇一二三四五六七八九"
CHINESE = {"chineseCounting", "chineseCountingThousand", "japaneseCounting", "taiwaneseCounting",
           "taiwaneseCountingThousand"}
STEMS = "甲乙丙丁戊己庚辛壬癸"


class Label(NamedTuple):
    text: str | None  # None: Word shows a number here, but it cannot be worked out.
    suffix: str = ""


def _val(element, name, attribute="val"):
    child = element.find(qn(f"w:{name}")) if element is not None else None
    return child.get(qn(f"w:{attribute}")) if child is not None else None


def chinese_number(value):
    if not 0 < value < 1000:
        return None
    hundreds, tens, ones = value // 100, value // 10 % 10, value % 10
    text = DIGITS[hundreds] + "百" if hundreds else ""
    if tens:
        text += ("" if tens == 1 and not hundreds else DIGITS[tens]) + "十"
    elif hundreds and ones:
        text += "零"
    return text + (DIGITS[ones] if ones else "")


def _roman(value):
    text = ""
    for size, letters in ((1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"), (50, "L"),
                          (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
        text += letters * (value // size)
        value %= size
    return text


def format_number(value, style):
    """The number as Word shows it, or None for a style that is not supported."""
    if style in (None, "decimal"):
        return str(value)
    if style == "decimalZero":
        return f"{value:02d}"
    if style in ("decimalFullWidth", "decimalFullWidth2"):
        return str(value).translate({ord(str(n)): chr(0xFF10 + n) for n in range(10)})
    if style == "none":
        return ""
    if value < 1:
        return None
    if style in CHINESE:
        return chinese_number(value)
    if style in ("upperLetter", "lowerLetter"):
        text = chr(ord("A") + (value - 1) % 26) * ((value - 1) // 26 + 1)
        return text if style == "upperLetter" else text.lower()
    if style in ("upperRoman", "lowerRoman"):
        return _roman(value) if style == "upperRoman" else _roman(value).lower()
    if style in ("decimalEnclosedCircle", "decimalEnclosedCircleChinese") and value <= 20:
        return chr(0x2460 + value - 1)
    if style == "ideographTraditional" and value <= 10:
        return STEMS[value - 1]
    return None


class Numbering:
    """Counts numbered paragraphs in document order. Call `label` once for every paragraph, in order."""

    def __init__(self, document, styles):
        self.styles = styles
        self.abstracts, self.nums = {}, {}
        part = next((rel.target_part for rel in document.part.rels.values()
                     if rel.reltype == RELATIONSHIP_TYPE.NUMBERING and not rel.is_external), None)
        if part is not None:
            root = part.element
            self.abstracts = {a.get(qn("w:abstractNumId")): a for a in root.findall(qn("w:abstractNum"))}
            self.nums = {n.get(qn("w:numId")): n for n in root.findall(qn("w:num"))}
        self.counts, self.started, self.cache = {}, set(), {}

    def _definition(self, num_id, seen=()):
        """(abstract id, levels, start overrides) for a list, or None when Word shows no number."""
        if num_id in self.cache:
            return self.cache[num_id]
        num = self.nums.get(num_id)
        abstract_id = _val(num, "abstractNumId")
        abstract = self.abstracts.get(abstract_id)
        if abstract is None or num_id in seen:
            return None
        linked = _val(abstract, "numStyleLink")
        if linked:
            target = next((_val(numbering, "numId") for style in self.styles.chain(linked)
                           if (numbering := style.find(f"{qn('w:pPr')}/{qn('w:numPr')}")) is not None), None)
            definition = self._definition(target, (*seen, num_id))
            if definition is None:
                return None
            abstract_id, levels, _ = definition
            levels = dict(levels)
        else:
            levels = {int(level.get(qn("w:ilvl"))): level for level in abstract.findall(qn("w:lvl"))}
        starts = {}
        for override in num.findall(qn("w:lvlOverride")):
            level = int(override.get(qn("w:ilvl")))
            replacement = override.find(qn("w:lvl"))
            if replacement is not None:
                levels[level] = replacement
            if (start := _val(override, "startOverride")) is not None:
                starts[level] = int(start)
        self.cache[num_id] = abstract_id, levels, starts
        return self.cache[num_id]

    def _position(self, paragraph, style_id):
        """(list id, level) after direct settings and styles are combined."""
        direct = paragraph.find(f"{qn('w:pPr')}/{qn('w:numPr')}")
        num_id, level = _val(direct, "numId"), _val(direct, "ilvl")
        if num_id is None:
            for style in self.styles.chain(style_id):
                numbering = style.find(f"{qn('w:pPr')}/{qn('w:numPr')}")
                if numbering is None or _val(numbering, "numId") is None:
                    continue
                num_id = _val(numbering, "numId")
                if level is None:
                    definition = self._definition(num_id)
                    owners = {_val(item, "pStyle"): number for number, item in (definition[1] if definition else {}).items()}
                    level = owners.get(style.get(qn("w:styleId")), _val(numbering, "ilvl"))
                break
        return num_id, int(level or 0)

    def listed(self, paragraph, style_id):
        """Whether Word shows a number or a bullet, also one that cannot be worked out."""
        return self._position(paragraph, style_id)[0] not in (None, "0")

    def hangs(self, paragraph, style_id):
        """Whether the list sets a hanging first line. None when its settings are missing."""
        num_id, level = self._position(paragraph, style_id)
        definition = self._definition(num_id)
        if definition is None or level not in definition[1]:
            return None
        indent = definition[1][level].find(f"{qn('w:pPr')}/{qn('w:ind')}")
        return indent is not None and any(indent.get(qn(f"w:{name}"), "0") != "0" for name in ("hanging", "hangingChars"))

    def label(self, paragraph, style_id):
        num_id, level = self._position(paragraph, style_id)
        if num_id in (None, "0"):
            return None
        definition = self._definition(num_id)
        if definition is None or level not in definition[1]:
            return None
        abstract_id, levels, starts = definition
        counts = self.counts.setdefault(abstract_id, {})
        if num_id not in self.started:
            self.started.add(num_id)
            for number, start in starts.items():
                counts[number] = start - 1
        first = int(_val(levels[level], "start") or 0)
        counts[level] = counts[level] + 1 if level in counts else first
        for deeper in [number for number in counts if number > level]:
            restart = _val(levels.get(deeper), "lvlRestart")
            if restart is None or level < int(restart):
                del counts[deeper]
        return self._show(levels, level, counts)

    @staticmethod
    def _show(levels, level, counts):
        current = levels[level]
        style = _val(current, "numFmt")
        pattern = _val(current, "lvlText") or ""
        if style == "bullet":
            return None
        legal = current.find(qn("w:isLgl"))
        legal = legal is not None and legal.get(qn("w:val")) not in ("0", "false", "off")
        text = pattern
        for number in range(level, -1, -1):
            mark = f"%{number + 1}"
            if mark not in text:
                continue
            # Word shows 0 or 1 for a parent level that has not appeared yet, depending on its version.
            if number not in counts or number not in levels:
                return Label(None)
            shown = format_number(counts[number], "decimal" if legal and number < level else _val(levels[number], "numFmt"))
            if shown is None:
                return Label(None)
            text = text.replace(mark, shown)
        if not text:
            return None
        return Label(text, {"nothing": "", "space": " "}.get(_val(current, "suff"), "\t"))
