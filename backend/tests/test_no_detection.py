"""The platform works without detection runs, and data left by earlier detection releases stays exactly as it was."""
import ast
from hashlib import sha256
import json
from pathlib import Path
import re
from uuid import UUID

from alembic import command
from alembic.config import Config
import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError

from app.db.models import (
    CheckRun, CheckViolation, FormalSubmission, Issue, IssueEvent, Paper, PaperVersion, PaperWorkspace, User,
)
from app.modules.reviews import blind
from app.modules.workspaces import analysis
from app.modules.workspaces.analysis import gc_unreferenced_documents
from app.parsers.entry import ParseResult, can_open, parse_paper
from tests.fixtures_generator import make_pku_docx, make_pku_pdf
from tests.test_s0_platform_core import forget_constraints, API, _actors_and_tasks, _analysis, _claim, _json, _upload, login
from tests.test_s4_polyglot_mongo_render import ARTIFACTS, real_mongo, s4_pg, s4_runtime  # noqa: F401

BACKEND_DIR = Path(__file__).resolve().parents[1]
OLD_TABLES = ("check_runs", "check_violations", "check_batches", "sealed_workspace_runs", "rule_items",
              "revision_sessions", "revision_feedbacks")
DETECTION_FIELD = re.compile(
    r"^(run_id|current_run_id|runs|rule_code|rule_count|rule_items|rules_payload|remaining|violations|rulebook_summary"
    r"|error_count|warning_count|compliance|needs_rejudge|pending_rejudge_count|auto_.*)$")
SCORES = {"topic": 88, "method": 90, "experiment": 85, "writing": 92}


def _imports(path):
    names = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            names.update(item.name for item in node.names)
        elif isinstance(node, ast.ImportFrom):
            names.update(f"{node.module}.{item.name}" for item in node.names)
    return names


def _detection_fields(value, path=""):
    if isinstance(value, list):
        return [hit for i, item in enumerate(value) for hit in _detection_fields(item, f"{path}[{i}]")]
    if isinstance(value, dict):
        return [f"{path}.{key}" for key in value if DETECTION_FIELD.match(key)] + [
            hit for key, item in value.items() for hit in _detection_fields(item, f"{path}.{key}")]
    return []


def _space(client):
    secretary, mentor, _, student, _, _, _, task, _ = _actors_and_tasks(client)
    space = _json(_claim(client, student, task), 201)
    return secretary, mentor, student, task, space, f"{API}/workspaces/{space['id']}"


def _confirm(client, student, url, version_id, status=200):
    plan = _json(client.get(f"{url}/submissions/preview", headers=student, params={"version_id": version_id}))
    return plan, _json(client.post(f"{url}/submissions", headers=student, json={
        "version_id": version_id, "confirmation": plan["confirmation"]}), status)


def _review(client, mentor, submission, verdict="approved"):
    return _json(client.post(f"{API}/submissions/{submission['id']}/review/submit", headers=mentor, json={
        "verdict": verdict, "ai_assisted": False, "scores": SCORES, "comment": "已阅读原件。", "excerpts": []}))


def _add_old_detection(sessions, store, version_id):
    """What a release with detection left behind for one version. No current code writes these rows."""
    with sessions.begin() as db:
        version = db.get(PaperVersion, UUID(version_id))
        workspace = db.get(PaperWorkspace, version.workspace_id)
        run = CheckRun(paper_id=version.paper_id, rule_set_id=db.scalar(text("SELECT id FROM rule_sets LIMIT 1")),
                       spec_snapshot_id=version.spec_snapshot_id, workspace_version_id=version.id, verdict="fail",
                       score=95, error_count=1, artifact_doc_id=f"artifact:{version.id}",
                       rulebook_summary=[{"rule_code": "FILE_NAME_PATTERN"}])
        db.add(run)
        db.flush()
        db.add(CheckViolation(check_run_id=run.id, rule_code="FILE_NAME_PATTERN", category="file", rule_name="文件命名",
                              severity="error", location={}, expected="规范", actual="不符", message="请修正"))
        db.flush()
        version.check_run_id, version.artifact_doc_id = run.id, run.artifact_doc_id
        anchor = {"version_id": str(version.id), "run_id": str(run.id), "paragraph_index": 0, "page": 1}
        auto = Issue(workspace_id=workspace.id, source="auto", automatic_key="FILE_NAME_PATTERN", remaining=1,
                     rule_code="FILE_NAME_PATTERN", title="文件命名", body="旧检测问题", category="file",
                     status="open", anchor=anchor)
        manual = Issue(workspace_id=workspace.id, source="manual", title="旧意见", body="检测时期写下的意见",
                       category="逻辑", status="open", anchor=anchor)
        db.add_all([auto, manual])
        db.flush()
        db.add(IssueEvent(issue_id=auto.id, version_id=version.id, run_id=run.id, automatic_run_id=run.id,
                          action="create", status="open", message="", remaining=1, anchor=anchor))
        db.add(IssueEvent(issue_id=manual.id, version_id=version.id, run_id=run.id, actor_id=workspace.mentor_id,
                          action="create", status="open", message="", anchor=anchor))
    store.db[ARTIFACTS].insert_one({"_id": run.artifact_doc_id, "version_id": version_id, "violations": [{"a": 1}]})
    return run.id, str(auto.id), str(manual.id)


def _old_data(sessions, store):
    with sessions() as db:
        rows = {name: db.execute(text(f"SELECT to_jsonb(t)::text FROM {name} t ORDER BY 1")).scalars().all()
                for name in OLD_TABLES}
    rows[ARTIFACTS] = list(store.db[ARTIFACTS].find({}, sort=[("_id", 1)]))
    return {name: (len(items), sha256(json.dumps(items, default=str).encode()).hexdigest()) for name, items in rows.items()}


def _migrate(sessions, step, revision):
    config = Config(BACKEND_DIR / "alembic.ini")
    with sessions.kw["bind"].begin() as connection:
        config.attributes["connection"] = connection
        getattr(command, step)(config, revision)


def test_parser_boundary_and_detection_code_is_gone():
    app = BACKEND_DIR / "app"
    assert not (app / "engine").exists() and not (app / "revisions").exists()
    forbidden = ("app.modules", "app.engine", "app.db")
    for path in (app / "parsers").rglob("*.py"):
        assert not [name for name in _imports(path) if name.startswith(forbidden)], path
    for path in app.rglob("*.py"):
        if path.name != "models.py":
            names = {name.rsplit(".", 1)[-1] for name in _imports(path)}
            assert not names & {"CheckRun", "CheckViolation", "CheckBatch", "RuleItem"}, path


def test_parse_result_only_describes_the_document(tmp_path):
    for path in (make_pku_docx(tmp_path), make_pku_pdf(tmp_path)):
        data, ext = path.read_bytes(), path.suffix[1:]
        result = parse_paper(file_name=path.name, file_ext=ext, file_bytes=data)
        assert set(result.model_dump()) == {"parse_status", "parse_error", "parsed_ir", "duration_ms"}
        assert result.parse_status == "success" and result.parsed_ir.paragraphs and can_open(data, ext)
        damaged = parse_paper(file_name=path.name, file_ext=ext, file_bytes=data[:200])
        assert damaged.parse_status == "failed" and damaged.parse_error and damaged.parsed_ir is None
        assert not can_open(data[:200], ext) and not can_open(b"", ext)
    with pytest.raises(ValueError):
        parse_paper(file_name="a.txt", file_ext="txt", file_bytes=b"x")


@pytest.mark.parametrize("state", ["pending", "running", "failed", "completed"])
@pytest.mark.parametrize("make", [make_pku_docx, make_pku_pdf], ids=["docx", "pdf"])
def test_same_original_can_be_submitted_in_every_parse_state(s4_runtime, tmp_path, monkeypatch, state, make):
    client, sessions, _ = s4_runtime
    _, mentor, student, _, space, url = _space(client)
    path = make(tmp_path)
    if state in {"pending", "running"}:
        monkeypatch.setattr(client.app.state.analysis_executor, "submit", lambda *_: None)
    elif state == "failed":
        monkeypatch.setattr(analysis, "parse_paper",
                            lambda **_: ParseResult(parse_status="failed", parse_error="版面过于复杂，未能读出段落"))
    version_id = _upload(client, student, space, path.name, path.read_bytes())["version_id"]
    if state == "running":
        with sessions.begin() as db:
            db.get(PaperVersion, UUID(version_id)).analysis_status = "running"
    elif state != "pending":
        detail = _analysis(client, student, space, {"version_id": version_id})
        assert detail["analysis_status"] == state
        assert (detail["parse_error"] == "版面过于复杂，未能读出段落") is (state == "failed")
    opinion = {"version_id": version_id, "paragraph_index": 0, "ai_assisted": False, "category": "逻辑", "title": "补充论证", "body": "请解释。"}
    _json(client.post(f"{url}/issues", headers=mentor, json=opinion), 201 if state == "completed" else 409)

    plan, submission = _confirm(client, student, url, version_id)
    assert not _detection_fields(plan) and submission["sha256"] == sha256(path.read_bytes()).hexdigest()
    original = client.get(f"{url}/submissions/{submission['id']}/original", headers=mentor)
    assert original.status_code == 200 and original.content == path.read_bytes()
    assert _json(client.get(f"{API}/review-queue/{submission['id']}", headers=mentor))["submission"]["id"] == submission["id"]
    assert _review(client, mentor, submission)["workspace_status"] == "reviewed"
    with sessions() as db:
        assert db.get(FormalSubmission, UUID(submission["id"])).run_id is None
        assert db.scalar(select(func.count(CheckRun.id))) == 0


def test_originals_that_cannot_be_used_are_refused(s4_runtime, tmp_path):
    client, sessions, _ = s4_runtime
    _, _, student, _, space, url = _space(client)
    good = make_pku_docx(tmp_path)

    def attempt(version_id, status):
        return _json(client.get(f"{url}/submissions/preview", headers=student, params={"version_id": version_id}), status)

    for name, data in (("损坏.docx", good.read_bytes()[:300]), ("损坏.pdf", b"%PDF-1.7 broken")):
        version = _upload(client, student, space, name, data)
        assert _analysis(client, student, space, version)["analysis_status"] == "failed"
        assert "无法打开" in attempt(version["version_id"], 409)["detail"]
        _json(client.post(f"{url}/submissions", headers=student, json={
            "version_id": version["version_id"], "confirmation": "0" * 64}), 409)

    version = _upload(client, student, space, good.name, good.read_bytes())
    _analysis(client, student, space, version)
    plan = attempt(version["version_id"], 200)
    with sessions() as db:
        stored = Path(db.get(Paper, db.get(PaperVersion, UUID(version["version_id"])).paper_id).storage_path)
    body = {"version_id": version["version_id"], "confirmation": plan["confirmation"]}
    stored.write_bytes(good.read_bytes() + b"x")
    attempt(version["version_id"], 503)
    _json(client.post(f"{url}/submissions", headers=student, json=body), 503)
    stored.unlink()
    attempt(version["version_id"], 503)
    _json(client.post(f"{url}/submissions", headers=student, json=body), 503)
    with sessions() as db:
        assert db.scalar(select(func.count(FormalSubmission.id))) == 0


def test_old_detection_data_is_ignored_and_untouched(s4_runtime, tmp_path):
    client, sessions, store = s4_runtime
    secretary, mentor, student, task, space, url = _space(client)
    path = make_pku_docx(tmp_path)
    old = _upload(client, student, space, path.name, path.read_bytes())["version_id"]
    _analysis(client, student, space, {"version_id": old})
    run_id, auto_id, manual_id = _add_old_detection(sessions, store, old)
    before = _old_data(sessions, store)
    assert all(before[name][0] == 1 for name in ("check_runs", "check_violations", "sealed_workspace_runs", ARTIFACTS))

    # Automatic issues are gone from every reader. Opinions of the same period are kept, without their run.
    issue, = _json(client.get(f"{url}/issues", headers=mentor))
    assert issue["id"] == manual_id and issue["anchor"]["version_id"] == old
    for actor, action in ((student, "comment"), (mentor, "close")):
        _json(client.post(f"{url}/issues/{auto_id}/events", headers=actor,
                          json={"version_id": old, "action": action, "message": "旧问题"}), 404)
    _json(client.post(f"{url}/issues/{manual_id}/events", headers=student,
                      json={"version_id": old, "action": "comment", "message": "已补充"}))

    current = _upload(client, student, space, "二稿.docx", path.read_bytes())["version_id"]
    _analysis(client, student, space, {"version_id": current})
    plan, first = _confirm(client, student, url, current)
    assert [item["id"] for item in plan["open_issues"]] == [manual_id]
    returned = _review(client, mentor, first, "revision_requested")
    assert returned["workspace_status"] == "revision_requested"
    # The old version itself can still be delivered, and its delivery does not refer to the old run.
    _, second = _confirm(client, student, url, old)
    assert _review(client, mentor, second)["workspace_status"] == "reviewed"

    readers = [(student, path) for path in (
        f"{url}/versions/{old}", url, f"{url}/issues", f"{url}/submissions", f"{url}/reviews", f"{API}/todos")]
    readers += [(mentor, path) for path in (f"{API}/review-queue", f"{API}/review-queue/{second['id']}", f"{API}/todos")]
    readers += [(secretary, path) for path in (
        f"{API}/tasks/{task['id']}/dashboard", f"{API}/tasks/{task['id']}/materials", f"{API}/spec-templates",
        f"{API}/todos", f"{API}/tasks/{task['id']}/spec-upgrades")]
    for actor, endpoint in readers:
        body = _json(client.get(endpoint, headers=actor))
        assert not _detection_fields(body), endpoint
        assert not re.search("自动检测|自动问题|重判|FILE_NAME_PATTERN", json.dumps(body, ensure_ascii=False)), endpoint
    assert not [name for name in blind.DOUBLE_BLIND_ALLOWED_FIELDS if DETECTION_FIELD.match(name)]

    gc_unreferenced_documents(sessions, store)
    assert _old_data(sessions, store) == before
    # The protection of old results still holds.
    for sql in ("UPDATE check_violations SET message='x'", "DELETE FROM check_violations", "DELETE FROM check_runs"):
        with pytest.raises(DBAPIError, match="immutable"), sessions.begin() as db:
            db.execute(text(sql))
    with sessions() as db:
        assert db.scalars(select(FormalSubmission.run_id)).all() == [None, None]
        assert db.get(CheckRun, run_id) is not None


def test_detection_optional_migration(s4_runtime, tmp_path):
    client, sessions, store = s4_runtime
    _, mentor, student, _, space, url = _space(client)
    path = make_pku_docx(tmp_path)
    version_id = _upload(client, student, space, path.name, path.read_bytes())["version_id"]
    _analysis(client, student, space, {"version_id": version_id})
    run_id, _, _ = _add_old_detection(sessions, store, version_id)
    before = _old_data(sessions, store)
    workspace_spec = UUID(space["active_spec_snapshot_id"])

    def nullable():
        with sessions() as db:
            return db.execute(text(
                "SELECT table_name, is_nullable FROM information_schema.columns WHERE column_name='run_id' AND "
                "table_schema=current_schema() AND table_name IN ('formal_submissions','issue_events') ORDER BY 1"
            )).all()

    with sessions.kw["bind"].begin() as connection:
        forget_constraints(connection)
    _migrate(sessions, "downgrade", "0015_blind_review_rounds")
    assert nullable() == [("formal_submissions", "NO"), ("issue_events", "NO")]
    _migrate(sessions, "upgrade", "0016_detection_optional")
    assert nullable() == [("formal_submissions", "YES"), ("issue_events", "YES")]
    assert _old_data(sessions, store) == before

    # A delivery frozen with a detection run blocks the upgrade and changes nothing.
    _migrate(sessions, "downgrade", "0015_blind_review_rounds")
    with sessions() as db, db.begin() as transaction:
        workspace, user = db.get(PaperWorkspace, UUID(space["id"])), db.scalar(select(User).limit(1))
        db.add(FormalSubmission(
            workspace_id=workspace.id, task_id=workspace.task_id, student_id=workspace.student_id, sequence=1,
            version_id=UUID(version_id), run_id=run_id, spec_snapshot_id=workspace_spec, confirmation="c" * 64,
            file_name=path.name, file_ext="docx", file_size=1, sha256="b" * 64, snapshot={}, submitted_by=user.id))
        db.flush()
        config = Config(BACKEND_DIR / "alembic.ini")
        config.attributes["connection"] = db.connection()
        with pytest.raises(DBAPIError, match="formal submissions exist"):
            command.upgrade(config, "0016_detection_optional")
        transaction.rollback()
    assert nullable() == [("formal_submissions", "NO"), ("issue_events", "NO")]

    # An opinion without a run, then a delivery without a run, each block the downgrade.
    _migrate(sessions, "upgrade", "head")
    _json(client.post(f"{url}/issues", headers=mentor, json={
        "version_id": version_id, "paragraph_index": 0, "ai_assisted": False, "category": "逻辑", "title": "补充论证", "body": "请解释。"}), 201)
    with pytest.raises(DBAPIError, match="without a detection run"):
        _migrate(sessions, "downgrade", "0015_blind_review_rounds")
    with sessions.begin() as db:
        db.execute(text("TRUNCATE issue_events, issues CASCADE"))
    _confirm(client, student, url, version_id)
    with pytest.raises(DBAPIError, match="without a detection run"):
        _migrate(sessions, "downgrade", "0015_blind_review_rounds")
    assert nullable() == [("formal_submissions", "YES"), ("issue_events", "YES")]
    assert _old_data(sessions, store) == before


def test_any_finished_version_can_be_parsed_again(s4_runtime, tmp_path):
    client, _, _ = s4_runtime
    _, mentor, student, _, space, url = _space(client)
    path = make_pku_pdf(tmp_path)
    first = _upload(client, student, space, path.name, path.read_bytes())
    _analysis(client, student, space, first)
    _json(client.post(f"{url}/versions/{first['version_id']}/reanalyze", headers=mentor), 403)
    again = _json(client.post(f"{url}/versions/{first['version_id']}/reanalyze", headers=student), 202)
    detail = _analysis(client, student, space, again)
    assert detail["version_no"] == 2 and detail["analysis_status"] == "completed"
