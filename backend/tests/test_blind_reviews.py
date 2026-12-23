"""V2.1-S3 tests: 0015 migration round-trip, conflict-avoidance draw, and double-blind redaction/isolation."""

from __future__ import annotations

import ast
from datetime import UTC, datetime
import json
from pathlib import Path
from uuid import UUID, uuid4

from alembic import command
from alembic.config import Config
import pymupdf
import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import IntegrityError, DBAPIError
from sqlalchemy.orm import sessionmaker

from app.db.models import (
    FinalReview,
    FormalSubmission,
    GuidanceHistory,
    PaperWorkspace,
    ReviewAssignment,
    ReviewDrawAuditLog,
    ReviewRound,
    User,
)
from app.db.seed import seed_builtin_templates, seed_s0_demo_users
from app.modules.auth.security import hash_password, issue_token
from app.config import settings
from app.modules.reviews import blind
from app.modules.reviews.blind import DOUBLE_BLIND_FORBIDDEN_FIELDS
from tests.fixtures_generator import make_pku_pdf
from tests.test_s0_platform_core import (
    API, _analysis, _claim, _class, _join, _json, _publish, _task, _upload, login,
)
from tests.test_s4_polyglot_mongo_render import real_mongo, s4_pg, s4_runtime

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _make_mentor(db_sessions, username: str, display_name: str) -> tuple[dict[str, str], UUID]:
    with db_sessions.begin() as db:
        user = User(
            username=username,
            display_name=display_name,
            role="mentor",
            password_hash=hash_password("Demo@2026"),
        )
        db.add(user)
        db.flush()
        token = issue_token(user.id, user.auth_revision)
        return {"Authorization": f"Bearer {token}"}, user.id


def _make_pdf_with_identifying_metadata(tmp_dir: Path, name: str, *, author: str, title: str, creator: str) -> Path:
    base_pdf = make_pku_pdf(tmp_dir / name, violation="LINE_SPACING_MIN")
    doc = pymupdf.open(base_pdf)
    try:
        doc.set_metadata({
            "author": author,
            "title": title,
            "creator": creator,
            "producer": "ConfidentialProducer",
            "subject": author,
            "keywords": f"{author},{creator}",
        })
        doc.set_xml_metadata(
            f'<?xpacket begin="" id="W5M0MpCehiHzreSzNTczkc9d"?>'
            f'<x:xmpmeta xmlns:x="adobe:ns:meta/"><dc:creator>{author}</dc:creator></x:xmpmeta>'
            f'<?xpacket end="w"?>'
        )
        out = tmp_dir / f"{name}_meta.pdf"
        doc.save(out)
        return out
    finally:
        doc.close()


def _submit_version(client, student_headers, workspace_id: str, version_id: str) -> tuple[dict, dict]:
    preview = _json(
        client.get(
            f"{API}/workspaces/{workspace_id}/submissions/preview",
            headers=student_headers,
            params={"version_id": version_id},
        )
    )
    sub = _json(
        client.post(
            f"{API}/workspaces/{workspace_id}/submissions",
            headers=student_headers,
            json={"version_id": version_id, "confirmation": preview["confirmation"]},
        )
    )
    return preview, sub


def _walk_json(obj, path="$"):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield ("key", f"{path}.{k}", k)
            yield from _walk_json(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            yield from _walk_json(item, f"{path}[{idx}]")
    elif isinstance(obj, str):
        yield ("value", path, obj)


def test_blind_migration_and_v20_compat(s4_pg):
    """Verify 0014 <-> 0015 migration round-trip, v2.0 history preservation, and immutable audit triggers."""
    url = s4_pg.url
    schema = f"test_v21_s3_mig_{uuid4().hex[:12]}"
    admin = create_engine(url)
    try:
        with admin.begin() as conn:
            conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
        eng = create_engine(url, connect_args={"options": f"-csearch_path={schema}"})
        try:
            cfg = Config(BACKEND_DIR / "alembic.ini")

            # 1. Seed with the current models, go back to 0014_grace_and_task_audit, add a v2.0 submitted final review
            with eng.begin() as conn:
                cfg.attributes["connection"] = conn
                command.upgrade(cfg, "head")

            sessions = sessionmaker(bind=eng, expire_on_commit=False)
            with sessions.begin() as db:
                seed_builtin_templates(db)
                seed_s0_demo_users(db)
            with eng.begin() as conn:
                cfg.attributes["connection"] = conn
                command.downgrade(cfg, "0014_grace_and_task_audit")

            # Insert minimal v2.0 task/workspace/submission/final_review via SQL (schema is at 0014)
            ws_id = uuid4()
            task_id = uuid4()
            snap_id = uuid4()
            paper_id = uuid4()
            ver_id = uuid4()
            run_id = uuid4()
            sub_id = uuid4()
            rev_id = uuid4()
            with eng.begin() as conn:
                sec_id = conn.execute(text("SELECT id FROM users WHERE username = 'sec_lin'")).scalar_one()
                mentor_id = conn.execute(text("SELECT id FROM users WHERE username = 'mentor_chen'")).scalar_one()
                stu_id = conn.execute(text("SELECT id FROM users WHERE username = 'stu_zhang'")).scalar_one()
                rs_id = conn.execute(text("SELECT id FROM rule_sets LIMIT 1")).scalar_one()

                conn.execute(text("""
                    INSERT INTO spec_snapshots (id, source_rule_set_id, code, version, name, degree_level, rules_payload, manual_checklist, sha256, created_by)
                    VALUES (:id, :rs, 't', '1.0', 'snap', 'master', '[]'::jsonb, '[]'::jsonb, :sha, :by)
                """), {"id": snap_id, "rs": rs_id, "sha": "a" * 64, "by": sec_id})
                conn.execute(text("""
                    INSERT INTO paper_tasks (id, title, degree_level, status, source_rule_set_id, active_spec_snapshot_id, target_class_ids, submit_deadline, submission_policy, rubric_config, created_by)
                    VALUES (:id, 'v2.0历史任务', 'master', 'published', :rs, :snap, '[]'::jsonb, now() + interval '7 days', '{}'::jsonb, '[]'::jsonb, :by)
                """), {"id": task_id, "rs": rs_id, "snap": snap_id, "by": sec_id})
                conn.execute(text("""
                    INSERT INTO paper_workspaces (id, task_id, student_id, mentor_id, status, latest_version_no)
                    VALUES (:id, :tid, :sid, :mid, 'reviewed', 1)
                """), {"id": ws_id, "tid": task_id, "sid": stu_id, "mid": mentor_id})
                conn.execute(text("""
                    INSERT INTO papers (id, file_name, file_ext, file_size, sha256, storage_path, parse_status)
                    VALUES (:id, 'hist.pdf', 'pdf', 100, :sha, '/tmp/hist.pdf', 'success')
                """), {"id": paper_id, "sha": "b" * 64})
                conn.execute(text("""
                    INSERT INTO check_runs (id, paper_id, rule_set_id, spec_snapshot_id, verdict, score, error_count, warning_count, passed_rules_count, skipped_rules_count, duration_ms)
                    VALUES (:id, :pid, :rs, :snap, 'pass', 100, 0, 0, 1, 0, 10)
                """), {"id": run_id, "pid": paper_id, "rs": rs_id, "snap": snap_id})
                conn.execute(text("""
                    INSERT INTO paper_versions (id, workspace_id, version_no, paper_id, spec_snapshot_id, analysis_status, check_run_id, uploaded_by)
                    VALUES (:id, :ws, 1, :pid, :snap, 'completed', :run, :stu)
                """), {"id": ver_id, "ws": ws_id, "pid": paper_id, "snap": snap_id, "run": run_id, "stu": stu_id})
                conn.execute(text("""
                    INSERT INTO formal_submissions (id, workspace_id, task_id, student_id, sequence, version_id, run_id, spec_snapshot_id, confirmation, file_name, file_ext, file_size, sha256, snapshot, submitted_by)
                    VALUES (:id, :ws, :tid, :stu, 1, :ver, :run, :snap, :conf, 'hist.pdf', 'pdf', 100, :sha, '{}'::jsonb, :stu)
                """), {"id": sub_id, "ws": ws_id, "tid": task_id, "stu": stu_id, "ver": ver_id, "run": run_id, "snap": snap_id, "conf": "c" * 64, "sha": "b" * 64})
                conn.execute(text("""
                    INSERT INTO final_reviews (id, workspace_id, task_id, submission_id, reviewer_id, status, verdict, scores, weighted_score, comment, submitted_at)
                    VALUES (:id, :ws, :tid, :sub, :mid, 'submitted', 'approved', '{"topic": 90}'::jsonb, 90.00, 'v2.0历史终评保留', now())
                """), {"id": rev_id, "ws": ws_id, "tid": task_id, "sub": sub_id, "mid": mentor_id})

            # 2. Upgrade 0014 -> 0015: verify v2.0 historical final_review is 100% preserved
            with eng.begin() as conn:
                cfg.attributes["connection"] = conn
                command.upgrade(cfg, "0015_blind_review_rounds")

            with eng.connect() as conn:
                row = conn.execute(
                    text("SELECT round_no, assignment_id, status, verdict, comment FROM final_reviews WHERE id = :id"),
                    {"id": rev_id},
                ).one()
                assert row.round_no == 1
                assert row.assignment_id is None
                assert row.status == "submitted"
                assert row.verdict == "approved"
                assert row.comment == "v2.0历史终评保留"

            # 3. Clean round-trip 0015 -> 0014 -> 0015 while v2.0 historical final_review exists!
            with eng.begin() as conn:
                cfg.attributes["connection"] = conn
                command.downgrade(cfg, "0014_grace_and_task_audit")
            with eng.begin() as conn:
                cfg.attributes["connection"] = conn
                command.upgrade(cfg, "0015_blind_review_rounds")

            # 4. Verify multi-reviewer final_reviews on the SAME submission_id + immutable audit trigger (23514)
            second_reviewer_id = uuid4()
            round_id = uuid4()
            assign_id = uuid4()
            audit_id = uuid4()
            with eng.begin() as conn:
                conn.execute(text("""
                    INSERT INTO users (id, username, display_name, role, password_hash)
                    VALUES (:id, 'mentor_mig_2', '迁移测试评委', 'mentor', :pw)
                """), {"id": second_reviewer_id, "pw": hash_password("Demo@2026")})
                conn.execute(text("""
                    INSERT INTO review_rounds (id, task_id, round_no, mode, reviewers_per_paper, draw_seed, status, created_by)
                    VALUES (:id, :tid, 2, 'double_blind', 2, 'mig-seed', 'locked', :by)
                """), {"id": round_id, "tid": task_id, "by": sec_id})
                conn.execute(text("""
                    INSERT INTO review_assignments (id, round_id, task_id, workspace_id, submission_id, reviewer_id, blind_code, status, assigned_by)
                    VALUES (:id, :rid, :tid, :ws, :sub, :rev, 'R2-0001', 'submitted', :by)
                """), {"id": assign_id, "rid": round_id, "tid": task_id, "ws": ws_id, "sub": sub_id, "rev": second_reviewer_id, "by": sec_id})
                conn.execute(text("""
                    INSERT INTO final_reviews (id, workspace_id, task_id, submission_id, reviewer_id, round_no, assignment_id, status, verdict, scores, weighted_score, comment, submitted_at)
                    VALUES (:id, :ws, :tid, :sub, :rev, 2, :aid, 'submitted', 'approved', '{"topic": 88}'::jsonb, 88.00, '盲审第二评委', now())
                """), {"id": uuid4(), "ws": ws_id, "tid": task_id, "sub": sub_id, "rev": second_reviewer_id, "aid": assign_id})
                conn.execute(text("""
                    INSERT INTO review_draw_audit_logs (id, task_id, round_id, assignment_id, actor_id, action, reason, details)
                    VALUES (:id, :tid, :rid, :aid, :by, 'lock_draw', '', '{}'::jsonb)
                """), {"id": audit_id, "tid": task_id, "rid": round_id, "aid": assign_id, "by": sec_id})

            # Immutable review_draw_audit_logs trigger rejects UPDATE & DELETE with SQLSTATE 23514
            for sql in (
                "UPDATE review_draw_audit_logs SET reason = 'tamper' WHERE id = :id",
                "DELETE FROM review_draw_audit_logs WHERE id = :id",
            ):
                with pytest.raises(DBAPIError) as exc_info:
                    with eng.begin() as conn:
                        conn.execute(text(sql), {"id": audit_id})
                assert getattr(exc_info.value.orig, "sqlstate", None) == "23514"

            # Immutable submitted final_reviews trigger still rejects UPDATE & DELETE with 23514
            with pytest.raises(DBAPIError) as exc_info:
                with eng.begin() as conn:
                    conn.execute(text("UPDATE final_reviews SET comment = 'tamper' WHERE id = :id"), {"id": rev_id})
            assert getattr(exc_info.value.orig, "sqlstate", None) == "23514"

            # Downgrade blocked safely while blind review data exists
            with pytest.raises(DBAPIError):
                with eng.begin() as conn:
                    cfg.attributes["connection"] = conn
                    command.downgrade(cfg, "0014_grace_and_task_audit")
        finally:
            eng.dispose()
    finally:
        with admin.begin() as conn:
            conn.exec_driver_sql(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        admin.dispose()


def test_blind_draw_conflict_avoidance(s4_runtime, tmp_path):
    """Verify DTO import boundary, 4 hard-avoidance constraints (incl. guidance_history), determinism, unsolvable 409, recuse & reassign."""
    # 1. Static DTO forbidden_imports check
    forbidden_imports = ("app.modules.issues.router", "app.modules.workspaces.events")
    tree = ast.parse((BACKEND_DIR / "app/modules/reviews/blind.py").read_text())
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
    for forbidden in forbidden_imports:
        assert not any(name == forbidden or name.startswith(forbidden + ".") for name in imported)

    client, db_sessions, _ = s4_runtime
    sec, _ = login(client, "sec_lin")
    mentor_a, mentor_a_user = login(client, "mentor_chen")
    student, _ = login(client, "stu_zhang")
    mentor_b, mentor_b_id = _make_mentor(db_sessions, "mentor_hist_b", "历史原导师乙")
    mentor_c, mentor_c_id = _make_mentor(db_sessions, "mentor_pool_c", "盲审评委丙")
    mentor_d, mentor_d_id = _make_mentor(db_sessions, "mentor_pool_d", "盲审评委丁")
    mentor_e, mentor_e_id = _make_mentor(db_sessions, "mentor_pool_e", "替补评委戊")

    group = _class(client, mentor_a)
    _json(_join(client, student, group))
    task = _task(client, sec, targets=[group["id"]])
    _publish(client, sec, task)
    workspace = _json(_claim(client, student, task), 201)

    # Record historical mentor_b in guidance_history for this workspace
    with db_sessions.begin() as db:
        db.add(
            GuidanceHistory(
                workspace_id=UUID(workspace["id"]),
                class_id=UUID(group["id"]),
                mentor_id=mentor_b_id,
                reviewer_id=None,
                removed_by=UUID(mentor_a_user["id"]),
            )
        )

    pdf_path = make_pku_pdf(tmp_path / "draw_case", violation="LINE_SPACING_MIN")
    ver = _upload(client, student, workspace, pdf_path.name, pdf_path.read_bytes())
    assert _analysis(client, student, workspace, ver)["analysis_status"] == "completed"
    _, sub = _submit_version(client, student, workspace["id"], ver["version_id"])

    # 2. Non-secretary cannot manage review rounds
    for denied in (student, mentor_a):
        assert client.post(
            f"{API}/tasks/{task['id']}/review-rounds",
            headers=denied,
            json={"mode": "double_blind", "reviewers_per_paper": 2},
        ).status_code == 403

    # 3. Unsolvable pool: [mentor_a (current mentor), mentor_b (historical mentor), mentor_c] -> only 1 eligible < 2!
    r_bad = _json(
        client.post(
            f"{API}/tasks/{task['id']}/review-rounds",
            headers=sec,
            json={
                "mode": "double_blind",
                "reviewers_per_paper": 2,
                "reviewer_pool_ids": [mentor_a_user["id"], str(mentor_b_id), str(mentor_c_id)],
                "draw_seed": "unsolvable-seed",
            },
        ),
        201,
    )
    bad_preview = _json(client.post(f"{API}/tasks/{task['id']}/review-rounds/{r_bad['id']}/preview-draw", headers=sec))
    assert bad_preview["solvable"] is False
    assert len(bad_preview["conflicts"]) == 1
    conflict = bad_preview["conflicts"][0]
    assert conflict["submission_id"] == sub["id"]
    assert conflict["eligible_count"] == 1
    assert "current_mentor" in conflict["excluded_reasons"][mentor_a_user["id"]]
    assert "historical_mentor" in conflict["excluded_reasons"][str(mentor_b_id)]
    assert client.post(f"{API}/tasks/{task['id']}/review-rounds/{r_bad['id']}/lock", headers=sec).status_code == 409

    # 4. Solvable pool: [mentor_a, mentor_b, mentor_c, mentor_d] -> MUST pick exactly {mentor_c, mentor_d}, 100% deterministic
    r_ok = _json(
        client.post(
            f"{API}/tasks/{task['id']}/review-rounds",
            headers=sec,
            json={
                "mode": "double_blind",
                "reviewers_per_paper": 2,
                "reviewer_pool_ids": [mentor_a_user["id"], str(mentor_b_id), str(mentor_c_id), str(mentor_d_id)],
                "draw_seed": "deterministic-seed-2026",
            },
        ),
        201,
    )
    p1 = _json(client.post(f"{API}/tasks/{task['id']}/review-rounds/{r_ok['id']}/preview-draw", headers=sec))
    p2 = _json(client.post(f"{API}/tasks/{task['id']}/review-rounds/{r_ok['id']}/preview-draw", headers=sec))
    assert p1["solvable"] is True
    assert p1["assignments"] == p2["assignments"]
    picked_ids = {item["reviewer_id"] for item in p1["assignments"]}
    assert picked_ids == {str(mentor_c_id), str(mentor_d_id)}
    assert mentor_a_user["id"] not in picked_ids
    assert str(mentor_b_id) not in picked_ids

    # 5. Lock draw -> atomic write + duplicate lock rejected 409
    locked = _json(client.post(f"{API}/tasks/{task['id']}/review-rounds/{r_ok['id']}/lock", headers=sec))
    assert locked["status"] == "locked"
    assert locked["counts"]["total"] == 2
    assert client.post(f"{API}/tasks/{task['id']}/review-rounds/{r_ok['id']}/lock", headers=sec).status_code == 409

    assign_c = next(a for a in locked["assignments"] if a["reviewer_id"] == str(mentor_c_id))

    # 6. Reviewer recuse + Secretary reassign enforcing ALL hard exclusions
    _json(
        client.post(
            f"{API}/review-assignments/{assign_c['id']}/recuse",
            headers=mentor_c,
            json={"reason": "曾合作课题需利益冲突回避"},
        )
    )
    assert client.get(f"{API}/blind-reviews/{assign_c['id']}", headers=mentor_c).status_code == 403

    # Reassign to current mentor, historical mentor, or already-assigned mentor_d MUST fail with 409
    for forbidden_target in (mentor_a_user["id"], str(mentor_b_id), str(mentor_d_id), str(mentor_c_id)):
        assert client.post(
            f"{API}/review-assignments/{assign_c['id']}/reassign",
            headers=sec,
            json={"new_reviewer_id": forbidden_target, "reason": "尝试违规改派"},
        ).status_code == 409

    # Valid reassign to mentor_e succeeds and writes audit log
    reassigned = _json(
        client.post(
            f"{API}/review-assignments/{assign_c['id']}/reassign",
            headers=sec,
            json={"new_reviewer_id": str(mentor_e_id), "reason": "评委回避后改派无冲突专家"},
        )
    )
    assert reassigned["assignment"]["reviewer_id"] == str(mentor_e_id)

    audits = _json(client.get(f"{API}/tasks/{task['id']}/review-rounds/{r_ok['id']}/audit-logs", headers=sec))
    actions = [log["action"] for log in audits]
    assert {"create_round", "preview_draw", "lock_draw", "recuse", "reassign"} <= set(actions)


def test_double_blind_redaction_and_isolation(s4_runtime, tmp_path):
    """Verify zero identity leakage in double-blind DTOs, PDF Info/XMP stripping, 403 process isolation, and anonymous student view."""
    client, db_sessions, _ = s4_runtime
    sec, _ = login(client, "sec_lin")
    mentor_a, mentor_a_user = login(client, "mentor_chen")
    student, student_user = login(client, "stu_zhang")
    mentor_c, mentor_c_id = _make_mentor(db_sessions, "mentor_blind_c", "双盲专家丙")
    mentor_d, mentor_d_id = _make_mentor(db_sessions, "mentor_blind_d", "无关评委丁")

    group = _class(client, mentor_a, name="涉密导师班级Alpha")
    _json(_join(client, student, group))
    task = _task(client, sec, targets=[group["id"]])
    _publish(client, sec, task)
    workspace = _json(_claim(client, student, task), 201)

    # Create double-blind round BEFORE student submits so D-09 self-checklist appears in submission preview
    round_obj = _json(
        client.post(
            f"{API}/tasks/{task['id']}/review-rounds",
            headers=sec,
            json={
                "mode": "double_blind",
                "reviewers_per_paper": 1,
                "reviewer_pool_ids": [mentor_a_user["id"], str(mentor_c_id)],
                "draw_seed": "redaction-seed",
            },
        ),
        201,
    )

    secret_filename = "20220101_张明_陈教授指导终稿.pdf"
    pdf_path = _make_pdf_with_identifying_metadata(
        tmp_path,
        "secret_meta",
        author="张明_20220101",
        title="张明的涉密论文标题",
        creator="陈教授课题组Word",
    )
    ver = _upload(client, student, workspace, secret_filename, pdf_path.read_bytes())
    detail = _analysis(client, student, workspace, ver)
    assert detail["analysis_status"] == "completed"

    # Mentor creates a private manual pdf_bbox issue BEFORE submission -> must NEVER leak to blind reviewer!
    private_issue_title = "私密导师过程批注XYZ"
    _json(
        client.post(
            f"{API}/workspaces/{workspace['id']}/issues",
            headers=mentor_a,
            json={
                "anchor_kind": "pdf_bbox",
                "version_id": ver["version_id"],
                "page": 1,
                "bbox": {"x0": 0.1, "y0": 0.2, "x1": 0.8, "y1": 0.3},
                "ai_assisted": False, "category": "内容",
                "title": private_issue_title,
                "body": "这是仅师生可见的私密讨论内容。",
            },
        ),
        201,
    )

    # Student previews & submits -> D-09 blind self-checklist present
    preview, sub = _submit_version(client, student, workspace["id"], ver["version_id"])
    assert preview["blind_review_mode"] == "double_blind"
    assert len(preview["blind_self_checklist"]) >= 3

    # Lock round -> mentor_c gets the single assignment
    locked = _json(client.post(f"{API}/tasks/{task['id']}/review-rounds/{round_obj['id']}/lock", headers=sec))
    assert len(locked["assignments"]) == 1
    assign = locked["assignments"][0]
    assert assign["reviewer_id"] == str(mentor_c_id)
    blind_code = assign["blind_code"]
    assign_id = assign["id"]

    # 1. Double-blind queue & detail recursive zero-leakage assertion
    queue_payload = _json(client.get(f"{API}/blind-reviews/queue", headers=mentor_c))
    detail_payload = _json(client.get(f"{API}/blind-reviews/{assign_id}", headers=mentor_c))
    assert queue_payload["counts"]["pending"] == 1
    assert detail_payload["blind_code"] == blind_code

    forbidden_substrings = [
        student_user["display_name"],
        student_user["student_no"] or "20220101",
        mentor_a_user["display_name"],
        "涉密导师班级Alpha",
        secret_filename,
        private_issue_title,
        workspace["id"],
        student_user["id"],
        mentor_a_user["id"],
    ]
    for label, payload in (("queue", queue_payload), ("detail", detail_payload)):
        for kind, path, val in _walk_json(payload):
            if kind == "key":
                assert val not in DOUBLE_BLIND_FORBIDDEN_FIELDS, f"Forbidden key {val} leaked in {label} at {path}"
            else:
                for secret in forbidden_substrings:
                    assert secret not in val, f"Forbidden value {secret!r} leaked in {label} at {path}: {val!r}"

    # 2. PDF Info/XMP Metadata stripping & Range 206 & blind_code filename headers
    pdf_url = f"{API}/blind-reviews/{assign_id}/source-pdf"
    head_resp = client.head(pdf_url, headers=mentor_c)
    assert head_resp.status_code == 200
    assert head_resp.headers["accept-ranges"] == "bytes"
    assert head_resp.headers["cache-control"] == "private, no-store"
    assert head_resp.headers["x-content-type-options"] == "nosniff"
    assert f'filename="{blind_code}.pdf"' in head_resp.headers["content-disposition"]
    assert secret_filename not in head_resp.headers["content-disposition"]

    full_resp = client.get(pdf_url, headers=mentor_c)
    assert full_resp.status_code == 200
    redacted_bytes = full_resp.content
    assert len(redacted_bytes) == int(head_resp.headers["content-length"])
    doc = pymupdf.open(stream=redacted_bytes, filetype="pdf")
    try:
        meta = doc.metadata or {}
        for k in ("author", "title", "subject", "keywords", "creator", "producer"):
            assert meta.get(k, "") == "", f"PDF metadata {k} not stripped: {meta}"
        assert (doc.get_xml_metadata() or "") == ""
    finally:
        doc.close()
    for leaked_bytes in ("张明".encode(), "陈教授".encode(), b"ConfidentialProducer"):
        assert leaked_bytes not in redacted_bytes

    r206 = client.get(pdf_url, headers=mentor_c | {"Range": "bytes=0-511"})
    assert r206.status_code == 206
    assert r206.content == redacted_bytes[:512]
    assert client.get(pdf_url, headers=mentor_c | {"Range": "bytes=99999999-999999999"}).status_code == 416

    dl_resp = client.get(f"{API}/blind-reviews/{assign_id}/original", headers=mentor_c)
    assert dl_resp.status_code == 200
    assert f'filename="{blind_code}.pdf"' in dl_resp.headers["content-disposition"]
    assert dl_resp.content == redacted_bytes

    # 3. Blind reviewer STRICTLY isolated from process workspace drafts, versions, private issues, SSE & source-pdf (403)
    for forbidden_url in (
        f"{API}/workspaces/{workspace['id']}",
        f"{API}/workspaces/{workspace['id']}/versions/{ver['version_id']}",
        f"{API}/workspaces/{workspace['id']}/versions/{ver['version_id']}/source-pdf",
        f"{API}/workspaces/{workspace['id']}/issues",
        f"{API}/workspaces/{workspace['id']}/events/stream",
    ):
        assert client.get(forbidden_url, headers=mentor_c).status_code == 403, f"Expected 403 for {forbidden_url}"

    # Other users cannot read mentor_c's blind assignment or stream
    for other in (mentor_d, student, sec):
        assert client.get(f"{API}/blind-reviews/{assign_id}", headers=other).status_code == 403
        assert client.get(pdf_url, headers=other).status_code == 403

    # 4. Blind draft save, submit & student anonymous review view
    _json(
        client.put(
            f"{API}/blind-reviews/{assign_id}/draft",
            headers=mentor_c,
            json={"verdict": "approved", "scores": {"topic": 88, "method": 85}, "comment": "盲审草稿意见", "excerpts": []},
        )
    )
    undeclared = {"verdict": "approved", "comment": "未声明是否使用 AI。", "excerpts": [],
                  "scores": {"topic": 88, "method": 85, "experiment": 90, "writing": 86}}
    _json(client.post(f"{API}/blind-reviews/{assign_id}/submit", headers=mentor_c, json=undeclared), 422)
    submit_res = _json(
        client.post(
            f"{API}/blind-reviews/{assign_id}/submit",
            headers=mentor_c,
            json={
                "verdict": "approved",
                "ai_assisted": False, "scores": {"topic": 88, "method": 85, "experiment": 90, "writing": 86},
                "comment": "结构清晰，实验充分，建议通过。",
                "excerpts": [],
            },
        )
    )
    assert submit_res["assignment"]["review_state"] == "submitted"
    assert submit_res["assignment"]["review"]["weighted_score"] == 87.4
    assert submit_res["assignment"]["review"]["ai_assisted"] is False

    # Student views workspace reviews -> blind reviewer's real name & ID are hidden!
    stu_reviews = _json(client.get(f"{API}/workspaces/{workspace['id']}/reviews", headers=student))
    assert len(stu_reviews) == 1
    assert stu_reviews[0]["reviewer_id"] is None
    assert stu_reviews[0]["reviewer_name"] == "匿名评审专家 A"
    assert "双盲专家丙" not in json.dumps(stu_reviews, ensure_ascii=False)
    assert str(mentor_c_id) not in json.dumps(stu_reviews, ensure_ascii=False)


def test_blind_review_docx_redacted_pdf_stream(s4_runtime, tmp_path, monkeypatch):
    """Blind reviewers can inspect DOCX formal submissions via metadata-stripped redacted PDF stream."""
    from docx import Document
    from tests.fixtures_generator import make_pku_docx

    client, db_sessions, _ = s4_runtime
    sec, _ = login(client, "sec_lin")
    student, _ = login(client, "stu_zhang")
    _, mentor_c_id = _make_mentor(db_sessions, "mentor_blind_docx", "双盲专家丁")
    mentor_c, _ = login(client, "mentor_blind_docx")

    task = _publish(client, sec, _task(client, sec))
    workspace = _json(_claim(client, student, task), 201)

    docx_path = make_pku_docx(tmp_path / "blind_docx")
    document = Document(docx_path)
    document.core_properties.author = document.core_properties.last_modified_by = "张明"
    document.save(docx_path)
    ver = _upload(client, student, workspace, "20220101_张明_双盲DOCX.docx", docx_path.read_bytes())
    detail = _analysis(client, student, workspace, ver)
    assert detail["analysis_status"] == "completed"
    if not detail.get("preview_pdf_ready"):
        pytest.skip("LibreOffice not available in this environment")
    _submit_version(client, student, workspace["id"], ver["version_id"])

    round_data = _json(
        client.post(
            f"{API}/tasks/{task['id']}/review-rounds",
            headers=sec,
            json={
                "mode": "double_blind",
                "reviewers_per_paper": 1,
                "reviewer_pool_ids": [str(mentor_c_id)],
                "draw_seed": "docx-blind-seed",
            },
        ),
        201,
    )
    locked = _json(client.post(f"{API}/tasks/{task['id']}/review-rounds/{round_data['id']}/lock", headers=sec))
    assert len(locked["assignments"]) == 1
    assign_id = locked["assignments"][0]["id"]
    pdf_url = f"{API}/blind-reviews/{assign_id}/source-pdf"

    head = client.head(pdf_url, headers=mentor_c)
    assert head.status_code == 200
    resp = client.get(pdf_url, headers=mentor_c)
    assert resp.status_code == 200
    assert resp.content.startswith(b"%PDF")
    doc = pymupdf.open(stream=resp.content, filetype="pdf")
    try:
        meta = doc.metadata or {}
        for k in ("author", "title", "subject", "keywords", "creator", "producer"):
            assert meta.get(k, "") == "", f"DOCX redacted PDF metadata {k} not stripped: {meta}"
        assert (doc.get_xml_metadata() or "") == ""
    finally:
        doc.close()
    assert "张明".encode() not in resp.content

    # The download is the same redacted copy. The Word file itself carries the author and is never handed out.
    download = client.get(f"{API}/blind-reviews/{assign_id}/original", headers=mentor_c)
    assert download.status_code == 200 and download.headers["content-type"] == "application/pdf"
    assert download.content == resp.content
    assert f'filename="{locked["assignments"][0]["blind_code"]}.pdf"' in download.headers["content-disposition"]

    # When a copy cannot be redacted the reviewer gets nothing but a reason.
    def fail(_):
        raise pymupdf.mupdf.FzErrorFormat("broken object")

    monkeypatch.setattr(blind, "strip_pdf_metadata_bytes", fail)
    for cached in (settings.storage_dir / "blind-redacted-pdfs").iterdir():
        cached.unlink()
    for path in ("source-pdf", "original"):
        refused = client.get(f"{API}/blind-reviews/{assign_id}/{path}", headers=mentor_c)
        assert refused.status_code == 409 and "教秘" in refused.json()["detail"]
