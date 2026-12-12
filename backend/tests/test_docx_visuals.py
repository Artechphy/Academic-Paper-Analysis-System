"""Regression cases for the shared DOCX object/caption and reader projections."""
from hashlib import sha256
from io import BytesIO
import shutil

from docx import Document
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.opc.packuri import PackURI
from docx.opc.part import Part
from docx.oxml import parse_xml
from docx.shared import Inches
import pymupdf
import pytest

from app.config import settings
from app.db.mongo_store import InMemoryDocumentStore
from app.engine.render_blocks import extract_render_blocks
from app.engine.rules_catalog import figure_table
from app.parsers.docx_parser import parse_docx

PARAMS = dict(number_format="decimal", numbering_modes=["continuous", "by_chapter"],
              figure=dict(position="below", alignment="center"), table=dict(position="above", alignment="center"))


def thesis():
    doc = Document()
    doc.add_heading("第一章 研究结果", 1)
    return doc


def pic(p, panel=0):
    with pymupdf.open() as doc:
        page = doc.new_page(width=110, height=60)
        page.draw_rect((5, 5, 60 + panel * 20, 45), fill=(0, .5, .7))
        png = page.get_pixmap().tobytes("png")
    p.add_run().add_picture(BytesIO(png), width=Inches(1.5))
    return sha256(png).hexdigest()


def title(doc, text="图 1 观测结果"):
    p = doc.add_paragraph(text, style="Caption")
    p.alignment = 1


def render(doc):
    out = BytesIO()
    doc.save(out)
    data = out.getvalue()
    ir = parse_docx(data, "test.docx")
    result = extract_render_blocks(data, "docx", ir)
    return ir, result, [b for b in result.blocks if b["kind"] in ("table", "figure")]


@pytest.mark.parametrize("case", ["baseline", "same", "blank", "pair", "rows", "cell", "bilingual"])
def test_caption_and_assets(case):
    doc = thesis()
    body = doc.add_table(1, 1).cell(0, 0) if case == "cell" else doc
    p = body.add_paragraph()
    expected = [pic(p)]
    if case in ("pair", "rows"):
        expected.append(pic(p if case == "pair" else doc.add_paragraph(), 1))
    if case == "blank":
        doc.add_paragraph()
        doc.add_paragraph()
    if case == "same":
        p.add_run("\n图 1 观测结果")
        p.alignment = 1
    else:
        title(body)
    if case == "bilingual":
        title(doc, "Figure 1 Results")
    ir, result, blocks = render(doc)
    item, = ir.figures_tables
    assert item.kind == "figure" and item.relative_position == "below"
    assert not [f for f in figure_table(ir, PARAMS) if f.severity != "warning"]
    block, = blocks
    assert block["caption"].count("观测结果") == 1
    assert ("Results" in block["caption"]) == (case == "bilingual")
    assert not any("观测结果" in b["text"] for b in result.blocks)
    assert set(result.assets) == set(expected)
    assert item.subfigure_count == len(expected) == block["figure"]["subfigure_count"]
    store = InMemoryDocumentStore()
    rid = store.save_render_blocks("a"*64, result.blocks, result.page_count, result.pages, result.block_counts)
    assert all(store.asset_belongs_to_render(rid, key) for key in expected)
    assert not store.asset_belongs_to_render(rid, "0"*64)


def test_continued_and_cell_contents():
    doc = thesis()
    title(doc, "表 1 实验结果")
    table = doc.add_table(2, 2)
    table.cell(0, 0).text = "图示"
    key = pic(table.cell(1, 0).paragraphs[0])
    title(doc, "续表 1 实验结果")
    doc.add_table(2, 2)
    ir, result, blocks = render(doc)
    assert [i.is_continuation for i in ir.figures_tables] == [False, True]
    assert not figure_table(ir, PARAMS)
    assert key in result.assets and blocks[1]["caption"].startswith("续表")
    assert key in str(blocks[0]["table"]["rows"])


def test_wrong_side_distinct_figures_and_missing_title():
    doc = thesis()
    title(doc)
    pic(doc.add_paragraph())
    pic(doc.add_paragraph())
    title(doc, "图 2 实验")
    doc.add_paragraph("图 2 表明这是一段正文。")
    pic(doc.add_paragraph())
    ir, result, blocks = render(doc)
    assert len(blocks) == 3 and len(result.assets) == 1
    assert [o.relative_position for o in ir.figures_tables] == ["above", "below", "unknown"]
    findings = figure_table(ir, PARAMS)
    assert len(findings) == 2 and findings[-1].actual == "未识别到图题"


def chart(d):
    ns = "http://schemas.openxmlformats.org/drawingml/2006/chart"
    xml = f"""<c:chartSpace xmlns:c="{ns}"><c:chart><c:plotArea><c:layout/>
        <c:pieChart><c:varyColors val="1"/><c:ser><c:idx val="0"/><c:order val="0"/>
        <c:cat><c:strLit><c:ptCount val="2"/><c:pt idx="0"><c:v>Alpha</c:v></c:pt>
        <c:pt idx="1"><c:v>Beta</c:v></c:pt></c:strLit></c:cat>
        <c:val><c:numLit><c:formatCode>General</c:formatCode><c:ptCount val="2"/>
        <c:pt idx="0"><c:v>20</c:v></c:pt><c:pt idx="1"><c:v>80</c:v></c:pt>
        </c:numLit></c:val></c:ser></c:pieChart></c:plotArea>
        <c:legend><c:legendPos val="r"/></c:legend></c:chart></c:chartSpace>"""
    part = Part(PackURI("/word/charts/chart1.xml"),
                "application/vnd.openxmlformats-officedocument.drawingml.chart+xml",
                xml.encode(), d.part.package)
    rid = d.part.relate_to(part, RT.CHART)
    d.add_paragraph().add_run()._r.append(parse_xml(f"""<w:drawing
        xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
        xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
        xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:c="{ns}"
        xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
        <wp:inline><wp:extent cx="3200400" cy="1828800"/><wp:docPr id="1" name="Chart 1"/>
        <a:graphic><a:graphicData uri="{ns}"><c:chart r:id="{rid}"/></a:graphicData></a:graphic>
        </wp:inline></w:drawing>"""))


@pytest.mark.parametrize("available", [False, True])
def test_chart(available, monkeypatch):
    if available and not shutil.which(settings.soffice_bin):
        pytest.skip("LibreOffice not installed")
    if not available:
        monkeypatch.setattr(settings, "soffice_bin", "/missing/soffice")
    doc = thesis()
    chart(doc)
    title(doc)
    ir, result, blocks = render(doc)
    assert not figure_table(ir, PARAMS)
    block, = blocks
    assert block["figure"]["source_type"] == "chart"
    if available:
        asset = result.assets[block["figure"]["asset_sha256"]]
        assert pymupdf.Pixmap(asset).width > 300
    else:
        assert not result.assets and block["figure"]["fallback_reason"]


def test_nested_grid_and_version_scoped_assets():
    doc = thesis()
    title(doc, "表 1 结果")
    outer = doc.add_table(2, 2)
    outer.cell(0, 0).text = "样本"
    nested = outer.cell(1, 0).add_table(1, 2)
    nested.cell(0, 0).text = "示意"
    key = pic(nested.cell(0, 1).paragraphs[0])
    ir, result, blocks = render(doc)
    block, = blocks
    rows = block["table"]["rows"][1][0]["content"][0]["rows"]
    assert rows[0][0]["text"] == "示意"
    assert rows[0][1]["content"][0]["images"][0]["asset_sha256"] == key
    store = InMemoryDocumentStore()
    digest = "b" * 64
    ir_id = store.save_ir(digest, ir.model_dump(mode="json"))
    assert ir_id.endswith(":v2")
    assert store.load_ir(ir_id) == ir.model_dump(mode="json")
    old = store.save_render_blocks(digest, [], 0, [], {})
    new = store.save_render_blocks(digest, result.blocks, result.page_count, result.pages, result.block_counts,
                                   file_ext="docx")
    assert old != new and store.asset_belongs_to_render(new, key)
    assert not store.asset_belongs_to_render(old, key)


def test_manual_page_and_filtered_pagination():
    doc = thesis()
    doc.add_page_break()
    for i in range(305):
        pic(doc.add_paragraph())
        title(doc, f"图 {i+1} 实验")
    ir, result, blocks = render(doc)
    assert len(blocks) == 305 and len(result.assets) == 1
    assert not figure_table(ir, PARAMS)
    store = InMemoryDocumentStore()
    rid = store.save_render_blocks("d" * 64, result.blocks, result.page_count, result.pages,
                                   result.block_counts, file_ext="docx")
    summary = store.get_render_summary(rid)
    assert summary["pagination_source"] == "flow"
    assert summary["paragraph_pages"][str(ir.figures_tables[-1].paragraph_index)] == 2
    assert store.list_render_blocks(rid, page=2, limit=300, offset=300)["total"] == 305
    assert store.list_render_blocks(rid, kind="figure", limit=300, offset=300)["items"][-1]["caption"] == "图 305 实验"


def test_missing_relationship_does_not_drop_other_photos():
    from docx.oxml.ns import qn

    doc = thesis()
    p = doc.add_paragraph()
    pic(p)
    next(p._p.iter(qn("a:blip"))).set(qn("r:embed"), "rIdMissing")
    key = pic(p, 1)
    title(doc)
    _, result, blocks = render(doc)
    assert list(result.assets) == [key]
    first, second = blocks[0]["figure"]["members"]
    assert first["fallback_reason"] and second["asset_sha256"] == key


def test_sequence_field_and_floating_object():
    from docx.oxml.ns import qn

    doc = thesis()
    p = doc.add_paragraph()
    pic(p)
    next(p._p.iter(qn("wp:inline"))).tag = qn("wp:anchor")
    cap = doc.add_paragraph("实验示意 ", style="Caption")
    cap.alignment = 1
    cap._p.append(parse_xml('''<w:fldSimple xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
        w:instr=" SEQ Figure "><w:r><w:t>1</w:t></w:r></w:fldSimple>'''))
    ir, result, blocks = render(doc)
    assert blocks[0]["caption"] == "实验示意 1"
    assert ir.figures_tables[0].relative_position == "unknown"
    assert [issue.severity for issue in figure_table(ir, PARAMS)] == ["warning"]
