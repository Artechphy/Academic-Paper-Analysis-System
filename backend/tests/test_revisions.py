"""Annotated PDF rendering, Word conversion and parser geometry on real documents."""
from collections import Counter
from contextlib import closing
from io import BytesIO

from docx import Document
import pymupdf
import pytest

from app.config import Settings
from app.parsers import latex_annotator
from app.parsers.docx_parser import parse_docx
from app.parsers.pdf_parser import parse_pdf
from app.schemas.annotations import AnchorLocation, MarginNote
from tests.fixtures_generator import CHAPTER, EXAMPLE, _PdfSample, _png, make_pku_docx


def _note(text="请补充论证。", *, page=1, author="mentor", status="open", bbox=(40, 90, 130, 102)):
    return MarginNote(author=author, status=status, title="逻辑·补充论证", text=text,
                      anchor=AnchorLocation(page=page, bbox=bbox and list(bbox), excerpt="原文"))


def _word_bytes(document):
    result = BytesIO()
    document.save(result)
    return result.getvalue()


def test_notes_are_capped_per_page_and_unresolved_ones_come_first():
    notes = [_note(status="closed") for _ in range(10)] + [_note(status="open") for _ in range(6)]
    notes += [_note(page=page, author="student") for page in range(2, 40)]
    selected = latex_annotator.select_notes(notes)
    counts = Counter(n.anchor.page for n in selected)
    assert counts[1] == 8 and set(counts) == set(range(1, 40))
    assert Counter(n.status for n in selected if n.anchor.page == 1) == {"open": 6, "closed": 2}
    assert len(latex_annotator.select_notes(notes, max_total=5)) == 5


def test_docx_bilingual_captions_can_match_an_object_two_paragraphs_away():
    doc = Document()
    doc.add_heading(CHAPTER, level=1)
    doc.add_paragraph("表1 汇总结果")
    doc.add_paragraph("Table 1 Summary")
    doc.add_table(rows=2, cols=2)
    ir = parse_docx(_word_bytes(doc))
    table, = ir.figures_tables
    assert table.caption_text == "表1 汇总结果" and table.relative_position == "above"


def test_pdf_bboxes_for_wrapped_text_objects_and_headers():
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
    issues = [_note("中文，危险字符 \\{}$&#%^~_ 均转义"),
              _note("请问这样可以吗", author="student", status="closed", bbox=None)]
    output = tmp_path / "annotated.pdf"
    count = latex_annotator.compile_annotated_pdf(source, output, issues, file_name="论文_&%{}.pdf")
    assert count == 2
    with pymupdf.open(output) as document:
        assert "论文修订批注" in document[0].get_text().replace(" ", "")
        assert "Source text" in document[1].get_text()
        text = "".join(page.get_text() for page in document).replace(" ", "").replace("\n", "")
        assert "导师批注1条" in text and "学生提问1条" in text and "已解答" in text
        assert not any(word in text for word in ("ERROR", "WARN", "自动检测", "违规"))
        card, = document[1].search_for("导师批注")
        source_box, = document[1].search_for("Source text")
        assert source_box.x0 < 130 < card.x0
        assert 70 < card.y0 < 150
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
