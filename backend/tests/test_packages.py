"""Packages for students, mentors and blind reviewers, and how opinions are placed in them."""
from hashlib import sha256
from io import BytesIO
import json
from uuid import UUID
from zipfile import ZipFile

from docx import Document
from docx.oxml.ns import qn
import pytest
from sqlalchemy import select, text

from app.config import settings
from app.db.models import CommentDraft, CommentImport, Issue, PaperVersion, User
from app.modules.issues.locate import Paragraphs, locate
from app.modules.packages import router as packages
from app.modules.packages.opinions import NOTICE
from app.modules.workspaces import annotated_export
from tests.fixtures_generator import make_pku_pdf
from tests.test_blind_reviews import _make_mentor
from tests.test_collaboration import _discussion
from tests.test_reviews import confirm, preview
from tests.test_s0_platform_core import API, _analysis, _json, _upload, login
from tests.test_s4_polyglot_mongo_render import real_mongo, s4_pg, s4_runtime  # noqa: F401

MOVED = "本文收集了某校二手书平台一个学期的交易记录。"
TWICE = "实验结果见下表，差异在两组之间并不明显。"
CHANGED = "混合推荐显著优于其他两种推荐方法。"
SPLIT = "这一段在新版本里被拆成了两段，前后两半的文字都没有改动。"
LONG = "推荐方法的效果取决于数据的规模与质量，" * 8
CELL = "表格里的召回率为零点一八七。"


def _docx(*paragraphs, cell=CELL):
    document = Document()
    for item in paragraphs:
        document.add_paragraph(item)
    document.add_table(1, 1).cell(0, 0).text = cell
    output = BytesIO()
    document.save(output)
    return output.getvalue()


class Pack:
    def __init__(self, response):
        assert response.status_code == 200, response.text
        assert response.headers["cache-control"] == "private, no-store"
        assert response.headers["x-content-type-options"] == "nosniff"
        with ZipFile(BytesIO(response.content)) as archive:
            assert archive.testzip() is None
            self.files = {name: archive.read(name) for name in archive.namelist()}

    def text(self, name):
        return self.files[name].decode("utf-8")

    def json(self, name):
        return json.loads(self.files[name])

    def item(self, title):
        return next(item for item in self.json("意见.json") if item["标题"] == title)

    def everything(self):
        """All text in the package, including what is inside Word files."""
        parts = []
        for name, content in self.files.items():
            parts.append(name)
            if name.endswith(".docx"):
                with ZipFile(BytesIO(content)) as inner:
                    parts += [inner.read(part).decode("utf-8", "ignore") for part in inner.namelist()]
            else:
                parts.append(content.decode("utf-8", "ignore"))
        return "\n".join(parts)


def _comments(raw):
    """Every comment as (author, text, framed words, whole paragraph)."""
    document, found = Document(BytesIO(raw)), []
    for comment in document.comments:
        number, words, inside = str(comment.comment_id), "", False
        for element in document.element.body.iter():
            if element.tag == qn("w:commentRangeStart") and element.get(qn("w:id")) == number:
                inside, home = True, next(element.iterancestors(qn("w:p")))
            elif element.tag == qn("w:commentRangeEnd") and element.get(qn("w:id")) == number:
                break
            elif inside and element.tag == qn("w:t"):
                words += element.text or ""
        found.append((comment.author, comment.text, words, "".join(t.text or "" for t in home.iter(qn("w:t")))))
    return found


class Room:
    def __init__(self, client, sessions):
        self.c, self.sessions = client, sessions
        _, self.space, self.mentor, self.student, self.li, self.sec = _discussion(client)
        self.url = f"{API}/workspaces/{self.space['id']}"

    def upload(self, name, data, **fields):
        return _analysis(self.c, self.student, self.space, _upload(self.c, self.student, self.space, name, data, **fields))

    def raise_opinion(self, version, words, title, *, actor=None, path="issues", **extra):
        index = next(p["index"] for p in version["paragraphs"] if words in p["text"])
        return _json(self.c.post(f"{self.url}/{path}", headers=actor or self.mentor, json={
            "version_id": version["id"], "paragraph_index": index, "category": "内容", "title": title,
            "body": f"{title}的正文。", "ai_assisted": False} | extra), 201)

    def reanchor(self, issue, **anchor):
        with self.sessions.begin() as db:
            row = db.get(Issue, UUID(issue["id"]))
            row.anchor = row.anchor | anchor

    def package(self, version=None, actor=None):
        return self.c.get(f"{self.url}/package", headers=actor or self.student,
                          params={"version_id": version["id"]} if version else {})

    def review_package(self, version, actor=None):
        return self.c.get(f"{self.url}/review-package", headers=actor or self.mentor, params={"version_id": version["id"]})

    def material(self, name, data):
        return _json(self.c.post(f"{API}/tasks/{self.space['task_id']}/materials/templates", headers=self.sec,
                                 files={"file": (name, data)}), 201)

    def return_paper(self, version, comment, **extra):
        submission = confirm(self.c, self.space, self.student, preview(self.c, self.space, self.student, version))
        _json(self.c.post(f"{API}/submissions/{submission['id']}/review/submit", headers=self.mentor, json={
            "verdict": "revision_requested", "comment": comment, "ai_assisted": False,
            "scores": {"topic": 60, "method": 70, "experiment": 60, "writing": 60}} | extra))
        return submission


def _rows(sessions):
    """A fingerprint of every table, to show that a download changes nothing."""
    with sessions() as db:
        tables = db.scalars(text("SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY 1")).all()
        return {name: db.scalar(text(f'SELECT md5(coalesce(string_agg(t::text, chr(10) ORDER BY t::text), \'\')) FROM "{name}" t'))
                for name in tables}


@pytest.mark.parametrize("anchor,same,index,reason", [
    ({"paragraph_index": 9, "excerpt": "甲 方\n法"}, False, 0, ""),
    ({"paragraph_index": 1, "excerpt": "重复"}, True, 1, ""),
    ({"paragraph_index": 1, "excerpt": "重复"}, False, None, "出现 2 处"),
    ({"page": 3, "excerpt": "重复"}, True, 2, ""),
    ({"page": 9, "excerpt": "重复"}, True, None, "出现 2 处"),
    ({"excerpt": "重复"}, True, None, "出现 2 处"),
    # An imported excerpt outweighs its paragraph number. A paragraph picked on the page needs no search.
    ({"paragraph_index": 1, "excerpt": "甲方法", "scope": "excerpt"}, True, 0, ""),
    ({"paragraph_index": 1, "excerpt": "甲方法"}, True, 1, ""),
    ({"paragraph_index": 3, "excerpt": ""}, True, 3, ""),
    ({"paragraph_index": 3, "excerpt": ""}, False, None, "没有文字"),
    ({"page": 2, "bbox": {}}, False, None, "见第 2 页"),
    ({}, True, None, "没有指定"),
    ({"paragraph_index": 0, "excerpt": "删掉的话"}, False, None, "找不到"),
])
def test_locate(anchor, same, index, reason):
    paragraphs = Paragraphs((i, {"text": value, "page": page}) for i, (value, page) in enumerate(
        [("采用甲方法。", 1), ("重复的话。", 2), ("重复的话。", 3), ("", 3)]))
    place = locate(paragraphs, anchor, same_version=same)
    assert place.paragraph_index == place.last_index == index
    assert reason in place.reason and bool(place.reason) == (index is None)


@pytest.mark.parametrize("anchor,same,span,reason", [
    ({"excerpt": "前半句后半句"}, False, (0, 1), ""),
    ({"excerpt": "半句后半句，又断一次"}, False, (0, 3), ""),  # An empty paragraph in between does not count.
    ({"excerpt": "一次。接着说"}, False, None, "找不到"),  # A page header stands in between.
    ({"excerpt": "甲乙丙"}, False, (6, 6), ""),  # Scanned PDFs hide placeholder characters in the text.
    ({"excerpt": "相同的一句话"}, False, None, "出现 2 处"),  # Once inside a paragraph, once across two.
    ({"excerpt": "相同的一句话", "paragraph_index": 9}, True, (8, 9), ""),
    ({"excerpt": "相同的一句话", "paragraph_index": 9}, False, None, "出现 2 处"),
    ({"excerpt": "相同的一句话", "page": 3}, True, (8, 9), ""),
    ({"excerpt": "相同的一句话", "page": 1}, True, None, "出现 2 处"),
])
def test_locate_across_paragraphs(anchor, same, span, reason):
    paragraphs = Paragraphs((i, {"text": value, "page": page}) for i, (value, page) in enumerate([
        ("这里是前半句", 1), ("后半 句，又断", 1), ("", 1), ("一次。", 1), ("北京大学硕士学位论文", 2), ("接着说。", 2),
        ("甲\ue5d2乙\u200b丙", 2), ("相同的一句话。", 2), ("相同的", 3), ("一句话。", 3)]))
    place = locate(paragraphs, anchor | {"scope": "excerpt"}, same_version=same)
    assert (place.paragraph_index, place.last_index) == (span or (None, None))
    assert reason in place.reason and bool(place.reason) == (span is None)


def test_student_word_package(s4_runtime):
    client, sessions, _ = s4_runtime
    at = Room(client, sessions)
    v1 = at.upload("论文.docx", _docx(MOVED, TWICE, TWICE, CHANGED, LONG, SPLIT))
    at.raise_opinion(v1, MOVED, "位置移动")
    at.raise_opinion(v1, TWICE, "两处相同")
    at.raise_opinion(v1, CHANGED, "原文已改")
    at.raise_opinion(v1, LONG[:20], "长段落")
    at.raise_opinion(v1, CELL, "表格内容", body="含控制字符\x0b的正文")
    framed = at.raise_opinion(v1, MOVED, "只框摘录")
    at.reanchor(framed, excerpt="一个学期的交易记录", scope="excerpt")
    at.raise_opinion(v1, SPLIT, "拆成两段")
    across = at.raise_opinion(v1, SPLIT, "摘录跨段")
    at.reanchor(across, excerpt=SPLIT[10:20], scope="excerpt")
    page_only = at.raise_opinion(v1, MOVED, "只有页面")
    at.reanchor(page_only, anchor_kind="pdf_bbox", page=1, bbox={"x0": .1, "y0": .1, "x1": .2, "y1": .2}, excerpt="",
                paragraph_index=None)
    at.raise_opinion(v1, LONG[:20], "学生提问", actor=at.student, path="questions")
    data = _docx("新增的一段说明文字，放在全文最前面。", MOVED, TWICE, TWICE, CHANGED.replace("显著", ""), LONG, SPLIT[:15], SPLIT[15:])
    v2 = at.upload("论文.docx", data, ai_assisted="true")
    here = at.raise_opinion(v2, TWICE, "本版重复段")

    before = _rows(sessions)
    pack = Pack(at.package())
    assert _rows(sessions) == before
    assert set(pack.files) == {"批注版/论文.docx", "原件/论文.docx", "意见.md", "意见.json", "规范.md", "约束.md", "指引.md", "版本.json"}
    info = pack.json("版本.json")
    assert info["版本号"] == 2 and info["sha256"] == sha256(data).hexdigest() == sha256(pack.files["原件/论文.docx"]).hexdigest()

    comments = {text.split("】")[0][1:]: (author, words, home) for author, text, words, home in _comments(pack.files["批注版/论文.docx"])}
    assert set(comments) == {"位置移动", "长段落", "表格内容", "只框摘录", "学生提问", "本版重复段", "拆成两段", "摘录跨段"}
    assert comments["位置移动"][1:] == (MOVED, MOVED)
    assert comments["长段落"][1:] == (LONG, LONG)  # The stored excerpt stops at 120 characters. The frame does not.
    assert comments["表格内容"][1:] == (CELL, CELL)
    assert comments["只框摘录"][1:] == ("一个学期的交易记录", MOVED)
    assert comments["拆成两段"][1] == SPLIT and comments["摘录跨段"][1] == SPLIT[10:20]
    assert comments["本版重复段"][0] == f"导师 M-{here['id']}" and comments["学生提问"][0].startswith("学生 M-")

    shown = {p["index"] + 1: p["text"] for p in v2["paragraphs"]}  # "原文第 N 段" on the page
    for title in comments:
        item = pack.item(title)
        assert item["未挂上的原因"] is None
        start = item["所下载版本中的段落序号"]
        assert "".join(item["原文摘录"].rstrip("…").split()) in "".join((shown[start] + shown.get(start + 1, "")).split())
    moved = pack.item("位置移动")
    assert (moved["论文版本"], moved["段落序号"], moved["所下载版本中的段落序号"]) == (1, 1, 2)
    assert pack.item("长段落")["原文摘录"].endswith("…") and not moved["原文摘录"].endswith("…")
    assert moved["讨论"] == [{"角色": "学生", "动作": "处理说明", "论文版本": 2, "内容": "见正文。", "处理结果": "未改", "AI 辅助": True}]
    for title, reason in (("两处相同", "2 处"), ("原文已改", "找不到"), ("只有页面", "第 1 页")):
        item = pack.item(title)
        assert reason in item["未挂上的原因"] and item["所下载版本中的段落序号"] is None
        assert item["未挂上的原因"] in pack.text("意见.md")
    assert pack.text("意见.md").startswith(f"> {NOTICE}") and pack.text("指引.md").startswith(f"> {NOTICE}")
    assert "模板/：" in pack.text("指引.md")
    assert "不编造数字" in pack.text("约束.md")

    # The first version can still be downloaded, and codes never change.
    older = Pack(at.package(v1))
    assert older.item("原文已改")["所下载版本中的段落序号"] == 4
    assert older.item("本版重复段")["未挂上的原因"]
    assert {i["编号"] for i in older.json("意见.json")} == {i["编号"] for i in pack.json("意见.json")}


def test_student_package_isolation(s4_runtime, monkeypatch):
    client, sessions, _ = s4_runtime
    at = Room(client, sessions)
    _json(at.package(), 404)
    v1 = at.upload("论文.docx", _docx(MOVED))
    opinion = at.raise_opinion(v1, MOVED, "补充来源")
    with sessions.begin() as db:
        mentor = db.scalar(select(User.id).where(User.username == "mentor_chen"))
        batch = CommentImport(workspace_id=UUID(at.space["id"]), version_id=UUID(v1["id"]), mentor_id=mentor,
                              file_name="机密导入.json", sha256="a" * 64, format="thesis-comments/1", item_count=1)
        db.add(batch)
        db.flush()
        db.add(CommentDraft(import_id=batch.id, seq=1, reply_to_issue_id=UUID(opinion["id"]), body="机密草稿正文"))
    old, new = _docx("旧模板"), _docx("新模板")
    for name, data in (("封面.docx", old), ("封面.docx", new), ("正文.docx", old)):
        at.material(name, data)

    for actor in (at.mentor, at.sec, at.li):
        _json(at.package(actor=actor), 403)
    _json(client.get(f"{at.url}/package"), 401)
    _json(at.package({"id": at.space["id"]}), 404)
    modes, diff = [], packages._spec_changes

    def spy(db, *args):
        modes.append([db.scalar(text(f"SHOW transaction_{name}")) for name in ("isolation", "read_only")])
        return diff(db, *args)

    monkeypatch.setattr(packages, "_spec_changes", spy)
    pack = Pack(at.package())
    assert modes == [["repeatable read", "on"]]
    assert "机密" not in pack.everything()
    assert "陈" not in pack.text("意见.md") + pack.text("意见.json")
    assert pack.files["模板/封面.docx"] == new and pack.files["模板/正文.docx"] == old
    assert "模板/封面.docx：有同名的旧文件" in pack.text("指引.md")

    template = settings.storage_dir / "task-materials" / sha256(new).hexdigest()
    with sessions() as db:
        version = db.get(PaperVersion, UUID(v1["id"]))
        path = db.scalar(text("SELECT storage_path FROM papers WHERE id=:id").bindparams(id=version.paper_id))
    for target in (template, type(template)(path)):
        saved = target.read_bytes()
        target.write_bytes(saved + b"x")
        assert "校验失败" in _json(at.package(), 503)["detail"]
        target.unlink()
        assert "读不到" in _json(at.package(), 503)["detail"]
        target.write_bytes(saved)
    Pack(at.package())


def test_unparsed_version_is_still_packed(s4_runtime):
    client, sessions, _ = s4_runtime
    at = Room(client, sessions)
    v1 = at.upload("论文.docx", _docx(MOVED))
    opinion = at.raise_opinion(v1, MOVED, "补充来源")
    with sessions.begin() as db:
        db.execute(text("UPDATE paper_versions SET analysis_status='running'"))
    assert "还在解析" in _json(at.package(v1), 409)["detail"]
    assert "还在解析" in _json(at.review_package(v1), 409)["detail"]
    with sessions.begin() as db:
        db.execute(text("UPDATE paper_versions SET analysis_status='failed'"))
    pack = Pack(at.package(v1))
    assert "批注版/论文.docx" not in pack.files and "批注版/论文.docx：这一版没有解析成功" in pack.text("指引.md")
    assert pack.item("补充来源")["编号"] == f"M-{opinion['id']}" and "没有解析成功" in pack.item("补充来源")["未挂上的原因"]


def test_returned_review_is_listed_once(s4_runtime):
    client, sessions, _ = s4_runtime
    at = Room(client, sessions)
    v1 = at.upload("论文.docx", _docx(MOVED, TWICE))
    at.return_paper(v1, "请补充数据来源。", create_issue=True)
    item, = Pack(at.package()).json("意见.json")
    assert item["编号"].startswith("M-") and item["终评"]["结论"] == "退回修改"
    assert item["终评"]["评分"]["研究方法与深度"] == 70 and item["终评"]["加权总分"] == 63

    # Without an opinion the review itself is listed, with everything it quoted.
    index = next(p["index"] for p in v1["paragraphs"] if p["text"] == TWICE)
    at.return_paper(v1, "仍缺少来源。", create_issue=False, excerpts=[
        {"paragraph_index": index, "text": TWICE}, {"paragraph_index": 0, "text": MOVED}])
    pack = Pack(at.package())
    review = pack.item("终评（第 2 次交付）")
    assert review["编号"].startswith("R-") and review["提出者角色"] == "导师" and review["其他摘录"][0]["原文摘录"] == MOVED
    assert "终评" not in pack.item("终评退回修改（第 1 次交付）")
    assert [words for author, _, words, _ in _comments(pack.files["批注版/论文.docx"]) if author.startswith("导师 R-")] == [TWICE]
    # Mentors get the same list.
    assert Pack(at.review_package(v1)).json("意见.json") == pack.json("意见.json")


def test_pdf_package_needs_the_annotated_copy(s4_runtime, tmp_path, monkeypatch):
    client, sessions, _ = s4_runtime
    at = Room(client, sessions)
    drawn = []

    def compile_pdf(source, output, notes, **_):
        drawn.append({note.title.split("·")[1]: note.anchor for note in notes})
        output.write_bytes(b"%PDF-1.4 annotated")

    monkeypatch.setattr(annotated_export, "compile_annotated_pdf", compile_pdf)
    v1 = at.upload("论文.docx", _docx(MOVED, CHANGED))
    data = make_pku_pdf(tmp_path).read_bytes()
    kept = at.raise_opinion(v1, MOVED, "仍在原文")
    at.raise_opinion(v1, CHANGED, "已经删掉")
    v2 = at.upload("论文.pdf", data)
    target = next(p for p in v2["paragraphs"] if p["page_no"] and p["page_no"] > 1 and len(p["text"]) > 20
                  and sum(p["text"] in q["text"] for q in v2["paragraphs"]) == 1)
    at.reanchor(kept, excerpt=target["text"][:120])

    assert "批注版" in _json(at.package(v2), 409)["detail"]
    job = client.post(f"{at.url}/versions/{v2['id']}/annotated-pdf", headers=at.student, json={"page_mode": "full"})
    assert job.status_code == 202
    annotated_export._EXPORT_EXECUTOR.submit(lambda: None).result()  # The export queue has one worker.
    # Opinions about v1 are drawn where their words are now, or nowhere.
    assert (drawn[0]["仍在原文"].paragraph_index, drawn[0]["仍在原文"].page) == (target["index"], target["page_no"])
    assert (drawn[0]["已经删掉"].paragraph_index, drawn[0]["已经删掉"].page) == (None, None)
    pack = Pack(at.package(v2))
    assert pack.files["批注版/论文.pdf"] == b"%PDF-1.4 annotated" and pack.files["原件/论文.pdf"] == data
    assert pack.item("仍在原文")["所下载版本中的段落序号"] == target["index"] + 1

    at.raise_opinion(v2, target["text"], "新意见")
    _json(at.package(v2), 409)  # The copy made before this opinion is out of date.


def test_review_package(s4_runtime):
    client, sessions, _ = s4_runtime
    at = Room(client, sessions)
    first, second = _docx(MOVED, CHANGED), _docx("新增的一段说明文字，放在全文最前面。", MOVED, CHANGED)
    v1 = at.upload("论文.docx", first)
    opinion = at.raise_opinion(v1, CHANGED, "缺少检验")
    v2 = at.upload("论文.docx", second, ai_assisted="true")
    outsider, _ = _make_mentor(sessions, "mentor_other", "无关导师")
    for actor in (at.student, at.sec, at.li, outsider):
        _json(at.review_package(v2, actor), 403)
    _json(client.get(f"{at.url}/review-package", headers=at.mentor), 422)

    before = _rows(sessions)
    pack = Pack(at.review_package(v2))
    assert _rows(sessions) == before
    assert pack.files["待审版本/论文.docx"] == second and pack.files["上一版/论文.docx"] == first
    assert set(pack.files) == {"待审版本/论文.docx", "上一版/论文.docx", "处理说明.md", "意见.md", "意见.json", "约束.md",
                               "评审标准.md", "导入格式.md", "版本.json", "指引.md"}
    answers = pack.text("处理说明.md")
    assert f"M-{opinion['id']}" in answers and "结果：未改" in answers and "AI 辅助：是" in answers
    assert pack.item("缺少检验")["所下载版本中的段落序号"] == 3
    assert "| 研究方法与深度 | 30% |" in pack.text("评审标准.md")
    guide = pack.text("导入格式.md")
    example = json.loads(guide.split("```json\n")[1].split("```")[0])
    assert example["version"] == {"version_no": 2, "sha256": sha256(second).hexdigest()}
    assert pack.text("指引.md").startswith(f"> {NOTICE}")

    older = Pack(at.review_package(v1))
    assert not any(name.startswith("上一版/") or name == "处理说明.md" for name in older.files)
    assert "上一版/：这是第一版" in older.text("指引.md")


def test_blind_review_package(s4_runtime, tmp_path):
    client, sessions, _ = s4_runtime
    at = Room(client, sessions)
    secrets = ["张明", "张三", "机密意见", "机密处理说明", "双盲专家丙", "mentor_blind_c", "20220101"]
    v1 = at.upload("20220101_张明.pdf", make_pku_pdf(tmp_path).read_bytes())
    words = next(p["text"] for p in v1["paragraphs"] if len(p["text"]) > 20)
    opinion = at.raise_opinion(v1, words, "机密意见")
    v2 = at.upload("20220101_张明.pdf", make_pku_pdf(tmp_path).read_bytes(), responses=json.dumps(
        [{"issue_id": f"M-{opinion['id']}", "resolution": "changed", "message": "机密处理说明"}]))
    reviewer, reviewer_id = _make_mentor(sessions, "mentor_blind_c", "双盲专家丙")
    _, chen = login(client, "mentor_chen")
    round_url = f"{API}/tasks/{at.space['task_id']}/review-rounds"
    made = _json(client.post(round_url, headers=at.sec, json={
        "mode": "double_blind", "reviewers_per_paper": 1, "reviewer_pool_ids": [chen["id"], str(reviewer_id)],
        "draw_seed": "package"}), 201)
    confirm(client, at.space, at.student, preview(client, at.space, at.student, v2))
    assigned, = _json(client.post(f"{round_url}/{made['id']}/lock", headers=at.sec))["assignments"]
    url = f"{API}/blind-reviews/{assigned['id']}"
    for actor in (at.mentor, at.student, at.sec):
        _json(client.get(f"{url}/package", headers=actor), 403)
    _json(at.review_package(v2, reviewer), 403)

    before = _rows(sessions)
    response = client.get(f"{url}/package", headers=reviewer)
    assert _rows(sessions) == before
    pack, code = Pack(response), assigned["blind_code"]
    assert set(pack.files) == {f"脱敏原件/{code}.pdf", "评审标准.md", "约束.md", "指引.md"}
    assert pack.files[f"脱敏原件/{code}.pdf"] == client.get(f"{url}/original", headers=reviewer).content
    content = pack.everything() + str(response.headers)
    assert not [secret for secret in secrets if secret in content]
    assert at.space["id"] not in content and pack.text("指引.md").startswith(f"> {NOTICE}")

    # After a double-blind return the student sees the verdict under a code name only.
    _json(client.post(f"{url}/submit", headers=reviewer, json={
        "verdict": "revision_requested", "comment": "论证不足。", "ai_assisted": True,
        "scores": {"topic": 60, "method": 60, "experiment": 60, "writing": 60}}))
    export = client.post(f"{at.url}/versions/{v2['id']}/annotated-pdf", headers=at.student, json={"page_mode": "full"})
    assert export.status_code == 202
    annotated_export._EXPORT_EXECUTOR.submit(lambda: None).result()
    returned = Pack(at.package(v2))
    review = returned.item("终评（第 1 次交付）")
    assert review["提出者角色"] == "匿名评审专家 A" and review["AI 辅助"] is True
    names = "\n".join(returned.text(name) for name in returned.files if not name.endswith(".pdf"))
    assert not [secret for secret in ("双盲专家丙", "mentor_blind_c", str(reviewer_id)) if secret in names]
