"""Render complex drawings together on isolated pages, without neighbouring thesis content."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches
from lxml.etree import QName
import pymupdf as fitz

from app.engine.subsystem import _pdf_parse_lock
from app.revisions.latex_annotator import convert_docx_to_pdf, ExportError

_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def _isolated_drawing(source, target, original):
    # Copy only drawings and their local graphic dependencies into the temporary document.
    drawing = deepcopy(original)
    if drawing.tag != qn("w:drawing"):
        return None
    anchor = drawing.find(qn("wp:anchor"))
    if anchor is not None:
        inline = OxmlElement("wp:inline")
        for child in list(anchor):
            if QName(child).localname in {"extent", "effectExtent", "docPr", "cNvGraphicFramePr", "graphic"}:
                inline.append(child)
        drawing.replace(anchor, inline)
    references = []
    for el in drawing.iter():
        if el.tag in {qn("w:object"), qn("w:instrText"), qn("w:fldSimple")}:
            return None
        for attr, rid in list(el.attrib.items()):
            if not attr.startswith(_REL):
                continue
            rel = source.part.rels.get(rid)
            if rel is None or rel.is_external or rel.reltype.rsplit("/", 1)[-1] not in {
                "chart", "chartEx", "image", "diagramData", "diagramLayout",
                "diagramQuickStyle", "diagramColors",
            }:
                return None
            part = rel.target_part
            if not _local_graphic(part):
                return None
            references.append((el, attr, part, rel.reltype))
    for node, attr, part, reltype in references:
        node.set(attr, target.part.relate_to(part, reltype))
    return drawing


def _local_graphic(root):
    pending, seen = [root], set()
    while pending:
        part = pending.pop()
        if part in seen:
            continue
        seen.add(part)
        for rel in part.rels.values():
            if rel.is_external:
                return False
            kind = rel.reltype.rsplit("/", 1)[-1]
            if kind == "package":
                # Office charts may ship with an embedded XLSX data source.
                if rel.target_part.content_type != "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet":
                    return False
            elif kind not in {"image", "chartStyle", "chartColorStyle", "themeOverride", "diagramDrawing"}:
                return False
            pending.append(rel.target_part)
    return True


def _clip(page):
    # The entire page belongs to a single drawing. Include axis labels and legends.
    bounds = fitz.Rect()
    for kind, coords in page.get_bboxlog():
        if kind == "ignore-text":
            continue
        rect = fitz.Rect(coords) & page.rect
        if not rect.is_empty:
            bounds |= rect
    if bounds.is_empty:
        return None
    return (bounds + (-3, -3, 3, 3)) & page.rect


def render_drawings(source, requests):
    if not requests:
        return {}
    target = Document()
    section = target.sections[0]
    section.page_height = section.page_width = Inches(16)
    keys = []
    for key, node in requests.items():
        try:
            drawing = _isolated_drawing(source, target, node)
        except (ValueError, KeyError, AttributeError):
            continue
        if drawing is None:
            continue
        p = target.add_paragraph()
        p.paragraph_format.page_break_before = bool(keys)
        p.add_run()._r.append(drawing)
        keys.append(key)
    if not keys:
        return {}
    assets = {}
    try:
        with TemporaryDirectory(prefix="thesis-drawings-") as tmp:
            path = Path(tmp) / "drawings.docx"
            target.save(path)
            rendered = convert_docx_to_pdf(path, Path(tmp))
            with _pdf_parse_lock, fitz.open(rendered) as pdf:
                if len(pdf) != len(keys):
                    return {}  # Never assign a crop from an ambiguous page.
                for page, key in zip(pdf, keys):
                    rect = _clip(page)
                    if rect is not None:
                        pix = page.get_pixmap(clip=rect, dpi=160, alpha=False)
                        assets[key] = (pix.tobytes("png"), pix.width, pix.height)
    except (OSError, ExportError, ValueError, RuntimeError, KeyError):
        # A failed optional preview must not discard other blocks or the analysis.
        return assets
    return assets
