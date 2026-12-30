"""Importing opinions drafted by a mentor's agent, and approving or rejecting them one by one."""
from concurrent.futures import ThreadPoolExecutor
import json
from hashlib import sha256
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select, text

from app.db.models import CommentDraft, CommentImport, Issue, IssueEvent, PaperVersion, PaperWorkspace, User
from app.modules.issues.imports import MAX_BYTES
from tests.fixtures_generator import make_pku_pdf
from tests.test_blind_reviews import _make_mentor
from tests.test_packages import CELL, CHANGED, MOVED, TWICE, Pack, Room, _comments, _docx, _rows
from tests.test_s0_platform_core import API, _json
from tests.test_s4_polyglot_mongo_render import real_mongo, s4_pg, s4_runtime  # noqa: F401

FIRST, SECOND = "推荐系统的评价指标通常包括准确率", "和召回率，二者往往难以兼顾。"


def opinion(excerpt=MOVED, title="缺少来源", **anchor):
    return {"title": title, "body": f"{title}的正文。", "category": "内容", "anchor": {"excerpt": excerpt} | anchor}


def reply(issue, body="处理说明说已改，正文没有变化。"):
    return {"reply_to": f"M-{issue['id']}", "body": body}


class Desk(Room):
    """A mentor's desk: `paper` is the version whose drafts are imported."""

    def file(self, version, data, *items, **changes):
        return {"format": "thesis-comments/1", "items": list(items),
                "version": {"version_no": version["version_no"], "sha256": sha256(data).hexdigest()}} | changes

    def send(self, version, content, actor=None):
        raw = content if isinstance(content, bytes) else json.dumps(content, ensure_ascii=False).encode()
        return self.c.post(f"{self.url}/versions/{version['id']}/comment-imports", headers=actor or self.mentor,
                           files={"file": ("意见导入.json", raw)})

    def drafts(self, version, data, *items):
        return _json(self.send(version, self.file(version, data, *items)), 201)["drafts"]

    def decide(self, draft, decision="approve", actor=None, **changes):
        return self.c.post(f"{API}/comment-drafts/{draft['id']}/decision", headers=actor or self.mentor,
                           json={"decision": decision} | changes)

    def issues(self):
        return {item["title"]: item for item in _json(self.c.get(f"{self.url}/issues", headers=self.student))}

    def seen_by_student(self, version):
        """Everything the student can read: opinions, to-dos, the version, the workspace, the package."""
        urls = [f"{self.url}/issues", f"{API}/todos", self.url, f"{self.url}/versions/{version['id']}",
                f"{self.url}/reviews", f"{API}/workspaces"]
        return "".join(self.c.get(url, headers=self.student).text for url in urls) + Pack(self.package(version)).everything()


def _counts(sessions):
    with sessions() as db:
        return [db.scalar(select(func.count()).select_from(table)) for table in (CommentImport, CommentDraft, Issue, IssueEvent)]


def test_import_version_and_locate(s4_runtime):
    client, sessions, _ = s4_runtime
    at = Desk(client, sessions)
    old = _docx(MOVED)
    v1 = at.upload("论文.docx", old)
    data = _docx("新增的一段。", MOVED, TWICE, TWICE, FIRST, SECOND, CHANGED)
    v2 = at.upload("论文.docx", data)
    index = {}
    for paragraph in v2["paragraphs"]:
        index.setdefault(paragraph["text"], paragraph["index"])
    good = at.file(v2, data, opinion())

    before = _rows(sessions)
    refused = [
        # The whole file is about another version, or about another copy of this one.
        (at.file(v1, old, opinion()), 409, "v1"),
        (good | {"version": good["version"] | {"sha256": "0" * 64}}, 409, "这份原件"),
        (b"{", 422, "不是有效的 JSON"),
        (good | {"format": "thesis-comments/2"}, 422, "format"),
        (good | {"items": []}, 422, "至少要有 1 条"),
        (good | {"items": [opinion()] * 201}, 422, "超过 200 条"),
        (good | {"items": [opinion(), opinion(title="长" * 101)]}, 422, "第 2 条的 title：超过 100 字"),
        (good | {"items": [opinion() | {"body": "长" * 3001}]}, 422, "超过 3000 字"),
        (good | {"items": [opinion("长" * 121)]}, 422, "第 1 条的 anchor.excerpt：超过 120 字"),
        (good | {"items": [opinion(" ")]}, 422, "不能为空"),
        (good | {"items": [opinion() | {"category": "格式"}]}, 422, "'其他'"),
        (good | {"items": [opinion(paragraph_index=0)]}, 422, "paragraph_index"),
        (good | {"items": [opinion(page=1, bbox={"x0": .1, "y0": .1, "x1": .2, "y1": .2})]}, 422, "只用于 PDF"),
        (good | {"items": [{"title": "没有正文"}]}, 422, "缺少这一项"),
        (good | {"items": [opinion() | {"body": "空\x00字符"}]}, 422, "非法空字符"),
        (b" " * (MAX_BYTES + 1), 413, "1 MiB"),
    ]
    for content, status, words in refused:
        assert words in _json(at.send(v2, content), status)["detail"]
    outsider, _ = _make_mentor(sessions, "mentor_other", "无关导师")
    before = _rows(sessions)
    for actor in (at.student, at.li, at.sec, outsider):
        _json(at.send(v2, good, actor), 403)
    assert _rows(sessions) == before

    drafts = at.drafts(
        v2, data,
        opinion(),  # Once in the paper: nothing else is needed.
        opinion(TWICE, "带序号", paragraph_index=index[TWICE] + 2),
        opinion(TWICE, "不带序号"),
        opinion("论文里没有的话", "找不到"),
        opinion((FIRST + SECOND)[8:28], "跨两段"),
        opinion(FIRST[-4:] + CHANGED[:4], "隔着一段"),
        opinion(CELL, "序号写错", paragraph_index=1),
    )
    placed = {draft["title"]: (draft["locate_status"], draft["anchor"]) for draft in drafts}
    for title, paragraph in (("缺少来源", index[MOVED]), ("带序号", index[TWICE] + 1), ("跨两段", index[FIRST]),
                             ("序号写错", index[CELL])):
        status, anchor = placed[title]
        assert (status, anchor["paragraph_index"], anchor["scope"]) == ("located", paragraph, "excerpt"), title
    assert placed["跨两段"][1]["excerpt"] == (FIRST + SECOND)[8:28]  # The words given, not the paragraph's opening.
    for title, reason in (("不带序号", "2 处"), ("找不到", "找不到"), ("隔着一段", "找不到")):
        assert placed[title][0] == "unlocated" and reason in placed[title][1]["reason"]

    # Without a position it cannot be approved. The mentor supplies one.
    by_title = {draft["title"]: draft for draft in drafts}
    assert "选定位置" in _json(at.decide(by_title["不带序号"]), 422)["detail"]
    _json(at.decide(by_title["不带序号"], position={"paragraph_index": 999}), 422)
    assert not at.issues()
    chosen = _json(at.decide(by_title["不带序号"], position={"paragraph_index": index[TWICE]}))
    assert chosen["review_status"] == "approved"
    _json(at.decide(by_title["找不到"], position={"paragraph_index": index[CHANGED]}))
    issues = at.issues()
    picked, whole = issues["不带序号"]["anchor"], issues["找不到"]["anchor"]
    assert (picked["paragraph_index"], picked["excerpt"], picked["scope"]) == (index[TWICE], TWICE, "excerpt")
    assert (whole["paragraph_index"], whole["excerpt"]) == (index[CHANGED], CHANGED) and "scope" not in whole

    # The same rule places the comments in Word, over both paragraphs.
    _json(at.decide(by_title["跨两段"]))
    pack = Pack(at.package(v2))
    words = {body.split("】")[0][1:]: framed for _, body, framed, _ in _comments(pack.files["批注版/论文.docx"])}
    assert words["跨两段"] == (FIRST + SECOND)[8:28] and words["不带序号"] == TWICE
    assert pack.item("跨两段")["所下载版本中的段落序号"] == index[FIRST] + 1


def test_import_reply_to_issue(s4_runtime):
    client, sessions, _ = s4_runtime
    at = Desk(client, sessions)
    data = _docx(MOVED)
    v1 = at.upload("论文.docx", data)
    target = at.raise_opinion(v1, MOVED, "原意见")
    closed = at.raise_opinion(v1, MOVED, "已关闭的意见")
    _json(client.post(f"{at.url}/issues/{closed['id']}/events", headers=at.mentor, json={
        "version_id": v1["id"], "action": "close"}))
    with sessions.begin() as db:
        words = {"title": "别处的意见", "body": "正文", "category": "内容", "status": "open", "anchor": {}}
        other = PaperWorkspace(task_id=db.get(PaperWorkspace, UUID(at.space["id"])).task_id,
                               student_id=db.scalar(select(User.id).where(User.username == "stu_li")))
        db.add(other)
        db.flush()
        elsewhere = Issue(workspace_id=other.id, source="manual", **words)
        detected = Issue(workspace_id=UUID(at.space["id"]), source="auto", automatic_key="k", rule_code="r", **words)
        db.add_all([elsewhere, detected])
        db.flush()
        foreign = [f"M-{elsewhere.id}", f"M-{detected.id}"]
    before = _rows(sessions)
    for item, words in (
        *(({"reply_to": code, "body": "回复"}, "这篇论文没有这条意见") for code in foreign),
        ({"reply_to": f"M-{uuid4()}", "body": "回复"}, "第 1 条的 reply_to：这篇论文没有这条意见"),
        ({"reply_to": "M-1", "body": "回复"}, "不完整"),
        ({"reply_to": target["id"], "body": "回复"}, "M- 开头"),
        (reply(target) | {"title": "带标题"}, "title：不能有这一项"),
        (reply(target) | {"anchor": {"excerpt": MOVED}}, "anchor：不能有这一项"),
    ):
        assert words in _json(at.send(v1, at.file(v1, data, item)), 422)["detail"]
    assert _rows(sessions) == before

    first, second = at.drafts(v1, data, reply(target, "机密回复"), reply(closed, "补充一点"))
    assert first["reply_to"] == {"issue_id": target["id"], "title": "原意见", "status": "open"} and first["title"] is None
    assert "机密回复" not in at.seen_by_student(v1)
    _json(at.decide(first, title="改标题"), 422)
    _json(at.decide(first, position={"paragraph_index": 0}), 422)
    total = len(at.issues())
    _json(at.decide(first, body="改过的回复"))
    _json(at.decide(second))
    issues = at.issues()
    event = issues["原意见"]["events"][-1]
    assert (event["action"], event["message"], event["role"], event["ai_assisted"]) == ("comment", "改过的回复", "mentor", True)
    assert event["version_id"] == v1["id"] and not issues["原意见"]["ai_assisted"]
    assert len(issues) == total
    assert (issues["原意见"]["status"], issues["已关闭的意见"]["status"]) == ("open", "closed")
    with sessions() as db:
        draft = db.get(CommentDraft, UUID(first["id"]))
        assert (draft.event_id, draft.body) == (event["id"], "机密回复")  # What was imported is kept.


def test_draft_never_leaks(s4_runtime, monkeypatch):
    client, sessions, _ = s4_runtime
    at = Desk(client, sessions)
    from app.modules.issues import service
    sent, emit = [], service.emit_workspace_event
    monkeypatch.setattr(service, "emit_workspace_event", lambda db, **event: (sent.append(event), emit(db, **event)))
    data = _docx(MOVED, CHANGED)
    v1 = at.upload("论文.docx", data)
    old_todos = client.get(f"{API}/todos", headers=at.student).json()
    kept, dropped = at.drafts(v1, data, opinion(title="机密甲"), opinion(CHANGED, "机密乙"))
    imported, = _json(client.get(f"{at.url}/comment-imports", headers=at.mentor))
    detail = f"{at.url}/comment-imports/{imported['id']}"
    assert _json(client.get(detail, headers=at.mentor)) == imported and imported["item_count"] == 2
    with sessions() as db:
        # The public schema can also be migrated. Check the table this session uses.
        assert db.scalar(text("""
            SELECT count(*) FROM pg_trigger
            WHERE tgrelid = 'comment_imports'::regclass
              AND tgname = 'protect_comment_import'
              AND tgenabled IN ('O', 'A')
        """)) == 1

    # Nobody else, not even another mentor of the same paper, can read or decide a draft.
    outsider, other_id = _make_mentor(sessions, "mentor_other", "同篇评审")
    with sessions.begin() as db:
        db.execute(text("UPDATE paper_workspaces SET reviewer_id=:id WHERE id=:ws"), {"id": other_id, "ws": UUID(at.space["id"])})
    assert _json(client.get(f"{at.url}/comment-imports", headers=outsider)) == []
    for actor in (at.student, at.li, at.sec, outsider):
        _json(client.get(detail, headers=actor), 403)
        _json(at.decide(kept, actor=actor), 403)
        if actor is not outsider:
            _json(client.get(f"{at.url}/comment-imports", headers=actor), 403)
    assert not sent and "机密" not in at.seen_by_student(v1)
    assert client.get(f"{API}/todos", headers=at.student).json() == old_todos
    waiting, = [item for item in _json(client.get(f"{API}/todos", headers=at.mentor))["items"] if item["kind"] == "review_drafts"]
    assert "审核 2 条" in waiting["title"] and waiting["workspace_id"] == at.space["id"]
    assert not [item for item in _json(client.get(f"{API}/todos", headers=outsider))["items"] if item["kind"] == "review_drafts"]

    # A mentor who no longer supervises the paper loses the drafts too.
    move = text("UPDATE paper_workspaces SET mentor_id=:id WHERE id=:ws")
    with sessions.begin() as db:
        mentor = db.scalar(text("SELECT mentor_id FROM comment_imports"))
        db.execute(move, {"id": other_id, "ws": UUID(at.space["id"])})
    for response in (client.get(detail, headers=at.mentor), at.decide(kept), at.decide(kept, "reject")):
        _json(response, 403)
    assert not [item for item in _json(client.get(f"{API}/todos", headers=at.mentor))["items"] if item["kind"] == "review_drafts"]
    with sessions.begin() as db:
        db.execute(move, {"id": mentor, "ws": UUID(at.space["id"])})

    _json(at.decide(dropped, "reject", body="改一下"), 422)
    assert _json(at.decide(dropped, "reject"))["review_status"] == "rejected"
    assert not sent
    approved = _json(at.decide(kept, title="公开标题", body="公开正文", category="方法"))
    for draft in (kept, dropped):
        for decision in ("approve", "reject"):
            assert "已经处理过" in _json(at.decide(draft, decision), 409)["detail"]
    issue, = at.issues().values()
    assert (issue["id"], issue["title"], issue["body"], issue["category"], issue["ai_assisted"]) == (
        approved["issue_id"], "公开标题", "公开正文", "方法", True)
    assert issue["events"][0]["ai_assisted"] and [event["kind"] for event in sent] == ["issue_created"]
    seen = at.seen_by_student(v1)
    assert "公开标题" in seen and "机密" not in seen
    assert "机密" not in Pack(at.review_package(v1)).everything()
    with sessions() as db:
        draft = db.get(CommentDraft, UUID(kept["id"]))
        assert draft.title == "机密甲" and draft.reviewed_by and draft.reviewed_at
    assert not [item for item in _json(client.get(f"{API}/todos", headers=at.mentor))["items"] if item["kind"] == "review_drafts"]


def test_import_is_all_or_nothing(s4_runtime, monkeypatch):
    client, sessions, _ = s4_runtime
    at = Desk(client, sessions)
    data = _docx(MOVED)
    v1 = at.upload("论文.docx", data)
    waiting, = at.drafts(v1, data, opinion())
    before = _counts(sessions)
    from app.modules.issues import imports
    place, calls = imports._place, []

    def fail_later(*args):
        calls.append(1)
        if len(calls) == 2:
            raise RuntimeError("中断")
        return place(*args)

    with monkeypatch.context() as patch, pytest.raises(RuntimeError):
        patch.setattr(imports, "_place", fail_later)
        at.send(v1, at.file(v1, data, opinion(), opinion()))
    assert _counts(sessions) == before

    def fail(*_, **__):
        raise RuntimeError("中断")

    with monkeypatch.context() as patch, pytest.raises(RuntimeError):
        patch.setattr(imports, "_payload", fail)  # After the opinion is written, before the commit.
        at.decide(waiting)
    assert _counts(sessions) == before and not at.issues()

    with sessions.begin() as db:
        db.get(PaperVersion, UUID(v1["id"])).is_void = True
    assert "作废" in _json(at.decide(waiting), 409)["detail"]
    assert "作废" in _json(at.send(v1, at.file(v1, data, opinion())), 409)["detail"]
    _json(at.decide(waiting, "reject"))


def test_two_decisions_at_once(s4_runtime):
    client, sessions, _ = s4_runtime
    at = Desk(client, sessions)
    data = _docx(MOVED)
    v1 = at.upload("论文.docx", data)
    drafts = at.drafts(v1, data, *[opinion(title=f"意见 {n}") for n in range(4)])
    with ThreadPoolExecutor(8) as pool:
        codes = list(pool.map(lambda draft: at.decide(draft).status_code, [draft for draft in drafts for _ in range(2)]))
    assert sorted(codes) == [200] * 4 + [409] * 4 and _counts(sessions)[2] == 4


def test_import_for_pdf(s4_runtime, tmp_path):
    client, sessions, _ = s4_runtime
    at = Desk(client, sessions)
    data = make_pku_pdf(tmp_path).read_bytes()
    v1 = at.upload("论文.pdf", data)
    target = next(p for p in v1["paragraphs"] if p["page_no"] and p["page_no"] > 1 and len(p["text"]) > 20
                  and sum(p["text"] in q["text"] for q in v1["paragraphs"]) == 1)
    words, page, box = target["text"][:20], target["page_no"], {"x0": .1, "y0": .1, "x1": .5, "y1": .2}
    right, wrong = at.drafts(v1, data, opinion(words, "框对了", page=page, bbox=box), opinion(words, "框错页", page=page - 1, bbox=box))
    assert right["locate_status"] == wrong["locate_status"] == "located"
    assert (right["anchor"]["anchor_kind"], right["anchor"]["bbox"], right["anchor"]["page"]) == ("pdf_bbox", box, page)
    assert wrong["anchor"]["anchor_kind"] == "paragraph" and wrong["anchor"]["page"] == page
    assert "同时填写 page" in _json(at.send(v1, at.file(v1, data, opinion(words, bbox=box))), 422)["detail"]
    _json(at.decide(right))
    moved = _json(at.decide(wrong, position={"anchor_kind": "pdf_bbox", "page": 1, "bbox": box}))
    issues = at.issues()
    assert issues["框对了"]["anchor"]["excerpt"] == words and issues["框对了"]["anchor"]["paragraph_index"] == target["index"]
    assert issues["框错页"]["anchor"]["page"] == 1 and moved["review_status"] == "approved"
    package = Pack(at.review_package(v1))
    assert package.item("框对了")["原文摘录"] == words and package.item("框对了")["AI 辅助"] is True
