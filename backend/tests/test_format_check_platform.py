"""Format checks inside the platform: batches, self-checks, access, annotated PDFs and the package."""
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from io import BytesIO
from itertools import count
import json
import re
import time
from uuid import UUID
from zipfile import ZipFile

import pymupdf
import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError

from app.config import settings
from app.db.base import Base
from app.db.models import (
    FormatCheckBatchItem, FormatCheckResult, Paper, PaperTask, PaperVersion, PaperWorkspace, User,
)
from app.modules.auth.security import hash_password, issue_token
from app.modules.format_check import jobs, pdf as check_pdf, router as check_router, service
from app.parsers.preview_pdf import ensure_docx_preview_pdf
from tests.fixtures_generator import make_pku_pdf
from tests.format_check_samples import CLEAN, changed, make, qn, reopen, save
from tests.test_agent_exchange import _migrate
from tests.test_api import _json
from tests.test_format_check import SAMPLES, _sample, needs_samples
from tests.test_s0_platform_core import (  # noqa: F401
    API, _analysis, _claim, _class, _join, _publish, _task, _upload, login, s0_client, s0_db,
)

GOOD = make()
# One wrong citation and one leftover phrase: C-1 and C-9, 13 of 15 checks without a problem.
BAD = make(changed(("本章给出了结果^[1-4]^。", "本章给出了结果^[1-4]^，另见文献[9]。"), ("问卷内容略。", "问卷内容略（此处待补充）。")))
NO_COPYRIGHT = make([line for line in changed(("第二章 结果\t3", "第二章 结论\t3")) if line[1] not in {"本页为占位文字。", "版权声明"}])


class Room:
    def __init__(self, client, sessions):
        self.c, self.sessions, self._numbers = client, sessions, count(1)
        self.sec, _ = login(client, "sec_lin")
        self.mentor, _ = login(client, "mentor_chen")
        self.group = _class(client, self.mentor, name="测试一班")
        self.task = _publish(client, self.sec, _task(client, self.sec))
        self.url = f"{API}/tasks/{self.task['id']}/format-check-batches"

    def person(self, name, role="student", number=True):
        with self.sessions.begin() as db:
            order = next(self._numbers)
            user = User(username=f"user{order}", display_name=name, role=role, password_hash=hash_password("Demo@2026"),
                        student_no=f"S{order:03}" if role == "student" and number else None)
            db.add(user)
            db.flush()
            return {"Authorization": f"Bearer {issue_token(user.id, user.auth_revision)}"}

    def student(self, name, *files, submit=False, group=None, claim=True, number=True):
        who = self.person(name, number=number)
        _json(_join(self.c, who, group or self.group))
        if not claim:
            return who, None, []
        space = _json(_claim(self.c, who, self.task), 201)
        versions = [self.upload(who, space, data) for data in files]
        if submit:
            self.submit(who, space, versions[-1])
        return who, space, versions

    def upload(self, who, space, data):
        name = "论文.pdf" if data.startswith(b"%PDF") else "论文.docx"
        return _analysis(self.c, who, space, _upload(self.c, who, space, name, data))["id"]

    def preview(self, who, space, version):
        return _json(self.c.get(f"{API}/workspaces/{space['id']}/submissions/preview", headers=who, params={"version_id": version}))

    def submit(self, who, space, version):
        plan = self.preview(who, space, version)
        return _json(self.c.post(f"{API}/workspaces/{space['id']}/submissions", headers=who,
                                 json={"version_id": version, "confirmation": plan["confirmation"]}))

    def latest(self, mentor=None):
        return _json(self.c.get(f"{self.url}/latest", headers=mentor or self.mentor))

    def check_all(self, mentor=None):
        started = self.c.post(self.url, headers=mentor or self.mentor)
        assert started.status_code == 202, started.text
        return wait(lambda: self.latest(mentor), lambda report: not report["running"])

    def result_url(self, space, version):
        return f"{API}/workspaces/{space['id']}/versions/{version}/format-check"

    def self_check(self, who, space, version, **asked):
        url = self.result_url(space, version)
        started = self.c.post(url, headers=who, params=asked)
        assert started.status_code in {200, 202}, started.text
        return wait(lambda: _json(self.c.get(url, headers=who, params=asked)), lambda got: got["status"] != "running")

    def file(self, url, who, body=None):
        """Ask for a file, wait for it and return (job, content)."""
        response = self.c.post(url, headers=who, json=body)
        if response.status_code == 200:
            return None, response.content
        assert response.status_code == 202, response.text
        job = f"{url}/jobs/{response.json()['job_id']}"
        state = wait(lambda: _json(self.c.get(job, headers=who)), lambda got: got["status"] in {"completed", "failed"}, 90)
        got = self.c.get(f"{job}/download", headers=who)
        if state["status"] == "completed":
            assert got.status_code == 200 and got.headers["cache-control"] == "private, no-store"
            return state, got.content
        assert got.status_code == 503
        return state, None

    def package(self, batch):
        state, content = self.file(f"{API}/format-check-batches/{batch['id']}/package", self.mentor)
        if content is None:
            return state, None
        with ZipFile(BytesIO(content)) as archive:
            assert archive.testzip() is None
            return state, {name: archive.read(name) for name in archive.namelist()}


def wait(read, done, seconds=30):
    limit = time.monotonic() + seconds
    while time.monotonic() < limit:
        value = read()
        if done(value):
            return value
        time.sleep(.05)
    pytest.fail("等待检查结果超时")


def words(content):
    with pymupdf.open(stream=content, filetype="pdf") as pdf:
        return [re.sub(r"\s+", "", page.get_text()) for page in pdf]


def by_name(report):
    return {row["student"]["name"]: row for row in report["rows"]}


@pytest.fixture
def room(s0_client, s0_db, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(settings, "revisions_dir", tmp_path / "revisions")
    monkeypatch.setattr(settings, "render_assets_dir", tmp_path / "assets")
    return Room(s0_client, s0_db)


def test_every_student_gets_one_row_with_a_clear_outcome(room, tmp_path):
    room.student("已提交", BAD, submit=True)
    room.student("只有草稿", GOOD, NO_COPYRIGHT)
    room.student("交PDF", make_pku_pdf(tmp_path / "a.pdf").read_bytes(), submit=True)
    room.student("坏文件", b"PK not a word file")
    room.student("没上传")
    room.student("没认领", claim=False)
    other = room.person("别的导师", "mentor")
    room.student("别人的学生", BAD, submit=True, group=_class(room.c, other, name="测试二班"))

    report = room.check_all()
    rows = by_name(report)
    assert len(report["rows"]) == len(rows) == 6 and "别人的学生" not in json.dumps(report, ensure_ascii=False)
    assert report["rows"][0]["student"]["name"] == "已提交"  # Most problems first.
    done = rows["已提交"]
    assert (done["mode"], done["outcome"], done["remaining"], done["passed"], done["checked"], done["percent"]) == (
        "final", "checked", 2, 27, 29, 93)
    draft = rows["只有草稿"]
    assert (draft["mode"], draft["version_no"], draft["outcome"]) == ("draft", 2, "checked")
    assert draft["passed"] is draft["checked"] is draft["percent"] is None  # Accuracy is for what was submitted.
    assert draft["remaining"] == 1  # The missing copyright page is not a problem in a draft.
    assert (rows["交PDF"]["outcome"], rows["交PDF"]["reason"]) == ("uncheckable", service.PDF_ONLY)
    assert rows["坏文件"]["outcome"] == "uncheckable" and "打不开" in rows["坏文件"]["reason"]
    assert (rows["没上传"]["outcome"], rows["没上传"]["reason"]) == ("no_paper", "还没有上传论文")
    assert (rows["没认领"]["outcome"], rows["没认领"]["reason"]) == ("no_paper", "还没有认领任务")
    for name in ("交PDF", "坏文件", "没上传", "没认领"):
        assert rows[name]["percent"] is rows[name]["remaining"] is None
    assert not any(row["stale"] for row in rows.values()) and report["total"] == report["done"] == 4
    assert "文献表、引用标注和脚注的排版" in report["scope"] and "英文封面的排版" in report["scope"]
    assert [row["student"]["name"] for row in room.check_all(other)["rows"]] == ["别人的学生"]


def test_which_version_is_checked_and_when_it_is_out_of_date(room):
    who, space, (first,) = room.student("甲", BAD, submit=True)
    draft, draft_space, _ = room.student("乙", GOOD)
    room.check_all()
    second = room.upload(who, space, GOOD)
    row = by_name(room.latest())["甲"]
    assert (row["version_id"], row["stale"]) == (first, False)  # A newer draft does not replace what was submitted.
    room.upload(draft, draft_space, BAD)
    assert by_name(room.latest())["乙"]["stale"]
    room.submit(who, space, second)
    assert by_name(room.latest())["甲"]["stale"]
    rows = by_name(room.check_all())
    assert (rows["甲"]["version_id"], rows["甲"]["remaining"], rows["乙"]["remaining"]) == (second, 0, 2)
    assert not any(row["stale"] for row in rows.values())
    room.submit(who, space, first)  # An older version may be chosen. Its earlier result is used again.
    with room.sessions() as db:
        before = db.scalar(select(func.count()).select_from(FormatCheckResult))
    again = room.c.post(room.url, headers=room.mentor).json()
    assert not again["running"] and by_name(again)["甲"]["remaining"] == 2
    with room.sessions() as db:
        assert db.scalar(select(func.count()).select_from(FormatCheckResult)) == before == 4


def test_a_new_version_of_the_checks_makes_results_out_of_date(room, monkeypatch):
    room.student("甲", BAD, submit=True)
    batch = room.check_all()
    for module in (service, check_router):
        monkeypatch.setattr(module, "CHECKER_VERSION", "next")
    monkeypatch.setattr(service.find_result, "__defaults__", ("next",))
    assert by_name(room.latest())["甲"]["stale"]
    refused = room.c.post(f"{API}/format-check-batches/{batch['id']}/package", headers=room.mentor)
    assert refused.status_code == 409 and "甲" in refused.json()["detail"]
    assert not by_name(room.check_all())["甲"]["stale"]


def test_a_student_moved_to_another_mentor_disappears(room):
    who, space, (version,) = room.student("甲", BAD, submit=True)
    room.student("乙", GOOD, submit=True)
    room.check_all()
    student_id = by_name(room.latest())["甲"]["student"]["id"]
    _json(room.c.delete(f"{API}/classes/{room.group['id']}/members/{student_id}", headers=room.mentor))
    room.student("丙", GOOD, submit=True)
    report = room.latest()
    assert list(by_name(report)) == ["乙"] and report["added_students"] == ["丙"]
    assert room.c.get(room.result_url(space, version), headers=room.mentor).status_code == 403
    refused = room.c.post(f"{API}/format-check-batches/{report['id']}/package", headers=room.mentor)
    assert refused.status_code == 409 and "丙" in refused.json()["detail"] and "甲" not in refused.json()["detail"]


def test_self_check_and_access(room, tmp_path):
    who, space, (first, picture) = room.student("甲", BAD, make_pku_pdf(tmp_path / "a.pdf").read_bytes())
    stranger, _, _ = room.student("乙", GOOD)
    other = room.person("别的导师", "mentor")
    url = room.result_url(space, first)
    assert room.c.get(url, headers=who).status_code == 404
    assert room.preview(who, space, first)["format_check"] is None
    draft = room.self_check(who, space, first)
    assert (draft["mode"], draft["remaining"]) == ("draft", 2) and "28 项" in draft["scope"]
    assert draft["passed"] is draft["checked"] is draft["percent"] is None
    assert room.self_check(who, space, first, mode="final") == draft  # Asking for the other view changes nothing.
    issue = next(item for item in draft["items"] if item["check"] == "C-1")["issues"][0]
    assert issue["kind"] == "引用的文献序号不存在" and len(issue["spots"]) == 1
    finding = issue["spots"][0]
    assert set(finding) == {"message", "evidence", "section", "paragraph_index", "word_section", "part", "place"} and finding["section"] == "2.2 小结"
    paragraphs = _json(room.c.get(url.removesuffix("/format-check"), headers=who))["paragraphs"]
    assert "[9]" in next(p["text"] for p in paragraphs if p["index"] == finding["paragraph_index"])
    assert room.c.post(room.result_url(space, picture), headers=who).status_code == 409

    # Mentors see nothing until they check, and then the same as the student.
    assert room.c.get(url, headers=room.mentor).status_code == 404
    assert room.c.get(f"{room.url}/latest", headers=room.mentor).status_code == 404
    second = room.upload(who, space, BAD)
    room.check_all()
    assert room.c.get(url, headers=room.mentor).status_code == 404
    seen = room.result_url(space, second)
    assert _json(room.c.get(seen, headers=room.mentor)) == _json(room.c.get(seen, headers=who))

    batch = room.latest()["id"]
    refusals = [("get", seen, None), ("post", seen, None), ("post", f"{seen}/pdf", None),
                ("get", f"{seen}/pdf/jobs/x", None), ("get", f"{seen}/pdf/jobs/x/download", None)]
    batches = [("post", room.url, None), ("get", f"{room.url}/latest", None),
               ("post", f"{API}/format-check-batches/{batch}/package", None),
               ("get", f"{API}/format-check-batches/{batch}/package/jobs/x", None)]
    for person, targets in ((stranger, refusals + batches), (room.sec, refusals + batches), (who, batches),
                            (other, refusals + batches[2:]), (room.mentor, refusals[1:2])):
        for method, target, body in targets:
            got = room.c.request(method, target, headers=person, json=body)
            assert got.status_code == 403, (method, target, got.text)
    for method, target, body in refusals + batches:
        assert room.c.request(method, target, json=body).status_code == 401
    assert room.c.get(f"{seen}/pdf/jobs/x", headers=who).status_code == 404

    # Neither the secretary's board nor the student's start page mentions any of it.
    for person, page in ((room.sec, f"/tasks/{room.task['id']}/dashboard"), (who, "/todos"), (room.sec, "/todos")):
        shown = room.c.get(f"{API}{page}", headers=person)
        assert shown.status_code == 200 and "format_check" not in shown.text and "正确率" not in shown.text


def test_submitting_does_not_depend_on_the_check(room):
    who, space, (bad, good, broken, bare) = room.student("甲", BAD, GOOD, b"PK not a word file", NO_COPYRIGHT)
    room.self_check(who, space, bad)
    shown = room.preview(who, space, bad)
    assert shown["format_check"] == {"status": "completed", "error": None, "remaining": 2, "spots": 2, "problems": [
        {"title": "引用的文献序号", "count": 1}, {"title": "残留文字", "count": 1}]}
    # A missing part counts only in what was submitted, and nobody is told before that.
    before = room.self_check(who, space, bare)
    assert before["remaining"] == room.preview(who, space, bare)["format_check"]["remaining"] == 1
    assert "format_check" not in shown["snapshot"]
    assert room.preview(who, space, good)["format_check"] is None
    failed = room.self_check(who, space, broken)
    assert failed["status"] == "failed" and failed["percent"] is None and failed["items"] == []
    room.submit(who, space, bare)
    after = _json(room.c.get(room.result_url(space, bare), headers=who))
    assert (after["mode"], after["remaining"], after["passed"], after["checked"], after["percent"]) == ("final", 2, 27, 29, 93)
    assert "29 项" in after["scope"]
    assert room.submit(who, space, bad)["version_id"] == bad  # Neither the newest version nor one without problems.
    with room.sessions.begin() as db:
        db.get(PaperTask, UUID(room.task["id"])).submit_deadline = datetime.now(UTC) - timedelta(hours=1)
    assert room.self_check(who, space, good)["remaining"] == 0
    late = room.c.get(f"{API}/workspaces/{space['id']}/submissions/preview", headers=who, params={"version_id": good})
    assert late.status_code == 409


def test_accuracy_counts():
    def item(check, status, issues=0, reason=None):
        return {"check": check, "title": check, "status": status, "reason": reason, "issues": [{"kind": "错", "spots": [{}, {}]}] * issues}
    items = [item("C-1", "passed"), item("C-2", "issues", 3), item("C-3", "unreadable", reason="读不出"),
             item("C-4", "not_applicable", reason="没有"), item("C-5", "issues", 1, "部分读不出"), item("C-13", "issues", 2)]
    final, draft = service.summarize(items, "final"), service.summarize(items, "draft")
    assert (final["remaining"], final["spots"], final["passed"], final["checked"]) == (6, 12, 1, 4)
    assert (draft["remaining"], draft["spots"], draft["passed"], draft["checked"]) == (4, 8, 1, 3)
    # As saved before places were grouped: one problem for each place, still counted that way.
    old = {"message": "引用了 [9]，参考文献里没有这一条", "evidence": ["原文"], "section": "2.2 小结", "paragraph_index": 5}
    earlier = service.summarize([item("C-1", "issues") | {"issues": [old, old]}], "final")
    assert (earlier["remaining"], earlier["spots"]) == (2, 2)
    assert earlier["items"][0]["issues"][0] == {"kind": old["message"], "spots": [old]}
    assert [row["check"] for row in final["not_checked"]] == ["C-3", "C-4", "C-5"]
    assert [service.percent(*pair) for pair in ((11, 13), (26, 29), (1, 8), (0, 0), (13, 13), (0, 5))] == [84, 89, 12, None, 100, 0]


def test_interrupted_checks_continue_on_the_next_click(room, monkeypatch):
    who, space, (version,) = room.student("甲", BAD, submit=True)
    room.student("乙", GOOD, submit=True)
    monkeypatch.setattr(room.c.app.state, "format_check_executor", type("Lost", (), {"submit": lambda *_: None})())
    started = _json(room.c.post(room.url, headers=room.mentor), 202)
    _json(room.c.post(room.result_url(space, version), headers=who), 202)
    again = room.c.post(room.url, headers=room.mentor)
    assert again.status_code == 200 and again.json()["id"] == started["id"]  # Still running, so no second batch.
    waiting = room.c.post(f"{API}/format-check-batches/{started['id']}/package", headers=room.mentor)
    assert waiting.status_code == 409 and "还在检查" in waiting.json()["detail"]

    with service._exclusive(room.sessions, f"batch:{started['id']}"), service._exclusive(room.sessions, f"version:{version}"):
        service.recover(room.sessions)  # Another process still works on both.
    assert room.latest()["running"]
    service.recover(room.sessions)
    rows = by_name(room.latest())
    assert {row["reason"] for row in rows.values()} == {service.INTERRUPTED}
    assert _json(room.c.get(room.result_url(space, version), headers=who))["error"] == service.INTERRUPTED
    refused = room.c.post(f"{API}/format-check-batches/{started['id']}/package", headers=room.mentor)
    assert refused.status_code == 409 and "甲" in refused.json()["detail"]

    # A batch that was only waiting in line still gets done, and a new click works as well.
    service.run_batch(room.sessions, UUID(started["id"]))
    assert {row["outcome"] for row in room.latest()["rows"]} == {"checked"}
    assert not _json(room.c.post(room.url, headers=room.mentor), 202)["running"]


def test_one_bad_paper_does_not_stop_the_others(room, monkeypatch):
    room.student("甲", BAD, submit=True)
    _, _, (lost,) = room.student("乙", GOOD, submit=True)
    room.student("丙", GOOD, NO_COPYRIGHT)
    with room.sessions() as db:
        path = db.scalar(select(Paper.storage_path).join(PaperVersion, PaperVersion.paper_id == Paper.id)
                         .where(PaperVersion.id == UUID(lost)))
    original = open(path, "rb").read()
    open(path, "wb").write(b"changed")
    rows = by_name(room.check_all())
    assert (rows["乙"]["outcome"], rows["乙"]["reason"]) == ("uncheckable", "论文原件校验失败")
    assert rows["甲"]["outcome"] == rows["丙"]["outcome"] == "checked"
    open(path, "wb").write(original)
    assert by_name(room.check_all())["乙"]["remaining"] == 0  # A failure is not a result, so it is tried again.
    monkeypatch.setattr(service, "CHECK_TIMEOUT", .001)
    room.student("丁", NO_COPYRIGHT)
    rows = by_name(room.check_all())
    assert "超时" in rows["丁"]["reason"] and rows["甲"]["outcome"] == "checked"


def _table_rows(sessions):
    with sessions() as db:
        return {table.name: sorted(map(repr, db.execute(select(table)).all())) for table in Base.metadata.sorted_tables
                if not table.name.startswith("format_check")}


def _exports(room):
    """All words in both exports of the secretary's board."""
    csv, xlsx = (room.c.get(f"{API}/tasks/{room.task['id']}/dashboard/export", headers=room.sec, params={"format": kind})
                 for kind in ("csv", "xlsx"))
    assert csv.status_code == xlsx.status_code == 200 and "甲" in csv.text
    with ZipFile(BytesIO(xlsx.content)) as book:
        sheets = "".join(book.read(name).decode() for name in sorted(book.namelist())
                         if name.startswith("xl/worksheets/") or name == "xl/sharedStrings.xml")
    assert not re.search("正确率|剩余问题|没有核对|C-1", csv.text + sheets)
    return csv.text, sheets


def test_files_agree_and_nothing_else_changes(room, tmp_path):
    student, space, (version,) = room.student("甲", BAD, submit=True)
    picture = make_pku_pdf(tmp_path / "a.pdf").read_bytes()
    room.student("乙", picture, submit=True)
    hidden, hidden_space, (hidden_version,) = room.student("丙草稿", BAD)
    room.student("同名", GOOD, submit=True, number=False)
    before, board = _table_rows(room.sessions), _exports(room)
    batch = room.check_all()
    state, files = room.package(batch)
    assert (state["done"], state["total"]) == (3, 3) and state["export_name"].endswith(".zip")
    assert set(files) == {"整批报告.pdf", "论文原稿/S001_甲.docx", "批注版/S001_甲_批注版.pdf", "论文原稿/S002_乙.pdf",
                          "论文原稿/同名_1.docx", "批注版/同名_1_批注版.pdf"}
    assert files["论文原稿/S001_甲.docx"] == BAD and files["论文原稿/S002_乙.pdf"] == picture

    report = "".join(words(files["整批报告.pdf"]))
    assert "剩余问题2条" in report and "27/29，93%" in report and "29/29，100%" in report
    assert "引用了[9]" in report and "只能检查Word稿" in report and "不判定论文是否合格" in report and "英文封面的排版" in report
    row = report[report.index("丙草稿"):]
    assert row.startswith("丙草稿测试一班未正式提交") and "v1" not in row[:20]

    pages = words(files["批注版/S001_甲_批注版.pdf"])
    assert "剩余问题2条" in pages[0] and "27/29，93%" in pages[0] and "不能当作最终论文上传" in pages[0]
    assert pages[0].count("（本文件第") == 2 and "没有核对" in pages[0]
    shown = [int(number) for number in re.findall(r"本文件第(\d+)页", pages[0])]
    assert "另见文献[9]" in pages[shown[0] - 1] and "引用的文献序号" in pages[shown[0] - 1]
    assert "（此处待补充）" in pages[shown[1] - 1] and "残留文字" in pages[shown[1] - 1]

    url = room.result_url(space, version) + "/pdf"
    job, content = room.file(url, student)
    assert job is None and content == files["批注版/S001_甲_批注版.pdf"]  # Already made for the package.
    job, content = room.file(room.result_url(hidden_space, hidden_version) + "/pdf", room.mentor)
    assert job["status"] == "completed" and "剩余问题2条" in words(content)[0] and "按草稿检查" in words(content)[0]
    assert "正确率" not in "".join(words(content))
    other_job = f"{url}/jobs/{job['job_id']}"
    assert room.c.get(other_job, headers=student).status_code == 404
    assert _exports(room) == board  # The secretary's exports know nothing about the checks.
    assert _table_rows(room.sessions) == before


def test_a_package_is_refused_once_a_student_in_it_has_moved(room):
    who, space, _ = room.student("甲", GOOD, submit=True)
    room.student("乙", BAD, submit=True)
    batch = room.check_all()
    package = f"{API}/format-check-batches/{batch['id']}/package"
    state, _ = room.file(package, room.mentor)
    old = f"{package}/jobs/{state['job_id']}/download"
    assert room.c.get(old, headers=room.mentor).status_code == 200

    student_id = by_name(batch)["甲"]["student"]["id"]
    _json(room.c.delete(f"{API}/classes/{room.group['id']}/members/{student_id}", headers=room.mentor))
    assert room.c.get(f"{API}/workspaces/{space['id']}", headers=room.mentor).status_code == 403
    refused = room.c.get(old, headers=room.mentor)
    assert refused.status_code == 403 and "重新打包" in refused.json()["detail"]

    # The other students are not held up: the same batch makes a new package, without the one who left.
    state, files = room.package(batch)
    assert state["total"] == 1 and set(files) == {"整批报告.pdf", "论文原稿/S002_乙.docx", "批注版/S002_乙_批注版.pdf"}
    assert "甲" not in "".join(words(files["整批报告.pdf"]))

    other = room.person("另一位导师", role="mentor")
    _json(_join(room.c, who, _class(room.c, other, name="测试二班")))
    assert room.c.get(f"{API}/workspaces/{space['id']}", headers=other).status_code == 200
    assert [room.c.get(old, headers=mentor).status_code for mentor in (room.mentor, other)] == [403, 403]


def test_a_package_that_does_not_say_whose_papers_it_holds_is_refused(room):
    room.student("甲", GOOD, submit=True)
    batch = room.check_all()
    package = f"{API}/format-check-batches/{batch['id']}/package"
    state, _ = room.file(package, room.mentor)
    path = jobs._folder() / f"{state['job_id']}.json"
    saved = json.loads(path.read_text(encoding="utf-8"))
    del saved["workspace_ids"]  # As written before packages kept this record.
    path.write_text(json.dumps(saved), encoding="utf-8")
    assert room.c.get(f"{package}/jobs/{state['job_id']}/download", headers=room.mentor).status_code == 403


def test_no_package_without_submissions_or_when_a_file_cannot_be_made(room, monkeypatch):
    who, space, (version,) = room.student("甲", GOOD)
    batch = room.check_all()
    url = f"{API}/format-check-batches/{batch['id']}/package"
    assert "还没有学生正式提交" in room.c.post(url, headers=room.mentor).json()["detail"]
    room.submit(who, space, version)
    refused = room.c.post(url, headers=room.mentor)
    assert refused.status_code == 409 and "甲" in refused.json()["detail"]
    batch = room.check_all()

    def fail(*_, **__):
        raise check_pdf_error("XeLaTeX 未成功生成 PDF。")
    from app.parsers.latex_annotator import ExportError as check_pdf_error
    monkeypatch.setattr(check_router, "build_annotated_pdf", fail)
    state, files = room.package(batch)
    assert files is None and "甲的批注版" in state["error"]
    (settings.storage_dir / "formal-submissions" / sha256(GOOD).hexdigest()).unlink()
    state, files = room.package(batch)
    assert files is None and "甲的论文原稿读不到" in state["error"]
    assert not list(jobs._folder().glob("*.out")) and not list(jobs._folder().glob("*.partial"))
    assert room.c.post(f"{API}/format-check-batches/{room.task['id']}/package", headers=room.mentor).status_code == 404


def test_a_job_left_by_a_stopped_server_is_reported_as_failed(room):
    folder = jobs._folder()
    folder.mkdir(parents=True)
    state = {"job_id": "abc", "owner": "pdf:x", "export_name": "a.pdf", "media_type": "application/pdf",
             "status": "running", "error": None, "done": 0, "total": 1}
    jobs._write(state)
    (folder / "abc.lock").touch()
    assert jobs.find("pdf:x", "abc")["status"] == "failed" and jobs.running("pdf:x") is None
    assert jobs.find("pdf:y", "abc") is None and jobs.find("pdf:x", "../abc") is None


def test_places_on_one_page_share_a_card_and_each_has_a_frame():
    place = {"message": "残留占位符", "evidence": ["原文"], "section": "", "paragraph_index": 1}
    findings = [{"check": "C-9", "title": "残留文字", "kind": "残留占位符", "spots": [place] * 4},
                {"check": "C-1", "title": "引用的文献序号", "kind": "引用的文献序号不存在", "spots": [place]}]
    first, second, third, other = [1, 1, 2, 2], [3, 3, 4, 4], [5, 5, 6, 6], [7, 7, 8, 8]
    notes, cards = check_pdf._notes(findings, [(2, first), (5, second), None, (2, third), (2, other)])
    assert cards == [0, 1, None, 0, 2]
    assert [(note.anchor.page, note.boxes) for note in notes] == [(2, [first, third]), (5, [second]), (2, [other])]
    assert [note.text for note in notes] == ["本页 2 处。原文", "本页 1 处。原文", "原文"]
    look = {"check": "F-1", "title": "正文排版", "kind": "正文行距不对", "spots": [
        {"message": f"行距是 {number} 倍，应为固定值 20 磅", "evidence": ["原文"]} for number in ("1.5", "1.5", "2")]}
    notes, _ = check_pdf._notes([look], [(2, first), (2, second), (2, third)])
    assert [note.text for note in notes] == ["本页 3 处。行距是 1.5 倍，应为固定值 20 磅；行距是 2 倍，应为固定值 20 磅"]


def test_names_of_checks_do_not_say_how_it_should_be():
    """"引用的文献序号存在 1 条" would read as the opposite of what was found. Saved results get the names of today too."""
    assert not [name for name in service.TITLES.values() if re.search("存在|没有|不|都|一致|只用|正确", name)]
    old = {"check": "C-1", "title": "引用的文献序号存在", "status": "issues", "reason": "部分读不出", "issues": [{"kind": "错", "spots": [{}]}]}
    shown = service.summarize([old], "final")
    assert shown["items"][0]["title"] == shown["not_checked"][0]["title"] == "引用的文献序号"


def test_the_report_has_the_students_in_the_order_of_the_page(room):
    room.student("没有问题", GOOD, submit=True)
    room.student("两条两处", BAD, submit=True)
    room.student("一条三处", make(changed(("问卷内容略。", "甲（待补充）。", "乙（待补充）。", "丙（待补充）。"))), submit=True)
    batch = room.check_all()
    assert [(row["student"]["name"], row["remaining"], row["spots"]) for row in batch["rows"]] == [("一条三处", 1, 3), ("两条两处", 2, 2), ("没有问题", 0, 0)]
    report = "".join(words(room.package(batch)[1]["整批报告.pdf"]))
    table = report[:report.index("问题明细")]
    assert table.index("一条三处") < table.index("两条两处") < table.index("没有问题")


def test_quotes_are_joined_by_one_mark():
    assert check_pdf._quotes({"evidence": ["已有讨论[34]。", "参考文献共 12 条"]}) == "已有讨论[34]；参考文献共 12 条"
    assert check_pdf._quotes({"evidence": ["第一行；", "这里很长…", "最后一句。"]}) == "第一行；这里很长…；最后一句。"
    assert check_pdf._quotes({"evidence": []}) == ""


def test_no_heading_is_left_alone_at_the_foot_of_a_page(tmp_path):
    """The cover with 30 to 79 places, so that every heading comes to the foot of a page at some length."""
    paper = check_pdf.CheckedPaper("测试", None, 1, "论文.docx", "0", tmp_path, "final", UUID(int=1), "1", datetime.now(UTC), [])
    spot = {"message": "行距是 1.5 倍", "evidence": [], "section": "", "paragraph_index": 1}
    out = check_pdf.preamble("a4paper,margin=16mm", "xcolor")
    for count_ in range(30, 80):
        items = [{"check": "F-1", "title": "正文排版", "status": "issues", "reason": None, "issues": [{"kind": "正文行距不对", "spots": [spot] * count_}]},
                 {"check": "F-2", "title": "标题排版", "status": "issues", "reason": "读不出", "issues": [{"kind": "标题字体不对", "spots": [spot]}]},
                 {"check": "F-3", "title": "题注和表内文字", "status": "passed", "reason": None, "issues": []}]
        summary = service.summarize(items, "final")
        out += [r"\clearpage", *check_pdf._cover(paper, summary, check_pdf._findings(summary["items"]), [None] * (count_ + 1))([], [])]
    pages = [re.sub(r"\d+$", "", page) for page in words(check_pdf.run_xelatex("\n".join([*out, r"\end{document}"]), tmp_path, 1).read_bytes())]
    assert len(pages) > 70
    assert not [page[-20:] for page in pages if re.search(r"(?:全部问题|已核对，没有问题|没有核对|标题字体不对，共1?处?)$", page)]


def test_problems_that_do_not_fit_are_still_on_the_cover(room):
    """Nine kinds of errors on one page, one of them in many places."""
    texts = [f"第{number}处内容（待补充）。" for number in range(101, 121)]
    others = ["参见图9.9。", "如所示。", "见错误！未找到引用源。", "共 XXX 个。", "单击此处输入文字。", "另见^[77]^。", "也有不同看法（测试甲，2020）。",
              ("h3", "（一）来源"), ("h3", "（三）去向")]
    first = "已有研究整理过这类数据^[1]^，后来又有补充^[2,3]^。"
    who, space, (version,) = room.student("甲", make(changed((first, first, *others, *texts))))
    result = room.self_check(who, space, version)
    assert (result["remaining"], result["spots"]) == (9, 28)
    _, content = room.file(room.result_url(space, version) + "/pdf", who)
    pages = words(content)
    cover = "".join(pages[:next(number for number, page in enumerate(pages) if "示例课题的整理方法" in page)])
    marked = re.findall(r"本文件第(\d+)页", cover)
    assert "剩余问题9条，共28处" in cover and "共20处" in cover
    assert cover.count("（未标在页边）") == 28 - len(marked) > 0  # Nine cards, and eight fit beside one page.
    assert all(text in cover for text in texts)


def _marked_text(digest, place):
    """The words of the preview page inside the box that the page draws."""
    with pymupdf.open(check_pdf.preview_pdf_path(digest)) as pdf:
        page, box = pdf[place["page_no"] - 1], place["bbox"]
        assert 0 <= box["x0"] < box["x1"] <= 1 and 0 <= box["y0"] < box["y1"] <= 1
        size = page.rect
        return check_pdf._normalized(page.get_text(clip=pymupdf.Rect(
            box["x0"] * size.width - 1, box["y0"] * size.height - 1, box["x1"] * size.width + 1, box["y1"] * size.height + 1)))


def test_the_page_marks_the_words_that_are_wrong(room, tmp_path):
    path = tmp_path / "paper.docx"
    path.write_bytes(BAD)
    assert ensure_docx_preview_pdf(path, sha256(BAD).hexdigest())[0]  # Uploads make it only with MongoDB on.
    who, space, (version,) = room.student("甲", BAD)
    room.self_check(who, space, version)
    items = _json(room.c.get(room.result_url(space, version), headers=who))["items"]
    issues = {item["check"]: item["issues"][0]["spots"][0] for item in items if item["issues"]}
    assert issues and all(issue["place"] for issue in issues.values())
    assert "[9]" in _marked_text(sha256(BAD).hexdigest(), issues["C-1"]["place"])


def test_a_result_without_a_preview_has_no_places(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "render_assets_dir", tmp_path)
    issue = {"message": "错", "evidence": ["原文"], "section": None, "paragraph_index": 1}
    items = [{"check": "C-1", "issues": [{"kind": "错", "spots": [issue]}]}, {"check": "C-2", "issues": []}]
    assert check_pdf.with_places(items, tmp_path / "missing.docx", "0" * 64) == [
        {"check": "C-1", "issues": [{"kind": "错", "spots": [issue | {"place": None}]}]}, {"check": "C-2", "issues": []}]
    assert "place" not in issue


def test_a_place_that_is_not_certain_is_not_guessed():
    with pymupdf.open() as pdf:
        for lines in (["Contents", "Chapter one of this thesis", "Results"], ["Chapter one of this thesis", "same words", "A long unique paragraph of text"],
                      ["Results", "same words", "same words", "Another long unique paragraph"]):
            page = pdf.new_page()
            for number, line in enumerate(lines):
                page.insert_text((72, 100 + 40 * number), line)
        paragraphs = {0: "Contents", 1: "Chapter one of this thesis", 2: "Results", 3: "Chapter one of this thesis", 4: "same words",
                      5: "A long unique paragraph of text", 6: "Results", 7: "same words", 8: "same words",
                      9: "Another long unique paragraph", 10: "Not on any page at all"}
        places = check_pdf.locate(pdf, paragraphs, [{"paragraph_index": index, "evidence": []} for index in (5, 6, 7, 9, 10, None)])
    assert [place and place[0] for place in places] == [2, 3, 3, 3, None, None]


def test_words_that_occur_several_times_are_told_apart_only_by_a_matching_order():
    """The contents, the page header and the heading all show the same title."""
    spots = [{"paragraph_index": index, "evidence": []} for index in (0, 1, 2)]
    paragraphs = {0: "Results 7", 1: "Results", 2: "Odd words"}
    with pymupdf.open() as pdf:
        for lines in ([(200, "Results"), (260, "7")], [(60, "Results"), (200, "Results"), (240, "Odd words"), (280, "Odd words")]):
            page = pdf.new_page()
            for height, line in lines:
                page.insert_text((72, height), line)
        contents, heading, odd = check_pdf.locate(pdf, paragraphs, spots)
        assert contents[0] == 1 and heading[0] == 2 and heading[1][1] > 180  # Not the header.
        assert odd is None  # Shown twice for one paragraph: nobody can tell which.


def test_a_whole_section_is_marked_on_the_page_where_it_begins():
    """At its header, at its page number, or in the corner. Never around the text."""
    with pymupdf.open() as pdf:
        for lines in ([(200, "The first words of the first section")], [(60, "Head"), (200, "The first words of the other section"), (800, "- 3 -")]):
            page = pdf.new_page()
            for height, line in lines:
                page.insert_text((280, height), line)
        paragraphs = {0: "The first words of the first section", 1: "The first words of the other section"}
        spots = [{"paragraph_index": None, "evidence": list(evidence), "word_section": section, "part": part} for section, part, *evidence in (
            (0, "header"), (1, "footer", "页脚：1"), (1, "page"), (1, "header", "页眉：Not shown", "页眉：Head"), (1, "header", "页眉：Not shown"), (5, "page"))]
        empty, number, corner, head, *none = check_pdf.locate(pdf, paragraphs, spots, [(1, "Not shown", {1}), (1, "Head", {1})], {0: 0, 1: 1})
        words = [pdf[place[0] - 1].get_text(clip=pymupdf.Rect(place[1])).strip() for place in (empty, number, corner, head)]
    assert [place[0] for place in (empty, number, corner, head)] == [1, 2, 2, 2]
    assert words == ["", "- 3 -", "", "Head"] and none == [None, None]


def test_circled_numbers_are_printed(tmp_path, monkeypatch):
    """The rules for footnotes speak of ①②③, which the Latin font of the annotated PDF does not have."""
    monkeypatch.setattr(settings, "revisions_dir", tmp_path)
    monkeypatch.setattr(settings, "render_assets_dir", tmp_path)
    document = reopen(make())
    document.settings.element.find(f"{qn('w:footnotePr')}/{qn('w:numFmt')}").set(qn("w:val"), "decimal")
    path, data = tmp_path / "paper.docx", save(document)
    path.write_bytes(data)
    items = service._examine(path, sha256(data).hexdigest())["items"]
    assert [item["check"] for item in items if item["issues"]] == ["F-11"]
    pages = words(check_pdf.build_annotated_pdf(check_pdf.CheckedPaper(
        "测试", None, 1, "论文.docx", sha256(data).hexdigest(), path, "final", UUID(int=1), "1", datetime.now(UTC), items)))
    assert any("应该用①②③" in page for page in pages[1:])


def test_a_footnote_is_marked_at_the_foot_of_the_page():
    """Or at the paragraph that has its mark, when its words are not found there or stand in several places."""
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        for height, line in ((200, "The paragraph that has the mark"), (300, "Same words"), (760, "1 The words of the note"), (780, "2 Same words")):
            page.insert_text((72, height), line)
        spots = [{"paragraph_index": 0, "evidence": [words], "part": "footnote"} for words in ("The words of the note", "Same words", "Not shown")]
        note, *hosts = check_pdf.locate(pdf, {0: "The paragraph that has the mark"}, spots)
    assert note[1][1] > 700 and [place[1][1] < 210 for place in hosts] == [True, True]


def test_a_formula_is_found_by_its_number_or_by_what_stands_around_it():
    """The formula itself is not in the text of the paragraph. A line of a derivation cannot be told from the next."""
    paragraphs = {0: "The words before the formula", 1: "\ufffc\t(2.1)", 2: "Formula (2.1) has a number.", 3: "\ufffc", 4: "",
                  5: "These words come after it.", 6: "\ufffc", 7: "\ufffc", 8: "The last words of the page"}
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        for height, *line in ((100, (72, "The words before the formula")), (140, (72, "d = x - s"), (480, "(2.1)")), (180, (72, "Formula (2.1) has a number.")),
                              (220, (90, "S = w + r")), (260, (72, "These words come after it.")), (300, (72, "a = b")), (340, (72, "= c")),
                              (380, (72, "The last words of the page"))):
            for left, text in line:
                page.insert_text((left, height), text)
        numbered, plain, *derivation = check_pdf.locate(pdf, paragraphs, [{"paragraph_index": index, "evidence": []} for index in (1, 3, 6, 7)])
        shown = [check_pdf._normalized(page.get_text(clip=pymupdf.Rect(place[1]))) for place in (numbered, plain)]
    assert shown == ["d=x-s(2.1)", "s=w+r"] and derivation == [None, None]


def test_a_picture_is_found_between_the_lines_around_it():
    """Also at the top of the next page. Two pictures cannot be told apart, and a mark in the page header is not one."""
    paragraphs = {0: "The words before the picture", 1: "\ufffc", 2: "The words after the picture", 3: "\ufffc", 4: "The first line of page two",
                  5: "\ufffc", 6: "The last line of page two"}
    with pymupdf.open() as pdf:
        dot = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 4, 4), False)
        dot.clear_with(120)
        pdf.new_page(), pdf.new_page()
        first, second = pdf[0], pdf[1]  # A page made before another one is no longer valid.
        for page, height, line in ((first, 100, paragraphs[0]), (first, 300, paragraphs[2]), (second, 300, paragraphs[4]), (second, 500, paragraphs[6])):
            page.insert_text((72, height), line)
        for page, *box in ((first, 72, 150, 172, 250), (second, 72, 20, 92, 40), (second, 72, 150, 172, 250), (second, 72, 320, 172, 380), (second, 72, 400, 172, 460)):
            page.insert_image(pymupdf.Rect(box), pixmap=dot)
        between, next_page, two = check_pdf.locate(pdf, paragraphs, [{"paragraph_index": index, "evidence": []} for index in (1, 3, 5)])
    assert (between[0], round(between[1][1]), next_page[0], round(next_page[1][1]), two) == (1, 150, 2, 150, None)


def test_a_paragraph_broken_by_a_note_mark_is_still_found():
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((72, 200), "The first words of it1 and what comes after")
        place, = check_pdf.locate(pdf, {4: "The first words of it and what comes after"}, [{"paragraph_index": 4, "evidence": []}])
    assert place[0] == 1


@pytest.mark.parametrize("headers,marked", [
    ({"*": "第一章 绪论", "第二章": "第一章 绪论"}, "结果第"),  # The same header is right in chapter 1.
    ({"致谢": "北京大学博士学位论文"}, "感谢第"),
])
def test_a_wrong_header_is_marked_in_its_own_part(headers, marked, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "revisions_dir", tmp_path)
    monkeypatch.setattr(settings, "render_assets_dir", tmp_path)
    data = make(changed(("第二章 结果", ("section", "第二章"), "第二章 结果"),
                        ("本章给出了结果^[1-4]^。", "本章给出了结果^[1-4]^。", *[f"结果第{number}条，这一行要写得长一些。" for number in range(60)]),  # Two pages, so one is odd.
                        ("感谢各位。", *[f"感谢第{number}位。" for number in range(60)])),
                headers={"*": "第一章 绪论", "第二章": "第二章 结果"} | headers)
    path = tmp_path / "paper.docx"
    path.write_bytes(data)
    items = service._examine(path, sha256(data).hexdigest())["items"]
    assert [item["check"] for item in items if item["issues"]] == ["C-12"]
    pages = words(check_pdf.build_annotated_pdf(check_pdf.CheckedPaper(
        "测试", None, 1, "论文.docx", sha256(data).hexdigest(), path, "final", UUID(int=1), "1", datetime.now(UTC), items)))
    page = pages[int(re.search(r"本文件第(\d+)页", pages[0])[1]) - 1]
    assert marked in page and "页眉内容" in page


@needs_samples
@pytest.mark.parametrize("name,unmarked", [("S02", set()), ("S05", set())])
def test_sample_problems_are_marked_where_they_are(name, unmarked, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "revisions_dir", tmp_path)
    monkeypatch.setattr(settings, "render_assets_dir", tmp_path)
    data = _sample(name, "带错")[0]
    path = tmp_path / "paper.docx"
    path.write_bytes(data)
    items = service._examine(path, sha256(data).hexdigest())["items"]
    paper = check_pdf.CheckedPaper("测试", None, 1, "论文.docx", sha256(data).hexdigest(), path, "final", UUID(int=1), "1",
                                   datetime.now(UTC), items)
    pages = words(check_pdf.build_annotated_pdf(paper))
    marks = [(part[0], page) for part in re.findall(r"\d+\.([CF]-\d+)(.*?)(?=\d+\.[CF]-\d+|已核对，没有问题)", pages[0])
             for page in re.findall(r"（(?:本文件第(\d+)页|未标在页边)）", part[1])]
    findings = {item["check"] for item in items if item["issues"]}
    assert len(marks) == service.summarize(items, "final")["spots"] and {check for check, page in marks if not page} == unmarked
    where = {check: int(page) for check, page in marks if page}
    assert set(where) == findings - unmarked
    for item in items:
        if item["check"] in where:
            for finding in [spot for issue in item["issues"] for spot in issue["spots"]]:
                # The paragraph itself stands on one of the marked pages. Titles in the contents are set apart from their numbers.
                if finding["paragraph_index"] is None:
                    shown = check_pdf._normalized(finding["evidence"][0].removeprefix("页眉："))
                    page = next(int(page) for check, page in marks if check == item["check"])
                    top = re.sub(r'styleref"[^"]*"', "", check_pdf._normalized(pages[page - 1][:80]))
                    assert top.startswith(shown)
                    continue
                body = re.sub(r"^[\d.\s]+", "", _text(data, finding["paragraph_index"]).split("\t")[0])
                body = check_pdf._normalized(re.sub(r"[\d.\s]+$", "", body))[:12]
                # A long paragraph may begin on the page before the words in question.
                assert any(body in check_pdf._normalized(pages[int(page) - 1]) or body in check_pdf._normalized(pages[int(page) - 2])
                           for check, page in marks if check == item["check"])


def _text(data, index):
    from app.format_check.word import read_word
    return next(para.text for para in read_word(data).paras if para.index == index)


def test_migration_and_finished_results_are_protected(room):
    if room.sessions.kw["bind"].dialect.name != "postgresql":
        pytest.skip("需要 PostgreSQL")
    room.student("甲", BAD, submit=True)
    room.check_all()
    for statement in ("UPDATE format_check_results SET error='x'", "DELETE FROM format_check_results",
                      "UPDATE format_check_batches SET checker_version='x'", "DELETE FROM format_check_batches"):
        with pytest.raises(DBAPIError, match="cannot be changed"), room.sessions.begin() as db:
            db.execute(text(statement))
    before = _table_rows(room.sessions)
    _migrate(room.sessions, "downgrade", "0017_agent_exchange")
    with room.sessions() as db:
        assert db.scalars(text("SELECT tablename FROM pg_tables WHERE schemaname=current_schema() AND tablename LIKE 'format_check%'")).all() == []
    assert _table_rows(room.sessions) == before
    _migrate(room.sessions, "upgrade", "head")
    assert _table_rows(room.sessions) == before and by_name(room.check_all())["甲"]["remaining"] == 2
