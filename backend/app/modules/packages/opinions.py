"""Opinions and returned final reviews, as they are written into a package (API-014)."""
from typing import Any, NamedTuple

from app.modules.issues.locate import Place, locate, squash
from app.modules.issues.service import returned_title

NOTICE = "Agent 不是许愿机，确认即由本人负责。Agent 的产出只是草稿，确认和发出由本人负责。"
ROLES = {"mentor": "导师", "student": "学生"}
STATUSES = {"open": "待修改", "awaiting_review": "待导师复核", "closed": "已关闭"}
ACTIONS = {"comment": "评论", "request_review": "申请复核", "respond": "处理说明", "return": "退回待修改",
           "close": "关闭", "reopen": "重新打开"}
RESOLUTIONS = {"changed": "已改", "not_changed": "未改"}
VERDICTS = {"approved": "通过", "revision_requested": "退回修改", "rejected": "不通过"}


class Version(NamedTuple):
    """One version of the paper. `paragraphs` maps the parser's index to its text and page; empty if unparsed."""
    id: str
    version_no: int
    file_name: str
    file_ext: str
    sha256: str
    storage_path: str
    parsed: bool
    ai_assisted: bool | None
    paragraphs: dict[int, dict[str, Any]]


class Entry(NamedTuple):
    item: dict[str, Any]
    place: Place
    excerpt: str | None  # Frame only these words in Word.


def yes_no(value: bool | None) -> str:
    return "未声明" if value is None else "是" if value else "否"


def _position(anchor, origin: Version, target: Version):
    """The position fields of an item, and where it belongs in the version being downloaded."""
    index, excerpt = anchor.get("paragraph_index"), anchor.get("excerpt") or ""
    own = origin.paragraphs.get(index)
    page = own["page"] if own and anchor.get("anchor_kind") != "pdf_bbox" else anchor.get("page")
    if not target.parsed:
        place = Place(None, "这一版没有解析成功，无法对应到段落")
    else:
        place = locate(target.paragraphs, anchor, same_version=origin.id == target.id)
    whole = squash(own["text"]) if own else ""
    cut = anchor.get("scope") != "excerpt" and whole != squash(excerpt) and whole.startswith(squash(excerpt))
    return {
        "论文版本": origin.version_no,
        "页码": page,
        "段落序号": None if index is None else index + 1,
        "原文摘录": f"{excerpt}…" if excerpt and cut else excerpt,
        "所下载版本中的段落序号": None if place.paragraph_index is None else place.paragraph_index + 1,
        "未挂上的原因": place.reason or None,
    }, place


def _discussion(event):
    entry = {"角色": ROLES.get(event["role"], "系统"), "动作": ACTIONS.get(event["action"], event["action"]),
             "论文版本": event["version_no"], "内容": event["message"]}
    if event["resolution"]:
        entry |= {"处理结果": RESOLUTIONS[event["resolution"]], "AI 辅助": bool(event["ai_assisted"])}
    return entry


def _verdict(review, rubric):
    labels = {item["id"]: item["label"] for item in rubric}
    return {"结论": VERDICTS.get(review["verdict"], review["verdict"]),
            "评分": {labels.get(key, key): value for key, value in (review["scores"] or {}).items()},
            "加权总分": review["weighted_score"]}


def build_entries(threads, raised_by, reviews, versions: dict[str, Version], target: Version, rubric) -> list[Entry]:
    """`raised_by` maps an opinion to its author. `reviews` holds the returned delivery's reviews as the student
    sees them, each with the version delivered and the reviewer."""
    entries, merged = [], set()
    for thread in threads:
        anchor, first = thread["anchor"], thread["events"][0]
        origin = versions[str(anchor.get("version_id") or first["version_id"])]
        position, place = _position(anchor, origin, target)
        item = {"编号": f"M-{thread['id']}", "提出者角色": ROLES.get(first["role"], "系统"), **position,
                "标题": thread["title"], "正文": thread["body"],
                "讨论": [_discussion(event) for event in thread["events"][1:]],
                "状态": STATUSES[thread["status"]], "AI 辅助": bool(thread["ai_assisted"])}
        for review, _, reviewer_id in reviews:
            # Returning a paper can raise an opinion with the same words. Listing both would ask for one change twice.
            if (thread["title"] == returned_title(review["sequence"]) and raised_by[thread["id"]] == reviewer_id
                    and thread["body"] == (review["comment"] or "")[:3000]):
                merged.add(review["id"])
                item["终评"] = _verdict(review, rubric)
        entries.append(Entry(item, place, anchor.get("excerpt") if anchor.get("scope") == "excerpt" else None))
    for review, version_id, _ in reviews:
        if review["id"] in merged:
            continue
        excerpts = review["excerpts"] or []
        quotes = [_position({"paragraph_index": quote.get("paragraph_index"), "page": quote.get("page"),
                             "excerpt": quote["text"]}, versions[version_id], target) for quote in excerpts]
        position, place = quotes[0] if quotes else _position({}, versions[version_id], target)
        item = {"编号": f"R-{review['id']}", "提出者角色": review["reviewer_role"], **position,
                "标题": f"终评（第 {review['sequence']} 次交付）", "正文": review["comment"] or "", "讨论": [],
                "状态": "已提交", "AI 辅助": bool(review["ai_assisted"]), "终评": _verdict(review, rubric)}
        if len(quotes) > 1:
            item["其他摘录"] = [quote for quote, _ in quotes[1:]]
        entries.append(Entry(item, place, None))
    return entries


def one_line(text: str) -> str:
    return " ".join(text.split())


def comment_text(item) -> str:
    """The text of a Word comment: the opinion followed by everything said about it."""
    lines = [f"【{item['标题']}】{item['正文']}", f"状态：{item['状态']}{'；AI 辅助' if item['AI 辅助'] else ''}"]
    lines += [f"{entry['角色']}（{_action(entry)}）：{entry['内容']}" for entry in item["讨论"] if entry["内容"]]
    return "\n".join(lines)


def _action(entry):
    return "，".join(filter(None, (entry["动作"], entry.get("处理结果"), f"v{entry['论文版本']}")))


def _where(position):
    parts = [f"第 {position['段落序号']} 段" if position["段落序号"] else "", f"第 {position['页码']} 页" if position["页码"] else ""]
    return f"v{position['论文版本']} " + ("，".join(filter(None, parts)) or "未指定位置")


def _position_lines(position, version_no):
    here = position["所下载版本中的段落序号"]
    lines = [f"- 提出时的位置：{_where(position)}",
             f"- 在 v{version_no} 中：" + (f"第 {here} 段" if here else f"没有对应到段落。{position['未挂上的原因']}")]
    if position["原文摘录"]:
        lines.append(f"- 原文摘录：{one_line(position['原文摘录'])}")
    return lines


def opinions_markdown(items, version_no) -> str:
    out = [f"> {NOTICE}", "", "# 意见", ""]
    if not items:
        out.append("还没有意见。")
    for item in items:
        out += [f"## {one_line(item['标题'])}", "", f"- 编号：`{item['编号']}`",
                f"- 提出者：{item['提出者角色']}；状态：{item['状态']}；AI 辅助：{yes_no(item['AI 辅助'])}",
                *_position_lines(item, version_no)]
        if "终评" in item:
            verdict = item["终评"]
            scores = "，".join(f"{label} {score}" for label, score in verdict["评分"].items())
            out.append(f"- 终评：{verdict['结论']}；加权总分 {verdict['加权总分']}；{scores}")
        out += ["", item["正文"], ""]
        for quote in item.get("其他摘录", []):
            out += ["其他摘录：", "", *_position_lines(quote, version_no), ""]
        if item["讨论"]:
            out += ["讨论：", ""] + [f"- {entry['角色']}（{_action(entry)}）：{one_line(entry['内容'])}"
                                   for entry in item["讨论"]] + [""]
    return "\n".join(out).rstrip() + "\n"
