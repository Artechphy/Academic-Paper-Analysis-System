"""Three-role collaboration using application endpoints and isolated persistence."""
from datetime import UTC, datetime, timedelta
from uuid import UUID

from docx import Document
from sqlalchemy import text
from tests.fixtures_generator import make_fjnu_docx
from tests.test_s0_platform_core import _actors_and_tasks, _analysis
from tests.test_s4_polyglot_mongo_render import real_mongo, s4_pg, s4_runtime
from tests.test_guidance import second_mentor
from tests.test_s0_platform_core import (
    API, _claim, _class, _join, _json, _publish, _task, _upload, login, s0_client, s0_db,
)
from tests.test_s4_polyglot_mongo_render import _rich_docx


def test_unified_materials(s0_client, s0_db):
    c = s0_client
    sec, _ = login(c, "sec_lin")
    mentor, _ = login(c, "mentor_chen")
    student, _ = login(c, "stu_zhang")
    li, _ = login(c, "stu_li")
    other = second_mentor(s0_db)
    group = _class(c, mentor)
    _json(_join(c, student, group))
    task = _task(c, sec, targets=[group["id"]])
    url = f"{API}/tasks/{task['id']}/materials"
    data, png = _rich_docx()

    def attach(actor, content, name="模板.docx"):
        return c.post(url + "/templates", headers=actor, files={"file": (name, content)})

    def advise(actor, text, target=group):
        return c.post(url + "/advice", headers=actor, data={"body": text, "class_id": target["id"]},
                      files={"image": ("example.png", png)})

    _json(attach(mentor, data), 403)
    _json(attach(sec, b"broken"), 422)
    _json(attach(sec, data, "bad.exe"), 422)
    template = _json(attach(sec, data), 201)
    _json(c.get(url, headers=student), 403)
    _json(c.get(url + "/" + template["id"] + "/file", headers=student), 403)
    published = _publish(c, sec, task)
    _json(_claim(c, student, task), 201)
    _json(advise(other, "不适用"), 403)
    _json(advise(student, "学生越权"), 403)
    _json(advise(mentor, "   "), 422)
    first = _json(advise(mentor, "从数据来源开始"), 201)
    second = _json(advise(mentor, "补充采样方案"), 201)
    current = _json(c.get(url, headers=student))
    assert current["snapshot"]["id"] == published["active_spec_snapshot_id"]
    assert current["snapshot"]["rules_payload"]
    assert [m["id"] for m in current["advice"]] == [second["id"], first["id"]]
    assert current["advice"][1]["body"] == "从数据来源开始"
    assert current["templates"][0]["id"] == template["id"]
    assert current["task"]["review_deadline"] and current["task"]["submit_deadline"]
    assert sum(d["weight"] for d in current["task"]["rubric_config"]) == 100
    assert current["task"]["submission_policy"]["mode"] == "soft"
    for item, expected in ((template, data), (first, png)):
        file_url = url + "/" + item["id"] + "/file"
        response = c.get(file_url, headers=student)
        assert response.status_code == 200 and response.content == expected
        assert "no-store" in response.headers["cache-control"]
        for outsider in (other, li):
            _json(c.get(file_url, headers=outsider), 403)
    _json(c.get(url, headers=li), 403)
    public = _publish(c, sec, _task(c, sec))
    public_url = f"{API}/tasks/{public['id']}/materials"
    _json(c.get(public_url + "/" + first["id"] + "/file", headers=student), 404)
    image = _json(c.post(public_url + "/advice", headers=mentor,
                         data={"body": "本班建议", "class_id": group["id"]},
                         files={"image": ("example.png", png)}), 201)
    assert not _json(c.get(public_url, headers=li))["advice"]
    _json(c.get(public_url + "/" + image["id"] + "/file", headers=li), 403)


def test_task_settings(s0_client):
    c = s0_client
    sec, _ = login(c, "sec_lin")
    student, _ = login(c, "stu_zhang")
    templates = _json(c.get(f"{API}/spec-templates", headers=sec))
    deadline = datetime.now(UTC) + timedelta(days=10)
    base = dict(title="专题作业", source_rule_set_id=templates[0]["id"], degree_level="course",
                description="引用须标注页码", submit_deadline=deadline.isoformat(),
                review_deadline=(deadline + timedelta(days=4)).isoformat(),
                submission_policy={"mode":"soft", "formats":["pdf"], "allow_resubmit":False})
    for patch in ({"review_deadline": base["submit_deadline"]}, {"submission_policy":{"formats":[]}},
                  {"submission_policy":{"mode":"fake"}}, {"template_files":[{"path":"invalid"}]},
                  {"rubric_config":[{"weight":200}]}):
        _json(c.post(f"{API}/tasks", headers=sec, json=base | patch), 422)
    task = _json(c.post(f"{API}/tasks", headers=sec, json=base), 201)
    _publish(c, sec, task)
    workspace = _json(_claim(c, student, task), 201)
    current = _json(c.get(f"{API}/tasks/{task['id']}/materials", headers=student))
    assert current["task"]["description"] == base["description"]
    assert current["task"]["submission_policy"] == base["submission_policy"]
    _upload(c, student, workspace, "wrong.docx", _rich_docx()[0], 422)


def _discussion(c):
    sec, mentor, _, student, _, li, group, task, _ = _actors_and_tasks(c)
    _json(_join(c, li, group))
    space = _json(_claim(c, student, task), 201)
    return f"{API}/workspaces/{space['id']}/issues", space, mentor, student, li, sec


def test_auto_issue_dedup_and_reopen(s4_runtime, tmp_path):
    c, sessions, _ = s4_runtime
    url, workspace, mentor, student, *_ = _discussion(c)
    good = make_fjnu_docx(tmp_path)

    def check(name, content):
        return _analysis(c, student, workspace, _upload(c, student, workspace, name, content))

    def issues(code):
        return [i for i in _json(c.get(url, headers=mentor)) if i["rule_code"] == code]

    data = good.read_bytes()
    for n, name in enumerate(["bad.docx", "bad.docx", good.name, "bad.docx"], 1):
        version = check(name, data)
        assert version["analysis_status"] == "completed"
        issue, = issues("FILE_NAME_PATTERN")
        if n == 1:
            original = issue["id"]
        assert issue["id"] == original
        assert issue["status"] == ("closed" if n == 3 else "open")
        assert issue["remaining"] == (0 if n == 3 else 1)
        assert issue["events"][-1]["version_no"] == n
        assert issue["events"][-1]["run_id"] == version["current_run_id"]
    assert [e["action"] for e in issue["events"]] == ["create", "update", "close", "reopen"]
    assert check("broken.docx", b"broken")["analysis_status"] == "failed"
    assert issues("FILE_NAME_PATTERN") == [issue]
    path = make_fjnu_docx(tmp_path, violation="FIGURE_TABLE_CAPTION")
    check(path.name, path.read_bytes())
    point, = issues("FIGURE_TABLE_CAPTION")
    document = Document(path)
    caption_p = next(p for p in document.paragraphs if "图3 文档结构" in p.text)
    caption_p.insert_paragraph_before("说明")
    document.save(path)
    check(path.name, path.read_bytes())
    # Phase 3 L1 fingerprint tracks the shifted paragraph in-place as open
    shifted = issues("FIGURE_TABLE_CAPTION")
    assert next(i for i in shifted if i["id"] == point["id"])["status"] == "open"
    # Completely rewriting the caption to an unrelated compliant sentence honestly marks pending_confirmation
    document2 = Document(path)
    next(p for p in document2.paragraphs if "图3 文档结构" in p.text).text = "本段已整体重写为普通说明文字不再作为题注。"
    document2.save(path)
    check(path.name, path.read_bytes())
    assert next(i for i in issues("FIGURE_TABLE_CAPTION") if i["id"] == point["id"])["status"] == "pending_confirmation"
    with sessions() as db:
        assert db.scalar(text("SELECT count(*) FROM issues WHERE rule_code='FILE_NAME_PATTERN'")) == 1
        assert db.scalar(text("SELECT count(*) FROM issue_events WHERE issue_id=:id"), {"id": original}) == 5


def test_manual_issue_parallel(s4_runtime, tmp_path):
    c, sessions, _ = s4_runtime
    url, workspace, mentor, student, li, sec = _discussion(c)
    data = make_fjnu_docx(tmp_path).read_bytes()

    def upload():
        return _analysis(c, student, workspace, _upload(c, student, workspace, "bad.docx", data))

    first = current = upload()
    assert any(i["status"] == "open" for i in _json(c.get(url, headers=mentor)))
    payload = dict(version_id=first["id"], run_id=first["run_id"],
                   paragraph_index=first["paragraphs"][0]["index"],
                   category="方法", title="补充依据", body="请说明样本选择。")
    _json(c.post(url, headers=student, json=payload), 403)
    _json(c.post(url, headers=mentor, json=payload | {"paragraph_index": 99999}), 422)
    _json(c.post(url, headers=mentor, json=payload | {"run_id": first["id"]}), 409)
    issue = _json(c.post(url, headers=mentor, json=payload), 201)
    assert issue["anchor"]["excerpt"] == first["paragraphs"][0]["text"][:120]

    def event(actor, action, status=200, message=""):
        return _json(c.post(f"{url}/{issue['id']}/events", headers=actor,
                            json=dict(action=action, message=message, version_id=current["id"], run_id=current["run_id"])), status)

    for outsider in (li, sec, second_mentor(sessions)):
        _json(c.get(url, headers=outsider), 403)
        event(outsider, "comment", 403, "不应写入")
    event(student, "close", 403)
    event(student, "request_review", 409)
    event(student, "comment", message="已加说明")
    current = upload()
    assert event(student, "request_review")["status"] == "awaiting_review"
    event(student, "request_review", 409)
    current = upload()
    pending = next(i for i in _json(c.get(url, headers=student)) if i["id"] == issue["id"])
    assert pending["status"] == "awaiting_review" and pending["events"][-1]["version_no"] == 2
    assert event(mentor, "close", message="复核通过")["status"] == "closed"
    event(student, "reopen", 403)
    reopened = event(mentor, "reopen")
    assert reopened["status"] == "open"
    assert [e["action"] for e in reopened["events"]] == ["create", "comment", "request_review", "close", "reopen"]
    assert reopened in _json(c.get(url, headers=student))


def test_late_and_replayed_analysis(s4_runtime, tmp_path, monkeypatch):
    c, sessions, store = s4_runtime
    url, workspace, mentor, student, *_ = _discussion(c)
    path = make_fjnu_docx(tmp_path)
    jobs = []
    monkeypatch.setattr(c.app.state.analysis_executor, "submit", lambda fn, *args: jobs.append((fn, args)))
    for name in (path.name, "bad.docx"):
        _upload(c, student, workspace, name, path.read_bytes())
    for idx in [1, 0, 1, 0]:
        fn, args = jobs[idx]
        fn(*args)
        issue, = [i for i in _json(c.get(url, headers=mentor)) if i["rule_code"] == "FILE_NAME_PATTERN"]
        assert issue["status"] == "open"
        assert [event["version_no"] for event in issue["events"]] == [2]
    detail = _json(c.get(url.removesuffix("/issues"), headers=student))
    assert len(detail["versions"]) == 2
    assert all(v["analysis_status"] == "completed" for v in detail["versions"])


def test_backfill_valid_only_and_protect_events(s4_runtime, tmp_path):
    from pathlib import Path
    from alembic import command
    from alembic.config import Config
    import pytest
    from sqlalchemy.exc import DBAPIError

    c, sessions, _ = s4_runtime
    url, workspace, mentor, student, *_ = _discussion(c)
    doc = make_fjnu_docx(tmp_path).read_bytes()
    for name in ["one.docx", "two.docx", "broken.docx"]:
        _analysis(c, student, workspace, _upload(c, student, workspace, name, b"broken" if name.startswith("broken") else doc))
    config = Config(Path(__file__).parents[1] / "alembic.ini")
    with sessions.kw["bind"].begin() as conn:
        config.attributes["connection"] = conn
        conn.execute(text("TRUNCATE issue_events, issues"))
        command.downgrade(config, "0010_task_materials")
        command.upgrade(config, "head")
    issue, = [i for i in _json(c.get(url, headers=mentor)) if i["rule_code"] == "FILE_NAME_PATTERN"]
    assert [e["version_no"] for e in issue["events"]] == [2]
    for sql in ("DELETE FROM issue_events", "UPDATE issue_events SET message='edited'"):
        with pytest.raises(DBAPIError, match="immutable"), sessions.begin() as db:
            db.execute(text(sql))
    _analysis(c, student, workspace, _upload(c, student, workspace, "bad.docx", doc))
    again, = [i for i in _json(c.get(url, headers=student)) if i["rule_code"] == "FILE_NAME_PATTERN"]
    assert again["id"] == issue["id"] and [e["version_no"] for e in again["events"]] == [2, 4]


def test_reupload_identical_document_without_unique_anchors(s4_runtime):
    c, _, _ = s4_runtime
    url, workspace, mentor, student, *_ = _discussion(c)
    data, _ = _rich_docx()
    for n in (1, 2):
        _analysis(c, student, workspace, _upload(c, student, workspace, "same.docx", data))
        rows = _json(c.get(url, headers=mentor))
        assert rows
        if n == 1:
            ids = {row["id"] for row in rows}
        else:
            assert {row["id"] for row in rows} == ids
            assert all(row["status"] == "open" and len(row["events"]) == 2 for row in rows)
