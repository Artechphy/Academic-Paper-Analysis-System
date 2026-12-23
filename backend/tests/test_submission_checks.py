"""Formal submission: which originals are accepted, what the check may wait for, and delivering a version again."""
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID

import pymupdf
import pytest
from sqlalchemy import func, select, text

from app.db.models import FormalSubmission
from app.modules.reviews import router as submissions
from app.parsers.base import pdf_lock
from app.parsers.entry import can_open
from tests.fixtures_generator import make_pku_docx, make_pku_pdf
from tests.test_no_detection import _confirm, _review, _space
from tests.test_s0_platform_core import API, _analysis, _json, _upload
from tests.test_s4_polyglot_mongo_render import real_mongo, s4_pg, s4_runtime  # noqa: F401


def _pages(count=15, **save):
    with pymupdf.open() as pdf:
        for number in range(count):
            pdf.new_page().insert_text((72, 72), f"page {number} " * 20)
        return pdf.tobytes(**save)


def _without_index(raw):
    """Damage only the part that says where objects are. Every page is still there."""
    return raw[:raw.rfind(b"startxref")] + b"startxref\n7\n%%EOF"


def _is_repaired(raw):
    with pymupdf.open(stream=raw, filetype="pdf") as pdf:
        return pdf.page_count > 0 and pdf.is_repaired


def test_pdf_that_lost_page_content_cannot_be_opened(tmp_path):
    paper = make_pku_pdf(tmp_path).read_bytes()
    simple = _pages()
    for raw, kept in ((paper, .1), (paper, .5), (paper, .9), (simple, .3), (simple, .7)):
        cut = raw[:int(len(raw) * kept)]
        # The PDF library repairs these and reports every page, which is why counting pages is not enough.
        assert _is_repaired(cut) and not can_open(cut, "pdf"), kept

    # Without the trailer the key is gone: the pages are all there but none of their text can be decoded.
    locked = _pages(encryption=pymupdf.PDF_ENCRYPT_AES_128, owner_pw="owner", user_pw="", deflate=True)
    assert can_open(locked, "pdf")
    keyless = locked[:locked.rfind(b"trailer")]
    assert _is_repaired(keyless) and not can_open(keyless, "pdf")


def test_pdf_with_only_structural_damage_can_be_opened(tmp_path):
    with pymupdf.open(stream=_pages(3), filetype="pdf") as pdf:
        pdf.new_page()  # An intentionally blank page is not lost content.
        with_blank = pdf.tobytes()
    for raw in (make_pku_pdf(tmp_path).read_bytes(), _pages(), with_blank):
        damaged = _without_index(raw)
        assert _is_repaired(damaged) and can_open(damaged, "pdf") and can_open(raw, "pdf")


def test_truncated_pdf_is_refused_when_previewed_and_when_confirmed(s4_runtime, tmp_path, monkeypatch):
    client, sessions, _ = s4_runtime
    _, _, student, _, space, url = _space(client)
    raw = make_pku_pdf(tmp_path).read_bytes()
    version = _upload(client, student, space, "残缺.pdf", raw[:len(raw) // 2])
    assert _analysis(client, student, space, version)["analysis_status"] == "failed"
    params = {"version_id": version["version_id"]}
    assert "无法打开" in _json(client.get(f"{url}/submissions/preview", headers=student, params=params), 409)["detail"]

    # With a valid confirmation the only thing left to stop it is the check made while confirming.
    with monkeypatch.context() as patch:
        patch.setattr(submissions, "can_open", lambda *_: True)
        plan = _json(client.get(f"{url}/submissions/preview", headers=student, params=params))
    refused = _json(client.post(f"{url}/submissions", headers=student,
                                json=params | {"confirmation": plan["confirmation"]}), 409)
    assert "无法打开" in refused["detail"]
    with sessions() as db:
        assert db.scalar(select(func.count(FormalSubmission.id))) == 0


def test_submitting_does_not_wait_for_another_paper_being_parsed(s4_runtime, tmp_path):
    client, _, _ = s4_runtime
    _, _, student, _, space, url = _space(client)
    path = make_pku_pdf(tmp_path)
    version = _upload(client, student, space, path.name, path.read_bytes())
    _analysis(client, student, space, version)
    with ThreadPoolExecutor(1) as pool:
        with pdf_lock:
            submitted = pool.submit(_confirm, client, student, url, version["version_id"])
            _, submission = submitted.result(timeout=10)
    assert submission["sequence"] == 1


def test_original_is_checked_before_any_record_is_locked(s4_runtime, tmp_path, monkeypatch):
    client, sessions, _ = s4_runtime
    _, _, student, task, space, url = _space(client)
    path = make_pku_pdf(tmp_path)
    version = _upload(client, student, space, path.name, path.read_bytes())
    _analysis(client, student, space, version)
    checked = []

    def check(data, ext):
        with sessions() as db:
            for table, key in (("paper_workspaces", space["id"]), ("paper_tasks", task["id"])):
                db.execute(text(f"SELECT 1 FROM {table} WHERE id = :id FOR UPDATE NOWAIT"), {"id": UUID(key)}).one()
        checked.append(ext)
        return can_open(data, ext)

    monkeypatch.setattr(submissions, "can_open", check)
    _confirm(client, student, url, version["version_id"])
    assert checked == ["pdf", "pdf"]


def test_returned_version_can_be_delivered_again_unchanged(s4_runtime, tmp_path):
    client, sessions, _ = s4_runtime
    _, mentor, student, _, space, url = _space(client)
    path = make_pku_docx(tmp_path)
    version_id = _upload(client, student, space, path.name, path.read_bytes())["version_id"]
    _analysis(client, student, space, {"version_id": version_id})
    old_plan, first = _confirm(client, student, url, version_id)
    old = {"version_id": version_id, "confirmation": old_plan["confirmation"]}
    # A repeated click or a retried request is still the same delivery.
    assert _json(client.post(f"{url}/submissions", headers=student, json=old))["id"] == first["id"]
    assert _review(client, mentor, first, "revision_requested")["workspace_status"] == "revision_requested"

    # The confirmation that was already used must not look like a new success.
    _json(client.post(f"{url}/submissions", headers=student, json=old), 409)
    plan, second = _confirm(client, student, url, version_id)
    assert plan["next_sequence"] == second["sequence"] == 2 and second["id"] != first["id"]
    assert _json(client.get(url, headers=student))["status"] == "submitted"
    pending = _json(client.get(f"{API}/review-queue/{second['id']}", headers=mentor))
    assert pending["submission"]["id"] == second["id"]
    assert _review(client, mentor, second)["workspace_status"] == "reviewed"
    with sessions() as db:
        assert db.scalar(select(func.count(FormalSubmission.id))) == 2
