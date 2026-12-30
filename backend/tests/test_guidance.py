"""Current guidance belongs to the workspace, never to a copy of the student's draft."""
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text

from app.db.models import PaperTask, PaperWorkspace, User
from app.modules.auth.security import issue_token
from tests.test_s0_platform_core import (
    API, _analysis, _claim, _class, _join, _json, _publish, _task, _upload, login, s0_client, s0_db,
)

QUEUE = f"{API}/guidance"


@pytest.mark.parametrize("via", ["invite", "import"])
def test_late_membership(s0_client, via):
    client = s0_client
    student, account = login(client, "stu_zhang")
    mentor, teacher = login(client, "mentor_chen")
    sec, _ = login(client, "sec_lin")
    task = _publish(client, sec, _task(client, sec))
    ws = _json(_claim(client, student, task), 201)
    url = f"{API}/workspaces/{ws['id']}"
    _json(client.get(url, headers=mentor), 403)
    group = _class(client, mentor)
    if via == "invite":
        _json(_join(client, student, group))
        _json(_join(client, student, group), 409)
    else:
        row = {k: account[k] for k in ("student_no", "username", "display_name")}
        for count in (1, 0):
            result = _json(client.post(f"{API}/classes/{group['id']}/members/import",
                                       headers=mentor, json={"students": [row]}))
            assert result["added_count"] == count
    current = _json(client.get(url, headers=student))
    assert current["class_id"] == group["id"]
    assert current["mentor_id"] == current["reviewer_id"] == teacher["id"]
    assert _json(client.get(f"{API}/workspaces", headers=mentor)) == [current]


def second_mentor(db_factory, username="mentor_other"):
    with db_factory.begin() as db:
        other = User(username=username, role="mentor", display_name="第二导师", password_hash="disabled")
        db.add(other)
        db.flush()
        return {"Authorization": "Bearer " + issue_token(other.id)}


def test_secretary_assigns_ambiguous_guidance(s0_client, s0_db):
    client = s0_client
    student, account = login(client, "stu_zhang")
    mentor, _ = login(client, "mentor_chen")
    other = second_mentor(s0_db)
    sec, _ = login(client, "sec_lin")
    first, second, excluded = _class(client, mentor), _class(client, other, "乙班"), _class(client, second_mentor(s0_db, "mentor_third"), "丙班")
    for group in (first, second, excluded):
        _json(_join(client, student, group))
    task = _publish(client, sec, _task(client, sec, targets=[first["id"], second["id"]]))
    ws = _json(_claim(client, student, task), 201)
    assert ws["class_id"] is ws["mentor_id"] is ws["reviewer_id"] is None
    url = f"{API}/workspaces/{ws['id']}"
    assign = f"{QUEUE}/{ws['id']}"
    payload = {"class_id": second["id"]}
    for actor in (mentor, other, student):
        _json(client.get(QUEUE, headers=actor), 403)
        _json(client.put(assign, headers=actor, json=payload), 403)
    for actor in (mentor, other, sec):
        _json(client.get(url, headers=actor), 403)
    pending, = _json(client.get(QUEUE, headers=sec))
    assert set(pending) == {"workspace_id", "student_name", "student_no", "task_title", "candidates"}
    assert pending["student_no"] == account["student_no"]
    assert {g["id"] for g in pending["candidates"]} == {first["id"], second["id"]}
    for invalid in (excluded["id"], str(uuid4())):
        _json(client.put(assign, headers=sec, json={"class_id": invalid}), 422)
    _json(client.put(assign, headers=sec, json=payload))
    _json(client.put(assign, headers=sec, json={"class_id": first["id"]}), 409)
    assert not _json(client.get(QUEUE, headers=sec))
    assert _json(client.get(url, headers=other))["class_id"] == second["id"]
    _json(client.get(url, headers=mentor), 403)
    _json(client.get(url, headers=sec), 403)


def test_rotate_remove_transfer_and_history(s0_client, s0_db):
    client = s0_client
    student, account = login(client, "stu_zhang")
    li, _ = login(client, "stu_li")
    mentor, _ = login(client, "mentor_chen")
    other = second_mentor(s0_db)
    sec, _ = login(client, "sec_lin")
    group = _class(client, mentor)
    base = f"{API}/classes/{group['id']}"
    rotate = base + "/reset-invite"
    remove = base + "/members/" + account["id"]
    for actor in (other, student, sec):
        _json(client.post(rotate, headers=actor), 403)
        _json(client.delete(remove, headers=actor), 403)
    fresh = _json(client.post(rotate, headers=mentor))
    _json(_join(client, li, group), 404)
    _json(_join(client, student, fresh))
    public = _publish(client, sec, _task(client, sec))
    ws = _json(_claim(client, student, public), 201)
    uploaded = _upload(client, student, ws, "invalid.pdf", b"invalid")
    _analysis(client, student, ws, uploaded)
    url = f"{API}/workspaces/{ws['id']}"
    detail = f"{url}/versions/{uploaded['version_id']}"
    original = _json(client.get(detail, headers=mentor))
    targeted = _publish(client, sec, _task(client, sec, targets=[group["id"]]))
    limited = _json(_claim(client, student, targeted), 201)
    replacement = _class(client, other)
    _json(_join(client, student, replacement))
    _json(client.get(detail, headers=other), 403)
    _json(client.delete(remove, headers=mentor))
    _json(client.delete(remove, headers=mentor), 404)
    _json(client.get(detail, headers=mentor), 403)
    _json(client.get(url, headers=mentor), 403)
    assert _json(client.get(detail, headers=other)) == original
    assert _json(client.get(url, headers=student))["class_id"] == replacement["id"]
    limited_url = f"{API}/workspaces/{limited['id']}"
    assert _json(client.get(limited_url, headers=student))["class_id"] is None
    _json(client.get(limited_url, headers=other), 403)
    _json(client.get(limited_url, headers=mentor), 403)
    with s0_db() as db:
        archived = db.execute(text("SELECT class_id, mentor_id, reviewer_id FROM guidance_history")).all()
        assert len(archived) == 2
        for previous in archived:
            assert UUID(str(previous.class_id)) == UUID(group["id"])
            assert UUID(str(previous.mentor_id)) == UUID(str(previous.reviewer_id)) == UUID(group["mentor_id"])


def test_independent_reviewer_preserved(s0_client, s0_db):
    client = s0_client
    student, _ = login(client, "stu_zhang")
    mentor, _ = login(client, "mentor_chen")
    sec, _ = login(client, "sec_lin")
    other = second_mentor(s0_db)
    reviewer = _json(client.get(f"{API}/auth/me", headers=other))
    ws = _json(_claim(client, student, _publish(client, sec, _task(client, sec))), 201)
    with s0_db.begin() as db:
        db.get(PaperWorkspace, UUID(ws["id"])).reviewer_id = UUID(reviewer["id"])
    group = _class(client, mentor)
    _json(_join(client, student, group))
    url = f"{API}/workspaces/{ws['id']}"
    _json(client.get(url, headers=mentor), 403)
    _json(client.put(f"{QUEUE}/{ws['id']}", headers=sec, json={"class_id": group["id"]}))
    assert _json(client.get(url, headers=mentor))["reviewer_id"] == reviewer["id"]


@pytest.mark.parametrize("status", ["closed", "completed"])
def test_a_student_can_change_mentor_after_the_deadline(s0_client, s0_db, status):
    client = s0_client
    student, account = login(client, "stu_zhang")
    mentor, _ = login(client, "mentor_chen")
    other, third = second_mentor(s0_db), second_mentor(s0_db, "mentor_third")
    sec, _ = login(client, "sec_lin")
    group = _class(client, mentor)
    _json(_join(client, student, group))
    task = _publish(client, sec, _task(client, sec))
    ws = _json(_claim(client, student, task), 201)
    url = f"{API}/workspaces/{ws['id']}"
    with s0_db.begin() as db:
        db.get(PaperTask, UUID(task["id"])).status = status
    _json(client.delete(f"{API}/classes/{group['id']}/members/{account['id']}", headers=mentor))
    _json(client.get(url, headers=mentor), 403)
    waiting, = _json(client.get(QUEUE, headers=sec))
    assert waiting["workspace_id"] == ws["id"] and waiting["candidates"] == []
    assert "sec:pending-guidance" in {item["id"] for item in _json(client.get(f"{API}/todos", headers=sec))["items"]}

    # One class settles it. When there are two, the secretary chooses, as before the deadline.
    replacement = _class(client, other, "乙班")
    _json(_join(client, student, replacement))
    assert _json(client.get(url, headers=other))["class_id"] == replacement["id"]
    assert _json(client.get(QUEUE, headers=sec)) == []
    chosen = _class(client, third, "丙班")
    _json(_join(client, student, group))
    _json(_join(client, student, chosen))
    _json(client.delete(f"{API}/classes/{replacement['id']}/members/{account['id']}", headers=other))
    waiting, = _json(client.get(QUEUE, headers=sec))
    assert {item["id"] for item in waiting["candidates"]} == {group["id"], chosen["id"]}
    _json(client.put(f"{QUEUE}/{ws['id']}", headers=sec, json={"class_id": chosen["id"]}))
    assert _json(client.get(url, headers=third))["class_id"] == chosen["id"]


def test_an_archived_task_asks_nobody_for_a_mentor(s0_client, s0_db):
    client = s0_client
    student, _ = login(client, "stu_zhang")
    sec, _ = login(client, "sec_lin")
    task = _publish(client, sec, _task(client, sec))
    _json(_claim(client, student, task), 201)
    assert len(_json(client.get(QUEUE, headers=sec))) == 1
    with s0_db.begin() as db:
        db.get(PaperTask, UUID(task["id"])).status = "archived"
    assert _json(client.get(QUEUE, headers=sec)) == []


def test_two_requests_at_once_make_one_class(s0_client):
    mentor, _ = login(s0_client, "mentor_chen")
    with ThreadPoolExecutor(2) as pool:
        answers = list(pool.map(lambda name: s0_client.post(f"{API}/classes", headers=mentor, json={"name": name}), ("甲班", "乙班")))
    assert sorted(answer.status_code for answer in answers) == [201, 409]
    assert len(_json(s0_client.get(f"{API}/classes", headers=mentor))) == 1


def test_board_of_a_task_for_every_class_lists_who_has_not_claimed(s0_client, s0_db):
    client = s0_client
    zhang, _ = login(client, "stu_zhang")
    li, account = login(client, "stu_li")
    mentor, _ = login(client, "mentor_chen")
    other = second_mentor(s0_db)
    sec, _ = login(client, "sec_lin")
    first, second = _class(client, mentor), _class(client, other, "乙班")
    for who, group in ((zhang, first), (li, first), (li, second)):
        _json(_join(client, who, group))
    task = _publish(client, sec, _task(client, sec))
    _json(_claim(client, zhang, task), 201)
    board = f"{API}/tasks/{task['id']}/dashboard"
    rows = {row["student_name"]: row for row in _json(client.get(board, headers=sec))["rows"]}
    assert {name: row["submission_status"] for name, row in rows.items()} == {"张明": "not_submitted", "李华": "unclaimed"}
    assert rows["李华"]["class_name"] == first["name"]  # Counted once, though the student is in two classes.
    left, = _json(client.get(board, headers=sec, params={"stage": "unclaimed"}))["rows"]
    assert left["student_id"] == account["id"]
    exported = client.get(f"{board}/export", headers=sec, params={"format": "csv"})
    assert exported.text.count("未认领") == 1
