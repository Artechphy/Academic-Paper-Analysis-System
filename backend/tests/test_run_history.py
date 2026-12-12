"""Persist real reruns through the application API. Only the task upgrade is staged in SQL."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import func, select

from app.db.models import CheckRun, CheckViolation, Paper, PaperTask, PaperVersion, SpecSnapshot
from app.db.mongo_store import ARTIFACTS
from app.modules.workspaces.analysis import gc_unreferenced_documents
from tests.fixtures_generator import make_fjnu_pdf
from tests.test_s0_platform_core import _json, _upload, login
from tests.test_s4_polyglot_mongo_render import (
    _completed, _rich_docx, _version_url, _workspace, real_mongo, s4_pg, s4_runtime,
)


def upgrade_fixture(sessions, workspace):
    with sessions.begin() as db:
        task = db.get(PaperTask, UUID(workspace["task_id"]))
        previous = db.get(SpecSnapshot, task.active_spec_snapshot_id)
        fields = {key: deepcopy(getattr(previous, key)) for key in (
            "code", "degree_level", "name", "manual_checklist", "rules_payload")}
        fields["version"] = previous.version + ".1"
        fields["rules_payload"] = [rule for rule in fields["rules_payload"] if rule["rule_code"] == "FILE_NAME_PATTERN"]
        canonical = json.dumps(fields, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        new = SpecSnapshot(**fields, sha256=sha256(canonical.encode()).hexdigest(),
                           source_rule_set_id=previous.source_rule_set_id)
        db.add(new)
        db.flush()
        task.active_spec_snapshot_id = new.id
        return str(new.id)


@pytest.mark.parametrize("ext", ["docx", "pdf"])
def test_run_history(s4_runtime, tmp_path, ext):
    client, sessions, store = s4_runtime
    student, workspace = _workspace(client)
    data = _rich_docx()[0] if ext == "docx" else make_fjnu_pdf(tmp_path, violation="PAGE_SIZE_A4").read_bytes()
    version = _upload(client, student, workspace, "sample." + ext, data)
    url = _version_url(workspace, version)
    first = _completed(client, student, url)
    runs = url + "/runs"
    issues_url = url.split("/versions/")[0] + "/issues"
    before = _json(client.get(issues_url, headers=student))
    original, = _json(client.get(runs, headers=student))
    assert original["spec_snapshot_id"] == first["spec_snapshot_id"]
    old_url = runs + "/" + original["id"]
    old = _json(client.get(old_url, headers=student))
    assert old["violations"] == first["violations"]
    vid = UUID(version["version_id"])
    with sessions() as db:
        paper = db.get(Paper, db.get(PaperVersion, vid).paper_id)
        Path(paper.storage_path).unlink()  # No original bytes available for re-parsing.
    new_id = upgrade_fixture(sessions, workspace)
    for name in ("sec_lin", "mentor_chen", "stu_li"):
        outsider, _ = login(client, name)
        _json(client.get(old_url, headers=outsider), 403)
        _json(client.post(runs, headers=outsider), 403)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: _json(client.post(runs, headers=student)), range(2)))
    assert results[0]["id"] == results[1]["id"] != original["id"]
    assert results[0]["spec_snapshot_id"] == new_id
    assert len(_json(client.get(runs, headers=student))) == 2
    assert _json(client.get(old_url, headers=student)) == old
    current = _json(client.get(url, headers=student))
    assert current["spec_snapshot_id"] == new_id and current["run_id"] == results[0]["id"]
    after = _json(client.get(issues_url, headers=student))
    skipped = [i for i in before if i["rule_code"] != "FILE_NAME_PATTERN"]
    assert skipped and all(i in after for i in skipped)
    name, = [i for i in after if i["rule_code"] == "FILE_NAME_PATTERN"]
    assert [e["run_id"] for e in name["events"]] == [original["id"], results[0]["id"]]
    assert current["error_count"] == 1 and current["rulebook_summary"] != first["rulebook_summary"]
    assert current["id"] == first["id"] and current["version_no"] == 1
    assert gc_unreferenced_documents(sessions, store)[ARTIFACTS] == 0
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(PaperVersion)) == 1
        history = db.scalars(select(CheckRun).where(CheckRun.workspace_version_id == vid)).all()
        assert len(history) == 2
        for run in history:
            doc = store.db[ARTIFACTS].find_one({"_id": run.artifact_doc_id})
            assert doc["spec_snapshot_sha256"] == db.get(SpecSnapshot, run.spec_snapshot_id).sha256
            assert len(doc["violations"]) == run.error_count + run.warning_count
            assert run.rulebook_summary == doc["rulebook_entries"]
            assert _json(client.get(runs + "/" + str(run.id), headers=student))["artifact"]["digest"] == doc["digest"]
        dims = (CheckViolation.rule_code, CheckViolation.category, CheckViolation.severity)
        stats = db.execute(select(*dims, func.count().label("violation_count"),
                                  func.count(func.distinct(CheckRun.workspace_version_id)).label("affected_version_count"))
                           .join(CheckRun, CheckRun.id == CheckViolation.check_run_id)
                           .where(CheckRun.workspace_version_id == vid).group_by(*dims).order_by(*dims)).mappings()
        assert [dict(row) for row in stats] == store.aggregate_violation_stats([vid])


def test_late_evaluation_cannot_replace_current(s4_runtime, monkeypatch):
    from app.modules.workspaces import analysis
    from sqlalchemy.exc import IntegrityError

    client, sessions, store = s4_runtime
    student, workspace = _workspace(client)
    version = _upload(client, student, workspace, "draft.docx", _rich_docx()[0])
    url = _version_url(workspace, version)
    initial = _completed(client, student, url)
    upgrade_fixture(sessions, workspace)
    original = analysis.rejudge_version_from_mongo

    def finish_newer_first(*args):
        result = original(*args)
        # A further snapshot is installed while the old computation is running.
        monkeypatch.setattr(analysis, "rejudge_version_from_mongo", original)
        newest = upgrade_fixture(sessions, workspace)
        assert _json(client.post(url + "/runs", headers=student))["spec_snapshot_id"] == newest
        return result

    monkeypatch.setattr(analysis, "rejudge_version_from_mongo", finish_newer_first)
    _json(client.post(url + "/runs", headers=student), 409)
    current = _json(client.get(url, headers=student))
    assert current["run_id"] != initial["run_id"]
    assert current["run_id"] == _json(client.post(url + "/runs", headers=student))["id"]
    assert len(_json(client.get(url + "/runs", headers=student))) == 2
    with pytest.raises(IntegrityError, match="immutable"), sessions.begin() as db:
        db.get(CheckRun, UUID(initial["run_id"])).error_count += 1
    assert store.db[ARTIFACTS].count_documents({}) == 2


def test_committed_run_protection(s4_runtime):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import delete, update, text
    from sqlalchemy.exc import IntegrityError, DBAPIError

    client, sessions, store = s4_runtime
    student, workspace = _workspace(client)
    version = _upload(client, student, workspace, "draft.docx", _rich_docx()[0])
    url = _version_url(workspace, version)
    initial = _completed(client, student, url)
    run_id = UUID(initial["run_id"])
    upgrade_fixture(sessions, workspace)
    _json(client.post(url + "/runs", headers=student))
    for statement in (
        update(CheckViolation).where(CheckViolation.check_run_id == run_id).values(message="changed"),
        delete(CheckViolation).where(CheckViolation.check_run_id == run_id),
        delete(CheckRun).where(CheckRun.id == run_id),
    ):
        with sessions() as db:
            with pytest.raises(IntegrityError, match="immutable"):
                db.execute(statement)
    with sessions() as db:
        artifact_id = db.get(CheckRun, run_id).artifact_doc_id
    config = Config(Path(__file__).parents[1] / "alembic.ini")
    with pytest.raises(DBAPIError, match="issue history exists"), sessions.kw["bind"].begin() as conn:
        config.attributes["connection"] = conn
        command.downgrade(config, "0007_guidance_history")
    with pytest.raises(DBAPIError, match="historical evaluations exist"), sessions.kw["bind"].begin() as conn:
        # Isolate the older guard inside this disposable transaction. Its failure rolls back the truncate.
        conn.execute(text("TRUNCATE issue_events, issues"))
        config.attributes["connection"] = conn
        command.downgrade(config, "0007_guidance_history")
    with sessions() as db:
        assert db.scalar(text("SELECT count(*) FROM issue_events")) > 0
        assert db.scalar(text("SELECT count(*) FROM sealed_workspace_runs")) == 2
    store.db[ARTIFACTS].delete_one({"_id": artifact_id})
    _json(client.get(url + "/runs/" + str(run_id), headers=student), 503)
    assert _json(client.get(url, headers=student))["run_id"] != str(run_id)
