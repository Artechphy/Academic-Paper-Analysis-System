"""Parser golden matrix across all real PDF samples in input/pdf/."""
from __future__ import annotations

import os
from pathlib import Path
import re

import pymupdf
import pytest

from app.parsers.pdf_parser import parse_pdf

ROOT = Path(__file__).resolve().parents[2]
SAMPLE_DIR = Path(os.getenv("TEST_PDF_SAMPLE_DIR", str(ROOT / "input" / "pdf")))
_TOC_LEADER_RE = re.compile(r"(?:[.．…·]\s*){3,}")


def _real_pdfs() -> list[Path]:
    if not SAMPLE_DIR.is_dir():
        return []
    return sorted(SAMPLE_DIR.glob("*.pdf"))


def _rect_overlap_ratio(a: list[float], b: list[float]) -> float:
    ra = pymupdf.Rect(a)
    rb = pymupdf.Rect(b)
    area = ra.get_area()
    if area <= 0:
        return 0.0
    return (ra & rb).get_area() / area


def test_real_pdf_golden_evaluation_matrix():
    """Verify all 9 real PDF samples have 0 TOC formula leaks and 0 figure/table inner-math formula FPs."""
    pdfs = _real_pdfs()
    if not pdfs:
        if os.getenv("TEST_REQUIRE_REAL_PDFS") == "1":
            pytest.fail(f"No real PDF samples found in {SAMPLE_DIR}")
        pytest.skip("Real PDF samples directory not present")

    assert len(pdfs) >= 9, f"Expected 9 real PDF samples, found {len(pdfs)}"

    for pdf_path in pdfs:
        ir = parse_pdf(pdf_path)
        assert ir.page_count > 0, f"{pdf_path.name}: empty page_count"
        assert len(ir.paragraphs) > 10, f"{pdf_path.name}: too few paragraphs"

        sections = {p.section_key for p in ir.paragraphs if p.section_key}
        assert sections & {"body", "introduction", "abstract_cn", "references"}, (
            f"{pdf_path.name}: missing core sections, got {sections}"
        )

        # 1. Zero TOC leaks into formulas
        toc_formula_leaks = [
            p for p in ir.paragraphs
            if p.object_kind == "formula"
            and (p.section_key == "toc" or _TOC_LEADER_RE.search(p.text or ""))
        ]
        assert toc_formula_leaks == [], (
            f"{pdf_path.name}: TOC leaked into formulas: {[p.text for p in toc_formula_leaks[:3]]}"
        )

        # 2. Zero figure/table inner-math false-positive standalone formulas
        containers_by_page: dict[int, list[list[float]]] = {}
        for p in ir.paragraphs:
            if p.object_kind in {"figure", "table"} and p.page_no and p.bbox:
                containers_by_page.setdefault(p.page_no, []).append(p.bbox)

        container_formula_fps = []
        for p in ir.paragraphs:
            if p.object_kind == "formula" and p.page_no and p.bbox:
                for cbox in containers_by_page.get(p.page_no, []):
                    padded = [cbox[0] - 2, cbox[1] - 2, cbox[2] + 2, cbox[3] + 2]
                    if _rect_overlap_ratio(p.bbox, padded) >= 0.5:
                        container_formula_fps.append((p.page_no, p.text, p.bbox))
                        break
        assert container_formula_fps == [], (
            f"{pdf_path.name}: formula inside figure/table: {container_formula_fps[:3]}"
        )
