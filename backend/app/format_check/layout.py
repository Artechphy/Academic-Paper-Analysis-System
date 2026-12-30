"""The format Word finally shows: defaults, then styles from the oldest to the newest, then settings made by hand.

Everything that cannot be worked out for certain is None, never a guess.
"""
from dataclasses import dataclass
import re

from docx.opc.constants import RELATIONSHIP_TYPE
from docx.oxml.ns import qn
from lxml import etree

DRAWING = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
SCRIPTS = {"zh-CN": "Hans", "zh-SG": "Hans", "zh-TW": "Hant", "zh-HK": "Hant", "zh-MO": "Hant", "ja-JP": "Jpan", "ko-KR": "Hang"}
POINTS = {"pt": 1, "in": 72, "cm": 72 / 2.54, "mm": 72 / 25.4, "pc": 12, "pi": 12}


@dataclass(frozen=True)
class Face:
    """How the characters of one run look."""
    han: str | None
    latin: str | None
    size: float | None  # Points
    shifted: bool  # Superscript, subscript, or moved up or down


@dataclass(frozen=True)
class Layout:
    align: str
    line: tuple[str, float] | None  # ("auto", 1.5) is a multiple. "exact" and "atLeast" are points.
    before: float | None  # Points
    after: float | None
    first: float | None  # First line, points. Negative when it hangs.
    first_chars: float | None  # The same in characters, when the paragraph is set that way.
    left: float | None
    left_chars: float | None
    tabs: tuple[tuple[str, float], ...] = ()  # (kind, points from the margin), from left to right
    width: float | None = None  # Points between the margins of the page


def to_points(value, unit=20):
    """Points, from twentieths of a point or from a number with a unit such as 24pt."""
    match = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*(pt|in|cm|mm|pc|pi)?\s*", value or "")
    if not match:
        return None
    return float(match[1]) * POINTS[match[2]] if match[2] else float(match[1]) / unit


def section_settings(document):
    """The settings of each section, in order, without the old ones that a revision replaced."""
    return [item for item in document.element.body.iter(qn("w:sectPr")) if item.getparent().tag != qn("w:sectPrChange")]


def _on(value):
    return value in ("1", "true", "on")


class Formats:
    def __init__(self, document, styles):
        self.styles = styles
        defaults = document.styles.element.find(qn("w:docDefaults"))
        find = lambda name: defaults.find(f"{qn(f'w:{name}Default')}/{qn(f'w:{name}')}") if defaults is not None else None
        self.run_defaults, self.paragraph_defaults = find("rPr"), find("pPr")
        self.theme = self._theme(document)
        sections = section_settings(document)
        self.grids = [self._grid(section) for section in sections]
        self.widths = [self._width(section) for section in sections]
        self.cache = {}

    @staticmethod
    def _theme(document):
        """Font names behind minorHAnsi, majorEastAsia and so on."""
        part = next((rel.target_part for rel in document.part.rels.values()
                     if rel.reltype == RELATIONSHIP_TYPE.THEME and not rel.is_external), None)
        if part is None:
            return {}
        root = etree.fromstring(part.blob, parser=etree.XMLParser(resolve_entities=False, no_network=True))
        language = document.settings.element.find(qn("w:themeFontLang"))
        script = SCRIPTS.get(language.get(qn("w:eastAsia")) if language is not None else None)
        fonts = {}
        for size in ("major", "minor"):
            group = next(root.iter(f"{DRAWING}{size}Font"), None)
            if group is None:
                continue
            face = lambda tag: (item.get("typeface") or None) if (item := group.find(f"{DRAWING}{tag}")) is not None else None
            by_script = {item.get("script"): item.get("typeface") for item in group.findall(f"{DRAWING}font")}
            fonts[f"{size}Ascii"] = fonts[f"{size}HAnsi"] = face("latin")
            fonts[f"{size}EastAsia"] = face("ea") or by_script.get(script)
        return fonts

    @staticmethod
    def _grid(section):
        """Points in one line of the page grid, or None when the section has no grid."""
        grid = section.find(qn("w:docGrid"))
        if grid is None or grid.get(qn("w:type"), "default") == "default":
            return None
        return to_points(grid.get(qn("w:linePitch")))

    @staticmethod
    def _width(section):
        size, margin = section.find(qn("w:pgSz")), section.find(qn("w:pgMar"))
        if size is None or margin is None:
            return None
        whole, *sides = (to_points(value) for value in (size.get(qn("w:w")), margin.get(qn("w:left")), margin.get(qn("w:right"))))
        return None if whole is None or None in sides else whole - sum(sides)

    # Tables

    def ruled(self, table):
        """Whether a table shows any line. One without lines only puts things side by side."""
        styles = self.styles.chain(self._table_style(table))
        edges = {}
        for holder in [style.find(qn("w:tblPr")) for style in reversed(styles)] + [table.find(qn("w:tblPr"))]:
            borders = holder.find(qn("w:tblBorders")) if holder is not None else None
            edges |= {edge.tag: self._line_shown(edge) for edge in (borders if borders is not None else ())}
        cells = [borders for cell in table.iter(qn("w:tcPr")) if (borders := cell.find(qn("w:tcBorders"))) is not None]
        cells += [borders for style in styles for part in style.findall(qn("w:tblStylePr"))
                  for borders in part.iter(qn("w:tblBorders"), qn("w:tcBorders"))]
        return any(edges.values()) or any(self._line_shown(edge) for borders in cells for edge in borders)

    @staticmethod
    def _line_shown(edge):
        return edge.get(qn("w:val"), "nil") not in ("nil", "none")

    @staticmethod
    def _table_style(table):
        properties = table.find(qn("w:tblPr"))
        style = properties.find(qn("w:tblStyle")) if properties is not None else None
        return style.get(qn("w:val")) if style is not None else None

    def _from_table(self, element, name):
        """What the style of the table around it adds, in the order in which it counts.

        Rows and columns can look different from the rest of the table. What such a part sets is not worked out.
        """
        table = next(element.iterancestors(qn("w:tbl")), None)
        styles = list(reversed(self.styles.chain(self._table_style(table)))) if table is not None else []
        parts = [found for style in styles for part in style.findall(qn("w:tblStylePr")) if (found := part.find(qn(f"w:{name}"))) is not None]
        return [found for style in styles if (found := style.find(qn(f"w:{name}"))) is not None], parts

    # Characters

    def face(self, run, style_id):
        own = run.find(qn("w:rPr"))
        reference = own.find(qn("w:rStyle")) if own is not None else None
        character = reference.get(qn("w:val")) if reference is not None else None
        table = next(run.iterancestors(qn("w:tbl")), None)
        key = style_id, character, self._table_style(table) if table is not None else None
        if key not in self.cache:
            look = self._merge({}, [self.run_defaults])
            whole, parts = self._from_table(run, "rPr")
            look = self._merge(look, whole)
            look |= dict.fromkeys(set(self._merge({}, parts)), "?")
            # Word lets the size of a table style win over the size of the Normal style, but not always.
            sized = any(layer.find(qn("w:sz")) is not None for layer in whole)
            for name in key[:2]:
                for style in reversed(self.styles.chain(name)):
                    look = self._merge(look, [style.find(qn("w:rPr"))])
                    if sized and style.get(qn("w:styleId")) == self.styles.default:
                        look["sz"] = "?"
            self.cache[key] = look
        look = self._merge(self.cache[key], [own]) if own is not None else self.cache[key]
        return self._faces(look)

    def _merge(self, look, layers):
        look = dict(look)
        for layer in layers:
            if layer is None:
                continue
            fonts = layer.find(qn("w:rFonts"))
            if fonts is not None:
                for slot in ("eastAsia", "ascii"):
                    if theme := fonts.get(qn(f"w:{slot}Theme")):
                        look[slot] = self.theme.get(theme)
                    elif name := fonts.get(qn(f"w:{slot}")):
                        look[slot] = name
            for name in ("sz", "vertAlign", "position"):
                if (item := layer.find(qn(f"w:{name}"))) is not None:
                    look[name] = item.get(qn("w:val"))
        return look

    @staticmethod
    def _faces(look):
        shifted = look.get("vertAlign", "baseline") != "baseline" or bool(to_points(look.get("position", "0")))
        look = {name: None if value == "?" and name != "sz" else value for name, value in look.items()}
        return Face(look.get("eastAsia"), look.get("ascii"), to_points(look["sz"], 2) if "sz" in look else 10.0, shifted)

    # Paragraphs

    def layout(self, element, style_id, section):
        """Indents that come from a Word list are left out: paragraphs with a number are never compared by indent."""
        whole, parts = self._from_table(element, "pPr")
        layers = [self.paragraph_defaults, *whole, "parts"] + [style.find(qn("w:pPr")) for style in reversed(self.styles.chain(style_id))]
        spacing, indent, align, close, tabs = {}, {}, "left", False, {}
        for layer in [*layers, element.find(qn("w:pPr"))]:
            if layer == "parts":
                spacing |= {etree.QName(name).localname: "?" for part in parts for item in part.findall(qn("w:spacing")) for name in item.attrib}
                continue
            if layer is None:
                continue
            if (item := layer.find(qn("w:jc"))) is not None:
                align = {"start": "left", "end": "right"}.get(item.get(qn("w:val")), item.get(qn("w:val")))
            if (item := layer.find(qn("w:contextualSpacing"))) is not None:
                close = item.get(qn("w:val"), "1") in ("1", "true", "on")
            if (item := layer.find(qn("w:spacing"))) is not None:
                spacing |= {etree.QName(name).localname: value for name, value in item.attrib.items()}
            if (item := layer.find(qn("w:ind"))) is not None:
                new = {etree.QName(name).localname: value for name, value in item.attrib.items()}
                # A first line and a hanging indent replace each other.
                for mine, other in (("hanging", "firstLine"), ("firstLine", "hanging")):
                    if mine in new or f"{mine}Chars" in new:
                        indent.pop(other, None)
                        indent.pop(f"{other}Chars", None)
                indent |= new
            for item in layer.iterfind(f"{qn('w:tabs')}/{qn('w:tab')}"):
                place = to_points(item.get(qn("w:pos")))
                tabs.pop(place, None)
                if item.get(qn("w:val")) != "clear" and place is not None:
                    tabs[place] = item.get(qn("w:val"))
        width = self.widths[section] if section is not None and section < len(self.widths) else None
        grid = self.grids[section] if section is not None and section < len(self.grids) else None
        first, first_chars = self._indent(indent, "firstLine")
        hanging, hanging_chars = self._indent(indent, "hanging")
        if "hanging" in indent or "hangingChars" in indent:
            first = None if hanging is None else -hanging
            first_chars = None if hanging_chars is None else -hanging_chars
        left, left_chars = self._indent(indent, "start" if "start" in indent or "startChars" in indent else "left")
        return Layout(align, self._line(spacing), self._gap(spacing, "before", grid, close), self._gap(spacing, "after", grid, close),
                      first, first_chars, left, left_chars, tuple((tabs[place], place) for place in sorted(tabs)), width)

    @staticmethod
    def _indent(indent, name):
        """(points, characters). Characters win over points, and 0 characters means that points count."""
        chars = to_points(indent.get(f"{name}Chars", "0"), 100)
        return (to_points(indent.get(name, "0")), None) if chars == 0 else (None, chars)

    @staticmethod
    def _line(spacing):
        rule = spacing.get("lineRule", "auto")
        value = to_points(spacing.get("line", "240"), 240 if rule == "auto" else 20)
        return None if value is None else (rule, value)

    @staticmethod
    def _gap(spacing, side, grid, close):
        if _on(spacing.get(f"{side}Autospacing")):
            return None
        lines = to_points(spacing.get(f"{side}Lines", "0"), 100)
        if lines == 0:
            gap = to_points(spacing.get(side, "0"))
        else:
            gap = lines * grid if lines is not None and grid is not None else None
        # "No space between paragraphs of the same style" depends on the neighbours.
        return None if close and gap else gap
