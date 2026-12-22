"""Rulebook grouping, annotated PDF rendering and Word conversion on real documents."""
from collections import Counter
from contextlib import closing
from io import BytesIO

from docx import Document
import pymupdf
import pytest

from app.config import Settings
from app.db.seed import PKU_MASTER_RULES, PKU_RULES_BY_CODE
from app.engine.evaluator import Violation, evaluate
from app.parsers.docx_parser import parse_docx
from app.parsers.pdf_parser import parse_pdf
from app.revisions import latex_annotator
from app.revisions.consolidator import consolidate, select_pdf_annotations
from tests.fixtures_generator import CHAPTER, EXAMPLE, _PdfSample, _png, make_pku_docx


def _violation(code, page=None, paragraph=None, *, expected="规范", actual="待修正", severity="error"):
    rule = PKU_RULES_BY_CODE[code]
    location = {}
    if page is not None:
        location.update(page=page, bbox=[40, 90, 130, 102], excerpt="原文")
    if paragraph is not None:
        location["paragraph_index"] = paragraph
    return Violation(rule_code=code, rule_name=rule.name, category=rule.category, severity=severity,
                     location=location, expected=expected, actual=actual, message="请修正格式。")


def _word_bytes(document):
    result = BytesIO()
    document.save(result)
    return result.getvalue()


def test_rulebook_scopes_fixed_points_and_caps():
    current = [
        _violation("FILE_NAME_PATTERN"),
        *(_violation("BODY_TYPOGRAPHY", page, index) for page in range(1, 40) for index in range(2)),
        *(_violation("REFERENCE_GBT7714", page, page + 100) for page in range(1, 40)),
        *(_violation("FIGURE_TABLE_CAPTION", 1, index + 200) for index in range(10)),
        _violation("LINE_SPACING_MIN", 4, 80),
    ]
    original = current + [_violation("REFERENCE_GBT7714", 40, 140), _violation("PAGE_MARGINS", 2)]
    book = consolidate(current, original, PKU_MASTER_RULES)
    global_entry = next(e for e in book if e.rule_code == "FILE_NAME_PATTERN")
    cluster = next(e for e in book if e.rule_code == "BODY_TYPOGRAPHY")
    fixed = [e for e in book if e.status == "fixed"]
    assert global_entry.scope == "global"
    assert cluster.scope == "cluster" and cluster.original_count == cluster.total_count == 78
    assert len(cluster.representative_anchors) == 39
    assert [(e.rule_code, e.scope, e.total_count) for e in fixed] == [
        ("PAGE_MARGINS", "global", 0), ("REFERENCE_GBT7714", "point", 0),
    ]
    # Stored rulebooks may still carry entries the retired assistant marked as ignored.
    ignored = next(e for e in book if e.rule_code == "LINE_SPACING_MIN")
    ignored.status = "ignored"
    annotations = select_pdf_annotations(book)
    assert len(annotations) == 25
    assert max(Counter(a.anchor.page for a in annotations).values()) <= 4
    assert all(a.entry.status != "ignored" for a in annotations)


def test_rulebook_keeps_rule_errors_and_warnings_on_separate_cards():
    wrong_header = _violation("HEADER_FORMAT", 5, expected="章名", actual="错误页眉")
    wrong_distance = _violation("HEADER_FORMAT", severity="warning", expected="页眉距", actual="当前距离")
    entries = consolidate([wrong_distance], [wrong_distance, wrong_header], PKU_MASTER_RULES)
    assert [(e.severity, e.status, e.total_count, e.original_count) for e in entries] == [
        ("error", "fixed", 0, 1), ("warning", "open", 1, 1),
    ]
    assert entries[0].affected_pages == [5] and entries[1].affected_pages == []


def test_partially_corrected_compound_finding_keeps_its_open_rulebook_entry():
    code = "FIGURE_TABLE_CAPTION"
    original = _violation(code, 1, 0, expected="位置正确；编号正确")
    remaining = _violation(code, 2, 0, expected="编号正确")
    entry, = consolidate([remaining], [original], PKU_MASTER_RULES)
    assert (entry.status, entry.total_count, entry.original_count, entry.affected_pages) == ("open", 1, 1, [2])


def test_docx_bilingual_captions_can_match_an_object_two_paragraphs_away():
    doc = Document()
    doc.add_heading(CHAPTER, level=1)
    doc.add_paragraph("表1 汇总结果")
    doc.add_paragraph("Table 1 Summary")
    doc.add_table(rows=2, cols=2)
    ir = parse_docx(_word_bytes(doc))
    table, = ir.figures_tables
    assert table.caption_text == "表1 汇总结果" and table.relative_position == "above"


def test_pdf_bboxes_for_wrapped_text_objects_headers_and_findings():
    sample = _PdfSample(None)
    with closing(sample.pdf):
        sample.new_page(1, chapter=True)
        sample.heading(CHAPTER)
        sample.text(EXAMPLE[:29], 137)
        sample.text("with English", 137, font="tiro", left=sample.left + 29 * 12)
        sample.text(EXAMPLE[:18], 158, left=sample.left)
        sample.page.insert_image((180, 195, 360, 310), stream=_png())
        sample.text("图1 研究流程", 329, left=sample.left)
        sample.new_page(2)
        sample.heading("参考文献")
        sample.text("[1] " + EXAMPLE, 141)
        sample.text("参考文献续行。", 164, left=sample.left + 18)
        document = parse_pdf(sample.pdf.tobytes(), "20260001_测试.pdf")

    first_body = next(p for p in document.paragraphs if "English" in p.text)
    assert first_body.line_count == 2 and first_body.bbox[3] > 158
    assert first_body.line_spacings_pt == pytest.approx([21])
    assert document.headers_footers.odd_headers[0].bbox[3] < first_body.bbox[1]
    assert document.headers_footers.page_numbers[0].bbox[1] > first_body.bbox[3]
    reference, = document.references
    assert "续行" in reference.raw_text
    assert document.paragraphs[reference.paragraph_index].bbox[3] > 164
    figure, = document.figures_tables
    assert figure.bbox == document.paragraphs[figure.paragraph_index].bbox
    result = evaluate(document, [PKU_RULES_BY_CODE["FIGURE_TABLE_CAPTION"], PKU_RULES_BY_CODE["REFERENCE_GBT7714"]])
    assert result.violations and all(len(v.location["bbox"]) == 4 for v in result.violations)


@pytest.mark.parametrize("on_path", [True, False], ids=["path-discovery", "homebrew-fallback"])
def test_rendering_executable_defaults(monkeypatch, on_path):
    monkeypatch.delenv("XELATEX_BIN", raising=False)
    monkeypatch.delenv("SOFFICE_BIN", raising=False)
    monkeypatch.setattr("app.config.shutil.which", lambda binary: f"/usr/bin/{binary}" if on_path else None)

    config = Settings(_env_file=None)
    directory = "/usr/bin" if on_path else "/opt/homebrew/bin"
    assert (config.xelatex_bin, config.soffice_bin) == (f"{directory}/xelatex", f"{directory}/soffice")


def test_rendering_executable_environment_overrides_path_discovery(monkeypatch):
    monkeypatch.setenv("XELATEX_BIN", "/custom/bin/xelatex")
    monkeypatch.setenv("SOFFICE_BIN", "/custom/bin/soffice")
    monkeypatch.setattr("app.config.shutil.which", lambda binary: f"/usr/bin/{binary}")

    config = Settings(_env_file=None)
    assert (config.xelatex_bin, config.soffice_bin) == ("/custom/bin/xelatex", "/custom/bin/soffice")


def test_latex_uses_ordered_cjk_font_fallbacks():
    with pymupdf.open() as pdf:
        pdf.new_page()
        tex, _ = latex_annotator._tex(pdf, [], [], "论文.pdf", "issues_only")

    assert (
        r"\IfFontExistsTF{Songti SC}{\setCJKmainfont{Songti SC}}{"
        r"\IfFontExistsTF{Noto Serif CJK SC}{\setCJKmainfont{Noto Serif CJK SC}}{"
        r"\IfFontExistsTF{FandolSong}{\setCJKmainfont{FandolSong}}{\setCJKmainfont{STSong}}}}"
    ) in tex


def test_real_latex_has_source_and_balloon_at_separate_coordinates(tmp_path):
    source = tmp_path / "source.pdf"
    with pymupdf.open() as document:
        page = document.new_page()
        page.insert_text((70, 101), "Source text & original placement")
        document.new_page()
        page = document.new_page()
        page.insert_text((55, 150), "Last page")
        document.save(source)
    issue = _violation("BODY_TYPOGRAPHY", 1, 2)
    issues = consolidate([issue], [issue], PKU_MASTER_RULES)
    issues[0].bubble_note = "中文，危险字符 \\{}$&#%^~_ 均转义"
    output = tmp_path / "annotated.pdf"
    count = latex_annotator.compile_annotated_pdf(source, output, issues, file_name="论文_&%{}.pdf")
    assert count == 2
    with pymupdf.open(output) as document:
        assert "论文修订批注" in document[0].get_text().replace(" ", "")
        assert "Source text" in document[1].get_text()
        error, = document[1].search_for("ERROR")
        source_box, = document[1].search_for("Source text")
        assert source_box.x0 < 130 < error.x0
        assert 70 < error.y0 < 150
    assert latex_annotator.compile_annotated_pdf(source, output, issues, file_name="论文.pdf", page_mode="full") == 4


def test_real_word_conversion_is_cached_by_content(tmp_path):
    cache = tmp_path / "pdf-cache"
    source = make_pku_docx(tmp_path)
    converted = latex_annotator.convert_docx_to_pdf(source, cache)
    with pymupdf.open(converted) as pdf:
        assert pdf.page_count > 1
        assert CHAPTER.replace(" ", "") in "".join(page.get_text() for page in pdf).replace(" ", "")
    stamp = converted.stat().st_mtime_ns
    renamed = source.rename(tmp_path / "改名.docx")
    assert latex_annotator.convert_docx_to_pdf(renamed, cache) == converted
    assert converted.stat().st_mtime_ns == stamp and list(cache.glob("*.pdf")) == [converted]
