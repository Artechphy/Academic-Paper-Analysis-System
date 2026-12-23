"""Write opinions into a copy of a Word file as comments. The original bytes are never changed."""
from copy import deepcopy
from io import BytesIO
import re
from typing import NamedTuple

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from app.parsers.docx_parser import paragraph_elements
from app.parsers.utils import squash

_NOT_XML = re.compile("[^\t\n\r\u0020-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")
_NOT_BODY_TEXT = {qn("w:del"), qn("w:txbxContent"), "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"}


class WordComment(NamedTuple):
    paragraph_index: int
    author: str
    initials: str
    text: str
    excerpt: str | None = None  # Frame only these words. None frames whole paragraphs.
    last_index: int | None = None  # The last paragraph to frame, when the words run on past the first.


def _texts(element):
    for child in element:
        if child.tag == qn("w:t"):
            yield child
        elif child.tag not in _NOT_BODY_TEXT:
            yield from _texts(child)


def _marker(tag, comment_id):
    element = OxmlElement(tag)
    element.set(qn("w:id"), str(comment_id))
    return element


def _reference(comment_id):
    run, properties, style = OxmlElement("w:r"), OxmlElement("w:rPr"), OxmlElement("w:rStyle")
    style.set(qn("w:val"), "CommentReference")
    properties.append(style)
    run.append(properties)
    run.append(_marker("w:commentReference", comment_id))
    return run


def _set_text(element, value):
    element.text = value
    element.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")


def _split(text, offset):
    """Cut the run holding `text` at `offset`. The right half keeps the formatting and everything after the cut."""
    run = text.getparent()
    right = OxmlElement("w:r")
    if run.rPr is not None:
        right.append(deepcopy(run.rPr))
    rest = OxmlElement("w:t")
    value = text.text or ""
    _set_text(rest, value[offset:])
    following = list(text.itersiblings())
    right.append(rest)
    right.extend(following)
    _set_text(text, value[:offset])
    run.addnext(right)
    return run, right


def _frame_excerpt(paragraphs, excerpt, comment_id):
    """Frame the excerpt if it occurs exactly once in the paragraphs taken together. Returns whether it did."""
    letters = [(text, offset) for paragraph in paragraphs for text in _texts(paragraph)
               for offset, letter in enumerate(text.text or "") if squash(letter)]
    needle = squash(excerpt)
    body = "".join(text.text[offset] for text, offset in letters)
    at = body.find(needle)
    if not needle or at < 0 or body.find(needle, at + 1) >= 0:
        return False
    (first, start), (last, end) = letters[at], letters[at + len(needle) - 1]
    # Cut the end first, so the offset of the start stays valid when both are in one run.
    left, _ = _split(last, end + 1)
    left.addnext(_reference(comment_id))
    left.addnext(_marker("w:commentRangeEnd", comment_id))
    _, right = _split(first, start)
    right.addprevious(_marker("w:commentRangeStart", comment_id))
    return True


def _frame_paragraphs(first, last, comment_id):
    start = _marker("w:commentRangeStart", comment_id)
    if first.pPr is not None:
        first.pPr.addnext(start)
    else:
        first.insert(0, start)
    last.append(_marker("w:commentRangeEnd", comment_id))
    last.append(_reference(comment_id))


def add_comments(raw: bytes, comments: list[WordComment]) -> bytes:
    """Paragraph numbers are the parser's own, counted from 0."""
    document = Document(BytesIO(raw))
    paragraphs = dict(paragraph_elements(document))
    for item in comments:
        # A table has a number of its own but no paragraph, so its comment goes on the first cell.
        first = paragraphs.get(item.paragraph_index, paragraphs.get(item.paragraph_index + 1))
        if first is None:
            raise ValueError(f"Word 中没有第 {item.paragraph_index + 1} 段")
        rest = range(item.paragraph_index + 1, (item.last_index or 0) + 1)
        framed = [first] + [paragraphs[index] for index in rest if index in paragraphs]
        comment_id = document.comments.add_comment(
            text=_NOT_XML.sub("", item.text), author=_NOT_XML.sub("", item.author), initials=item.initials).comment_id
        if not (item.excerpt and _frame_excerpt(framed, item.excerpt, comment_id)):
            _frame_paragraphs(framed[0], framed[-1], comment_id)
    output = BytesIO()
    document.save(output)
    return output.getvalue()
