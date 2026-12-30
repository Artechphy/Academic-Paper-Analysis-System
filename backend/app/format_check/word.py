"""Read a Word file the way a reader sees it: revisions accepted, generated numbers filled in, notes and text boxes kept."""
from dataclasses import dataclass, field
from io import BytesIO
import re
from zipfile import BadZipFile

from docx import Document
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.opc.exceptions import PackageNotFoundError
from docx.oxml.ns import qn
from lxml import etree

from app.format_check.layout import Face, Formats, Layout, section_settings, to_points
from app.format_check.numbering import Numbering
from app.parsers.base import ParseError
from app.parsers.docx_parser import paragraph_elements

MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
MATH = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
OBJECT = "\ufffc"  # Stands for a formula or a picture, so that text on both sides is not joined.
ON = {None, "1", "true", "on"}
SKIPPED = {qn(f"w:{name}") for name in (
    "del", "moveFrom", "pPr", "rPr", "delText", "delInstrText", "rt", "sdtPr", "sdtEndPr", "tbl")} | {f"{MC}Fallback"}
BREAKS = {qn("w:tab"): "\t", qn("w:ptab"): "\t", qn("w:br"): "\n", qn("w:cr"): "\n", qn("w:noBreakHyphen"): "-",
          qn("w:sym"): OBJECT}
PICTURES = {qn("w:drawing"), qn("w:pict"), qn("w:object")}


@dataclass
class Para:
    index: int | None  # Same numbering as the page's reading view. Notes and text boxes use the paragraph they hang on.
    source: str  # body, table, textbox, footnote, endnote, header
    text: str = ""
    raised: list[bool] = field(default_factory=list)  # Superscript, one flag per character of `text`.
    faces: list[Face | None] = field(default_factory=list)  # How each character of `text` looks. None for a number Word generates.
    layout: Layout | None = None
    label: str | None = None  # The number Word generates, already included at the start of `text`.
    label_unknown: bool = False
    listed: bool = False  # In a Word list, with a number or a bullet.
    list_hangs: bool | None = None  # Whether that list lets the first line hang.
    style_id: str | None = None
    styles: tuple[str, ...] = ()
    outline: int | None = None  # 0 for a chapter.
    centered: bool = False
    section: int = 0
    table: int | None = None
    row: int | None = None
    toc: bool = False
    fields: list[str] = field(default_factory=list)
    formula: bool = False
    math_text: str = ""
    equation: bool = False  # Surely a formula. `formula` is also true for other embedded objects.
    math_lines: int = 0
    math_centered: bool | None = None  # For a formula that Word sets on a line of its own, whatever the paragraph says.
    picture: bool = False
    drawn: bool = False  # Shows a picture or a chart. `picture` is also true for the frame of a text box.
    ruled: bool = False  # In a table that shows lines.
    parts: bool = False  # Holds a page break or ends a section.
    new_page: bool = False  # Set to begin on a new page, by hand or by its style.
    break_first: bool = False  # A page or column break stands before its text.
    break_last: bool = False  # The same after its text, or without any text.
    page_breaks: int = 0
    note: str | None = None  # Which footnote or endnote it belongs to.
    note_mark: str | None = None  # The mark of that note, when the author typed it instead of Word.
    placed: bool = False  # In a table, a frame or a text box, so that its alignment does not say where on the page it stands.

    @property
    def style(self):
        return self.styles[0] if self.styles else ""

    @property
    def blank(self):
        return not self.text.strip()


def _math_text(element):
    """The characters of a formula in one line. Word keeps the brackets around a part as a setting, not as text."""
    if element.tag == f"{MATH}t":
        return element.text or ""
    inside = "".join(_math_text(child) for child in element)
    if element.tag != f"{MATH}d":
        return inside
    ends = []
    for name, usual in (("begChr", "("), ("endChr", ")")):
        found = element.find(f"{MATH}dPr/{MATH}{name}")
        ends.append(usual if found is None else found.get(f"{MATH}val") or "")
    return ends[0] + inside + ends[1]


@dataclass
class Header:
    section: int
    kind: str  # default, even, first
    text: str
    fields: list[str]
    paras: list[Para]
    drawn: bool  # Shows a picture or a drawn shape.
    line: bool  # Has a line: a border, a table, an underline or a drawn shape.


@dataclass
class Section:
    start: str  # How it begins: nextPage, continuous, oddPage, evenPage, nextColumn
    size: tuple[float | None, float | None]  # Width and height in points
    margins: dict[str, float | None]  # top, bottom, left, right, header, footer, gutter in points
    first_page: bool  # Whether its first page has a header and footer of its own.
    numbering: str  # The form of its page numbers, such as decimal and upperRoman.
    first_number: int | None  # None when it goes on from the section before.
    border: bool  # Lines around the page
    note_form: str  # The form of its footnote numbers
    note_restart: str  # Where they begin again: continuous, eachSect, eachPage


@dataclass
class WordFile:
    paras: list[Para]  # Body, tables and text boxes in reading order.
    notes: list[Para]
    headers: list[Header]
    even_pages: bool  # Whether even pages have a header of their own.
    footers: list[Header]
    sections: list[Section]


def _flag(element):
    return element is not None and element.get(qn("w:val")) in ON


class _Styles:
    def __init__(self, document):
        self.by_id = {style.get(qn("w:styleId")): style for style in document.styles.element.findall(qn("w:style"))}
        self.default = next((key for key, style in self.by_id.items()
                             if style.get(qn("w:type")) == "paragraph" and style.get(qn("w:default")) in ("1", "true", "on")), None)

    def chain(self, style_id):
        """The style, then the styles it is based on."""
        result, seen = [], set()
        while style_id in self.by_id and style_id not in seen:
            seen.add(style_id)
            style = self.by_id[style_id]
            result.append(style)
            based = style.find(qn("w:basedOn"))
            style_id = based.get(qn("w:val")) if based is not None else None
        return result

    def names(self, style_id):
        return tuple(name.get(qn("w:val")) for style in self.chain(style_id)
                     if (name := style.find(qn("w:name"))) is not None)

    def first(self, element, style_id, path):
        """A setting on the element itself, or else from the nearest style that has it."""
        path = "/".join(qn(f"w:{name}") for name in path.split("/"))
        for holder in ([element] if element is not None else []) + self.chain(style_id):
            if (found := holder.find(path)) is not None:
                return found
        return None

    def raised(self, run):
        properties = run.find(qn("w:rPr"))
        if properties is None:
            return False
        reference = properties.find(qn("w:rStyle"))
        align = self.first(run, reference.get(qn("w:val")) if reference is not None else None, "rPr/vertAlign")
        if align is not None:
            return align.get(qn("w:val")) == "superscript"
        position = properties.find(qn("w:position"))
        return position is not None and int(position.get(qn("w:val"), "0")) > 0


class _Reader:
    def __init__(self, document):
        self.document = document
        self.styles = _Styles(document)
        self.numbering = Numbering(document, self.styles)
        self.formats = Formats(document, self.styles)
        self.open_fields = []  # [instruction, showing result]. A table of contents spans many paragraphs.
        self.note_hosts = {}
        self.boxes = []

    def _instruction_open(self):
        return any(not shown for _, shown in self.open_fields)

    def _add(self, para, text, raised=False, face=None):
        if text and not self._instruction_open():
            para.text += text
            para.raised += [raised] * len(text)
            para.faces += [face] * len(text)
            para.toc |= bool(text.strip()) and self._in_toc()
            para.break_last &= not text.strip()

    def _walk(self, element, para, raised=False, face=None):
        for child in element:
            tag = child.tag
            if tag in SKIPPED or not isinstance(tag, str):
                continue
            if tag == qn("w:r"):
                hidden = child.find(f"{qn('w:rPr')}/{qn('w:vanish')}")
                if not _flag(hidden) or child.find(qn("w:fldChar")) is not None or child.find(qn("w:instrText")) is not None:
                    self._walk(child, para, self.styles.raised(child), self.formats.face(child, para.style_id))
            elif tag == qn("w:t"):
                self._add(para, child.text or "", raised, face)
            elif tag == qn("w:instrText"):
                if self.open_fields and not self.open_fields[-1][1]:
                    self.open_fields[-1][0] += child.text or ""
            elif tag in BREAKS:
                if child.get(qn("w:type")) in ("page", "column"):
                    para.break_first |= para.blank
                    para.break_last = True
                    para.page_breaks += child.get(qn("w:type")) == "page"
                self._add(para, BREAKS[tag])
            elif tag == qn("w:pgNum"):
                para.fields.append("PAGE")
            elif tag == qn("w:fldChar"):
                kind = child.get(qn("w:fldCharType"))
                if kind == "begin":
                    self.open_fields.append(["", False])
                elif kind == "separate" and self.open_fields:
                    self.open_fields[-1][1] = True
                    para.fields.append(self.open_fields[-1][0].strip())
                elif kind == "end" and self.open_fields:
                    instruction, shown = self.open_fields.pop()
                    if not shown:
                        para.fields.append(instruction.strip())
            elif tag == qn("w:fldSimple"):
                para.fields.append((child.get(qn("w:instr")) or "").strip())
                self._walk(child, para, raised, face)
            elif tag in (qn("w:footnoteReference"), qn("w:endnoteReference")):
                typed = "".join(item.text or "" for item in element.iter(qn("w:t"))) if child.get(qn("w:customMarkFollows")) in ("1", "true", "on") else None
                self.note_hosts.setdefault((tag, child.get(qn("w:id"))), (para.index, typed))
            elif tag in (f"{MATH}oMath", f"{MATH}oMathPara"):
                para.formula = True
                para.math_text += _math_text(child)
                para.equation = True
                self._math(child, para)
                self._add(para, OBJECT)
            elif tag == qn("w:txbxContent"):
                self.boxes.append((child, para))
            elif tag in PICTURES:
                para.picture = True
                para.formula |= tag == qn("w:object")
                kinds = [item.get("ProgID") or "" for item in child.iter() if isinstance(item.tag, str) and item.tag.endswith("}OLEObject")]
                if any(re.match(r"Equation|MathType", kind, re.I) for kind in kinds):
                    para.equation = True
                    para.math_lines += 1
                else:
                    para.drawn |= any(isinstance(item.tag, str) and re.search(r"\}(?:blip|chart|relIds|imagedata|OLEObject)$", item.tag)
                                      for item in child.iter())
                self._add(para, OBJECT)
                self._walk(child, para, raised, face)
            else:
                self._walk(child, para, raised, face)

    def _math(self, element, para):
        """How many lines a formula has, and where Word puts one that stands on its own line."""
        formulas = [element] if element.tag == f"{MATH}oMath" else element.findall(f"{MATH}oMath")
        rows = [max([len(group.findall(f"{MATH}e")) for group in formula.findall(f"{MATH}eqArr")] + [1]) for formula in formulas]
        para.math_lines += sum(rows) + sum(1 for item in element.iter(f"{MATH}brk", qn("w:br")))
        if element.tag != f"{MATH}oMathPara":
            return
        if "#" in para.math_text:  # Word's own way to put a number at the end of the line.
            para.math_centered = True
            return
        justified = element.find(f"{MATH}oMathParaPr/{MATH}jc")
        if justified is None:
            justified = self.document.settings.element.find(f"{MATH}mathPr/{MATH}defJc")
        kind = justified.get(f"{MATH}val") if justified is not None else "centerGroup"
        para.math_centered = kind in ("center", "centerGroup")

    def paragraph(self, element, index, source, **place):
        properties = element.find(qn("w:pPr"))
        style = properties.find(qn("w:pStyle")) if properties is not None else None
        style_id = style.get(qn("w:val")) if style is not None else None
        if style_id not in self.styles.by_id:
            style_id = self.styles.default
        para = Para(index, source, style_id=style_id, styles=self.styles.names(style_id), **place)
        para.layout = self.formats.layout(element, style_id, place.get("section"))
        level = self.styles.first(element, style_id, "pPr/outlineLvl")
        if level is not None and level.get(qn("w:val"), "9").isdecimal() and int(level.get(qn("w:val"))) < 9:
            para.outline = int(level.get(qn("w:val")))
        elif level is None:
            named = next(filter(None, (re.fullmatch(r"(?:heading|标题)\s*([1-9])", name, re.I) for name in para.styles)), None)
            para.outline = int(named[1]) - 1 if named else None
        align = self.styles.first(element, style_id, "pPr/jc")
        para.centered = align is not None and align.get(qn("w:val")) == "center"
        # A paragraph whose mark was deleted joins the next one and takes no number of its own.
        para.parts = element.find(f"{qn('w:pPr')}/{qn('w:sectPr')}") is not None or any(
            item.get(qn("w:type")) in ("page", "column") for item in element.iter(qn("w:br")))
        para.new_page = _flag(self.styles.first(element, style_id, "pPr/pageBreakBefore"))
        para.placed = (source == "textbox" or self.styles.first(element, style_id, "pPr/framePr") is not None
                       or next(element.iterancestors(qn("w:tbl")), None) is not None)
        para.listed = self.numbering.listed(element, style_id)
        para.list_hangs = self.numbering.hangs(element, style_id) if para.listed else None
        numbered = source in ("body", "table") and not _mark_deleted(element)
        label = self.numbering.label(element, style_id) if numbered else None
        self._walk(element, para)
        if label is not None:
            para.label_unknown = label.text is None
            if label.text is not None:
                para.label = label.text
                shown = label.text + label.suffix
                para.text = shown + para.text
                para.raised = [False] * len(shown) + para.raised
                para.faces = [None] * len(shown) + para.faces
        return para

    def _in_toc(self):
        return any(shown and _is_toc(instruction) for instruction, shown in self.open_fields)

    def _boxes(self, place):
        while self.boxes:
            content, host = self.boxes.pop(0)
            for element in content.iter(qn("w:p")):
                if next(element.iterancestors(qn("w:txbxContent"))) is content:
                    yield self.paragraph(element, host.index, "textbox", **place)

    def body(self):
        paras, waiting = [], None
        section, tables, rows, lines = 0, {}, {}, {}
        for index, element in paragraph_elements(self.document):
            if next(element.iterancestors(qn("w:txbxContent"), f"{MC}Fallback"), None) is not None:
                continue  # Read together with the paragraph the text box hangs on.
            row = next(element.iterancestors(qn("w:tr")), None)
            if any(item.find(f"{qn('w:trPr')}/{qn('w:del')}") is not None for item in element.iterancestors(qn("w:tr"))):
                continue
            place = {"section": section}
            if row is not None:
                table = list(element.iterancestors(qn("w:tbl")))[-1]
                inner = next(element.iterancestors(qn("w:tbl")))
                if inner not in lines:
                    lines[inner] = self.formats.ruled(inner)
                place |= {"table": tables.setdefault(table, len(tables)), "row": rows.setdefault(row, len(rows)), "ruled": lines[inner]}
            para = self.paragraph(element, index, "table" if row is not None else "body", **place)
            if waiting is not None:  # The mark between the two paragraphs was deleted by a revision.
                para.text, para.raised = waiting.text + para.text, waiting.raised + para.raised
                para.faces = waiting.faces + para.faces
                para.index = waiting.index
                para.picture |= waiting.picture
                para.formula |= waiting.formula
                para.equation |= waiting.equation
                para.drawn |= waiting.drawn
                para.parts |= waiting.parts
                para.new_page = waiting.new_page  # The merged paragraph begins where the first one did.
                para.break_first = waiting.break_first or waiting.blank and para.break_first
                para.break_last = para.break_last or para.blank and waiting.break_last
                para.page_breaks += waiting.page_breaks
                para.math_text = waiting.math_text + para.math_text
                para.math_lines += waiting.math_lines
                para.fields = waiting.fields + para.fields
                waiting = None
            boxes = list(self._boxes(place))
            if _mark_deleted(element):
                waiting = para
                paras += boxes
            else:
                paras += [para, *boxes]
            if element.find(f"{qn('w:pPr')}/{qn('w:sectPr')}") is not None:
                section += 1
        return paras + ([waiting] if waiting is not None else [])

    def notes(self):
        result = []
        for name, reltype in (("footnote", RELATIONSHIP_TYPE.FOOTNOTES), ("endnote", RELATIONSHIP_TYPE.ENDNOTES)):
            part = next((rel.target_part for rel in self.document.part.rels.values()
                         if rel.reltype == reltype and not rel.is_external), None)
            if part is None:
                continue
            root = etree.fromstring(part.blob, parser=etree.XMLParser(resolve_entities=False, no_network=True))
            for note in root.findall(qn(f"w:{name}")):
                key = qn(f"w:{name}Reference"), note.get(qn("w:id"))
                if key in self.note_hosts:
                    host, typed = self.note_hosts[key]
                    result += [self.paragraph(element, host, name, note=key[1], note_mark=typed) for element in note.iter(qn("w:p"))]
        return result

    def even_pages(self):
        return _flag(self.document.settings.element.find(qn("w:evenAndOddHeaders")))

    def headers(self, side="header"):
        """Each header (or footer) with the section that shows it. A section without its own keeps the one before."""
        even_on = self.even_pages()
        result, inherited = [], {}
        for number, section in enumerate(section_settings(self.document)):
            for reference in section.findall(qn(f"w:{side}Reference")):
                inherited[reference.get(qn("w:type")) or "default"] = reference.get(qn("r:id"))
            for kind, used in (("default", True), ("even", even_on), ("first", _flag(section.find(qn("w:titlePg"))))):
                part = self.document.part.related_parts.get(inherited.get(kind)) if used else None
                if part is None:
                    continue
                self.open_fields.clear()
                elements = [element for element in part.element.iter(qn("w:p"))
                            if next(element.iterancestors(qn("w:txbxContent"), f"{MC}Fallback"), None) is None]
                lines = [self.paragraph(element, None, "header", section=number) for element in elements]
                lines += self._boxes({"section": number})
                drawn = next(part.element.iter(*PICTURES), None) is not None
                result.append(Header(number, kind, "\n".join(line.text for line in lines if not line.blank),
                                     [item for line in lines for item in line.fields], lines, drawn,
                                     drawn or self._line(part.element, list(zip(elements, lines)))))
        return result

    def _line(self, part, paras):
        """Whether anything in a header draws a line under or beside its text."""
        shown = lambda item: item is not None and item.get(qn("w:val"), "nil") not in ("nil", "none")
        return (any(shown(self.styles.first(element, para.style_id, f"pPr/pBdr/{edge}")) for element, para in paras for edge in ("bottom", "between"))
                or any(self.formats.ruled(table) for table in part.iter(qn("w:tbl")))
                or any(shown(item) for item in part.iter(qn("w:u")))
                or any(shown(self.styles.first(None, para.style_id, "rPr/u")) for _, para in paras))

    def sections(self):
        result = []
        whole = self.document.settings.element.find(qn("w:footnotePr"))
        for section in section_settings(self.document):
            own = section.find(qn("w:footnotePr"))
            note = lambda name, usual: next((item.get(qn("w:val")) for holder in (own, whole) if holder is not None
                                             and (item := holder.find(qn(f"w:{name}"))) is not None), usual)
            size, margins, start, pages = (section.find(qn(f"w:{name}")) for name in ("pgSz", "pgMar", "type", "pgNumType"))
            read = lambda item, name: to_points(item.get(qn(f"w:{name}"))) if item is not None else None
            first = pages.get(qn("w:start")) if pages is not None else None
            result.append(Section(
                start.get(qn("w:val"), "nextPage") if start is not None else "nextPage", (read(size, "w"), read(size, "h")),
                {name: read(margins, name) for name in ("top", "bottom", "left", "right", "header", "footer", "gutter")},
                _flag(section.find(qn("w:titlePg"))), pages.get(qn("w:fmt"), "decimal") if pages is not None else "decimal",
                int(first) if first is not None else None, section.find(qn("w:pgBorders")) is not None,
                note("numFmt", "decimal"), note("numRestart", "continuous")))
        return result


def _mark_deleted(paragraph):
    return paragraph.find(f"{qn('w:pPr')}/{qn('w:rPr')}/{qn('w:del')}") is not None


def _is_toc(instruction):
    """A table of contents of headings, or a list of figures or tables."""
    return re.match(r"\s*TOC\b", instruction, re.I) is not None


def read_word(content: bytes) -> WordFile:
    try:
        document = Document(BytesIO(content))
        if next(document.element.body.iter(qn("w:altChunk"), qn("w:subDoc")), None) is not None:
            raise ParseError("文件里嵌入了另一份文档，读不全")
        reader = _Reader(document)
        paras = reader.body()
        reader.open_fields.clear()
        word = WordFile(paras, reader.notes(), reader.headers(), reader.even_pages(), reader.headers("footer"), reader.sections())
    except (BadZipFile, PackageNotFoundError, KeyError, ValueError, AttributeError, TypeError, etree.XMLSyntaxError) as error:
        if isinstance(error, ParseError):
            raise
        raise ParseError("文件打不开，或者不是 Word 文档（.docx）") from error
    if all(para.blank for para in paras):
        raise ParseError("文件里没有读到文字")
    return word
