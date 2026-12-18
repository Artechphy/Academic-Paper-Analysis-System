"""Exercise the S0 contracts through the real router, parser and persistence layer."""

import ast
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
import json
from hashlib import sha256
from pathlib import Path
import time
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine, event, func, inspect, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import sessionmaker

from app import main
from app.config import Settings, settings
from app.db.models import (
    CheckRun, ClassMembership, Paper, PaperTask, PaperVersion, PaperWorkspace, RuleItem, RuleSet, SpecSnapshot, User,
)
from app.db.seed import FJNU_RULES_BY_CODE, seed_builtin_templates, seed_s0_demo_users
from app.db.session import get_db
from app.engine.subsystem import analyze_snapshot
from app.main import app
from app.modules.auth import security
from app.modules.auth.security import hash_password, issue_token
from app.services.paper_service import store_paper
from tests.conftest import _install_sqlite_schema
from tests.fixtures_generator import make_fjnu_docx, make_fjnu_pdf
from tests.test_api import _json

API = "/api/v2"
BACKEND_DIR = Path(__file__).resolve().parents[1]


@pytest.fixture
def s0_db(db_engine, tmp_path):
    if db_engine.dialect.name == "postgresql":
        engine = db_engine
    else:
        # File SQLite permits separate connections to committed rows in the worker thread.
        engine = create_engine(f"sqlite:///{tmp_path / 's0.sqlite'}")

        @event.listens_for(engine, "connect")
        def enable_foreign_keys(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")

        _install_sqlite_schema(engine)
    try:
        sessions = sessionmaker(bind=engine, expire_on_commit=False)
        with sessions.begin() as db:
            seed_builtin_templates(db)
            seed_s0_demo_users(db)
        yield sessions
    finally:
        if engine is not db_engine:
            engine.dispose()


@pytest.fixture
def s0_client(s0_db, tmp_path, monkeypatch):
    def database():
        with s0_db() as session:
            yield session

    monkeypatch.setattr(settings, "storage_dir", tmp_path / "papers")
    monkeypatch.setattr(settings, "mongo_enabled", False)
    monkeypatch.setattr(settings, "seed_demo_accounts", False)
    monkeypatch.setattr(settings, "s0_demo_password", "Demo@2026")
    monkeypatch.setattr(main, "SessionLocal", s0_db)
    monkeypatch.setitem(app.dependency_overrides, get_db, database)
    with TestClient(app) as client:
        yield client


def login(client, name):
    response = _json(client.post(f"{API}/auth/login", json={"username": name, "password": "Demo@2026"}))
    assert response["token_type"] == "bearer"
    return {"Authorization": "Bearer " + response["access_token"]}, response["user"]


def _class(client, headers, name="格式检查研讨班", **extra):
    return _json(client.post(f"{API}/classes", headers=headers, json={"name": name, **extra}), 201)


def _join(client, headers, group):
    return client.post(f"{API}/classes/join", headers=headers, json={"invite_code": group["invite_code"]})


def _task(client, secretary, *, targets=(), source=None):
    if source is None:
        templates = _json(client.get(f"{API}/spec-templates", headers=secretary))
        source = next(item["id"] for item in templates if item["code"] == "fjnu_master_2019")
    return _json(client.post(f"{API}/tasks", headers=secretary, json={
        "title": "论文格式检查", "degree_level": "master", "source_rule_set_id": source,
        "target_class_ids": list(targets), "submit_deadline": (datetime.now(UTC) + timedelta(days=7)).isoformat(),
    }), 201)


def _publish(client, secretary, task):
    return _json(client.post(f"{API}/tasks/{task['id']}/publish", headers=secretary))


def _claim(client, student, task):
    return client.post(f"{API}/tasks/{task['id']}/claim", headers=student)


def _upload(client, student, workspace, name, data, status=202):
    return _json(client.post(f"{API}/workspaces/{workspace['id']}/versions", headers=student,
                             files={"file": (name, data)}, data={"note": "V2 原稿"}), status)


def _analysis(client, student, workspace, uploaded):
    url = f"{API}/workspaces/{workspace['id']}/versions/{uploaded['version_id']}"
    timeout = time.monotonic() + 15
    while time.monotonic() < timeout:
        detail = _json(client.get(url, headers=student))
        if detail["analysis_status"] in {"completed", "failed"}:
            return detail
        time.sleep(.03)
    pytest.fail("等待异步分析超时")


def test_snapshot_immutable_and_generic_templates(s0_client, s0_db, tmp_path):
    client = s0_client
    secretary, _ = login(client, "sec_lin")
    rule = {"rule_code": "PAGE_SIZE_A4", "category": "page", "name": "课程版式",
            "params": {"width_mm": 210, "height_mm": 297, "tolerance_mm": 2}}
    for degree in ("bachelor", "course"):
        template = _json(client.post(f"{API}/spec-templates", headers=secretary, json={
            "code": f"other_{degree}", "name": "自定义通用格式", "degree_level": degree, "rule_items": [rule],
        }), 201)
        assert template["degree_level"] == degree
    for bad_rules in ([], [rule | {"params": {"width_mm": True}}], [rule | {"rule_code": "UNKNOWN"}]):
        _json(client.post(f"{API}/spec-templates", headers=secretary, json={
            "code": "invalid", "name": "非法规则", "degree_level": "course", "rule_items": bad_rules,
        }), 422)
    task = _publish(client, secretary, _task(client, secretary, source=template["id"]))
    snapshot_id = task["active_spec_snapshot_id"]
    url = f"{API}/spec-snapshots/{snapshot_id}"
    initial = _json(client.get(url, headers=secretary))
    payload = {key: initial[key] for key in ("code", "version", "name", "degree_level", "manual_checklist", "rules_payload")}
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    assert initial["sha256"] == sha256(canonical).hexdigest()

    rule_id = template["rule_items"][0]["id"]
    rule_url = f"{API}/spec-templates/{template['id']}/rules/{rule_id}"
    _json(client.patch(rule_url, headers=secretary, json={"params": {"width_mm": "bad"}}), 422)
    changed = _json(client.patch(rule_url, headers=secretary, json={"params": {"width_mm": 220}}))
    assert changed["params"]["width_mm"] == 220
    assert _json(client.get(url, headers=secretary)) == initial
    with s0_db() as db:
        snapshot = db.get(SpecSnapshot, UUID(snapshot_id))
        assert snapshot.rules_payload[0]["params"]["width_mm"] == 210

    student, _ = login(client, "stu_zhang")
    space = _json(_claim(client, student, task), 201)
    # A real A4 file must be judged using the frozen width after the source template changes.
    path = make_fjnu_docx(tmp_path)
    result = _analysis(client, student, space, _upload(client, student, space, path.name, path.read_bytes()))
    assert result["verdict"] == "pass"
    with s0_db.begin() as db:
        version = db.get(PaperVersion, UUID(result["id"]))
        assert db.get(CheckRun, version.check_run_id).spec_snapshot_id == UUID(snapshot_id)
        db.delete(db.get(RuleItem, UUID(rule_id)))
    wrong_size = make_fjnu_docx(tmp_path, violation="PAGE_SIZE_A4")
    result = _analysis(client, student, space,
                       _upload(client, student, space, wrong_size.name, wrong_size.read_bytes()))
    assert result["analysis_status"] == "completed"
    assert {finding["rule_code"] for finding in result["violations"]} == {"PAGE_SIZE_A4"}


def test_independent_class_join_and_import(s0_client, s0_db):
    client = s0_client
    mentor, _ = login(client, "mentor_chen")
    secretary, _ = login(client, "sec_lin")
    student, account = login(client, "stu_zhang")
    assert _json(client.get(f"{API}/auth/me", headers=student)) == account
    assert _json(client.get(f"{API}/tasks", headers=secretary)) == []
    _json(client.post(f"{API}/classes", headers=student, json={"name": "越权"}), 403)
    group = _class(client, mentor)
    assert _json(_join(client, student, group))["member_count"] == 1
    _json(_join(client, student, group), 409)
    _json(_join(client, student, {"invite_code": "unknown"}), 404)
    expired = _class(client, mentor, "过期组", invite_expires_at=(datetime.now(UTC) - timedelta(days=1)).isoformat())
    _json(_join(client, student, expired), 422)
    url = f"{API}/classes/{group['id']}/members"
    _json(client.get(url, headers=student), 403)
    _json(client.post(f"{url}/import", headers=mentor, json={"students": [{"username": "bad"}]}), 422)
    valid = {"student_no": "20220102", "username": "stu_li", "display_name": "李华"}
    assert _json(client.post(f"{url}/import", headers=mentor, json={"students": [valid]}))["added_count"] == 1
    roster = "student_no,username,display_name\n20220102,stu_li,李华\n20220103,stu_new,新同学\n"
    result = _json(client.post(f"{url}/import", headers=mentor, files={"file": ("roster.csv", roster.encode())}))
    assert result == {"added_count": 1, "skipped_count": 1, "errors": []}
    assert [item["username"] for item in _json(client.get(url, headers=secretary))] == [
        "stu_zhang", "stu_li", "stu_new",
    ]
    _json(client.post(f"{API}/auth/login", json={"username": "stu_new", "password": "Demo@2026"}), 401)
    assert [item["id"] for item in _json(client.get(f"{API}/classes", headers=student))] == [group["id"]]
    with s0_db() as db:
        assert db.scalar(select(func.count()).select_from(ClassMembership)
                         .where(ClassMembership.class_id == UUID(group["id"]))) == 3


def _actors_and_tasks(client):
    secretary, _ = login(client, "sec_lin")
    mentor, mentor_user = login(client, "mentor_chen")
    zhang, zhang_user = login(client, "stu_zhang")
    li, _ = login(client, "stu_li")
    group = _class(client, mentor)
    _json(_join(client, zhang, group))
    targeted = _publish(client, secretary, _task(client, secretary, targets=[group["id"]]))
    public = _publish(client, secretary, _task(client, secretary))
    return secretary, mentor, mentor_user, zhang, zhang_user, li, group, targeted, public


def test_task_publish_and_discover(s0_client):
    client = s0_client
    secretary, mentor, _, zhang, _, li, _, targeted, public = _actors_and_tasks(client)
    draft = _task(client, secretary)
    _json(client.post(f"{API}/tasks/{draft['id']}/publish", headers=mentor), 403)
    _json(client.post(f"{API}/tasks/{public['id']}/publish", headers=secretary), 409)
    for headers, visible in ((zhang, {targeted["id"], public["id"]}), (li, {public["id"]})):
        assert {task["id"] for task in _json(client.get(f"{API}/tasks", headers=headers))} == visible
    _json(client.get(f"{API}/tasks/{targeted['id']}", headers=li), 403)
    _json(client.get(f"{API}/spec-snapshots/{targeted['active_spec_snapshot_id']}", headers=li), 403)


def test_claim_no_reentry(s0_client, s0_db):
    client = s0_client
    _, _, mentor_user, zhang, zhang_user, li, group, targeted, _ = _actors_and_tasks(client)
    _json(_claim(client, li, targeted), 403)
    workspace = _json(_claim(client, zhang, targeted), 201)
    assert workspace["class_id"] == group["id"] and workspace["mentor_id"] == mentor_user["id"]
    assert workspace["student_id"] == zhang_user["id"] and workspace["student_name"] == "张明"
    _json(_claim(client, zhang, targeted), 409)
    assert _json(client.get(f"{API}/tasks/{targeted['id']}", headers=zhang))["claimed_workspace_id"] == workspace["id"]
    with s0_db() as db:
        assert db.scalar(select(func.count()).select_from(PaperWorkspace)) == 1


def test_analyze_and_parse_error(s0_client, s0_db, tmp_path):
    client = s0_client
    secretary, _ = login(client, "sec_lin")
    student, _ = login(client, "stu_zhang")
    task = _publish(client, secretary, _task(client, secretary))
    workspace = _json(_claim(client, student, task), 201)
    _upload(client, student, workspace, "无效.txt", b"data", 422)
    _upload(client, student, workspace, "空白.pdf", b"", 422)

    for index, (make, violation, verdict) in enumerate([
        (make_fjnu_docx, None, "pass"), (make_fjnu_pdf, None, "pass"), (make_fjnu_docx, "BODY_TYPOGRAPHY", "fail"),
    ], 1):
        path = make(tmp_path, violation=violation)
        accepted = _upload(client, student, workspace, path.name, path.read_bytes())
        assert (accepted["analysis_status"], accepted["version_no"]) == ("pending", index)
        good = _analysis(client, student, workspace, accepted)
        assert (good["verdict"], good["analysis_status"]) == (verdict, "completed")
        assert bool(good["violations"]) == bool(good["rulebook_summary"]) == (verdict == "fail")
        assert any(paragraph["is_heading"] for paragraph in good["paragraphs"])
        assert set(good["paragraphs"][0]) == {
            "index", "section", "page_no", "text", "is_heading", "heading_level",
            "role", "object_kind", "annotatable", "normalized_bbox",
        }
        assert good["ir_summary"]
    retained_url = f"{API}/workspaces/{workspace['id']}/versions/{good['id']}"
    for index, ext in enumerate(("docx", "pdf"), 4):
        accepted = _upload(client, student, workspace, f"损坏.{ext}", b"invalid")
        failed = _analysis(client, student, workspace, accepted)
        assert (failed["version_no"], failed["analysis_status"], failed["verdict"]) == (index, "failed", "error")
        assert failed["parse_error"] and not failed["paragraphs"]
        assert _json(client.get(retained_url, headers=student)) == good
    result = _json(client.get(f"{API}/workspaces/{workspace['id']}", headers=student))
    assert result["latest_valid_version_id"] == good["id"] and result["latest_version_no"] == 5
    with s0_db() as db:
        version = db.get(PaperVersion, UUID(good["id"]))
        run = db.get(CheckRun, version.check_run_id)
        assert run.workspace_version_id == version.id and run.spec_snapshot_id == version.spec_snapshot_id
        # Legacy anonymous routes cannot read or rejudge new private drafts by ID.
        _json(client.get(f"/api/v1/check-runs/{run.id}"), 404)
        _json(client.post(f"/api/v1/check-runs/{run.id}/revisions"), 404)
        _json(client.post(f"/api/v1/papers/{version.paper_id}/recheck", json={"rule_set_id": str(run.rule_set_id)}), 404)


def test_role_isolation(s0_client, s0_db, monkeypatch):
    client = s0_client
    secretary, mentor, _, zhang, user, li, group, targeted, public = _actors_and_tasks(client)
    workspace = _json(_claim(client, zhang, targeted), 201)
    other = _json(_claim(client, li, public), 201)
    uploaded = _upload(client, zhang, workspace, "损坏.pdf", b"invalid")
    _analysis(client, zhang, workspace, uploaded)
    url = f"{API}/workspaces/{workspace['id']}"
    detail = f"{url}/versions/{uploaded['version_id']}"
    for endpoint in (url, detail, f"{API}/classes", f"{API}/tasks"):
        _json(client.get(endpoint), 401)
    _json(client.get(url, headers={"Authorization": "Bearer x.y.z"}), 401)
    with monkeypatch.context() as patch:
        patch.setattr(settings, "jwt_ttl_seconds", -1)
        expired = issue_token(UUID(user["id"]))
    _json(client.get(url, headers={"Authorization": f"Bearer {expired}"}), 401)
    for headers in (secretary, li):
        _json(client.get(url, headers=headers), 403)
        _json(client.get(detail, headers=headers), 403)
    _json(client.get(f"{API}/workspaces", headers=secretary), 403)
    _json(client.get(detail, headers=mentor))
    _json(client.get(f"{API}/workspaces/{other['id']}", headers=mentor), 403)
    with s0_db.begin() as db:
        db.add(User(username="mentor_second", display_name="其他导师", role="mentor",
                    password_hash=hash_password("Demo@2026")))
    outsider, _ = login(client, "mentor_second")
    _json(client.get(detail, headers=outsider), 403)
    _json(client.get(f"{API}/classes/{group['id']}/members", headers=outsider), 403)
    _json(client.get(f"{API}/workspaces/{workspace['id']}/versions/{uuid4()}", headers=zhang), 404)


def test_analyzer_subsystem_boundary(tmp_path):
    forbidden_imports = {
        "app.modules.auth",
        "app.modules.tasks",
        "app.modules.workspaces",
        "app.modules.issues",
        "app.modules.reviews",
        "app.db.seed.FJNU_RULES_BY_CODE",
    }
    allowed_fields = {
        "file_name",
        "file_ext",
        "file_bytes",
        "parsed_ir",
        "parse_status",
        "parse_error",
        "spec_snapshot_rules",
        "verdict",
        "score",
        "error_count",
        "warning_count",
        "passed_rules_count",
        "skipped_rules_count",
        "duration_ms",
        "violations",
        "rulebook_entries",
    }
    for relative in ("app/engine/subsystem.py", "app/schemas/rules.py"):
        tree = ast.parse((BACKEND_DIR / relative).read_text())
        names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names.update(item.name for item in node.names)
            elif isinstance(node, ast.ImportFrom):
                names.update(f"{node.module}.{item.name}" for item in node.names)
            elif isinstance(node, ast.Name):
                assert node.id != "FJNU_RULES_BY_CODE"
        assert not any(name.startswith("app.modules.") or name in forbidden_imports for name in names)
    rules = [{"rule_code": "FILE_NAME_PATTERN", "name": "文件命名", "category": "file",
              "params": {"pattern": r"^\d+_.+\.docx$"}}]
    path = make_fjnu_docx(tmp_path)
    original = analyze_snapshot(file_name=path.name, file_ext="docx", file_bytes=path.read_bytes(),
                                spec_snapshot_rules=rules)
    checked = analyze_snapshot(file_name="bad.docx", file_ext="docx", parsed_ir=original.parsed_ir,
                               spec_snapshot_rules=rules)
    assert original.verdict == "pass" and checked.verdict == "fail"
    assert set(checked.model_dump()) <= allowed_fields
    with pytest.raises(ValueError, match="未注册"):
        analyze_snapshot(file_name="bad.docx", file_ext="docx", file_bytes=b"x",
                         spec_snapshot_rules=[{"rule_code": "UNKNOWN"}])
    failed = analyze_snapshot(file_name="bad.docx", file_ext="docx", file_bytes=b"x", spec_snapshot_rules=rules)
    assert failed.parse_status == "failed" and failed.verdict == "error" and failed.parse_error


def test_postgresql_s0_immutable_trigger_and_expand_round_trip(db_engine):
    if db_engine.dialect.name != "postgresql":
        pytest.skip("冻结验收需要 TEST_DATABASE_URL 指向真实 PostgreSQL")
    config = Config(BACKEND_DIR / "alembic.ini")
    sessions = sessionmaker(db_engine)
    with sessions.begin() as db:
        db.add(RuleSet(code="retain_on_rollback", version="1.0.0", name="本科模板", degree_level="bachelor"))
    with sessions() as db:
        snapshot = SpecSnapshot(code="sample", version="1.0.0", name="示例", degree_level="course",
                                rules_payload=[], sha256="1" * 64)
        db.add(snapshot)
        db.flush()
        for operation in ("UPDATE spec_snapshots SET name = 'modified' WHERE id = :id",
                          "DELETE FROM spec_snapshots WHERE id = :id"):
            with pytest.raises(IntegrityError, match="immutable"), db.begin_nested():
                db.execute(text(operation), {"id": snapshot.id})
        db.rollback()
    with db_engine.begin() as connection:
        config.attributes["connection"] = connection
        command.downgrade(config, "0003_spacing_rule_severity")
        assert not inspect(connection).has_table("users")
        assert connection.scalar(text("SELECT degree_level FROM rule_sets WHERE code = 'retain_on_rollback'")) == "bachelor"
        command.upgrade(config, "head")
        assert inspect(connection).has_table("paper_versions")
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == ScriptDirectory.from_config(config).get_current_head()


def test_s0_01_demo_accounts_and_worker_jwt_settings(monkeypatch):
    monkeypatch.delenv("SEED_DEMO_ACCOUNTS", raising=False)
    monkeypatch.delenv("AUTH_JWT_SECRET", raising=False)
    monkeypatch.delenv("APP_ENV", raising=False)
    first = Settings(_env_file=None)
    second = Settings(_env_file=None)
    assert first.seed_demo_accounts is False and not first.demo_accounts_enabled
    account = uuid4()
    monkeypatch.setattr(security, "settings", first)
    token = security.issue_token(account)
    monkeypatch.setattr(security, "settings", second)
    assert security.token_subject(token) == account

    monkeypatch.setenv("SEED_DEMO_ACCOUNTS", "true")
    assert Settings(_env_file=None).demo_accounts_enabled
    monkeypatch.setenv("APP_ENV", "production")
    with pytest.raises(ValidationError, match="AUTH_JWT_SECRET"):
        Settings(_env_file=None)
    monkeypatch.setenv("AUTH_JWT_SECRET", first.auth_jwt_secret)
    with pytest.raises(ValidationError, match="AUTH_JWT_SECRET"):
        Settings(_env_file=None)
    monkeypatch.setenv("AUTH_JWT_SECRET", f"test-external-secret-{uuid4().hex}")
    production = Settings(_env_file=None)
    monkeypatch.setattr(security, "settings", production)
    production_token = security.issue_token(account)
    monkeypatch.setattr(security, "settings", Settings(_env_file=None))
    assert security.token_subject(production_token) == account
    assert not production.demo_accounts_enabled
    assert first.legacy_v1_api_enabled
    assert not production.legacy_v1_api_enabled
    monkeypatch.setenv("ENABLE_LEGACY_V1_API", "true")
    assert Settings(_env_file=None).legacy_v1_api_enabled


def test_s0_02_task_template_rejects_legacy_patch(s0_client):
    secretary, _ = login(s0_client, "sec_lin")
    template = next(item for item in _json(s0_client.get(f"{API}/spec-templates", headers=secretary))
                    if item["code"] == "fjnu_master_2019")
    detail_url = f"{API}/spec-templates/{template['id']}"
    _json(s0_client.get(detail_url), 401)
    detail = _json(s0_client.get(detail_url, headers=secretary))
    assert detail["rule_count"] == len(detail["rule_items"]) == 21
    item = next(rule for rule in detail["rule_items"] if rule["rule_code"] == "PAGE_SIZE_A4")
    legacy_url = f"/api/v1/rule-items/{item['id']}"
    assert _json(s0_client.patch(legacy_url, json={"params": {"tolerance_mm": 1}}))["params"]["tolerance_mm"] == 1

    draft = _task(s0_client, secretary, source=template["id"])
    assert draft["status"] == "draft"
    blocked = _json(s0_client.patch(legacy_url, json={"params": {"tolerance_mm": 0}}), 403)
    assert "/api/v2/spec-templates/" in blocked["detail"]
    updated = _json(s0_client.get(detail_url, headers=secretary))
    assert next(rule for rule in updated["rule_items"] if rule["id"] == item["id"])["params"]["tolerance_mm"] == 1
    v2_url = f"{detail_url}/rules/{item['id']}"
    changed = _json(s0_client.patch(v2_url, headers=secretary, json={"params": {"tolerance_mm": 0}}))
    assert changed["params"]["tolerance_mm"] == 0


def test_production_disables_unauthenticated_legacy_v1_api(s0_client, monkeypatch):
    monkeypatch.setattr(main.settings, "app_env", "production")
    monkeypatch.setattr(main.settings, "enable_legacy_v1_api", None)
    assert s0_client.get("/api/v1/health").status_code == 200
    assert s0_client.get("/api/v1/rule-sets").status_code == 404
    assert s0_client.get("/api/v1/batches").status_code == 404
    assert s0_client.get("/api/v1/stats/overview").status_code == 404


def test_s0_03_postgresql_downgrade_protects_analyzed_drafts(db_engine, s0_client, tmp_path):
    if db_engine.dialect.name != "postgresql":
        pytest.skip("降级防护需要真实 PostgreSQL")
    secretary, _ = login(s0_client, "sec_lin")
    student, _ = login(s0_client, "stu_zhang")
    task = _publish(s0_client, secretary, _task(s0_client, secretary))
    workspace = _json(_claim(s0_client, student, task), 201)
    original = make_fjnu_docx(tmp_path)
    uploaded = _upload(s0_client, student, workspace, original.name, original.read_bytes())
    assert _analysis(s0_client, student, workspace, uploaded)["analysis_status"] == "completed"

    config = Config(BACKEND_DIR / "alembic.ini")
    with pytest.raises(DBAPIError, match="Cannot downgrade S0: platform data exists"), db_engine.begin() as conn:
        config.attributes["connection"] = conn
        command.downgrade(config, "0003_spacing_rule_severity")

    with db_engine.begin() as conn:
        assert conn.scalar(text("SELECT version_num FROM alembic_version")) == ScriptDirectory.from_config(config).get_current_head()
        run_id = conn.scalar(select(CheckRun.id).where(CheckRun.workspace_version_id == UUID(uploaded["version_id"])))
        assert run_id is not None
    _json(s0_client.get(f"/api/v1/check-runs/{run_id}"), 404)

    with db_engine.begin() as conn:
        # Roll back the seal before cleaning this disposable schema for the S0 downgrade.
        config.attributes["connection"] = conn
        command.downgrade(config, "0008_workspace_run_history")
        conn.execute(PaperVersion.__table__.update().values(check_run_id=None))
        conn.execute(CheckRun.__table__.delete().where(CheckRun.workspace_version_id.is_not(None)))
        for model in (PaperVersion, PaperWorkspace, PaperTask):
            conn.execute(model.__table__.delete())
        conn.exec_driver_sql("ALTER TABLE spec_snapshots DISABLE TRIGGER s0_spec_snapshots_immutable")
        conn.execute(SpecSnapshot.__table__.delete())
        config.attributes["connection"] = conn
        command.downgrade(config, "0003_spacing_rule_severity")
        assert conn.scalar(text("SELECT version_num FROM alembic_version")) == "0003_spacing_rule_severity"
        command.upgrade(config, "head")
        assert conn.scalar(text("SELECT version_num FROM alembic_version")) == ScriptDirectory.from_config(config).get_current_head()


def test_s0_04_scheduler_failure_preserves_previous_version(s0_client, tmp_path, monkeypatch):
    secretary, _ = login(s0_client, "sec_lin")
    student, _ = login(s0_client, "stu_zhang")
    task = _publish(s0_client, secretary, _task(s0_client, secretary))
    workspace = _json(_claim(s0_client, student, task), 201)
    original = make_fjnu_docx(tmp_path)
    upload = _upload(s0_client, student, workspace, original.name, original.read_bytes())
    assert _analysis(s0_client, student, workspace, upload)["analysis_status"] == "completed"
    stopped_executor = ThreadPoolExecutor(max_workers=1)
    stopped_executor.shutdown()
    monkeypatch.setattr(app.state, "analysis_executor", stopped_executor)
    error = _upload(s0_client, student, workspace, original.name, original.read_bytes(), 503)
    assert error["detail"] == "分析任务调度失败，请重新上传或稍后重试"
    current = _json(s0_client.get(f"{API}/workspaces/{workspace['id']}", headers=student))
    assert current["latest_valid_version_id"] == upload["version_id"]
    failed = current["versions"][1]
    assert failed["analysis_status"] == "failed"
    assert failed["verdict"] == "error"
    assert failed["parse_error"] == error["detail"]


def test_s0_04_lifespan_recovers_pending_running_and_missing_files(s0_client, s0_db, tmp_path):
    secretary, _ = login(s0_client, "sec_lin")
    student, student_user = login(s0_client, "stu_zhang")
    task = _publish(s0_client, secretary, _task(s0_client, secretary))
    workspace = _json(_claim(s0_client, student, task), 201)
    original = make_fjnu_docx(tmp_path)
    workspace_id = UUID(workspace["id"])
    pending, running, missing = uuid4(), uuid4(), uuid4()
    with s0_db.begin() as db:
        db.get(PaperWorkspace, workspace_id).latest_version_no = 3
        for number, (version_id, status) in enumerate(((pending, "pending"), (running, "running"),
                                                      (missing, "running")), 1):
            paper = store_paper(original.read_bytes(), original.name, version_id=version_id)
            if version_id == missing:
                Path(paper.storage_path).unlink()
            db.add(paper)
            db.flush()
            db.add(PaperVersion(id=version_id, version_no=number, workspace_id=workspace_id,
                                paper_id=paper.id, spec_snapshot_id=UUID(task["active_spec_snapshot_id"]),
                                analysis_status=status, uploaded_by=UUID(student_user["id"])))
    with TestClient(app) as restarted:
        for version_id in (pending, running):
            result = _analysis(restarted, student, workspace, {"version_id": version_id})
            assert result["analysis_status"] == "completed"
        error = _analysis(restarted, student, workspace, {"version_id": missing})
        assert error["analysis_status"] == "failed" and "文件缺失" in error["parse_error"]
        detail = _json(restarted.get(f"{API}/workspaces/{workspace_id}", headers=student))
        assert detail["latest_valid_version_id"] == str(running)
    with TestClient(app):
        pass
    with s0_db() as db:
        count = db.scalar(select(func.count()).select_from(CheckRun)
                          .where(CheckRun.workspace_version_id.in_((pending, running, missing))))
        assert count == 3


def _rule(code, **changes):
    seed = FJNU_RULES_BY_CODE[code]
    return {
        "rule_code": code, "name": seed.name, "category": seed.category,
        "params": seed.params | changes, "applies_to": seed.applies_to,
    }


def test_s0_05_rule_validation_and_optional_reference_group(s0_client, tmp_path):
    secretary, _ = login(s0_client, "sec_lin")
    student, _ = login(s0_client, "stu_zhang")

    def create(rule, status, code="audit_rule"):
        return _json(s0_client.post(f"{API}/spec-templates", headers=secretary, json={
            "code": code, "name": "审计用规范", "rule_items": [rule],
        }), status)

    for rule in (
        _rule("PAGE_SIZE_A4", width_mm=-1), _rule("PAGE_SIZE_A4", height_mm=0),
        _rule("PAGE_SIZE_A4", tolerance_mm=-1), _rule("PAGE_MARGINS", left_mm=-1),
        _rule("LINE_SPACING_MIN", min_pt=0), _rule("COVER_ELEMENTS", title_cn_style={"font_size_pt": -1}),
        _rule("WORD_COUNT_REQUIREMENTS", intro_min_chinese_chars=-1),
        _rule("ABSTRACT_CONTENT_RULES", keyword_min_count=0),
        _rule("FILE_NAME_PATTERN", pattern="a" * 257), _rule("FILE_NAME_PATTERN", pattern="(a+)+"),
        _rule("FILE_NAME_PATTERN", pattern="(?:(.+))+"),
    ):
        create(rule, 422)

    header = _rule("HEADER_FORMAT")
    del header["params"]["pdf_fields"]
    create(header, 422)
    header["applies_to"] = "docx"
    docx_template = create(header, 201, "docx_header")
    _publish(s0_client, secretary, _task(s0_client, secretary, source=docx_template["id"]))

    path = make_fjnu_docx(tmp_path)
    header_result = analyze_snapshot(file_name=path.name, file_ext="docx", file_bytes=path.read_bytes(),
                                     spec_snapshot_rules=[header])
    assert header_result.parse_status == "success"
    # The first alternative's capture does not participate for the first reference ([1]).
    reference = _rule("REFERENCE_GBT7714", number_pattern=r"^(?:\[(9)\]|\[\d+\])")
    template = create(reference, 201, "optional_reference")
    task = _publish(s0_client, secretary, _task(s0_client, secretary, source=template["id"]))
    workspace = _json(_claim(s0_client, student, task), 201)
    result = _analysis(s0_client, student, workspace, _upload(s0_client, student, workspace, path.name, path.read_bytes()))
    assert result["analysis_status"] == "completed" and result["verdict"] == "fail"
    assert any(item["rule_code"] == "REFERENCE_GBT7714" and "未识别" in item["actual"]
               for item in result["violations"])


def test_s0_06_upload_preflight_and_transaction_cleanup(s0_client, s0_db, tmp_path):
    secretary, _ = login(s0_client, "sec_lin")
    student, _ = login(s0_client, "stu_zhang")
    task = _publish(s0_client, secretary, _task(s0_client, secretary))
    workspace = _json(_claim(s0_client, student, task), 201)
    workspace_url = f"{API}/workspaces/{workspace['id']}"
    _json(s0_client.get(f"{API}/workspaces", headers=secretary), 403)

    def fail_if_read():
        raise AssertionError("超限请求不应读取 multipart 正文")
        yield b""

    _json(s0_client.post(f"{workspace_url}/versions", content=fail_if_read(), headers=student | {
        "Content-Type": "multipart/form-data; boundary=not-read",
        "Content-Length": str(settings.s0_max_upload_bytes + 65537),
    }), 422)

    with s0_db.begin() as db:
        db.get(PaperTask, UUID(task["id"])).active_spec_snapshot_id = None
    original = make_fjnu_docx(tmp_path)
    data = original.read_bytes()
    _upload(s0_client, student, workspace, original.name, data, 409)
    assert not settings.storage_dir.exists()
    with s0_db.begin() as db:
        db.get(PaperTask, UUID(task["id"])).active_spec_snapshot_id = UUID(task["active_spec_snapshot_id"])

    first = _upload(s0_client, student, workspace, original.name, data)
    _analysis(s0_client, student, workspace, first)
    originals = {path for path in settings.storage_dir.rglob("*") if path.is_file()}
    assert len(originals) == 1
    with s0_db.begin() as db:
        # Cause a real unique-key rejection after a new draft and paper were written.
        db.get(PaperWorkspace, UUID(workspace["id"])).latest_version_no = 0
    with pytest.raises(IntegrityError, match="version_no|uq_paper_versions_workspace_no"):
        _upload(s0_client, student, workspace, original.name, data)
    with s0_db() as db:
        assert db.scalar(select(func.count()).select_from(Paper)) == 1
        assert db.scalar(select(func.count()).select_from(PaperVersion)) == 1
    assert {path for path in settings.storage_dir.rglob("*") if path.is_file()} == originals
    assert next(iter(originals)).read_bytes() == data
