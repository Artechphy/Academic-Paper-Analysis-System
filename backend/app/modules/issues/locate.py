"""Find where an opinion belongs in one version of the paper. The quoted text decides; positions are never guessed."""
import re
from typing import Any, NamedTuple


class Place(NamedTuple):
    paragraph_index: int | None
    reason: str = ""


def squash(text: str | None) -> str:
    """Spaces and line breaks differ between Word, PDF and copied text, so they are ignored when comparing."""
    return re.sub(r"\s+", "", text or "")


def locate(paragraphs: dict[int, dict[str, Any]], anchor: dict[str, Any], *, same_version: bool) -> Place:
    """Place an anchor in `paragraphs`, a map of index to {"text", "page"}.

    `same_version` says the anchor was written about this very version. Only then can its paragraph or page
    tell repeated text apart: after a revision both may point at something else.
    """
    index, page, excerpt = anchor.get("paragraph_index"), anchor.get("page"), squash(anchor.get("excerpt"))
    if same_version and index in paragraphs and (
            anchor.get("scope") != "excerpt" or excerpt in squash(paragraphs[index]["text"])):
        return Place(index)  # The paragraph was picked on this version's page.
    if not excerpt:
        if index is not None:
            return Place(None, "原来那一段没有文字，无法在这一版里找到")
        return Place(None, f"只有页面位置，见第 {page} 页" if page else "没有指定原文位置")
    found = [i for i, paragraph in paragraphs.items() if excerpt in squash(paragraph["text"])]
    if len(found) == 1:
        return Place(found[0])
    if not found:
        return Place(None, "这一版里找不到原文摘录")
    if same_version:
        on_page = [i for i in found if page is not None and paragraphs[i]["page"] == page]
        if len(on_page) == 1:
            return Place(on_page[0])
    return Place(None, f"原文摘录在这一版里出现 {len(found)} 处，无法确定是哪一处")
