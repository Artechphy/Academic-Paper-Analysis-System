"""Identify DOCX drawing occurrences once, then associate captions in reading order."""
from collections import defaultdict
import re

from docx.oxml.ns import qn
from lxml.etree import QName

from app.parsers.utils import chapter_number
from app.parsers.base import CONTENT_SECTIONS, FORMULA_NUMBER, bilingual_captions, caption_parts
from app.schemas.ir import DocxAssociation, DocxParagraph, DocxVisual, FigureTableIR

_MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
_OBJECTS = {qn(tag) for tag in ("w:drawing", "w:pict", "w:object")}


def content_nodes(root):
    """Each drawing is atomic, even when it contains text boxes or fallback pictures."""
    for el in root:
        if el.tag == _MC + "AlternateContent":
            choices = [c for c in el if c.tag in {_MC + "Choice", _MC + "Fallback"}]
            branch = next((c for c in choices if any(n.tag in _OBJECTS for n in c.iter())), None)
            if branch is not None:
                yield from content_nodes(branch)
        elif el.tag in _OBJECTS or el.tag == qn("w:t"):
            yield el
        elif el.tag not in {qn("w:del"), qn("w:moveFrom"), qn("w:pPr"), qn("w:rPr")}:
            yield from content_nodes(el)


def paragraph_meta(element, index, fields):
    visuals = []
    seen_text = False
    for el in content_nodes(element):
        if el.tag == qn("w:t"):
            seen_text |= bool((el.text or "").strip())
            continue
        nodes = {QName(n).localname: n for n in el.iter() if isinstance(n.tag, str)}
        source, rid = "shape", None
        if "chart" in nodes:
            source, rid = "chart", nodes["chart"].get(qn("r:id"))
        elif "relIds" in nodes:
            source, rid = "diagram", nodes["relIds"].get(qn("r:dm"))
        elif "wgp" in nodes or "grpSp" in nodes or "group" in nodes or "wsp" in nodes:
            source = "shape"
        elif "imagedata" in nodes:
            source = "embedded" if el.tag == qn("w:object") else "vml"
            rid = nodes["imagedata"].get(qn("r:id"))
        elif "blip" in nodes:
            source, rid = "raster", nodes["blip"].get(qn("r:embed"))
        crop = nodes.get("srcRect")
        transform = nodes.get("xfrm")
        transformed = bool(crop is not None and any(v != "0" for v in crop.attrib.values())
                           or transform is not None and any(transform.get(k) not in (None, "0", "false")
                                                           for k in ("rot", "flipH", "flipV")))
        visuals.append(DocxVisual(occurrence_id=f"p{index}.{len(visuals)}", source_type=source,
                                  relationship_id=rid, floating="anchor" in nodes,
                                  after_text=seen_text, transformed=transformed))
    sequence = next((m[1].lower() for instruction, _ in fields
                     if (m := re.match(r'\s*SEQ\s+"?(图|表|Figure|Table)\b', instruction, re.I))), None)
    breaks = sum(br.get(qn("w:type")) == "page" for br in element.iter(qn("w:br")))
    if visuals or sequence or breaks:
        return DocxParagraph(visuals=visuals, sequence=sequence, page_breaks=breaks)
    return None


def _parts(p):
    if not p.text or len(p.text) > 200 or p.role in {"toc_entry", "reference_entry"}:
        return None
    parts = caption_parts(p.text)
    if parts:
        return parts
    if p.docx and p.docx.sequence:
        kind = "figure" if p.docx.sequence in {"图", "figure"} else "table"
        number = re.search(r"\d+(?:[.．—–-]\d+)*", p.text)
        return kind, number[0] if number else ""
    return None


def associate(paragraphs):
    # Keep the revision API's table sentinel and cell paragraph indices intact.
    groups = defaultdict(list)
    table = None
    for p in paragraphs:
        if p.object_kind == "table":
            table = p.index
        elif p.in_table and table is not None:
            groups[table].append(p)
    parts = {p.index: value for p in paragraphs if (value := _parts(p))}
    layout = set()
    previous = {}
    last = None
    for p in paragraphs:
        if p.in_table:
            continue
        if p.object_kind == "table":
            previous[p.index] = last
        if p.text or p.object_kind:
            last = p.index
    for index, cells in groups.items():
        if not any(p.has_image for p in cells):
            continue
        if any(p.text and parts.get(p.index, ("",))[0] != "figure"
               and not re.fullmatch(r"[（(][a-zA-Z][）)].*", p.text) for p in cells):
            continue
        if parts.get(previous[index], ("",))[0] != "table":
            layout.add(index)

    stream, result, chapters = [], [], {}
    chapter = table = None
    for p in paragraphs:
        if p.role in {"chapter_heading", "section_heading"}:
            chapter = chapter_number(p.text) or chapter
        chapters[p.index] = chapter
        if p.object_kind == "table":
            table = p.index
            if table not in layout:
                stream.append(("table", [p]))
            continue
        if p.in_table and table not in layout:
            continue
        if p.object_kind == "formula":
            number = FORMULA_NUMBER.search(p.text)
            result.append(FigureTableIR(kind="formula", caption_text=p.text, number_raw=number[1] if number else "",
                                        paragraph_index=p.index, alignment=p.alignment, chapter_index=chapter))
        if p.has_image:
            stream.append(("figure", [p]))
        if p.index in parts:
            kind, _ = parts[p.index]
            p.role = f"{kind}_caption"
            if stream and stream[-1][0] == "caption" and len(stream[-1][1]) == 1 and (
                    bilingual_captions(stream[-1][1][0].text, p.text)
                    and stream[-1][1][0].section_key == p.section_key):
                stream[-1][1].append(p)
            else:
                stream.append(("caption", [p]))
        elif not p.has_image and (p.text or p.object_kind or (p.docx and p.docx.page_breaks)):
            stream.append(("boundary", [p]))

    # Claim adjacent objects once. A picture with its own caption cannot be claimed elsewhere.
    claimed, links = set(), {}
    for i, (role, captions) in enumerate(stream):
        if role != "caption":
            continue
        cap = captions[0]
        kind, _ = parts[cap.index]
        for step in ((-1, 1) if kind == "figure" else (1, -1)):
            j = i + step
            if not 0 <= j < len(stream) or j in claimed or stream[j][0] != kind:
                continue
            obj = stream[j][1][0]
            if obj.section_key != cap.section_key or obj.section_index != cap.section_index:
                continue
            if obj.index in parts and obj.index != cap.index:
                continue
            links[j] = captions
            claimed.update((i, j))
            break

    # Adjacent rows sharing one caption form a tentative group, never steal a titled neighbour.
    uncertain = set()
    for j, captions in links.items():
        kind, members = stream[j]
        if kind != "figure":
            continue
        step = -1 if members[0].index < captions[0].index else 1
        k = j + step
        while 0 <= k < len(stream) and stream[k][0] == "figure" and k not in claimed:
            other = stream[k][1][0]
            first = members[0]
            if (other.text or first.text or other.in_table != first.in_table or other.section_key != first.section_key
                    or other.section_index != first.section_index or other.page_no != first.page_no):
                break
            members.append(other)
            claimed.add(k)
            uncertain.add(j)
            k += step
        members.sort(key=lambda p: p.index)

    for i, (kind, members) in enumerate(stream):
        if kind == "boundary" or i in claimed and i not in links:
            continue
        if kind == "caption":
            captions, members = members, []
            kind = parts[captions[0].index][0]
        else:
            captions = links.get(i, [])
        anchor = (captions or members)[0]
        obj = members[0] if members else None
        position = "unknown"
        status = "missing" if not captions else "orphan" if not obj else "matched"
        visuals = [v for p in members if p.docx for v in p.docx.visuals]
        if obj and captions:
            above = anchor.index < obj.index or (anchor.index == obj.index and visuals and visuals[0].after_text)
            position = "above" if above else "below"
            if any(v.floating for v in visuals):
                position, status = "unknown", "ambiguous"
            if i in uncertain:
                status = "ambiguous"
        if anchor.section_key not in CONTENT_SECTIONS:
            status = "display_only"
        link = DocxAssociation(object_id=f"{kind}-{obj.index}" if obj else f"caption-{anchor.index}",
                               object_indices=[p.index for p in members],
                               caption_indices=[p.index for p in captions], status=status)
        result.append(FigureTableIR(
            kind=kind, docx=link, caption_text=anchor.text if captions else "",
            number_raw=parts[anchor.index][1] if captions else "", paragraph_index=anchor.index,
            alignment=anchor.alignment, relative_position=position, chapter_index=chapters[anchor.index],
            object_page_no=obj.page_no if obj else None, subfigure_count=max(1, len(visuals)),
            is_continuation=bool(kind == "table" and captions and re.search(
                r"^续表|[（(]\s*(?:continued|续)\s*[）)]", anchor.text, re.I)),
        ))
    return sorted(result, key=lambda item: item.paragraph_index)
