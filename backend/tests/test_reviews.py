"""Formal delivery, review queue and dashboard via production routes and isolated DBs."""
from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import UTC, datetime, timedelta, timezone
from io import BytesIO, StringIO
from pathlib import Path
import re
from uuid import UUID
from xml.etree import ElementTree
from zipfile import ZipFile

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.db.models import ClassMembership, Paper, PaperTask, PaperVersion, PaperWorkspace, User
from tests.fixtures_generator import make_pku_docx
from tests.test_collaboration import _discussion
from tests.test_guidance import second_mentor
from tests.test_s0_platform_core import API, _analysis, _claim, _json, _upload, login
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
    path = make_pku_docx(tmp_path)
    v1 = draft(c, space, student, path, "bad.docx")
    initial = preview(c, space, student, v1)
    assert initial["open_issues"] == [] and initial["manual_open"] == 0 and initial["spec_changes"] is None
    _json(c.post(issues, headers=mentor, json=dict(version_id=v1["id"],
          paragraph_index=v1["paragraphs"][0]["index"], category="逻辑", title="补充论证", body="请解释。",
          ai_assisted=False)), 201)
    confirm(c, space, student, initial, 409)
    plan = preview(c, space, student, v1)
    assert plan["manual_open"] == 1 and plan["file_name"] == "bad.docx"
    assert [i["title"] for i in plan["open_issues"]] == ["补充论证"]
    assert plan["spec_snapshot_id"] == plan["uploaded_spec_snapshot_id"] == v1["spec_snapshot_id"]
    url = delivery(space)
    for outsider in (li, sec, second_mentor(sessions)):
        _json(c.get(url, headers=outsider), 403)
        confirm(c, space, outsider, plan, 403)
    confirm(c, space, mentor, plan, 403)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first, retry = pool.map(lambda _: confirm(c, space, student, plan), range(2))
    assert first == retry and first["sequence"] == 1
    assert first["snapshot"]["manual_open"] == 1
    v2 = draft(c, space, student, path)
    waiting = {"state": "waiting", "by": "mentor", "verdict": None, "weighted_score": None}
    assert _json(c.get(url, headers=mentor)) == [first | {"conclusion": waiting}]
    assert _json(c.get(url, headers=student)) == [first | {"conclusion": waiting}]
    with sessions() as db:
        paper_id = db.get(PaperVersion, UUID(v1["id"])).paper_id
        Path(db.get(Paper, paper_id).storage_path).unlink()
    original = url + "/" + first["id"] + "/original"
    assert c.get(original, headers=mentor).content == path.read_bytes()
    _json(c.get(original, headers=sec), 403)
    second = confirm(c, space, student, preview(c, space, student, v2))
    assert second["sequence"] == 2 and second["snapshot"]["manual_open"] == 1
    assert _json(c.get(url, headers=mentor)) == [item | {"conclusion": waiting} for item in (second, first)]
    assert confirm(c, space, student, plan) == first
    for sql in ("DELETE FROM formal_submissions", "UPDATE formal_submissions SET snapshot='{}'"):
        with pytest.raises(DBAPIError, match="immutable"), sessions.begin() as db:
            db.execute(text(sql))


def test_submission_window_and_policy(s4_runtime, tmp_path, monkeypatch):
    c, sessions, _ = s4_runtime
    _, space, _, student, *_ = _discussion(c)
    path = make_pku_docx(tmp_path)
    first = draft(c, space, student, path)
    second = draft(c, space, student, path, "next.docx")
    plan = preview(c, space, student, first)
    assert plan["version_no"] == 1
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


def test_continuous_review_queue(s4_runtime, tmp_path):
    c, sessions, _ = s4_runtime
    _, space1, mentor, student1, student2, sec = _discussion(c)
    other_mentor = second_mentor(sessions)
    task_id = space1["task_id"]
    space2 = _json(_claim(c, student2, {"id": task_id}), 201)
    path = make_pku_docx(tmp_path)

    # BR-001: uploading never triggers a verdict.
    v1_s1 = draft(c, space1, student1, path)
    v1_s2 = draft(c, space2, student2, path)
    assert _json(c.get(f"{API}/workspaces/{space1['id']}", headers=student1))["status"] == "in_progress"
    assert _json(c.get(f"{API}/workspaces/{space1['id']}/reviews", headers=student1)) == []

    sub1 = confirm(c, space1, student1, preview(c, space1, student1, v1_s1))
    sub2 = confirm(c, space2, student2, preview(c, space2, student2, v1_s2))
    assert _json(c.get(f"{API}/workspaces/{space1['id']}", headers=student1))["status"] == "submitted"

    # Outsiders and non-mentors cannot access the review queue or write reviews.
    for outsider in (student1, sec):
        _json(c.get(f"{API}/review-queue", headers=outsider), 403)
    assert _json(c.get(f"{API}/review-queue", headers=other_mentor))["items"] == []

    queue = _json(c.get(f"{API}/review-queue", headers=mentor, params={"task_id": task_id}))
    assert queue["counts"]["pending"] == 2
    assert [item["submission"]["id"] for item in queue["items"]] == [sub1["id"], sub2["id"]]

    # Draft save is persisted across refresh and hidden from student (A-04).
    scores = {"topic": 88, "method": 90, "experiment": 85, "writing": 92}
    draft_body = {
        "verdict": "approved",
        "scores": {"topic": 88, "method": 90},
        "comment": "初读方法部分较扎实，待核对实验结论。",
        "excerpts": [{"paragraph_index": 0, "page": 1, "text": "摘要内容摘录"}],
    }
    _json(c.put(f"{API}/submissions/{sub1['id']}/review/draft", headers=other_mentor, json=draft_body), 403)
    _json(c.put(f"{API}/submissions/{sub1['id']}/review/draft", headers=sec, json=draft_body), 403)
    saved = _json(c.put(f"{API}/submissions/{sub1['id']}/review/draft", headers=mentor, json=draft_body))
    assert saved["status"] == "draft" and saved["comment"] == draft_body["comment"]
    assert _json(c.get(f"{API}/workspaces/{space1['id']}/reviews", headers=student1)) == []
    reloaded = _json(c.get(f"{API}/review-queue/{sub1['id']}", headers=mentor))
    assert reloaded["review"]["comment"] == draft_body["comment"]
    assert reloaded["review"]["scores"] == {"topic": 88, "method": 90}
    assert reloaded["next_pending_submission_id"] == sub2["id"]

    # EX-05: Student 1 resubmits while mentor has a draft -> draft is preserved and mentor is alerted.
    v2_s1 = draft(c, space1, student1, path, "revised.docx")
    sub1_v2 = confirm(c, space1, student1, preview(c, space1, student1, v2_s1))
    assert sub1_v2["sequence"] == 2
    # Superseded submission #1 cannot be overwritten or submitted.
    _json(c.put(f"{API}/submissions/{sub1['id']}/review/draft", headers=mentor, json=draft_body), 409)
    _json(c.post(f"{API}/submissions/{sub1['id']}/review/submit", headers=mentor,
                 json={"verdict": "approved", "ai_assisted": False, "scores": scores, "comment": "旧版提交"}), 409)

    updated_ctx = _json(c.get(f"{API}/review-queue/{sub1_v2['id']}", headers=mentor))
    assert updated_ctx["resubmitted_since_draft"] is True
    assert updated_ctx["carried_draft"]["comment"] == draft_body["comment"]
    assert updated_ctx["carried_draft"]["sequence"] == 1

    # Validation: missing comment or incomplete rubric scores are rejected.
    _json(c.post(f"{API}/submissions/{sub1_v2['id']}/review/submit", headers=mentor,
                 json={"verdict": "approved", "ai_assisted": False, "scores": scores, "comment": "   "}), 422)
    _json(c.post(f"{API}/submissions/{sub1_v2['id']}/review/submit", headers=mentor,
                 json={"verdict": "approved", "ai_assisted": False, "scores": {"topic": 90}, "comment": "评语"}), 422)

    # Save & Next: submitting paper 1 returns next_pending_submission_id pointing to paper 2.
    res1 = _json(c.post(f"{API}/submissions/{sub1_v2['id']}/review/submit", headers=mentor, json={
        "verdict": "approved",
        "ai_assisted": False, "scores": scores,
        "comment": "结构清晰，数据详实，同意通过。",
        "excerpts": draft_body["excerpts"],
    }))
    assert res1["workspace_status"] == "reviewed"
    assert res1["review"]["status"] == "submitted"
    assert res1["review"]["weighted_score"] == 88.3
    assert res1["next_pending_submission_id"] == sub2["id"]

    # Student 1 sees their published final review; student 2 gets 403.
    s1_reviews = _json(c.get(f"{API}/workspaces/{space1['id']}/reviews", headers=student1))
    assert len(s1_reviews) == 1 and s1_reviews[0]["verdict"] == "approved"
    _json(c.get(f"{API}/workspaces/{space1['id']}/reviews", headers=student2), 403)

    # Submitted final review is immutable at DB level too.
    with pytest.raises(DBAPIError, match="immutable"), sessions.begin() as db:
        db.execute(text("UPDATE final_reviews SET comment='tampered' WHERE status='submitted'"))

    # D-02: Return for revision unlocks resubmit even if allow_resubmit=False and re-enters queue.
    with sessions.begin() as db:
        task = db.get(PaperTask, UUID(task_id))
        task.submission_policy = dict(task.submission_policy, allow_resubmit=False)
    res2 = _json(c.post(f"{API}/submissions/{sub2['id']}/review/submit", headers=mentor, json={
        "verdict": "revision_requested",
        "ai_assisted": False, "scores": {"topic": 75, "method": 70, "experiment": 68, "writing": 72},
        "comment": "实验对照组缺失，请补充后重交。",
    }))
    assert res2["workspace_status"] == "revision_requested"
    assert res2["next_pending_submission_id"] is None

    v2_s2 = draft(c, space2, student2, path, "s2_fixed.docx")
    sub2_v2 = confirm(c, space2, student2, preview(c, space2, student2, v2_s2))
    assert sub2_v2["sequence"] == 2
    ctx2 = _json(c.get(f"{API}/review-queue/{sub2_v2['id']}", headers=mentor))
    assert ctx2["resubmitted_since_draft"] is False
    assert len(ctx2["previous_reviews"]) == 1 and ctx2["previous_reviews"][0]["verdict"] == "revision_requested"

    # D-04: Independent reviewer_id overrides default mentor for final review authority.
    with sessions.begin() as db:
        ws2 = db.get(PaperWorkspace, UUID(space2["id"]))
        other_id = db.execute(text("SELECT id FROM users WHERE username='mentor_other'")).scalar_one()
        ws2.reviewer_id = other_id
    _json(c.post(f"{API}/submissions/{sub2_v2['id']}/review/submit", headers=mentor, json={
        "verdict": "approved", "ai_assisted": False, "scores": scores, "comment": "越权终评",
    }), 403)
    res2_v2 = _json(c.post(f"{API}/submissions/{sub2_v2['id']}/review/submit", headers=other_mentor, json={
        "verdict": "approved", "ai_assisted": False, "scores": scores, "comment": "独立评审通过。",
    }))
    assert res2_v2["workspace_status"] == "reviewed"


def test_secretary_realtime_export(s4_runtime, tmp_path):
    c, sessions, _ = s4_runtime
    _, space1, mentor, student1, student2, sec = _discussion(c)
    task_id = space1["task_id"]
    class_id = space1["class_id"]

    # Add a 3rd student to the class who has not claimed the task yet.
    with sessions.begin() as db:
        stu3 = User(username="stu_wang", role="student", display_name="王五", student_no="2026003", password_hash="disabled")
        db.add(stu3)
        db.flush()
        db.add(ClassMembership(class_id=UUID(class_id), student_id=stu3.id, status="active"))

    space2 = _json(_claim(c, student2, {"id": task_id}), 201)
    path = make_pku_docx(tmp_path)
    v1_s1 = draft(c, space1, student1, path)
    # Student 2 uploads a draft, but does NOT formally submit.
    draft(c, space2, student2, path, "secret_draft.docx")
    sub1 = confirm(c, space1, student1, preview(c, space1, student1, v1_s1))

    # Non-secretary access is rejected.
    board_url = f"{API}/tasks/{task_id}/dashboard"
    export_url = f"{board_url}/export"
    for actor in (student1, mentor):
        _json(c.get(board_url, headers=actor), 403)
        _json(c.get(export_url, headers=actor, params={"format": "csv"}), 403)

    # Mentor saves a draft on Student 1 (not submitted yet).
    scores = {"topic": 88, "method": 90, "experiment": 85, "writing": 92}
    _json(c.put(f"{API}/submissions/{sub1['id']}/review/draft", headers=mentor, json={
        "verdict": "approved", "scores": scores, "comment": "草稿评语不应暴露为终评",
    }))

    before = _json(c.get(board_url, headers=sec))
    assert before["summary"]["total_students"] == 3
    assert before["summary"]["claimed_count"] == 2
    assert before["summary"]["unclaimed_count"] == 1
    assert before["summary"]["submitted_count"] == 1
    assert before["summary"]["not_submitted_count"] == 2
    assert before["summary"]["review_progress"]["draft"] == 1
    assert before["summary"]["review_progress"]["reviewed"] == 0
    assert before["summary"]["verdicts"] == {"approved": 0, "revision_requested": 0, "rejected": 0}
    by_name = {r["student_name"]: r for r in before["rows"]}
    # Draft review does not publish verdict/comment to final results yet (A-04).
    assert by_name["张明"]["review_status"] == "draft"
    assert by_name["张明"]["review_verdict"] is None
    assert by_name["张明"]["review_comment"] is None
    # Unsubmitted student draft file name is not leaked (CON-001).
    assert by_name["李华"]["submission_status"] == "not_submitted"
    assert by_name["李华"]["file_name"] is None
    assert by_name["王五"]["submission_status"] == "unclaimed"

    # Mentor submits final review -> dashboard updates in real time.
    _json(c.post(f"{API}/submissions/{sub1['id']}/review/submit", headers=mentor, json={
        "verdict": "approved", "ai_assisted": False, "scores": scores, "comment": "论文逻辑完整，同意通过。",
    }))
    after = _json(c.get(board_url, headers=sec))
    assert after["summary"]["review_progress"]["draft"] == 0
    assert after["summary"]["review_progress"]["reviewed"] == 1
    assert after["summary"]["verdicts"]["approved"] == 1
    assert "compliance" not in after["summary"]
    assert after["summary"]["mentor_progress"][0]["reviewed"] == 1
    by_name = {r["student_name"]: r for r in after["rows"]}
    assert by_name["张明"]["review_status"] == "reviewed"
    assert by_name["张明"]["review_verdict"] == "approved"
    assert by_name["张明"]["weighted_score"] == 88.3
    assert by_name["张明"]["review_comment"] == "论文逻辑完整，同意通过。"

    # Filtering works consistently.
    assert [r["student_name"] for r in _json(c.get(board_url, headers=sec, params={"stage": "unclaimed"}))["rows"]] == ["王五"]
    assert [r["student_name"] for r in _json(c.get(board_url, headers=sec, params={"stage": "reviewed"}))["rows"]] == ["张明"]

    # CSV export matches dashboard rows identically.
    csv_resp = c.get(export_url, headers=sec, params={"format": "csv"})
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    csv_rows = list(csv.DictReader(StringIO(csv_resp.content.decode("utf-8-sig"))))
    assert len(csv_rows) == len(after["rows"]) == 3
    assert list(csv_rows[0]) == [
        "学号", "学生姓名", "所属班级", "指导老师", "交付状态", "交付序号", "正式提交时间", "是否逾期", "规范快照版本"]
    csv_by_name = {r["学生姓名"]: r for r in csv_rows}
    shown = datetime.fromisoformat(by_name["张明"]["submitted_at"]).astimezone(timezone(timedelta(hours=8)))
    assert list(csv_by_name["张明"].values())[4:] == [
        "已提交", "1", shown.strftime("%Y-%m-%d %H:%M:%S"), "正常", by_name["张明"]["spec_version"]]
    assert not re.search("同意通过|88.3|终评", csv_resp.content.decode("utf-8-sig"))
    assert csv_by_name["李华"]["交付状态"] == "已认领未提交"
    assert csv_by_name["王五"]["交付状态"] == "未认领"

    # Filtered CSV export matches filtered rows.
    filtered_csv = c.get(export_url, headers=sec, params={"format": "csv", "stage": "submitted"})
    assert len(list(csv.DictReader(StringIO(filtered_csv.content.decode("utf-8-sig"))))) == 1

    # The mentor filter follows the mentor of the class, the name shown in the table.
    choice, = _json(c.get(board_url, headers=sec))["filters"]["mentors"]
    assert choice["name"] == by_name["张明"]["mentor_name"]
    for mentor_id, count in ((choice["id"], len(by_name)), (UUID(int=0), 0)):
        assert len(_json(c.get(board_url, headers=sec, params={"mentor_id": str(mentor_id)}))["rows"]) == count

    # Excel (.xlsx) export is a valid OOXML workbook matching dashboard rows.
    xlsx_resp = c.get(export_url, headers=sec, params={"format": "xlsx"})
    assert xlsx_resp.status_code == 200
    assert "spreadsheetml" in xlsx_resp.headers["content-type"]
    with ZipFile(BytesIO(xlsx_resp.content)) as zf:
        sheet = ElementTree.fromstring(zf.read("xl/worksheets/sheet1.xml"))
    ns = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    xml_rows = []
    for row_el in sheet.findall(".//s:sheetData/s:row", ns):
        vals = []
        for cell in row_el.findall("s:c", ns):
            t_el = cell.find("s:is/s:t", ns)
            v_el = cell.find("s:v", ns)
            vals.append(t_el.text if t_el is not None and t_el.text is not None else (v_el.text if v_el is not None else ""))
        xml_rows.append(vals)
    assert len(xml_rows) == 4  # 1 header + 3 data rows
    headers = xml_rows[0]
    assert headers == list(csv_rows[0])
    xlsx_by_name = {dict(zip(headers, r))["学生姓名"]: dict(zip(headers, r)) for r in xml_rows[1:]}
    assert xlsx_by_name["张明"] == csv_by_name["张明"]
    assert xlsx_by_name["王五"]["交付状态"] == "未认领"
