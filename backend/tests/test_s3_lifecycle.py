"""S3 lifecycle tests: P3.1 spec upgrade notice, P3.2 grace/audit/mentor transfer, P3.3 todos & DOCX assistant."""
from datetime import datetime, timedelta, timezone
from io import BytesIO
import re
from uuid import UUID

from docx import Document
from sqlalchemy import func, select

from app.db.models import CheckRun, SpecSnapshot
from tests.test_s0_platform_core import CONSTRAINTS, _json, _upload, login
from tests.test_s4_polyglot_mongo_render import _completed, _rich_docx, _version_url, real_mongo, s4_pg, s4_runtime


def _sample_docx(extra_text: str = "这是补充正文内容。"):
    raw = _rich_docx()[0]
    doc = Document(BytesIO(raw))
    doc.add_paragraph(extra_text)
    out = BytesIO()
    doc.save(out)
    return out.getvalue()


def _setup_two_student_task(client, *, submit_deadline: datetime | None = None, allow_resubmit: bool = True):
    sec, _ = login(client, "sec_lin")
    mentor, mentor_u = login(client, "mentor_chen")
    stu1, stu1_u = login(client, "stu_zhang")
    stu2, stu2_u = login(client, "stu_li")

    grp = _json(client.post("/api/v2/classes", headers=mentor, json={"name": "S3 联调班"}), 201)
    for student in (stu1, stu2):
        _json(client.post("/api/v2/classes/join", headers=student, json={"invite_code": grp["invite_code"]}), 200)

    templates = _json(client.get("/api/v2/spec-templates", headers=sec))
    deadline = submit_deadline or (datetime.now(timezone.utc) + timedelta(days=10))
    task = _json(
        client.post(
            "/api/v2/tasks",
            headers=sec,
            json={
                "title": "S3 综合闭环论文任务",
                "academic_term": "2026-2027学年春季",
                "degree_level": "master",
                "source_rule_set_id": templates[0]["id"],
                "target_class_ids": [grp["id"]],
                "submit_deadline": deadline.isoformat(),
                "review_deadline": (deadline + timedelta(days=7)).isoformat(),
                "submission_policy": {"mode": "soft", "formats": ["docx", "pdf"], "allow_resubmit": allow_resubmit},
            },
        ),
        201,
    )
    task = _json(client.post(f"/api/v2/tasks/{task['id']}/publish", headers=sec, json=CONSTRAINTS))
    ws1 = _json(client.post(f"/api/v2/tasks/{task['id']}/claim", headers=stu1), 201)
    ws2 = _json(client.post(f"/api/v2/tasks/{task['id']}/claim", headers=stu2), 201)
    return {
        "sec": sec,
        "mentor": mentor,
        "mentor_u": mentor_u,
        "stu1": stu1,
        "stu1_u": stu1_u,
        "stu2": stu2,
        "stu2_u": stu2_u,
        "group": grp,
        "task": task,
        "ws1": ws1,
        "ws2": ws2,
    }


def test_spec_upgrade_notifies_without_rejudging(s4_runtime):
    """An upgrade records a summary and a checklist diff. Students are told, nothing is re-evaluated, history stays."""
    client, sessions, store = s4_runtime
    ctx = _setup_two_student_task(client)
    sec, mentor, stu1, stu2 = ctx["sec"], ctx["mentor"], ctx["stu1"], ctx["stu2"]
    task, ws1, ws2 = ctx["task"], ctx["ws1"], ctx["ws2"]
    old_snap_id = task["active_spec_snapshot_id"]

    v1_s1 = _upload(client, stu1, ws1, "bad_name_s1.docx", _sample_docx("学生一正式交付内容。"))
    _completed(client, stu1, _version_url(ws1, v1_s1))
    v1_s2 = _upload(client, stu2, ws2, "bad_name_s2.docx", _sample_docx("学生二未交草稿内容。"))
    v1_s2_detail = _completed(client, stu2, _version_url(ws2, v1_s2))

    # Student 1 formally submits and Mentor approves under old snapshot S1
    preview1 = _json(
        client.get(f"/api/v2/workspaces/{ws1['id']}/submissions/preview", params={"version_id": v1_s1["version_id"]}, headers=stu1)
    )
    sub1 = _json(
        client.post(
            f"/api/v2/workspaces/{ws1['id']}/submissions",
            headers=stu1,
            json={"version_id": v1_s1["version_id"], "confirmation": preview1["confirmation"]},
        )
    )
    assert sub1["spec_snapshot_id"] == old_snap_id
    rev1 = _json(
        client.post(
            f"/api/v2/submissions/{sub1['id']}/review/submit",
            headers=mentor,
            json={
                "verdict": "approved",
                "ai_assisted": False, "scores": {"topic": 88, "method": 90, "experiment": 86, "writing": 92},
                "comment": "依据旧版规范评审通过。",
                "excerpts": [],
            },
        )
    )
    assert rev1["workspace_status"] == "reviewed"

    # Non-secretary cannot upgrade spec
    _json(
        client.post(
            f"/api/v2/tasks/{task['id']}/spec-upgrades",
            headers=stu2,
            json=CONSTRAINTS | {"version": "1.1.0", "summary": "越权升版"},
        ),
        403,
    )
    _json(
        client.post(
            f"/api/v2/tasks/{task['id']}/spec-upgrades",
            headers=mentor,
            json=CONSTRAINTS | {"version": "1.1.0", "summary": "越权升版"},
        ),
        403,
    )

    url = f"/api/v2/tasks/{task['id']}/spec-upgrades"
    checklist = _json(client.get(f"/api/v2/spec-snapshots/{old_snap_id}", headers=sec))["manual_checklist"]
    # Rule edits are gone and a summary is always needed.
    _json(client.post(url, headers=sec, json=CONSTRAINTS | {"version": "1.1.0", "summary": "调整", "rule_overrides": []}), 422)
    _json(client.post(url, headers=sec, json=CONSTRAINTS | {"version": "1.1.0"}), 422)
    _json(client.post(url, headers=sec, json=CONSTRAINTS | {"version": "1.1.0", "summary": "  "}), 422)

    # The student confirmed a preview before the upgrade. That confirmation must not go through afterwards.
    stale = _json(client.get(f"/api/v2/workspaces/{ws2['id']}/submissions/preview",
                             params={"version_id": v1_s2["version_id"]}, headers=stu2))
    assert stale["spec_changes"] is None

    upgraded = _json(client.post(url, headers=sec, json=CONSTRAINTS | {
        "version": "1.1.0", "summary": "新增数据来源说明要求。", "manual_checklist": checklist[1:] + ["附数据来源说明"],
    }), 201)
    new_snap_id = upgraded["new_snapshot"]["id"]
    assert new_snap_id != old_snap_id and upgraded["previous_snapshot"]["id"] == old_snap_id
    assert upgraded["upgrade"]["summary"] == "新增数据来源说明要求。" and "pending_rejudge_count" not in upgraded
    changes = {"previous_version": "1.0.0", "new_version": "1.1.0",
               "checklist_added": ["附数据来源说明"], "checklist_removed": checklist[:1],
               "constraints_added": [], "constraints_removed": []}
    assert upgraded["diff"] == changes
    with sessions() as db:
        assert db.get(SpecSnapshot, UUID(new_snap_id)).rules_payload == []

    # Upgrade history readable by student, mentor, and secretary
    history = _json(client.get(f"/api/v2/tasks/{task['id']}/spec-upgrades", headers=stu2))
    assert len(history) == 1
    assert history[0]["new_version"] == "1.1.0"
    assert history[0]["previous_snapshot_id"] == old_snap_id

    # Old snapshot remains readable and immutable for historical evidence
    old_snap = _json(client.get(f"/api/v2/spec-snapshots/{old_snap_id}", headers=stu1))
    assert old_snap["id"] == old_snap_id
    new_snap = _json(client.get(f"/api/v2/spec-snapshots/{new_snap_id}", headers=stu2))
    assert new_snap["version"] == "1.1.0"

    # Student 2 is told in the workspace, in the todo list and when submitting. Nothing was judged.
    ws2_after = _json(client.get(f"/api/v2/workspaces/{ws2['id']}", headers=stu2))
    assert ws2_after["active_spec_snapshot_id"] == new_snap_id and ws2_after["spec_changed"] is True
    assert "needs_rejudge" not in ws2_after
    assert _json(client.get(f"/api/v2/workspaces/{ws1['id']}", headers=stu1))["spec_changed"] is False
    notice, = [i for i in _json(client.get("/api/v2/todos", headers=stu2))["items"] if i["kind"] == "spec_changed"]
    assert "新增数据来源说明要求。" in notice["why"] and notice["workspace_id"] == ws2["id"]
    assert not [i for i in _json(client.get("/api/v2/todos", headers=stu1))["items"] if i["kind"] == "spec_changed"]
    after = _json(client.get(_version_url(ws2, v1_s2), headers=stu2))
    assert after == v1_s2_detail and after["spec_snapshot_id"] == old_snap_id
    with sessions() as db:
        assert db.scalar(select(func.count(CheckRun.id))) == 0

    submissions2 = f"/api/v2/workspaces/{ws2['id']}/submissions"
    _json(client.post(submissions2, headers=stu2, json={
        "version_id": v1_s2["version_id"], "confirmation": stale["confirmation"]}), 409)

    # An upgrade that leaves the checklist alone is allowed. The preview lists both summaries in order.
    second = _json(client.post(url, headers=sec, json=CONSTRAINTS | {"version": "1.2.0", "summary": "更正措辞。"}), 201)
    assert second["diff"]["checklist_added"] == second["diff"]["checklist_removed"] == []
    fresh = _json(client.get(submissions2 + "/preview", params={"version_id": v1_s2["version_id"]}, headers=stu2))
    assert fresh["spec_changes"] == changes | {
        "new_version": "1.2.0", "summaries": ["新增数据来源说明要求。", "更正措辞。"]}
    assert fresh["uploaded_spec_snapshot_id"] == old_snap_id
    sub2 = _json(client.post(submissions2, headers=stu2, json={
        "version_id": v1_s2["version_id"], "confirmation": fresh["confirmation"]}))
    assert sub2["spec_snapshot_id"] == sub2["snapshot"]["spec_snapshot_id"] == second["new_snapshot"]["id"]
    assert sub2["snapshot"]["uploaded_spec_snapshot_id"] == old_snap_id

    # Student 1 historical formal submission and final review still reference OLD snapshot S1
    subs1 = _json(client.get(f"/api/v2/workspaces/{ws1['id']}/submissions", headers=stu1))
    assert len(subs1) == 1
    assert subs1[0]["spec_snapshot_id"] == old_snap_id
    assert subs1[0]["snapshot"]["spec_snapshot_id"] == old_snap_id
    assert subs1[0]["snapshot"]["spec_version"] == old_snap["version"]


def test_grace_grant_deadline_extension_archive_and_audit(s4_runtime):
    """P3.2: overdue default reject, per-student grace grant with is_overdue=True & audit, deadline extension & archive."""
    client, sessions, _ = s4_runtime
    past_deadline = datetime.now(timezone.utc) - timedelta(hours=2)
    ctx = _setup_two_student_task(client, submit_deadline=past_deadline)
    sec, mentor, stu1, stu2 = ctx["sec"], ctx["mentor"], ctx["stu1"], ctx["stu2"]
    stu1_u, stu2_u = ctx["stu1_u"], ctx["stu2_u"]
    task, ws1, ws2 = ctx["task"], ctx["ws1"], ctx["ws2"]

    v1_s1 = _upload(client, stu1, ws1, "20220101_stu1.docx", _sample_docx("逾期前草稿一。"))
    _completed(client, stu1, _version_url(ws1, v1_s1))
    v1_s2 = _upload(client, stu2, ws2, "20220102_stu2.docx", _sample_docx("逾期前草稿二。"))
    _completed(client, stu2, _version_url(ws2, v1_s2))

    # Overdue without grace -> rejected 409 for both students
    _json(
        client.get(f"/api/v2/workspaces/{ws1['id']}/submissions/preview", params={"version_id": v1_s1["version_id"]}, headers=stu1),
        409,
    )
    _json(
        client.get(f"/api/v2/workspaces/{ws2['id']}/submissions/preview", params={"version_id": v1_s2["version_id"]}, headers=stu2),
        409,
    )

    # Non-secretary cannot grant grace
    grace_exp = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
    _json(
        client.post(
            f"/api/v2/tasks/{task['id']}/grace-grants",
            headers=mentor,
            json={"student_id": stu1_u["id"], "expires_at": grace_exp, "reason": "病假延期"},
        ),
        403,
    )

    # Secretary grants grace ONLY to stu1
    grant1 = _json(
        client.post(
            f"/api/v2/tasks/{task['id']}/grace-grants",
            headers=sec,
            json={"student_id": stu1_u["id"], "expires_at": grace_exp, "reason": "因病医院证明批准宽限 48 小时"},
        ),
        201,
    )
    assert grant1["student_id"] == stu1_u["id"]
    assert grant1["status"] == "active"

    # Stu2 STILL rejected 409 (strict per-student isolation)
    _json(
        client.get(f"/api/v2/workspaces/{ws2['id']}/submissions/preview", params={"version_id": v1_s2["version_id"]}, headers=stu2),
        409,
    )

    # Stu1 preview & submit succeed with is_overdue=True and grace audit in snapshot
    preview1 = _json(
        client.get(f"/api/v2/workspaces/{ws1['id']}/submissions/preview", params={"version_id": v1_s1["version_id"]}, headers=stu1)
    )
    assert preview1["is_overdue"] is True
    assert preview1["grace_grant"]["id"] == grant1["id"]
    sub1 = _json(
        client.post(
            f"/api/v2/workspaces/{ws1['id']}/submissions",
            headers=stu1,
            json={"version_id": v1_s1["version_id"], "confirmation": preview1["confirmation"]},
        )
    )
    assert sub1["is_overdue"] is True
    assert sub1["snapshot"]["is_overdue"] is True
    assert sub1["snapshot"]["grace_grant"]["reason"] == "因病医院证明批准宽限 48 小时"

    # Consumed grant cannot be revoked (409)
    _json(client.delete(f"/api/v2/tasks/{task['id']}/grace-grants/{grant1['id']}", headers=sec), 409)

    # Dashboard & CSV export reflect overdue submission
    board = _json(client.get(f"/api/v2/tasks/{task['id']}/dashboard", headers=sec))
    assert board["summary"]["overdue_count"] == 1
    row_s1 = next(r for r in board["rows"] if r["student_id"] == stu1_u["id"])
    assert row_s1["is_overdue"] is True
    csv_resp = client.get(f"/api/v2/tasks/{task['id']}/dashboard/export", params={"format": "csv"}, headers=sec)
    assert csv_resp.status_code == 200
    assert "逾期" in csv_resp.content.decode("utf-8-sig")

    # Grant & revoke for stu2 -> revoked grant cannot be used
    grant2 = _json(
        client.post(
            f"/api/v2/tasks/{task['id']}/grace-grants",
            headers=sec,
            json={"student_id": stu2_u["id"], "expires_at": grace_exp, "reason": "误授测试"},
        ),
        201,
    )
    _json(client.delete(f"/api/v2/tasks/{task['id']}/grace-grants/{grant2['id']}", headers=sec), 200)
    _json(
        client.get(f"/api/v2/workspaces/{ws2['id']}/submissions/preview", params={"version_id": v1_s2["version_id"]}, headers=stu2),
        409,
    )

    # Secretary extends task deadline -> stu2 can now submit normally (is_overdue=False)
    new_submit_dl = datetime.now(timezone.utc) + timedelta(days=5)
    new_review_dl = new_submit_dl + timedelta(days=7)
    extended = _json(
        client.patch(
            f"/api/v2/tasks/{task['id']}",
            headers=sec,
            json={
                "submit_deadline": new_submit_dl.isoformat(),
                "review_deadline": new_review_dl.isoformat(),
                "reason": "学院统一顺延提交截止 5 天",
            },
        )
    )
    assert extended["status"] == "published"
    preview2 = _json(
        client.get(f"/api/v2/workspaces/{ws2['id']}/submissions/preview", params={"version_id": v1_s2["version_id"]}, headers=stu2)
    )
    assert preview2["is_overdue"] is False
    sub2 = _json(
        client.post(
            f"/api/v2/workspaces/{ws2['id']}/submissions",
            headers=stu2,
            json={"version_id": v1_s2["version_id"], "confirmation": preview2["confirmation"]},
        )
    )
    assert sub2["is_overdue"] is False

    # The page no longer asks for the review deadline, so a long extension moves it along.
    later = new_review_dl + timedelta(days=30)
    moved = _json(client.patch(f"/api/v2/tasks/{task['id']}", headers=sec, json={"submit_deadline": later.isoformat()}))
    assert datetime.fromisoformat(moved["review_deadline"]) == later + timedelta(days=7)
    _json(client.patch(f"/api/v2/tasks/{task['id']}", headers=sec, json={
        "submit_deadline": later.isoformat(), "review_deadline": new_submit_dl.isoformat()}), 422)

    # Secretary archives task -> mutations blocked (409), historical reads & export still work
    archived = _json(
        client.patch(
            f"/api/v2/tasks/{task['id']}",
            headers=sec,
            json={"status": "archived", "reason": "学期结束归档"},
        )
    )
    assert archived["status"] == "archived"
    _json(
        client.post(
            f"/api/v2/tasks/{task['id']}/grace-grants",
            headers=sec,
            json={"student_id": stu2_u["id"], "expires_at": grace_exp, "reason": "归档后不可授权"},
        ),
        409,
    )
    _json(
        client.post(
            f"/api/v2/workspaces/{ws2['id']}/versions",
            headers=stu2,
            files={"file": ("after_archive.docx", _sample_docx("归档后上传"), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            data={"ai_assisted": "false"},
        ),
        409,
    )
    # Historical reads & export remain accessible
    assert len(_json(client.get(f"/api/v2/workspaces/{ws1['id']}/submissions", headers=stu1))) == 1
    assert _json(client.get(f"/api/v2/tasks/{task['id']}/dashboard", headers=sec))["task"]["status"] == "archived"

    # Audit logs capture grant, revoke, extend, archive
    logs = _json(client.get(f"/api/v2/tasks/{task['id']}/audit-logs", headers=sec))
    actions = {log["action"] for log in logs}
    assert {"grant_grace", "revoke_grace", "extend_deadline", "archive"}.issubset(actions)


def test_return_resubmit_and_mentor_transfer_permissions(s4_runtime):
    """P3.2: return keeps old review, resubmit creates #2 & re-enters queue; mentor transfer updates active access & keeps history."""
    client, sessions, _ = s4_runtime
    ctx = _setup_two_student_task(client)
    sec, mentor_a, stu1 = ctx["sec"], ctx["mentor"], ctx["stu1"]
    stu1_u, grp_a, task, ws1 = ctx["stu1_u"], ctx["group"], ctx["task"], ctx["ws1"]

    # Create a second mentor and class B
    setup = _json(
        client.post(
            "/api/v2/auth/setup-codes",
            headers=sec,
            json={"action": "create", "role": "mentor", "username": "mentor_wang_s3", "display_name": "王导师", "student_no": None},
        ),
        200,
    )
    _json(
        client.post(
            "/api/v2/auth/set-password",
            json={"username": "mentor_wang_s3", "code": setup["code"], "password": "MentorWangPassword123!"},
        )
    )
    login_b = _json(
        client.post("/api/v2/auth/login", json={"username": "mentor_wang_s3", "password": "MentorWangPassword123!"})
    )
    mentor_b = {"Authorization": f"Bearer {login_b['access_token']}"}
    grp_b = _json(client.post("/api/v2/classes", headers=mentor_b, json={"name": "王导师转入班"}), 201)

    # Create a public task so both class A and class B are applicable for transfer
    templates = _json(client.get("/api/v2/spec-templates", headers=sec))
    dl = datetime.now(timezone.utc) + timedelta(days=10)
    pub_task = _json(
        client.post(
            "/api/v2/tasks",
            headers=sec,
            json={
                "title": "转导师回归公开任务",
                "degree_level": "master",
                "source_rule_set_id": templates[0]["id"],
                "target_class_ids": [],
                "submit_deadline": dl.isoformat(),
            },
        ),
        201,
    )
    pub_task = _json(client.post(f"/api/v2/tasks/{pub_task['id']}/publish", headers=sec, json=CONSTRAINTS))
    ws = _json(client.post(f"/api/v2/tasks/{pub_task['id']}/claim", headers=stu1), 201)
    assert ws["mentor_id"] == ctx["mentor_u"]["id"]

    # Student uploads v1, submits #1, Mentor A returns for revision
    v1 = _upload(client, stu1, ws, "20220101_v1.docx", _sample_docx("初稿内容。"))
    _completed(client, stu1, _version_url(ws, v1))
    prev1 = _json(client.get(f"/api/v2/workspaces/{ws['id']}/submissions/preview", params={"version_id": v1["version_id"]}, headers=stu1))
    sub1 = _json(client.post(f"/api/v2/workspaces/{ws['id']}/submissions", headers=stu1, json={"version_id": v1["version_id"], "confirmation": prev1["confirmation"]}))
    ret1 = _json(
        client.post(
            f"/api/v2/submissions/{sub1['id']}/review/submit",
            headers=mentor_a,
            json={
                "verdict": "revision_requested",
                "ai_assisted": False, "scores": {"topic": 70, "method": 72, "experiment": 68, "writing": 75},
                "comment": "请补充对比实验后重交。",
                "excerpts": [],
                "create_issue": True,
            },
        )
    )
    assert ret1["workspace_status"] == "revision_requested"
    # No passage was quoted, so the opinion must not claim to be about the first paragraph.
    opinion, = _json(client.get(f"/api/v2/workspaces/{ws['id']}/issues", headers=stu1))
    assert opinion["anchor"]["paragraph_index"] is None and opinion["anchor"]["excerpt"] == ""

    # Student uploads v2 and resubmits #2 -> sequence=2, old review preserved, re-enters review queue
    v2 = _upload(client, stu1, ws, "20220101_v2.docx", _sample_docx("补充对比实验后的二稿内容。"))
    _completed(client, stu1, _version_url(ws, v2))
    prev2 = _json(client.get(f"/api/v2/workspaces/{ws['id']}/submissions/preview", params={"version_id": v2["version_id"]}, headers=stu1))
    sub2 = _json(client.post(f"/api/v2/workspaces/{ws['id']}/submissions", headers=stu1, json={"version_id": v2["version_id"], "confirmation": prev2["confirmation"]}))
    assert sub2["sequence"] == 2
    assert len(_json(client.get(f"/api/v2/workspaces/{ws['id']}/submissions", headers=stu1))) == 2
    q_a_before = _json(client.get("/api/v2/review-queue", params={"task_id": pub_task["id"]}, headers=mentor_a))
    assert any(item["submission"]["id"] == sub2["id"] and item["review_state"] == "unstarted" for item in q_a_before["items"])

    # Mentor transfer: Mentor A removes student from Class A, Student joins Mentor B's Class B
    _json(client.delete(f"/api/v2/classes/{grp_a['id']}/members/{stu1_u['id']}", headers=mentor_a), 200)
    _json(client.post("/api/v2/classes/join", headers=stu1, json={"invite_code": grp_b["invite_code"]}), 200)

    # Mentor A immediately loses active workspace & review queue access (403)
    _json(client.get(f"/api/v2/workspaces/{ws['id']}", headers=mentor_a), 403)
    _json(client.get(f"/api/v2/review-queue/{sub2['id']}", headers=mentor_a), 403)

    # Mentor B automatically takes over active workspace & review queue for #2, while Mentor A's #1 review history is intact
    ws_b = _json(client.get(f"/api/v2/workspaces/{ws['id']}", headers=mentor_b))
    assert ws_b["mentor_id"] == login_b["user"]["id"]
    detail_b = _json(client.get(f"/api/v2/review-queue/{sub2['id']}", headers=mentor_b))
    assert detail_b["submission"]["sequence"] == 2
    assert len(detail_b["previous_reviews"]) == 1
    assert detail_b["previous_reviews"][0]["reviewer_id"] == ctx["mentor_u"]["id"]
    assert detail_b["previous_reviews"][0]["verdict"] == "revision_requested"

    # Mentor B approves #2
    rev2 = _json(
        client.post(
            f"/api/v2/submissions/{sub2['id']}/review/submit",
            headers=mentor_b,
            json={
                "verdict": "approved",
                "ai_assisted": False, "scores": {"topic": 88, "method": 89, "experiment": 90, "writing": 87},
                "comment": "新导师复核确认实验完整，通过。",
                "excerpts": [],
            },
        )
    )
    assert rev2["workspace_status"] == "reviewed"

    # Both historical review by Mentor A and final review by Mentor B are preserved
    reviews = _json(client.get(f"/api/v2/workspaces/{ws['id']}/reviews", headers=stu1))
    assert len(reviews) == 2
    assert {r["reviewer_id"] for r in reviews} == {ctx["mentor_u"]["id"], login_b["user"]["id"]}


def test_role_todos_derived_from_real_records(s4_runtime):
    """P3.3: student/mentor/secretary unified todo home derived strictly from live DB records."""
    client, _, _ = s4_runtime
    # Unauthenticated rejected
    _json(client.get("/api/v2/todos"), 401)

    sec, _ = login(client, "sec_lin")
    mentor, _ = login(client, "mentor_chen")
    stu1, stu1_u = login(client, "stu_zhang")
    stu2, _ = login(client, "stu_li")

    grp = _json(client.post("/api/v2/classes", headers=mentor, json={"name": "待办联调班"}), 201)
    for student in (stu1, stu2):
        _json(client.post("/api/v2/classes/join", headers=student, json={"invite_code": grp["invite_code"]}), 200)

    templates = _json(client.get("/api/v2/spec-templates", headers=sec))
    dl = datetime.now(timezone.utc) + timedelta(days=2)
    task = _json(
        client.post(
            "/api/v2/tasks",
            headers=sec,
            json={
                "title": "待办验证任务",
                "degree_level": "master",
                "source_rule_set_id": templates[0]["id"],
                "target_class_ids": [grp["id"]],
                "submit_deadline": dl.isoformat(),
            },
        ),
        201,
    )
    task = _json(client.post(f"/api/v2/tasks/{task['id']}/publish", headers=sec, json=CONSTRAINTS))

    # Student 1 sees claim_task todo before claiming
    stu_todos_0 = _json(client.get("/api/v2/todos", headers=stu1))
    assert stu_todos_0["role"] == "student"
    assert any(item["kind"] == "claim_task" and item["task_id"] == task["id"] for item in stu_todos_0["items"])

    # Claim, upload v1, mentor creates manual issue, student requests review on v2
    ws1 = _json(client.post(f"/api/v2/tasks/{task['id']}/claim", headers=stu1), 201)
    v1 = _upload(client, stu1, ws1, "bad_todo_v1.docx", _sample_docx("待办初稿段落。"))
    _completed(client, stu1, _version_url(ws1, v1))

    manual_issue = _json(
        client.post(
            f"/api/v2/workspaces/{ws1['id']}/issues",
            headers=mentor,
            json={
                "version_id": v1["version_id"],
                "paragraph_index": 0,
                "ai_assisted": False, "category": "内容",
                "title": "请完善研究背景论述",
                "body": "第一章背景偏薄，请补充近三年文献。",
            },
        ),
        201,
    )
    v2 = _upload(client, stu1, ws1, "20220101_todo_v2.docx", _sample_docx("补充文献后的二稿。"))
    _completed(client, stu1, _version_url(ws1, v2))
    _json(
        client.post(
            f"/api/v2/workspaces/{ws1['id']}/issues/{manual_issue['id']}/events",
            headers=stu1,
            json={"version_id": v2["version_id"], "action": "request_review", "message": "已补充完成"},
        ),
        200,
    )

    # Mentor todos now contain awaiting_review manual issue item
    mentor_todos_1 = _json(client.get("/api/v2/todos", headers=mentor))
    assert mentor_todos_1["role"] == "mentor"
    assert any(item["kind"] == "review_issue" and item["workspace_id"] == ws1["id"] for item in mentor_todos_1["items"])

    # Student formally submits -> Mentor todos now show real review_queue count = 1
    prev = _json(client.get(f"/api/v2/workspaces/{ws1['id']}/submissions/preview", params={"version_id": v2["version_id"]}, headers=stu1))
    sub = _json(client.post(f"/api/v2/workspaces/{ws1['id']}/submissions", headers=stu1, json={"version_id": v2["version_id"], "confirmation": prev["confirmation"]}))
    mentor_todos_2 = _json(client.get("/api/v2/todos", headers=mentor))
    q_item = next(item for item in mentor_todos_2["items"] if item["kind"] == "review_queue")
    assert q_item["meta"]["pending_count"] == 1

    # Mentor returns for revision -> Student todos show resubmit_revision top item
    _json(
        client.post(
            f"/api/v2/submissions/{sub['id']}/review/submit",
            headers=mentor,
            json={
                "verdict": "revision_requested",
                "ai_assisted": False, "scores": {"topic": 76, "method": 74, "experiment": 72, "writing": 78},
                "comment": "请补齐消融实验表后重交。",
                "excerpts": [],
            },
        )
    )
    stu_todos_ret = _json(client.get("/api/v2/todos", headers=stu1))
    assert stu_todos_ret["items"][0]["kind"] == "resubmit_revision"
    assert "消融实验" in stu_todos_ret["items"][0]["why"]

    # Secretary todos reflect live task stats (2 total, 1 claimed, 1 submitted, 1 reviewed)
    sec_todos = _json(client.get("/api/v2/todos", headers=sec))
    assert sec_todos["role"] == "secretary"
    task_card = next(item for item in sec_todos["items"] if item["task_id"] == task["id"])
    assert task_card["meta"]["total_students"] == 2
    assert task_card["meta"]["claimed_count"] == 1
    assert task_card["meta"]["submitted_count"] == 1
    assert task_card["meta"]["reviewed_count"] == 1

    # What the pages still show never points at a retired feature (ADR-011).
    retired = {"resubmit_revision", "fix_issues", "view_result"}
    kept = [item for item in stu_todos_ret["items"] if item["kind"] not in retired]
    assert kept == []  # The page shows this paper as submitted, so nothing is asked until there is a newer version.
    v3 = _upload(client, stu1, ws1, "20220101_todo_v3.docx", _sample_docx("再改一稿。"))
    _completed(client, stu1, _version_url(ws1, v3))
    kept = [item for item in _json(client.get("/api/v2/todos", headers=stu1))["items"] if item["kind"] not in retired]
    assert [item["kind"] for item in kept] == ["submit_paper"] and f"v{v3['version_no']}" in kept[0]["why"]
    for item in stu_todos_0["items"] + kept + sec_todos["items"]:
        texts = [item[key] for key in ("title", "why", "context", "action_label", "completion_hint", "outcome_hint")]
        assert not re.search("终评|评审|意见|盲审|仲裁|提问", "".join(texts)), texts


def test_version_annotated_pdf_export_multi_version(s4_runtime, tmp_path, monkeypatch):
    """Students can download annotated PDFs directly for every completed DOCX and PDF version."""
    from urllib.parse import unquote
    from app.modules.workspaces import annotated_export
    from tests.fixtures_generator import make_pku_pdf

    client, _, _ = s4_runtime
    ctx = _setup_two_student_task(client)
    sec, mentor, stu1, stu2 = ctx["sec"], ctx["mentor"], ctx["stu1"], ctx["stu2"]
    ws1 = ctx["ws1"]

    v1_docx = _upload(client, stu1, ws1, "20220101_v1.docx", _sample_docx("第一版需要批注的正文段落。"))
    _completed(client, stu1, _version_url(ws1, v1_docx))
    v2_pdf = _upload(client, stu1, ws1, "20220101_v2.pdf", make_pku_pdf(tmp_path).read_bytes())
    _completed(client, stu1, _version_url(ws1, v2_pdf))

    # Mentor adds a manual pdf_bbox issue on v2 so we verify it is merged into v2's annotated PDF
    _json(
        client.post(
            f"/api/v2/workspaces/{ws1['id']}/issues",
            headers=mentor,
            json={
                "version_id": v2_pdf["version_id"],
                "anchor_kind": "pdf_bbox",
                "page": 1,
                "bbox": {"x0": 0.1, "y0": 0.2, "x1": 0.6, "y1": 0.3},
                "ai_assisted": False, "category": "逻辑",
                "title": "摘要结论需补充数据",
                "body": "请在摘要中补充实验对比数据。",
            },
        ),
        201,
    )

    # Student posts a student question on v2 via /questions (and mentor is forbidden on /questions)
    _json(
        client.post(
            f"/api/v2/workspaces/{ws1['id']}/questions",
            headers=mentor,
            json={
                "version_id": v2_pdf["version_id"],
                "anchor_kind": "pdf_bbox",
                "page": 1,
                "bbox": {"x0": 0.15, "y0": 0.45, "x1": 0.65, "y1": 0.55},
                "ai_assisted": False, "category": "方法",
                "title": "请问这里需要加消融实验表吗",
                "body": "老师，这一节的对比表格是否需要再拆出一个消融表？",
            },
        ),
        403,
    )
    stu_q = _json(
        client.post(
            f"/api/v2/workspaces/{ws1['id']}/questions",
            headers=stu1,
            json={
                "version_id": v2_pdf["version_id"],
                "anchor_kind": "pdf_bbox",
                "page": 1,
                "bbox": {"x0": 0.15, "y0": 0.45, "x1": 0.65, "y1": 0.55},
                "ai_assisted": False, "category": "方法",
                "title": "请问这里需要加消融实验表吗",
                "body": "老师，这一节的对比表格是否需要再拆出一个消融表？",
            },
        ),
        201,
    )
    assert stu_q["anchor"]["authored_by_role"] == "student"

    compile_calls = []
    converted_pdf = tmp_path / "converted_v1.pdf"
    converted_pdf.write_bytes(make_pku_pdf(tmp_path / "conv").read_bytes())

    def fake_convert_docx(docx_path, cache_dir):
        return converted_pdf

    def fake_compile(source_pdf, output_path, notes, *, file_name, page_mode="issues_only", paragraphs=()):
        compile_calls.append(
            {
                "source_pdf": str(source_pdf),
                "file_name": file_name,
                "page_mode": page_mode,
                "authors": [note.author for note in notes],
                "paragraphs_count": len(paragraphs),
            }
        )
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(f"%PDF-1.4\n%{file_name}:{page_mode}\n".encode("utf-8"))
        return 2

    monkeypatch.setattr(annotated_export, "convert_docx_to_pdf", fake_convert_docx)
    monkeypatch.setattr(annotated_export, "compile_annotated_pdf", fake_compile)

    v1_url = f"/api/v2/workspaces/{ws1['id']}/versions/{v1_docx['version_id']}/annotated-pdf"
    v2_url = f"/api/v2/workspaces/{ws1['id']}/versions/{v2_pdf['version_id']}/annotated-pdf"

    # Auth isolation: unauthenticated 401, other student & secretary 403
    _json(client.post(v1_url), 401)
    _json(client.post(v1_url, headers=stu2), 403)
    _json(client.post(v1_url, headers=sec), 403)

    def _export_and_wait(url: str, headers: dict[str, str], page_mode: str):
        import time as _time
        res = client.post(url, headers=headers, json={"page_mode": page_mode})
        if res.status_code == 200:
            return res, False
        assert res.status_code == 202, res.text
        job = res.json()
        job_id = job["job_id"]
        poll_url = f"{url}/jobs/{job_id}"
        for _ in range(80):
            status_res = client.get(poll_url, headers=headers)
            assert status_res.status_code == 200
            body = status_res.json()
            if body["status"] == "completed":
                dl = client.get(f"{poll_url}/download", headers=headers)
                assert dl.status_code == 200
                return dl, True
            assert body["status"] != "failed", body
            _time.sleep(0.05)
        raise AssertionError("Annotated PDF export job timed out")

    # Export v1 (DOCX) annotated PDF -> cache miss returns 202 async job, then completes
    res_v1, was_async_v1 = _export_and_wait(v1_url, stu1, "issues_only")
    assert was_async_v1 is True
    assert res_v1.headers["content-type"] == "application/pdf"
    assert "20220101_v1_v1_批注版.pdf" in unquote(res_v1.headers["content-disposition"])
    assert res_v1.content.startswith(b"%PDF-1.4")
    assert len(compile_calls) == 1
    assert compile_calls[0]["page_mode"] == "issues_only"
    assert compile_calls[0]["authors"] == []

    # Second identical request hits cache and returns 200 immediately without re-compiling
    res_v1_cached, was_async_cached = _export_and_wait(v1_url, stu1, "issues_only")
    assert was_async_cached is False
    assert res_v1_cached.status_code == 200
    assert res_v1_cached.content == res_v1.content
    assert len(compile_calls) == 1

    # Export v2 (PDF) in full mode includes BOTH mentor manual_issue AND student_question annotations
    res_v2, was_async_v2 = _export_and_wait(v2_url, stu1, "full")
    assert was_async_v2 is True
    assert "20220101_v2_v2_批注版.pdf" in unquote(res_v2.headers["content-disposition"])
    assert len(compile_calls) == 2
    assert compile_calls[1]["page_mode"] == "full"
    assert sorted(compile_calls[1]["authors"]) == ["mentor", "student"]
    assert res_v1.content != res_v2.content


def test_annotated_export_lru_and_source_pdf_verify_cache(tmp_path):
    """LRU cache evicts oldest PDFs by mtime when exceeding cap, preserving protected files."""
    import os
    from app.modules.workspaces.annotated_export import enforce_cache_lru

    d1 = tmp_path / "version-annotated-cache"
    d2 = tmp_path / "pdf-cache"
    d1.mkdir()
    d2.mkdir()

    old_f = d1 / "old.pdf"
    mid_f = d2 / "mid.pdf"
    new_f = d1 / "new.pdf"
    old_f.write_bytes(b"A" * 100)
    mid_f.write_bytes(b"B" * 100)
    new_f.write_bytes(b"C" * 100)
    os.utime(old_f, (1000, 1000))
    os.utime(mid_f, (2000, 2000))
    os.utime(new_f, (3000, 3000))

    evicted = enforce_cache_lru((d1, d2), max_bytes=180, keep_paths={new_f})
    assert evicted == 2
    assert not old_f.exists()
    assert not mid_f.exists()
    assert new_f.exists()



