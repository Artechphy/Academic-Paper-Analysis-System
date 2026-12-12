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
