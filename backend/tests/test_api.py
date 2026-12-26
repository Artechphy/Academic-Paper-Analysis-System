"""Health check, removed endpoints, and checks shared by the API suites."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from uuid import uuid4

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import inspect, select

from app.db.models import RuleItem, RuleSet
from app.main import app

API = "/api/v1"
REMOVED = [
    ("GET", "/api/v1/rule-sets"),
    ("POST", "/api/v1/rule-sets"),
    ("GET", "/api/v1/rule-sets/{id}"),
    ("PATCH", "/api/v1/rule-items/{id}"),
    ("GET", "/api/v1/batches"),
    ("POST", "/api/v1/batches/check"),
    ("GET", "/api/v1/batches/{id}"),
    ("GET", "/api/v1/check-runs/{id}"),
    ("POST", "/api/v1/papers/{id}/recheck"),
    ("POST", "/api/v1/check-runs/{id}/revisions"),
    ("GET", "/api/v1/revisions/{id}"),
    ("PATCH", "/api/v1/revisions/{id}/paragraphs/0"),
    ("PATCH", "/api/v1/revisions/{id}/document-settings"),
    ("POST", "/api/v1/revisions/{id}/auto-fix"),
    ("POST", "/api/v1/revisions/{id}/export/annotated-pdf"),
    ("GET", "/api/v1/revisions/{id}/download/docx"),
    ("GET", "/api/v1/stats/overview"),
    ("GET", "/api/v2/workspaces/{id}/versions/{id}/runs"),
    ("POST", "/api/v2/workspaces/{id}/versions/{id}/runs"),
    ("GET", "/api/v2/workspaces/{id}/versions/{id}/runs/{id}"),
    ("POST", "/api/v2/tasks/{id}/rejudge"),
    ("PATCH", "/api/v2/spec-templates/{id}/rules/{id}"),
    ("POST", "/api/v2/workspaces/{id}/versions/{id}/docx-assistant"),
    ("GET", "/api/v2/workspaces/{id}/versions/{id}/docx-assistant/{id}"),
    ("POST", "/api/v2/workspaces/{id}/versions/{id}/docx-assistant/{id}/auto-fix"),
    ("PATCH", "/api/v2/workspaces/{id}/versions/{id}/docx-assistant/{id}/paragraphs/0"),
    ("GET", "/api/v2/workspaces/{id}/versions/{id}/docx-assistant/{id}/download"),
    ("POST", "/api/v2/workspaces/{id}/versions/{id}/docx-assistant/{id}/annotated-pdf"),
    ("POST", "/api/v2/workspaces/{id}/versions/{id}/docx-assistant/{id}/import-version"),
]


def _json(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


def test_health(client):
    assert _json(client.get(f"{API}/health")) == {"status": "ok", "database": "connected", "mongodb": "disabled"}


def test_removed_detection_endpoints_return_404(client):
    for method, path in REMOVED:
        _json(client.request(method, path.replace("{id}", str(uuid4()))), 404)
    paths = set(app.openapi()["paths"])
    assert {path for path in paths if path.startswith("/api/v1")} == {"/api/v1/health"}
    assert not [path for path in paths if any(word in path for word in ("docx-assistant", "rejudge", "/runs", "/rules"))]


def test_spacing_severity_migration_remembers_only_updated_builtin_version_rows(db_sessions):
    path = Path(__file__).resolve().parents[1] / "alembic/versions/0003_spacing_rule_severity.py"
    spec = spec_from_file_location("spacing_severity_migration", path)
    migration = module_from_spec(spec)
    spec.loader.exec_module(migration)
    with db_sessions.begin() as db:
        connection = db.connection()
        with Operations.context(MigrationContext.configure(connection)):
            if inspect(connection).has_table("spacing_rule_severity_0003"):
                migration.downgrade()
            builtin = db.scalar(select(RuleSet).where(RuleSet.code == "pku_master_2026"))
            # Templates are no longer seeded with rules. Databases of earlier releases still hold these rows.
            spacing, margins = [
                RuleItem(rule_set_id=builtin.id, rule_code=code, category="page", name="Test", description="Test",
                         severity=severity, applies_to="both")
                for code, severity in (("LINE_SPACING_MIN", "error"), ("PAGE_MARGINS", "warning"))
            ]
            db.add_all([spacing, margins])
            untouched = []
            for code, version in (("pku_master_2026", "2.0.0"), ("local_custom", "1.0.0")):
                future = RuleSet(id=uuid4(), code=code, version=version, name="Test")
                db.add(future)
                db.flush()
                rule = RuleItem(rule_set_id=future.id, rule_code="LINE_SPACING_MIN", category="page",
                                name="Test", description="Test", severity="error", applies_to="both")
                db.add(rule)
                untouched.append(rule)
            db.flush()

            migration.upgrade()
            db.expire_all()
            assert [rule.severity for rule in (spacing, margins, *untouched)] == ["warning", "warning", "error", "error"]
            migration.downgrade()
            db.expire_all()
            assert [rule.severity for rule in (spacing, margins, *untouched)] == ["error", "warning", "error", "error"]
