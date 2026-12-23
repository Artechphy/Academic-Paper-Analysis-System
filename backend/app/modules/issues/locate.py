"""Find where an opinion belongs in one version of the paper. The quoted text decides; positions are never guessed."""
from bisect import bisect_right
from functools import cached_property
from itertools import accumulate
from typing import Any, NamedTuple

from app.parsers.utils import squash


class Place(NamedTuple):
    """Where the quoted text starts, and the last paragraph it reaches."""
    paragraph_index: int | None
    reason: str = ""
    last_index: int | None = None


class Paragraphs(dict):
    """The paragraphs of one version in reading order, as a map of index to {"text", "page"}."""

    @classmethod
    def read(cls, rows, boxes, *, is_pdf):
        """Word files have no pages of their own. Theirs come from the preview, or stay empty without one."""
        return cls({row["index"]: {
            "text": row.get("text") or "",
            "page": row.get("page_no") if is_pdf else (boxes.get(str(row["index"])) or {}).get("page_no"),
        } for row in rows})

    @cached_property
    def _joined(self):
        texts = [squash(paragraph["text"]) for paragraph in self.values()]
        return "".join(texts), list(self), [0, *accumulate(map(len, texts))][:-1]

    def spans(self, excerpt: str) -> list[tuple[int, int]]:
        """First and last paragraph of every place the excerpt occurs. It may run on into the next paragraphs,
        because PDF parsing often splits one paragraph into several. Nothing in between is skipped."""
        text, indexes, starts = self._joined
        found, at = {}, text.find(excerpt)
        while at >= 0:
            first, last = (bisect_right(starts, end) - 1 for end in (at, at + len(excerpt) - 1))
            found[indexes[first], indexes[last]] = None
            at = text.find(excerpt, at + 1)
        return list(found)


def locate(paragraphs: Paragraphs, anchor: dict[str, Any], *, same_version: bool) -> Place:
    """`same_version` says the anchor was written about this very version. Only then can its paragraph or page
    tell repeated text apart: after a revision both may point at something else.
    """
    index, page, excerpt = anchor.get("paragraph_index"), anchor.get("page"), squash(anchor.get("excerpt"))
    if same_version and index in paragraphs and anchor.get("scope") != "excerpt":
        return Place(index, last_index=index)  # The paragraph was picked on this version's page.
    if not excerpt:
        if index is not None:
            return Place(None, "原来那一段没有文字，无法在这一版里找到")
        return Place(None, f"只有页面位置，见第 {page} 页" if page else "没有指定原文位置")
    found = paragraphs.spans(excerpt)
    if not found:
        return Place(None, "这一版里找不到原文摘录")
    if len(found) > 1 and same_version:
        order = {key: place for place, key in enumerate(paragraphs)}
        by_index = [span for span in found if index in order and order[span[0]] <= order[index] <= order[span[1]]]
        by_page = [span for span in found if page is not None
                   and paragraphs[span[0]]["page"] is not None and paragraphs[span[1]]["page"] is not None
                   and paragraphs[span[0]]["page"] <= page <= paragraphs[span[1]]["page"]]
        found = next((spans for spans in (by_index, by_page) if len(spans) == 1), found)
    if len(found) == 1:
        return Place(found[0][0], last_index=found[0][1])
    return Place(None, f"原文摘录在这一版里出现 {len(found)} 处，无法确定是哪一处")
