"""Small made-up theses for the format checks. Every sentence is invented."""
from io import BytesIO
import re
import struct
import zlib

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.style import WD_STYLE_TYPE
from docx.opc.constants import CONTENT_TYPE, RELATIONSHIP_TYPE
from docx.opc.packuri import PackURI
from docx.opc.part import Part
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm
from lxml.etree import tostring

W = nsdecls("w")
FORMULA = '<m:oMath xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"><m:r><m:t>a=b+c</m:t></m:r></m:oMath>'

# (kind, text). ^..^ is superscript, {note:..} a footnote, {end:..} an endnote, {box:..} a text box, {math} a formula.
CLEAN = [
    ("cover", "北京大学硕士学位论文"), ("name", "示例课题的整理方法"), ("cover", "姓名：测试作者"), ("cover", "学号：0000000000"),
    ("cover", "院系：测试学院"), ("cover", "专业：测试专业"), ("cover", "研究方向：示例方向"), ("cover", "导师姓名：测试导师 教授"),
    ("date", "二〇二六年十二月"),
    ("cover", "Sorting Methods for a Sample Topic"), ("cover", "Test Author"), ("cover", "Supervised by Prof. Test Mentor"),
    ("section", "版权声明"), ("title", "版权声明"), ("text", "本页为占位文字。"),
    ("section", "摘要"), ("title", "摘要"), ("text", "本文整理示例数据。"), ("text", "关键词：示例，整理，方法"),
    ("section", "ABSTRACT"), ("english", "ABSTRACT"), ("text", "We sort sample data and count the time that every step takes."), ("text", "KEY WORDS: Sample, Sorting, Method"),
    ("section", "目录"), ("title", "目录"),
    ("toc1", "第一章 绪论\t1"), ("toc2", "1.1 背景\t1"), ("toc2", "1.2 方法\t2"), ("toc3", "1.2.1 步骤\t2"), ("toc3", "1.2.2 范围\t2"),
    ("toc1", "第二章 结果\t3"), ("toc2", "2.1 数据\t3"), ("toc2", "2.2 小结\t4"),
    ("toc1", "参考文献\t5"), ("toc1", "附录A 补充材料\t6"), ("toc1", "附录B 问卷\t7"), ("toc1", "致谢\t8"),
    ("section", "*"),
    ("h1", "第一章 绪论"), ("h2", "1.1 背景"), ("text", "已有研究整理过这类数据^[1]^，后来又有补充^[2,3]^。"),
    ("h2", "1.2 方法"), ("h3", "1.2.1 步骤"), ("text", "整理步骤如图1.1所示，各步的耗时见表1.1。"),
    ("picture", ""), ("figure", "图1.1 整理步骤"), ("table", "表1.1 各步耗时"), ("grid", ""),
    ("h3", "1.2.2 范围"), ("text", "数量按式（1.1）计算，误差见公式（1.2）。"),
    ("text", "{math}\t(1.1)"), ("text", "{math}\t(1.2)"), ("text", "流程中的检查点见图1.2{note:检查点由作者选定。}。"), ("picture", ""), ("figure", "图1.2 检查点"),
    ("h1", "第二章 结果"), ("h2", "2.1 数据"), ("text", "结果见图2.1，补充说明见文献[4]。"), ("picture", ""), ("figure", "图2.1 数据分布"),
    ("h2", "2.2 小结"), ("text", "本章给出了结果^[1-4]^。"),
    ("section", "参考文献"), ("title", "参考文献"),
    ("ref", "[1] 测试甲. 示例数据的整理[J]. 示例学报, 2020, 1(1): 1-9."),
    ("ref", "[2] 测试乙, 测试丙. 示例数据的补充[J]. 示例学报, 2021, 2(1): 10-19."),
    ("ref", "[3] Tester A. Sorting sample data[C]. Sample Conference, 2022: 20-29."),
    ("ref", "[4] 测试丁. 示例方法导论[M]. 北京: 示例出版社, 2019."),
    ("section", "*附录"),
    ("h1", "附录A 补充材料"), ("text", "补充图见图A.1。"), ("picture", ""), ("figure", "图A.1 补充图"),
    ("h1", "附录B 问卷"), ("text", "问卷内容略。"),
    ("section", "致谢"), ("title", "致谢"), ("text", "感谢各位。"),
]
STYLES = {"title": "部分标题", "english": "英文摘要标题", "h1": "Heading 1", "h2": "Heading 2", "h3": "Heading 3", "h4": "Heading 4", "toc1": "toc 1", "toc2": "toc 2",
          "toc3": "toc 3", "figure": "图题", "table": "表题", "ref": "文献条目", "name": "封面题目", "cover": "封面信息", "date": "封面日期",
          "formula": "公式", "cell": "表格文字"}


# What the rules ask: Chinese font, points, alignment, line spacing, space before and after, first line, English font if not Times.
LOOKS = {"text": ("宋体", 12, "both", 'w:line="400" w:lineRule="exact"', 0, 0, 24)}
LOOKS |= dict.fromkeys(("title", "h1"), ("黑体", 16, "center", 'w:line="240" w:lineRule="auto"', 24, 18, 0))
LOOKS |= {kind: ("黑体", size, "left", 'w:line="400" w:lineRule="exact"', before, 6, 0)
          for kind, size, before in (("h2", 14, 24), ("h3", 13, 12), ("h4", 12, 12))}
LOOKS |= {kind: ("宋体", size, align, 'w:line="240" w:lineRule="auto"', before, after, first) for kind, size, align, before, after, first in (
    ("figure", 11, "center", 6, 12, 0), ("table", 11, "center", 12, 6, 0), ("cell", 11, "center", 3, 3, 0), ("formula", 12, "left", 6, 6, 24))}
LOOKS["ref"] = "宋体", 10.5, "both", 'w:line="320" w:lineRule="exact"', 3, 0, -24
NOTE = "宋体", 9, "both", 'w:line="240" w:lineRule="auto"', 0, 0, 0
LOOKS |= {kind: (font, size, "center", 'w:line="240" w:lineRule="auto"', 0, 0, 0) for kind, font, size in (("name", "黑体", 26), ("cover", "仿宋", 16), ("date", "宋体", 16))}
LOOKS["english"] = (*LOOKS["title"], "Arial")
LOOKS |= {kind: (font, 12, "left", 'w:line="400" w:lineRule="exact"', before, 0, 0) for kind, font, before in (
    ("toc1", "黑体", 6), ("toc2", "宋体", 0), ("toc3", "宋体", 0))}
EDGE = ("宋体", 10.5, "center", 'w:line="240" w:lineRule="auto"', 0, 0, 0)  # Headers and page numbers
NEW_PAGE = f"<w:pageBreakBefore {W}/>"
UNDERLINED = f'<w:pBdr {W}><w:bottom w:val="single" w:sz="6" w:space="1" w:color="auto"/></w:pBdr>'
ROMAN = "摘要", "ABSTRACT", "目录"  # The sections with Roman page numbers


def dress(properties, look):
    """Give a style or a paragraph this look. `properties` returns its pPr or its rPr."""
    font, size, align, line, before, after, first, *latin = look
    latin = latin[0] if latin else "Times New Roman"
    indent = f'w:firstLine="{first * 20}"' if first >= 0 else f'w:left="{-first * 20}" w:hanging="{-first * 20}"'
    for name, inside in (
            ("pPr", f'<w:spacing w:before="{before * 20}" w:after="{after * 20}" {line}/><w:ind {indent}/><w:jc w:val="{align}"/>'),
            ("rPr", f'<w:rFonts w:ascii="{latin}" w:hAnsi="{latin}" w:eastAsia="{font}"/><w:sz w:val="{size * 2:g}"/>')):
        target = properties(name)
        for item in parse_xml(f"<w:{name} {W}>{inside}</w:{name}>"):
            if (old := target.find(item.tag)) is not None:
                target.remove(old)
            target.append(item)


def by_hand(paragraph, kind):
    for run in paragraph.runs or [None]:
        dress(lambda name, run=run: paragraph._p.get_or_add_pPr() if name == "pPr" or run is None else run._r.get_or_add_rPr(), LOOKS[kind])
    if kind == "h1":
        paragraph._p.get_or_add_pPr().insert(0, parse_xml(NEW_PAGE))


def changed(*edits, base=CLEAN):
    """The clean thesis with some lines replaced. An edit is (old line, *new lines); a line is a text or (kind, text)."""
    lines = list(base)
    for old, *new in edits:
        found = [number for number, line in enumerate(lines) if old in (line, line[1])]
        assert len(found) == 1, (old, len(found))
        kind = lines[found[0]][0]
        lines[found[0]:found[0] + 1] = [line if isinstance(line, tuple) else (kind, line) for line in new]
    return lines


def _png():
    def chunk(name, data):
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"\0\x80")) + chunk(b"IEND", b""))


def _escape(text):
    return text.replace("&", "&amp;").replace("<", "&lt;")


def field(paragraph, code, shown, raised=False):
    for piece in ('<w:fldChar w:fldCharType="begin"/>', f'<w:instrText xml:space="preserve"> {code} </w:instrText>',
                  '<w:fldChar w:fldCharType="separate"/>', f"<w:t>{_escape(shown)}</w:t>", '<w:fldChar w:fldCharType="end"/>'):
        run = parse_xml(f"<w:r {W}>{piece}</w:r>")
        paragraph._p.append(run)
        if raised:
            run.get_or_add_rPr().append(parse_xml(f'<w:vertAlign {W} w:val="superscript"/>'))


def text_box(text):
    caption = '<w:pPr><w:jc w:val="center"/></w:pPr>', '<w:rPr><w:sz w:val="22"/></w:rPr>'
    item = "", '<w:rPr><w:rFonts w:eastAsia="仿宋"/><w:sz w:val="32"/></w:rPr>'  # On the cover
    looks = [caption if re.match(r"[图表]\d", line) else item if re.match(r"研究方向|导师", line) else ("", "") for line in text.split("|")]
    inside = "".join(f"<w:p>{p}<w:r>{r}<w:t>{_escape(line)}</w:t></w:r></w:p>" for line, (p, r) in zip(text.split("|"), looks))
    inside = f"<w:txbxContent>{inside}</w:txbxContent>"
    return parse_xml(
        f'<w:r {W} xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" xmlns:v="urn:schemas-microsoft-com:vml"'
        ' xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"><mc:AlternateContent>'
        f'<mc:Choice Requires="wps"><w:drawing><wps:txbx>{inside}</wps:txbx></w:drawing></mc:Choice>'
        f"<mc:Fallback><w:pict><v:textbox>{inside}</v:textbox></w:pict></mc:Fallback></mc:AlternateContent></w:r>")


def _numbered_list(document, number, levels, styles):
    root = document.part.numbering_part.element
    abstract = parse_xml(f'<w:abstractNum {W} w:abstractNumId="{number}">' + "".join(
        f'<w:lvl w:ilvl="{level}"><w:start w:val="1"/><w:numFmt w:val="{form}"/><w:pStyle w:val="{document.styles[style].style_id}"/>'
        f'{"<w:isLgl/>" if level else ""}<w:suff w:val="space"/><w:lvlText w:val="{text}"/></w:lvl>'
        for level, ((form, text), style) in enumerate(zip(levels, styles))) + "</w:abstractNum>")
    root.insert(0, abstract)
    root.append(parse_xml(f'<w:num {W} w:numId="{number}"><w:abstractNumId w:val="{number}"/></w:num>'))
    for level, style in enumerate(styles):
        document.styles[style].element.get_or_add_pPr().append(
            parse_xml(f'<w:numPr {W}><w:ilvl w:val="{level}"/><w:numId w:val="{number}"/></w:numPr>'))


def make(lines=None, *, generated=False, chapter_format="chineseCountingThousand", headers=None, styled=True,
         even="北京大学硕士学位论文"):
    """Bytes of a Word file. With `generated`, Word numbers the headings, captions and references instead of typed text.

    `headers` maps a chapter title or section name to the text of its page header, and `even` is the header of even pages.
    With None, even pages show the same header as odd ones. The first space after a heading number becomes a full-width one.
    With `styled` off, the same look is set by hand on every paragraph.
    """
    document = Document()
    page = document.sections[0]
    page.page_width, page.page_height, page.top_margin, page.bottom_margin = Cm(21), Cm(29.7), Cm(3), Cm(2.5)
    page.left_margin, page.right_margin, page.header_distance, page.footer_distance = Cm(2.6), Cm(2.6), Cm(2), Cm(1.75)
    for name in ("Header", "Footer"):
        style = document.styles[name].element
        dress(lambda part, style=style: style.get_or_add_pPr() if part == "pPr" else style.get_or_add_rPr(), EDGE)
        if name == "Header":
            style.get_or_add_pPr().insert(0, parse_xml(UNDERLINED))
    numbered = False
    for name in dict.fromkeys(STYLES.values()):
        if name not in [style.name for style in document.styles]:
            document.styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
    if styled:
        for kind, look in LOOKS.items():
            style = document.styles[STYLES.get(kind, "Normal")].element
            dress(lambda name, style=style: style.get_or_add_pPr() if name == "pPr" else style.get_or_add_rPr(), look)
        document.styles["Heading 1"].element.get_or_add_pPr().insert(0, parse_xml(NEW_PAGE))
    if generated:
        _numbered_list(document, 90, [(chapter_format, "第%1章"), ("decimal", "%1.%2"), ("decimal", "%1.%2.%3")],
                       ["Heading 1", "Heading 2", "Heading 3"])
        _numbered_list(document, 91, [("decimal", "[%1]")], ["文献条目"])
    notes = {"note": [], "end": []}
    headers = headers or {}
    document.settings.odd_and_even_pages_header_footer = even is not None
    for kind, text in lines or CLEAN:
        if kind == "section":
            section = document.add_section(WD_SECTION.NEW_PAGE)
            section.header.is_linked_to_previous = False
            if even and section.even_page_header.is_linked_to_previous and len(document.sections) == 2:
                section.even_page_header.paragraphs[0].text = even  # The later sections go on with it.
            shown = headers.get(text, text)
            if shown.startswith("*"):
                field(section.header.paragraphs[0], 'STYLEREF "Heading 1"', "第一章 绪论" if shown == "*" else "附录A 补充材料")
            else:
                section.header.paragraphs[0].text = shown
            if not numbered and text in (*ROMAN, "*"):  # The later sections go on with this footer.
                numbered = True
                for footer in (section.footer, *([section.even_page_footer] if even is not None else [])):
                    footer.is_linked_to_previous = False
                    field(footer.paragraphs[0], "PAGE", "1")
            for old in section._sectPr.findall(qn("w:pgNumType")):
                section._sectPr.remove(old)
            if text in ROMAN or text == "*":
                section._sectPr.append(parse_xml(f'<w:pgNumType {W} w:fmt="upperRoman"/>' if text in ROMAN else f'<w:pgNumType {W} w:start="1"/>'))
            continue
        if kind == "grid":
            table = document.add_table(2, 2, "Table Grid")
            for number, cell in enumerate(cell for row in table.rows for cell in row.cells):
                cell.text = (text.split("|") + [""] * 4)[number] if text else str(number)
                if styled:
                    cell.paragraphs[0].style = STYLES["cell"]
                else:
                    by_hand(cell.paragraphs[0], "cell")
            continue
        if kind == "text" and text.startswith("{math}"):
            kind = "formula"
        paragraph = document.add_paragraph(style=STYLES.get(kind) if styled or kind.startswith("toc") else None)
        if kind == "picture":
            paragraph.add_run().add_picture(BytesIO(_png()))
            continue
        if generated and kind in ("h1", "h2", "h3") and not text.startswith("附录"):
            text = text.split(" ", 1)[1]
        elif kind in ("h1", "h2", "h3", "h4") and re.match(r"第.+?章 |附录[A-Z] |[\d.]+ ", text):
            text = text.replace(" ", "\u3000", 1)
        if generated and kind == "h1" and text.startswith("附录"):
            paragraph._p.get_or_add_pPr().append(parse_xml(f'<w:numPr {W}><w:numId w:val="0"/></w:numPr>'))
        elif generated and kind == "ref":
            text = text.split(" ", 1)[1]
        elif generated and kind in ("figure", "table") and (match := re.match(r"([图表])(\d+\.)(\d+)( .*)", text)):
            paragraph.add_run(match[1] + match[2])
            field(paragraph, f"SEQ {match[1]} \\* ARABIC \\s 1", match[3])
            text = match[4]
        for piece in re.split(r"(\^[^^]+\^|\{(?:note|end|box):[^}]*\}|\{math\})", text):
            if re.fullmatch(r"\^[^^]+\^", piece):
                if generated:
                    field(paragraph, "REF _Ref1 \\r \\h", piece[1:-1], raised=True)
                else:
                    paragraph.add_run(piece[1:-1]).font.superscript = True
            elif piece == "{math}":
                paragraph._p.append(parse_xml(FORMULA))
            elif match := re.fullmatch(r"\{(note|end|box):(.*)\}", piece):
                if match[1] == "box":
                    paragraph._p.append(text_box(match[2]))
                    continue
                notes[match[1]].append(match[2])
                name = "footnoteReference" if match[1] == "note" else "endnoteReference"
                paragraph._p.append(parse_xml(f'<w:r {W}><w:{name} w:id="{len(notes[match[1]])}"/></w:r>'))
            elif piece:
                paragraph.add_run(piece)
        if not styled and kind in LOOKS:
            by_hand(paragraph, kind)
    for key, name, content_type, reltype in (
            ("note", "footnote", CONTENT_TYPE.WML_FOOTNOTES, RELATIONSHIP_TYPE.FOOTNOTES),
            ("end", "endnote", CONTENT_TYPE.WML_ENDNOTES, RELATIONSHIP_TYPE.ENDNOTES)):
        if notes[key]:
            root = parse_xml(f"<w:{name}s {W}>" + "".join(
                f'<w:{name} w:id="{number}"><w:p><w:r><w:t>{_escape(text)}</w:t></w:r></w:p></w:{name}>'
                for number, text in enumerate(notes[key], 1)) + f"</w:{name}s>")
            for paragraph in root.iter(qn("w:p")):
                dress(lambda part, paragraph=paragraph: paragraph.get_or_add_pPr() if part == "pPr" else paragraph.r_lst[0].get_or_add_rPr(), NOTE)
            blob = tostring(root, encoding="unicode")
            document.part.relate_to(Part(PackURI(f"/word/{name}s.xml"), content_type, blob.encode(), document.part.package), reltype)
    document.settings.element.append(parse_xml(
        f'<w:footnotePr {W}><w:numFmt w:val="decimalEnclosedCircleChinese"/><w:numRestart w:val="eachPage"/></w:footnotePr>'))
    return save(document)


def save(document):
    stream = BytesIO()
    document.save(stream)
    return stream.getvalue()


def reopen(content):
    return Document(BytesIO(content))


__all__ = ["CLEAN", "changed", "field", "make", "qn", "reopen", "save"]
