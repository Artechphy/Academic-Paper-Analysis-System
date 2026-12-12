"""Formal delivery, review queue and dashboard via production routes and isolated DBs."""
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.db.models import Paper, PaperTask, PaperVersion
from tests.fixtures_generator import make_fjnu_docx
from tests.test_collaboration import _discussion
from tests.test_guidance import second_mentor
from tests.test_s0_platform_core import API, _analysis, _claim, _json, _upload
from tests.test_s4_polyglot_mongo_render import real_mongo, s4_pg, s4_runtime


def delivery(space):
    return f"{API}/workspaces/{space['id']}/submissions"


def draft(c, space, student, path, name=None):
    file = _upload(c, student, space, name or path.name, path.read_bytes())
    detail = _analysis(c, student, space, file)
    assert detail["analysis_status"] == "completed"
    return detail


def preview(c, space, student, version, status=200):
    return _json(c.get(delivery(space) + "/preview", headers=student,
                       params={"version_id": version["id"]}), status)


def confirm(c, space, student, plan, status=200):
    return _json(c.post(delivery(space), headers=student,
                        json={"version_id": plan["version_id"], "confirmation": plan["confirmation"]}), status)


def test_formal_submission_snapshot(s4_runtime, tmp_path):
    c, sessions, _ = s4_runtime
    issues, space, mentor, student, li, sec = _discussion(c)
    path = make_fjnu_docx(tmp_path)
    v1 = draft(c, space, student, path, "bad.docx")
    initial = preview(c, space, student, v1)
    assert initial["error_count"] == 1 and initial["manual_open"] == 0
    _json(c.post(issues, headers=mentor, json=dict(version_id=v1["id"], run_id=v1["run_id"],
          paragraph_index=v1["paragraphs"][0]["index"], category="逻辑", title="补充论证", body="请解释。")), 201)
    confirm(c, space, student, initial, 409)
    plan = preview(c, space, student, v1)
    assert plan["manual_open"] == 1 and plan["file_name"] == "bad.docx"
    assert plan["spec_snapshot_id"] == v1["spec_snapshot_id"]
    url = delivery(space)
    for outsider in (li, sec, second_mentor(sessions)):
        _json(c.get(url, headers=outsider), 403)
        confirm(c, space, outsider, plan, 403)
    confirm(c, space, mentor, plan, 403)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first, retry = pool.map(lambda _: confirm(c, space, student, plan), range(2))
    assert first == retry and first["sequence"] == 1
    assert first["snapshot"]["manual_open"] == 1 and first["snapshot"]["run_id"] == v1["run_id"]
    v2 = draft(c, space, student, path)
    assert v2["error_count"] == 0
    assert _json(c.get(url, headers=mentor)) == [first]
    assert _json(c.get(url, headers=student)) == [first]
    with sessions() as db:
        paper_id = db.get(PaperVersion, UUID(v1["id"])).paper_id
        Path(db.get(Paper, paper_id).storage_path).unlink()
    original = url + "/" + first["id"] + "/original"
    assert c.get(original, headers=mentor).content == path.read_bytes()
    _json(c.get(original, headers=sec), 403)
    second = confirm(c, space, student, preview(c, space, student, v2))
    assert second["sequence"] == 2 and second["snapshot"]["error_count"] == 0
    assert _json(c.get(url, headers=mentor)) == [second, first]
    assert confirm(c, space, student, plan) == first
    for sql in ("DELETE FROM formal_submissions", "UPDATE formal_submissions SET snapshot='{}'"):
        with pytest.raises(DBAPIError, match="immutable"), sessions.begin() as db:
            db.execute(text(sql))


def test_submission_window_and_policy(s4_runtime, tmp_path, monkeypatch):
    c, sessions, _ = s4_runtime
    _, space, _, student, *_ = _discussion(c)
    path = make_fjnu_docx(tmp_path)
    first = draft(c, space, student, path)
    second = draft(c, space, student, path, "next.docx")
    plan = preview(c, space, student, first)
    assert plan["error_count"] == 0 and plan["version_no"] == 1
    with sessions.begin() as db:
        task = db.get(PaperTask, UUID(space["task_id"]))
        deadline = task.submit_deadline
        task.submission_policy = dict(task.submission_policy, allow_resubmit=False)
    from app.modules.reviews import router
    monkeypatch.setattr(router, "now", lambda: deadline + timedelta(microseconds=1))
    confirm(c, space, student, plan, 409)
    preview(c, space, student, first, 409)
    monkeypatch.setattr(router, "now", lambda: deadline)
    plan = preview(c, space, student, first)
    assert confirm(c, space, student, plan)["sequence"] == 1
    preview(c, space, student, second, 409)
