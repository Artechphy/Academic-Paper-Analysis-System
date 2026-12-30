"""Constraints for agents, answers to opinions, AI-assistance marks and returned opinions."""
import json
from pathlib import Path
from uuid import UUID, uuid4

from alembic.config import Config
import pytest
from alembic import command
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.config import settings
from app.db.models import (
    CommentDraft, CommentImport, Issue, IssueEvent, PaperVersion, PaperWorkspace, SpecSnapshot, User,
)
from app.modules.workspaces.events import WorkspaceEventBroker
from tests.fixtures_generator import make_pku_docx
from tests.test_collaboration import _discussion
from tests.test_reviews import confirm, preview
from tests.test_s0_platform_core import (
    API, CONSTRAINTS, _actors_and_tasks, _analysis, _json, _publish, _task, _upload, forget_constraints,
)
from tests.test_s4_polyglot_mongo_render import real_mongo, s4_pg, s4_runtime  # noqa: F401
from tests.test_workspace_events import _pg_dsn_from_engine, _wait_broker_events

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _migrate(sessions, step, revision):
    config = Config(BACKEND_DIR / "alembic.ini")
    with sessions.kw["bind"].begin() as connection:
        config.attributes["connection"] = connection
        getattr(command, step)(config, revision)


class Space:
    """One student's workspace with a parsed first version."""

    def __init__(self, client, tmp_path):
        self.c = client
        self.issues, self.space, self.mentor, self.student, self.li, self.sec = _discussion(client)
        self.data = make_pku_docx(tmp_path).read_bytes()
        self.url = f"{API}/workspaces/{self.space['id']}"
        self.v1 = self.upload()

    def upload(self, **fields):
        uploaded = _upload(self.c, self.student, self.space, "论文.docx", self.data, **fields)
        return _analysis(self.c, self.student, self.space, uploaded)

    def post(self, status, *, omit=(), **fields):
        body = {"ai_assisted": "true", "note": "修改稿"} | fields
        for key in ("responses", "expected_issue_ids"):
            if key in body and not isinstance(body[key], str):
                body[key] = json.dumps(body[key])
        return _json(self.c.post(f"{self.url}/versions", headers=self.student, files={"file": ("二稿.docx", self.data)},
                                 data={key: value for key, value in body.items() if key not in omit}), status)

    def raise_opinion(self, title="补充论证", path="issues", actor=None, status=201, **extra):
        return _json(self.c.post(f"{self.url}/{path}", headers=actor or self.mentor, json={
            "version_id": self.v1["id"], "paragraph_index": 0, "category": "逻辑", "title": title, "body": "请解释。",
            "ai_assisted": False} | extra), status)

    def act(self, issue, action, version, message="", actor=None, status=200):
        return _json(self.c.post(f"{self.issues}/{issue['id']}/events", headers=actor or self.mentor, json={
            "version_id": version["id"], "action": action, "message": message}), status)

    def thread(self, issue):
        return next(item for item in _json(self.c.get(self.issues, headers=self.student)) if item["id"] == issue["id"])


def _answer(issue, resolution="changed", message="已补充第三章的论证。"):
    return {"issue_id": f"M-{issue['id']}", "resolution": resolution, "message": message}


def _state(sessions):
    with sessions() as db:
        return (db.scalar(select(func.count(PaperVersion.id))), db.scalar(select(func.count(IssueEvent.id))),
                db.scalars(select(Issue.status).order_by(Issue.id)).all(),
                db.scalars(select(PaperWorkspace.latest_version_no).order_by(PaperWorkspace.id)).all())


def test_agent_exchange_migration(s4_runtime, tmp_path):
    client, sessions, _ = s4_runtime
    at = Space(client, tmp_path)
    old = at.raise_opinion()
    with pytest.raises(DBAPIError, match="Cannot downgrade 0017"):
        _migrate(sessions, "downgrade", "0016_detection_optional")
    with sessions.kw["bind"].begin() as connection:
        forget_constraints(connection)
    _migrate(sessions, "downgrade", "0016_detection_optional")
    _migrate(sessions, "upgrade", "head")
    # Records older than the mark: a version is unknown, an opinion is not AI-assisted.
    assert _json(client.get(at.url, headers=at.student))["versions"][0]["ai_assisted"] is None
    assert at.thread(old)["ai_assisted"] is False
    workspace_id, version_id, issue_id = UUID(at.space["id"]), UUID(at.v1["id"]), UUID(old["id"])

    with sessions.begin() as db:
        mentor_id = db.scalar(select(User.id).where(User.username == "mentor_chen"))
        batch = CommentImport(workspace_id=workspace_id, version_id=version_id, mentor_id=mentor_id, file_name="意见.json",
                              sha256="a" * 64, format="json", item_count=2)
        db.add(batch)
        db.flush()
        batch_id = batch.id
        event_id = db.scalar(select(IssueEvent.id).where(IssueEvent.issue_id == issue_id))
        opinion = dict(import_id=batch_id, anchor={"excerpt": "原文"}, locate_status="located", title="标题", body="正文",
                       category="逻辑")
        reply = dict(import_id=batch_id, reply_to_issue_id=issue_id, body="回复")
        db.add_all([CommentDraft(seq=1, **opinion), CommentDraft(seq=2, **reply)])
    bad = [
        opinion | {"anchor": None}, opinion | {"title": None}, opinion | {"locate_status": "guess"},
        reply | {"title": "回复不带标题"}, reply | {"anchor": {}}, opinion | {"seq": 1},
        opinion | {"review_status": "approved"}, opinion | {"issue_id": issue_id}, opinion | {"review_status": "done"},
        opinion | {"review_status": "approved", "event_id": event_id},
        reply | {"review_status": "approved", "issue_id": issue_id},
        opinion | {"review_status": "approved", "issue_id": issue_id, "event_id": event_id},
    ]
    for number, row in enumerate(bad, 10):
        with pytest.raises(IntegrityError), sessions.begin() as db:
            db.add(CommentDraft(**{"seq": number} | row))
    with sessions.begin() as db:
        db.add(CommentDraft(seq=50, review_status="approved", issue_id=issue_id, **opinion))
        db.add(CommentDraft(seq=51, review_status="approved", event_id=event_id, **reply))
    for sql in ("UPDATE comment_imports SET file_name='x'", "DELETE FROM comment_imports"):
        with pytest.raises(DBAPIError, match="append-only"), sessions.begin() as db:
            db.execute(text(sql))
    with pytest.raises(IntegrityError, match="ck_issue_events_resolution"), sessions.begin() as db:
        db.add(IssueEvent(issue_id=issue_id, version_id=version_id, actor_id=mentor_id, action="comment", status="open",
                          message="", anchor={}, resolution="changed"))

    # Each kind of new record blocks the downgrade by itself.
    with pytest.raises(DBAPIError, match="Cannot downgrade 0017"):
        _migrate(sessions, "downgrade", "0016_detection_optional")
    with sessions.begin() as db:
        db.execute(text("TRUNCATE comment_drafts, comment_imports"))
        db.execute(text("UPDATE rule_sets SET agent_constraints='不改样式' WHERE is_default"))
    with pytest.raises(DBAPIError, match="Cannot downgrade 0017"):
        _migrate(sessions, "downgrade", "0016_detection_optional")
    with sessions.begin() as db:
        db.execute(text("UPDATE rule_sets SET agent_constraints=''"))
    at.upload()  # answers the opinion
    with pytest.raises(DBAPIError, match="Cannot downgrade 0017"):
        _migrate(sessions, "downgrade", "0016_detection_optional")
    with sessions.begin() as db:
        db.execute(text("TRUNCATE issue_events, issues CASCADE"))
    _migrate(sessions, "downgrade", "0016_detection_optional")
    _migrate(sessions, "upgrade", "head")


def test_constraints_confirmed(s4_runtime):
    client, sessions, _ = s4_runtime
    secretary, mentor, _, student, _, _, _, _, _ = _actors_and_tasks(client)
    draft = _task(client, secretary)
    publish = f"{API}/tasks/{draft['id']}/publish"
    invalid = [None, {}, {"agent_constraints": "只改文字"}, {"constraints_confirmed": True}]
    invalid += [CONSTRAINTS | change for change in (
        {"agent_constraints": " \n "}, {"agent_constraints": None}, {"agent_constraints": "字" * 10001},
        {"agent_constraints": "含\x00空字符"}, {"constraints_confirmed": False}, {"constraints_confirmed": "true"})]
    for body in invalid:
        _json(client.post(publish, headers=secretary, json=body), 422)
    tasks = _json(client.get(f"{API}/tasks", headers=secretary))
    assert next(item for item in tasks if item["id"] == draft["id"])["status"] == "draft"

    task = _publish(client, secretary, draft)
    snapshot_url = f"{API}/spec-snapshots/{task['active_spec_snapshot_id']}"
    first = _json(client.get(snapshot_url, headers=secretary))
    assert first["agent_constraints"] == CONSTRAINTS["agent_constraints"]
    with sessions() as db:
        row = db.get(SpecSnapshot, UUID(first["id"]))
        assert row.constraints_confirmed_at is not None
        assert db.get(User, row.constraints_confirmed_by).username == "sec_lin"
    with pytest.raises(DBAPIError, match="immutable"), sessions.begin() as db:
        db.execute(text("UPDATE spec_snapshots SET agent_constraints='改写'"))

    upgrades = f"{API}/tasks/{task['id']}/spec-upgrades"
    wanted = {"version": "1.1.0", "summary": "补充约束"}
    for body in invalid:
        _json(client.post(upgrades, headers=secretary, json=wanted | (body or {})), 422)
    _json(client.post(upgrades, headers=mentor, json=wanted | CONSTRAINTS), 403)
    upgraded = _json(client.post(upgrades, headers=secretary, json=wanted | {
        "agent_constraints": "只改文字，不改样式。\n引用须有出处。", "constraints_confirmed": True}), 201)
    assert upgraded["diff"]["constraints_added"] == ["引用须有出处。"]
    assert upgraded["diff"]["constraints_removed"] == ["不编造数字。"]
    assert upgraded["new_snapshot"]["sha256"] != first["sha256"]
    assert _json(client.get(snapshot_url, headers=secretary)) == first
    record, = _json(client.get(upgrades, headers=student))
    assert record["diff"] == upgraded["diff"]
    material = _json(client.get(f"{API}/tasks/{task['id']}/materials", headers=student))["snapshot"]
    assert material["agent_constraints"] == "只改文字，不改样式。\n引用须有出处。"

    # The template keeps a draft that a new template copies. Only confirmation puts it into force.
    source = _json(client.post(f"{API}/spec-templates", headers=secretary, json={
        "code": "with_constraints", "name": "带约束", "agent_constraints": "模板草稿", "source_rule_set_id": first["source_rule_set_id"]}), 201)
    copy = _json(client.post(f"{API}/spec-templates", headers=secretary, json={
        "code": "copied_constraints", "name": "沿用", "source_rule_set_id": source["id"]}), 201)
    assert copy["agent_constraints"] == "模板草稿"


def test_response_coverage(s4_runtime, tmp_path):
    client, sessions, _ = s4_runtime
    at = Space(client, tmp_path)
    assert at.v1["ai_assisted"] is False
    first, second, closed = (at.raise_opinion(title) for title in ("一", "二", "三"))
    at.act(closed, "close", at.v1)
    question = at.raise_opinion("学生提问", "questions", at.student)
    codes = [f"M-{first['id']}", f"M-{second['id']}"]
    both = [_answer(first), _answer(second, "not_changed", "数据来自公开年鉴，保留原表述。")]
    before = _state(sessions)

    at.post(422, omit=("ai_assisted",), responses=both, expected_issue_ids=codes)
    for changes in (
        {"responses": []}, {"responses": both[:1]}, {"responses": both + both[:1]}, {"responses": [both[0], both[0]]},
        {"responses": both + [_answer(closed)]}, {"responses": both + [_answer(question)]},
        {"responses": [both[0], _answer({"id": str(uuid4())})]},
        {"responses": [both[0], both[1] | {"message": "  "}]}, {"responses": [both[0], both[1] | {"message": "字" * 2001}]},
        {"responses": [both[0], both[1] | {"resolution": "done"}]}, {"responses": [both[0], both[1] | {"extra": 1}]},
        {"responses": [both[0], both[1] | {"issue_id": second["id"]}]}, {"responses": "不是 JSON"},
        {"responses": {"issue_id": codes[0]}}, {"responses": both, "expected_issue_ids": ["M-无效"]},
    ):
        at.post(422, **{"expected_issue_ids": codes} | changes)
    at.post(422, responses=both)  # the page has to say what it was showing
    assert _state(sessions) == before

    created = at.post(202, responses=both, expected_issue_ids=codes)
    v2 = _analysis(client, at.student, at.space, created)
    assert v2["ai_assisted"] is True
    done, kept = at.thread(first), at.thread(second)
    assert (done["status"], kept["status"], at.thread(closed)["status"]) == ("awaiting_review", "open", "closed")
    assert at.thread(question)["status"] == "open" and len(at.thread(question)["events"]) == 1
    for thread, answer in ((done, both[0]), (kept, both[1])):
        event = thread["events"][-1]
        assert (event["action"], event["resolution"], event["message"]) == ("respond", answer["resolution"], answer["message"])
        assert event["ai_assisted"] is True and event["version_id"] == v2["id"] and event["role"] == "student"

    # An opinion that awaits review still needs an answer. "Not changed" leaves it with the mentor.
    v3 = at.upload(ai_assisted="false")
    assert [at.thread(item)["status"] for item in (first, second)] == ["awaiting_review", "open"]
    assert v3["ai_assisted"] is False and at.thread(first)["events"][-1]["ai_assisted"] is False

    # Parsing the same original again needs no answers and keeps the mark of the version.
    count = len(at.thread(first)["events"])
    again = _json(client.post(f"{at.url}/versions/{v2['id']}/reanalyze", headers=at.student), 202)
    assert _analysis(client, at.student, at.space, again)["ai_assisted"] is True
    assert len(at.thread(first)["events"]) == count

    # Without unclosed opinions there is nothing to say.
    for item in (first, second):
        at.act(item, "close", v3)
    at.post(202)
    with sessions() as db:
        assert db.scalar(select(func.count(PaperVersion.id))) == 5


def test_upload_without_a_word_about_opinions(s4_runtime, tmp_path):
    """The pages no longer show opinions, so an old one must not keep a student from uploading or submitting."""
    client, _, _ = s4_runtime
    at = Space(client, tmp_path)
    opinion = at.raise_opinion()
    before = at.thread(opinion)
    v2 = _analysis(client, at.student, at.space, at.post(202))
    assert v2["version_no"] == 2 and at.thread(opinion) == before
    kinds = {item["kind"] for item in _json(client.get(f"{API}/todos", headers=at.student))["items"]}
    assert "submit_paper" in kinds


def test_response_atomic_with_version(s4_runtime, s4_pg, tmp_path):
    client, sessions, _ = s4_runtime
    at = Space(client, tmp_path)
    opinion = at.raise_opinion()
    codes, answers = [f"M-{opinion['id']}"], [_answer(opinion)]
    files = {path for path in settings.storage_dir.rglob("*") if path.is_file()}

    # A mentor raises another opinion, then closes the first, while the student is filling in the page.
    late = at.raise_opinion("后来的意见")
    before = _state(sessions)
    assert "刷新" in at.post(409, responses=answers, expected_issue_ids=codes)["detail"]
    at.act(late, "close", at.v1)
    at.act(opinion, "close", at.v1)
    after_close = _state(sessions)
    at.post(409, responses=answers, expected_issue_ids=codes)
    assert after_close[0] == before[0] == 1 and _state(sessions) == after_close
    at.act(opinion, "reopen", at.v1)

    broker = WorkspaceEventBroker(_pg_dsn_from_engine(s4_pg), buffer_size=64, subscriber_queue_size=32)
    broker.start()
    try:
        assert broker.wait_ready(timeout=5.0)
        with sessions.begin() as db:
            db.get(PaperWorkspace, UUID(at.space["id"])).latest_version_no = 0
        before = _state(sessions)
        with pytest.raises(IntegrityError):  # the version number already exists, so everything is undone
            at.post(202, responses=answers, expected_issue_ids=codes)
        assert _state(sessions) == before and at.thread(opinion)["status"] == "open"
        assert {path for path in settings.storage_dir.rglob("*") if path.is_file()} == files
        with sessions.begin() as db:
            db.get(PaperWorkspace, UUID(at.space["id"])).latest_version_no = 1
        created = at.post(202, responses=answers, expected_issue_ids=codes)
        _analysis(client, at.student, at.space, created)
        # Events of the undone upload would have come first.
        events = _wait_broker_events(broker, at.space["id"], 3)
        assert [(item["kind"], item["version_id"]) for item in events[:2]] == [
            ("version_uploaded", created["version_id"]), ("issue_event", created["version_id"])]
    finally:
        broker.close()


def test_mentor_returns_an_opinion(s4_runtime, tmp_path):
    client, _, _ = s4_runtime
    at = Space(client, tmp_path)
    opinion = at.raise_opinion()
    at.act(opinion, "return", at.v1, "还没到复核", status=409)
    code = f"M-{opinion['id']}"
    v2 = _analysis(client, at.student, at.space, at.post(202, responses=[_answer(opinion)], expected_issue_ids=[code]))

    def todos(actor, kind):
        return [item for item in _json(client.get(f"{API}/todos", headers=actor))["items"] if item["kind"] == kind]

    assert todos(at.mentor, "review_issue") and not todos(at.student, "fix_issues")
    at.act(opinion, "return", v2, "学生不能退回", actor=at.student, status=403)
    at.act(opinion, "return", v2, "", status=422)
    at.act(opinion, "return", v2, "   ", status=422)
    returned = at.act(opinion, "return", v2, "第二段仍没有依据。")
    assert returned["status"] == "open"
    assert (returned["events"][-1]["action"], returned["events"][-1]["message"]) == ("return", "第二段仍没有依据。")
    at.act(opinion, "return", v2, "重复退回", status=409)
    assert not todos(at.mentor, "review_issue") and todos(at.student, "fix_issues")
    at.act(opinion, "close", v2)
    at.act(opinion, "return", v2, "已关闭", status=409)


def test_ai_assisted_marks(s4_runtime, tmp_path):
    client, _, _ = s4_runtime
    at = Space(client, tmp_path)
    for path, actor in (("issues", at.mentor), ("questions", at.student)):
        for value in (None, "true", 1):
            at.raise_opinion(path=path, actor=actor, status=422, ai_assisted=value)
        thread = at.raise_opinion(path=path, actor=actor, ai_assisted=True)
        assert thread["ai_assisted"] is True and thread["events"][0]["ai_assisted"] is True

    submission = confirm(client, at.space, at.student, preview(client, at.space, at.student, at.v1))
    url = f"{API}/submissions/{submission['id']}/review"
    body = {"verdict": "revision_requested", "comment": "论证还需补充。", "create_issue": True,
            "scores": {"topic": 60, "method": 60, "experiment": 60, "writing": 60}}
    _json(client.put(f"{url}/draft", headers=at.mentor, json={k: v for k, v in body.items() if k != "create_issue"} | {"excerpts": []}))
    for change in ({}, {"ai_assisted": None}, {"ai_assisted": "true"}):
        _json(client.post(f"{url}/submit", headers=at.mentor, json=body | change), 422)
    _json(client.post(f"{url}/submit", headers=at.mentor, json=body | {"ai_assisted": True}))
    review, = _json(client.get(f"{at.url}/reviews", headers=at.student))
    assert review["ai_assisted"] is True
    raised = _json(client.get(at.issues, headers=at.student))
    auto = [item for item in raised if item["body"].startswith("论证还需补充。") or "终评" in item["title"]]
    assert auto and auto[0]["ai_assisted"] is True
    # The next upload has to answer the opinion raised by the verdict too.
    at.post(422, responses=[])
