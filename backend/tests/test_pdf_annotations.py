"""V2.1-S1 tests: authenticated ranged PDF streaming and dual-mode pdf_bbox anchors."""
import ast
from hashlib import sha256
from pathlib import Path
from uuid import UUID

from app.db.models import Issue, IssueEvent, Paper, PaperVersion
from tests.fixtures_generator import make_fjnu_docx, make_fjnu_pdf
from tests.test_guidance import second_mentor
from tests.test_s0_platform_core import (
    API, _analysis, _claim, _class, _join, _json, _publish, _task, _upload, login, s0_client, s0_db,
)
from tests.test_s4_polyglot_mongo_render import real_mongo, s4_pg, s4_runtime

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _setup_workspace_with_pdf_and_docx(client, db_sessions, tmp_path):
    sec, _ = login(client, "sec_lin")
    mentor, _ = login(client, "mentor_chen")
    student, _ = login(client, "stu_zhang")
    peer, _ = login(client, "stu_li")
    other_mentor = second_mentor(db_sessions)

    group = _class(client, mentor)
    _json(_join(client, student, group))
    _json(_join(client, peer, group))
    task = _task(client, sec, targets=[group["id"]])
    _publish(client, sec, task)
    workspace = _json(_claim(client, student, task), 201)

    pdf_path = make_fjnu_pdf(tmp_path / "pdf_case", violation="LINE_SPACING_MIN")
    pdf_bytes = pdf_path.read_bytes()
    pdf_ver = _upload(client, student, workspace, pdf_path.name, pdf_bytes)
    pdf_detail = _analysis(client, student, workspace, pdf_ver)
    assert pdf_detail["analysis_status"] == "completed"
    pdf_issues_after_upload = _json(client.get(f"{API}/workspaces/{workspace['id']}/issues", headers=student))

    docx_path = make_fjnu_docx(tmp_path / "草稿_张明.docx")
    docx_bytes = docx_path.read_bytes()
    docx_ver = _upload(client, student, workspace, docx_path.name, docx_bytes)
    docx_detail = _analysis(client, student, workspace, docx_ver)
    assert docx_detail["analysis_status"] == "completed"

    return {
        "workspace": workspace["id"],
        "pdf_ver": pdf_ver["version_id"],
        "pdf_detail": pdf_detail,
        "pdf_bytes": pdf_bytes,
        "pdf_issues_after_upload": pdf_issues_after_upload,
        "docx_ver": docx_ver["version_id"],
        "docx_detail": docx_detail,
        "sec": sec,
        "mentor": mentor,
        "student": student,
        "peer": peer,
        "other_mentor": other_mentor,
    }


def test_pdf_bbox_dto_boundary():
    forbidden_imports = ("app.modules.auth.router", "app.modules.reviews", "app.modules.tasks")
    tree = ast.parse((BACKEND_DIR / "app/modules/issues/anchor.py").read_text())
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
    for forbidden in forbidden_imports:
        assert not any(name == forbidden or name.startswith(forbidden + ".") for name in imported)


def test_pdf_range_stream_and_auth(s4_runtime, tmp_path):
    client, db_sessions, _ = s4_runtime
    ctx = _setup_workspace_with_pdf_and_docx(client, db_sessions, tmp_path)
    pdf_url = f"{API}/workspaces/{ctx['workspace']}/versions/{ctx['pdf_ver']}/source-pdf"
    docx_url = f"{API}/workspaces/{ctx['workspace']}/versions/{ctx['docx_ver']}/source-pdf"
    raw = ctx["pdf_bytes"]
    total = len(raw)

    # 1. Unauthenticated & cross-role isolation
    assert client.get(pdf_url).status_code == 401
    assert client.head(pdf_url).status_code == 401
    for denied in (ctx["peer"], ctx["other_mentor"], ctx["sec"]):
        assert client.get(pdf_url, headers=denied).status_code == 403
        assert client.head(pdf_url, headers=denied).status_code == 403

    # 2. DOCX version streams preview PDF when LibreOffice is available (with X-Coord-Space: docx_preview_pdf),
    # or returns 409 when preview PDF is unavailable.
    docx_res = client.get(docx_url, headers=ctx["student"])
    docx_head = client.head(docx_url, headers=ctx["mentor"])
    if ctx["docx_detail"].get("preview_pdf_ready"):
        assert docx_res.status_code == 200
        assert docx_head.status_code == 200
        assert docx_res.headers["x-coord-space"] == "docx_preview_pdf"
        assert docx_res.content.startswith(b"%PDF")
    else:
        assert docx_res.status_code == 409
        assert docx_head.status_code == 409

    # 3. HEAD & full GET for student and mentor
    for allowed in (ctx["student"], ctx["mentor"]):
        head = client.head(pdf_url, headers=allowed)
        assert head.status_code == 200
        assert head.content == b""
        assert head.headers["accept-ranges"] == "bytes"
        assert head.headers["content-length"] == str(total)
        assert head.headers["cache-control"] == "private, max-age=3600"
        assert head.headers["x-content-type-options"] == "nosniff"
        assert "inline" in head.headers["content-disposition"]
        assert "filename*=UTF-8''" in head.headers["content-disposition"]

    full = client.get(pdf_url, headers=ctx["student"])
    assert full.status_code == 200
    assert full.headers["content-type"] == "application/pdf"
    assert full.headers["accept-ranges"] == "bytes"
    assert full.headers["cache-control"] == "private, max-age=3600"
    assert full.headers["x-content-type-options"] == "nosniff"
    assert sha256(full.content).hexdigest() == sha256(raw).hexdigest()

    # 4. Single-range 206 Partial Content (closed, open-ended, suffix, clamped end)
    r1 = client.get(pdf_url, headers=ctx["mentor"] | {"Range": "bytes=0-1023"})
    assert r1.status_code == 206
    assert r1.headers["content-range"] == f"bytes 0-1023/{total}"
    assert r1.headers["content-length"] == "1024"
    assert r1.content == raw[:1024]

    r2 = client.get(pdf_url, headers=ctx["student"] | {"Range": f"bytes={total - 500}-"})
    assert r2.status_code == 206
    assert r2.headers["content-range"] == f"bytes {total - 500}-{total - 1}/{total}"
    assert r2.content == raw[total - 500:]

    r3 = client.get(pdf_url, headers=ctx["student"] | {"Range": "bytes=-256"})
    assert r3.status_code == 206
    assert r3.headers["content-range"] == f"bytes {total - 256}-{total - 1}/{total}"
    assert r3.content == raw[-256:]

    r4 = client.get(pdf_url, headers=ctx["mentor"] | {"Range": f"bytes=100-{total + 9999}"})
    assert r4.status_code == 206
    assert r4.headers["content-range"] == f"bytes 100-{total - 1}/{total}"
    assert r4.content == raw[100:]

    # 5. Malformed or out-of-bounds Range -> 416
    for bad_range in (
        f"bytes={total}-{total + 10}",
        "bytes=500-100",
        "bytes=0-10, 20-30",
        "bytes=-0",
        "bytes=-",
        "items=0-10",
    ):
        resp = client.get(pdf_url, headers=ctx["student"] | {"Range": bad_range})
        assert resp.status_code == 416, f"expected 416 for {bad_range}, got {resp.status_code}"
        assert resp.headers["content-range"] == f"bytes */{total}"

    # 6. Disk tamper & missing file -> 409
    with db_sessions() as db:
        ver = db.get(PaperVersion, UUID(ctx["pdf_ver"]))
        paper = db.get(Paper, ver.paper_id)
        stored_path = Path(paper.storage_path)
    original_bytes = stored_path.read_bytes()
    try:
        stored_path.write_bytes(b"%PDF-1.4 tampered" + original_bytes[17:])
        assert client.get(pdf_url, headers=ctx["student"]).status_code == 409
        assert client.head(pdf_url, headers=ctx["mentor"]).status_code == 409
        stored_path.unlink()
        assert client.get(pdf_url, headers=ctx["student"]).status_code == 409
    finally:
        stored_path.write_bytes(original_bytes)


def test_pdf_bbox_anchor_and_compat(s4_runtime, tmp_path):
    client, db_sessions, _ = s4_runtime
    ctx = _setup_workspace_with_pdf_and_docx(client, db_sessions, tmp_path)
    issues_url = f"{API}/workspaces/{ctx['workspace']}/issues"
    blocks_url = f"{API}/workspaces/{ctx['workspace']}/versions/{ctx['pdf_ver']}/blocks"
    pdf_detail = ctx["pdf_detail"]
    docx_detail = ctx["docx_detail"]
    page_count = pdf_detail["render_summary"]["page_count"]
    assert page_count >= 1

    # 1. PDF render blocks preserve pt bbox and add valid normalized_bbox
    blocks_page = _json(client.get(blocks_url, headers=ctx["student"], params={"page": 1}))
    normalized_blocks = [b for b in blocks_page["items"] if b.get("normalized_bbox")]
    assert normalized_blocks, "expected PDF blocks to expose normalized_bbox"
    for b in normalized_blocks:
        nb = b["normalized_bbox"]
        assert set(nb.keys()) == {"x0", "y0", "x1", "y1"}
        assert 0.0 <= nb["x0"] < nb["x1"] <= 1.0
        assert 0.0 <= nb["y0"] < nb["y1"] <= 1.0
        assert isinstance(b["bbox"], list) and len(b["bbox"]) == 4

    # 2. Automatic PDF issues expose normalized_bbox when geometry exists
    auto_issues = [i for i in ctx["pdf_issues_after_upload"] if i["source"] == "auto"]
    pdf_auto_with_box = [i for i in auto_issues if i["anchor"].get("normalized_bbox")]
    assert pdf_auto_with_box, f"expected PDF auto issues to carry normalized_bbox, got {auto_issues}"
    for item in pdf_auto_with_box:
        nb = item["anchor"]["normalized_bbox"]
        assert 0.0 <= nb["x0"] < nb["x1"] <= 1.0
        assert 0.0 <= nb["y0"] < nb["y1"] <= 1.0

    # 3. Backward-compatible paragraph manual issue (anchor_kind omitted)
    first_para = pdf_detail["paragraphs"][0]
    para_issue = _json(client.post(issues_url, headers=ctx["mentor"], json={
        "version_id": ctx["pdf_ver"],
        "run_id": pdf_detail["run_id"],
        "paragraph_index": first_para["index"],
        "category": "逻辑",
        "title": "段落论证补充",
        "body": "请在首段补充研究动机",
    }), 201)
    assert para_issue["anchor"]["anchor_kind"] == "paragraph"
    assert para_issue["anchor"]["paragraph_index"] == first_para["index"]
    assert para_issue["anchor"]["excerpt"] == first_para["text"][:120]

    # 4. pdf_bbox manual issue on figure/blank region (paragraph_index=None) with quads
    bbox_issue = _json(client.post(issues_url, headers=ctx["mentor"], json={
        "anchor_kind": "pdf_bbox",
        "version_id": ctx["pdf_ver"],
        "run_id": pdf_detail["run_id"],
        "page": 1,
        "bbox": {"x0": 0.12, "y0": 0.25, "x1": 0.88, "y1": 0.42},
        "quads": [[0.12, 0.25, 0.88, 0.31], [0.12, 0.34, 0.75, 0.42]],
        "excerpt": "图 1 架构图横轴单位缺失",
        "paragraph_index": None,
        "category": "内容",
        "title": "补全坐标轴单位",
        "body": "请在图 1 中补充横纵轴单位说明。",
    }), 201)
    assert bbox_issue["anchor"]["anchor_kind"] == "pdf_bbox"
    assert bbox_issue["anchor"]["page"] == 1
    assert bbox_issue["anchor"]["bbox"] == {"x0": 0.12, "y0": 0.25, "x1": 0.88, "y1": 0.42}
    assert len(bbox_issue["anchor"]["quads"]) == 2
    assert bbox_issue["anchor"]["paragraph_index"] is None
    assert bbox_issue["anchor"]["excerpt"] == "图 1 架构图横轴单位缺失"

    # 5. pdf_bbox manual issue with optional paragraph_index backfill
    linked_issue = _json(client.post(issues_url, headers=ctx["mentor"], json={
        "anchor_kind": "pdf_bbox",
        "version_id": ctx["pdf_ver"],
        "run_id": pdf_detail["run_id"],
        "page": 1,
        "bbox": {"x0": 0.15, "y0": 0.10, "x1": 0.85, "y1": 0.20},
        "paragraph_index": first_para["index"],
        "category": "方法",
        "title": "划词定位方法说明",
        "body": "请核对方法假设条件。",
    }), 201)
    assert linked_issue["anchor"]["paragraph_index"] == first_para["index"]
    assert linked_issue["anchor"]["section"] == first_para["section"]
    assert linked_issue["anchor"]["excerpt"] == first_para["text"][:120]

    # Verify DB persistence in issues & issue_events
    with db_sessions() as db:
        row = db.get(Issue, UUID(bbox_issue["id"]))
        assert row is not None and row.anchor["anchor_kind"] == "pdf_bbox"
        ev = db.query(IssueEvent).filter(IssueEvent.issue_id == row.id).one()
        assert ev.anchor["bbox"] == {"x0": 0.12, "y0": 0.25, "x1": 0.88, "y1": 0.42}

    # 6. Student cannot create manual pdf_bbox issue -> 403
    _json(client.post(issues_url, headers=ctx["student"], json={
        "anchor_kind": "pdf_bbox",
        "version_id": ctx["pdf_ver"],
        "run_id": pdf_detail["run_id"],
        "page": 1,
        "bbox": {"x0": 0.1, "y0": 0.1, "x1": 0.5, "y1": 0.2},
        "category": "其他",
        "title": "越权创建",
        "body": "不应成功",
    }), 403)

    # 7. DOCX version: accepts pdf_bbox with coord_space="docx_preview_pdf" when preview PDF is ready,
    # otherwise rejects with 409.
    docx_bbox_resp = client.post(issues_url, headers=ctx["mentor"], json={
        "anchor_kind": "pdf_bbox",
        "version_id": ctx["docx_ver"],
        "run_id": docx_detail["run_id"],
        "page": 1,
        "bbox": {"x0": 0.1, "y0": 0.1, "x1": 0.5, "y1": 0.2},
        "category": "内容",
        "title": "DOCX 预览坐标批注",
        "body": "在预览 PDF 上框选批注",
    })
    if docx_detail.get("preview_pdf_ready"):
        docx_bbox_issue = _json(docx_bbox_resp, 201)
        assert docx_bbox_issue["anchor"]["anchor_kind"] == "pdf_bbox"
        assert docx_bbox_issue["anchor"]["coord_space"] == "docx_preview_pdf"
    else:
        _json(docx_bbox_resp, 409)

    # 8. Invalid pdf_bbox payloads -> 422
    base_pdf_payload = {
        "anchor_kind": "pdf_bbox",
        "version_id": ctx["pdf_ver"],
        "run_id": pdf_detail["run_id"],
        "page": 1,
        "bbox": {"x0": 0.1, "y0": 0.2, "x1": 0.5, "y1": 0.4},
        "category": "内容",
        "title": "测试校验",
        "body": "正文说明",
    }
    invalid_cases = [
        {"page": 0},
        {"page": page_count + 1},
        {"bbox": {"x0": -0.1, "y0": 0.2, "x1": 0.5, "y1": 0.4}},
        {"bbox": {"x0": 0.1, "y0": 0.2, "x1": 1.05, "y1": 0.4}},
        {"bbox": {"x0": 0.5, "y0": 0.2, "x1": 0.5, "y1": 0.4}},
        {"bbox": {"x0": 0.6, "y0": 0.2, "x1": 0.4, "y1": 0.4}},
        {"bbox": {"x0": 0.1, "y0": 0.5, "x1": 0.4, "y1": 0.2}},
        {"bbox": {"x0": True, "y0": 0.2, "x1": 0.5, "y1": 0.4}},
        {"bbox": {"x0": 0.1, "y0": 0.2, "x1": 0.5}},
        {"quads": [[0.1, 0.2, 0.5, 0.4]] * 65},
        {"quads": [[0.6, 0.2, 0.4, 0.4]]},
        {"excerpt": "字" * 121},
        {"excerpt": "非法\x00字符"},
        {"paragraph_index": 999999},
    ]
    for override in invalid_cases:
        resp = client.post(issues_url, headers=ctx["mentor"], json=base_pdf_payload | override)
        assert resp.status_code == 422, f"expected 422 for {override}, got {resp.status_code}: {resp.text}"


def test_docx_graceful_fallback_without_libreoffice(s4_runtime, tmp_path, monkeypatch):
    """When LibreOffice is unavailable, DOCX analysis still completes and gracefully falls back to text view."""
    from app.config import settings
    from tests.fixtures_generator import make_fjnu_docx

    client, _, _ = s4_runtime
    monkeypatch.setattr(settings, "soffice_bin", "/nonexistent/soffice-missing")

    sec, _ = login(client, "sec_lin")
    mentor, _ = login(client, "mentor_chen")
    student, _ = login(client, "stu_zhang")
    task = _publish(client, sec, _task(client, sec))
    ws = _json(_claim(client, student, task), 201)

    docx_path = make_fjnu_docx(tmp_path / "no_lo")
    up = _upload(client, student, ws, docx_path.name, docx_path.read_bytes())
    detail = _analysis(client, student, ws, up)
    assert detail["analysis_status"] == "completed"
    assert detail["preview_pdf_ready"] is False
    assert detail["preview_page_count"] is None
    assert client.get(f"{API}/workspaces/{ws['id']}/versions/{up['version_id']}/source-pdf", headers=student).status_code == 409
    _json(client.post(f"{API}/workspaces/{ws['id']}/questions", headers=student, json={
        "anchor_kind": "pdf_bbox",
        "version_id": up["version_id"],
        "run_id": detail["run_id"],
        "page": 1,
        "bbox": {"x0": 0.1, "y0": 0.1, "x1": 0.5, "y1": 0.2},
        "category": "内容",
        "title": "无预览 PDF 时拒绝 bbox",
        "body": "应降级为段落批注",
    }), 409)
