"""Three-role collaboration using application endpoints and isolated persistence."""
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from tests.fixtures_generator import make_pku_docx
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
    assert "rules_payload" not in current["snapshot"] and current["snapshot"]["manual_checklist"]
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


def test_manual_issue_parallel(s4_runtime, tmp_path):
    c, sessions, _ = s4_runtime
    url, workspace, mentor, student, li, sec = _discussion(c)
    data = make_pku_docx(tmp_path).read_bytes()

    def upload():
        return _analysis(c, student, workspace, _upload(c, student, workspace, "bad.docx", data))

    first = current = upload()
    assert _json(c.get(url, headers=mentor)) == []
    payload = dict(version_id=first["id"],
                   paragraph_index=first["paragraphs"][0]["index"],
                   category="方法", title="补充依据", body="请说明样本选择。", ai_assisted=False)
    _json(c.post(url, headers=student, json=payload), 403)
    _json(c.post(url, headers=mentor, json=payload | {"paragraph_index": 99999}), 422)
    _json(c.post(url, headers=mentor, json=payload | {"run_id": first["id"]}), 422)
    issue = _json(c.post(url, headers=mentor, json=payload), 201)
    assert issue["anchor"]["excerpt"] == first["paragraphs"][0]["text"][:120]

    def event(actor, action, status=200, message=""):
        return _json(c.post(f"{url}/{issue['id']}/events", headers=actor,
                            json=dict(action=action, message=message, version_id=current["id"])), status)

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
    assert pending["status"] == "awaiting_review"
    assert [e["version_no"] for e in pending["events"] if e["action"] == "request_review"] == [2]
    assert event(mentor, "close", message="复核通过")["status"] == "closed"
    event(student, "reopen", 403)
    reopened = event(mentor, "reopen")
    assert reopened["status"] == "open"
    assert [e["action"] for e in reopened["events"]] == [
        "create", "comment", "respond", "request_review", "respond", "close", "reopen"]
    assert reopened in _json(c.get(url, headers=student))


def test_late_and_replayed_analysis(s4_runtime, tmp_path, monkeypatch):
    c, sessions, store = s4_runtime
    url, workspace, mentor, student, *_ = _discussion(c)
    path = make_pku_docx(tmp_path)
    jobs = []
    monkeypatch.setattr(c.app.state.analysis_executor, "submit", lambda fn, *args: jobs.append((fn, args)))
    for name in (path.name, "bad.docx"):
        _upload(c, student, workspace, name, path.read_bytes())
    for idx in [1, 0, 1, 0]:
        fn, args = jobs[idx]
        fn(*args)
        # A late result of an older version never replaces the newest readable one.
        detail = _json(c.get(url.removesuffix("/issues"), headers=student))
        assert detail["latest_valid_version_id"] == detail["versions"][1]["id"]
    assert _json(c.get(url, headers=mentor)) == []
    assert len(detail["versions"]) == 2
    assert all(v["analysis_status"] == "completed" for v in detail["versions"])


def test_issue_events_are_immutable(s4_runtime, tmp_path):
    c, sessions, _ = s4_runtime
    url, workspace, mentor, student, *_ = _discussion(c)
    version = _analysis(c, student, workspace, _upload(c, student, workspace, "one.docx", make_pku_docx(tmp_path).read_bytes()))
    _json(c.post(url, headers=mentor, json={"version_id": version["id"], "paragraph_index": 0, "ai_assisted": False, "category": "方法",
                                            "title": "补充依据", "body": "请说明样本选择。"}), 201)
    for sql in ("DELETE FROM issue_events", "UPDATE issue_events SET message='edited'"):
        with pytest.raises(DBAPIError, match="immutable"), sessions.begin() as db:
            db.execute(text(sql))
