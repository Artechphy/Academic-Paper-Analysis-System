"""S4 regression probes. Integration cases require real PostgreSQL and MongoDB."""

import ast
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
from time import monotonic, sleep
from uuid import UUID

from alembic import command
from alembic.config import Config
from docx import Document
from docx.oxml import OxmlElement
from fastapi.testclient import TestClient
import psycopg
from pymongo.errors import PyMongoError
import pymupdf
import pytest
from sqlalchemy import func, inspect, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app import main
from app.config import settings
from app.db.models import CheckRun, CheckViolation, Paper, PaperVersion, PaperWorkspace, SpecSnapshot, User
from app.db.mongo_store import (
    ARTIFACTS, IR_HEADERS, IR_PARAGRAPHS, RENDER_BLOCKS, DocumentStoreError, InMemoryDocumentStore, MongoDocumentStore,
)
from app.db.seed import seed_builtin_templates, seed_s0_demo_users
from app.db.session import get_db
from app.engine.render_blocks import extract_render_blocks
from app.engine.subsystem import analyze_snapshot
from app.modules.auth.security import hash_password
from app.modules.workspaces.analysis import gc_unreferenced_documents, rejudge_version_from_mongo
from app.parsers.base import parse_document
from app.schemas.ir import DocumentIR, ParagraphIR
from tests.fixtures_generator import make_pku_pdf
from tests.test_api import _json
from tests.test_s0_platform_core import API, _actors_and_tasks, _claim, _publish, _task, _upload, login, s0_client, s0_db

BACKEND_DIR = Path(__file__).resolve().parents[1]
ROOT = Path(os.getenv("TEST_REPO_ROOT", str(BACKEND_DIR.parent)))
SAMPLE_DIR = Path(os.getenv("TEST_PDF_SAMPLE_DIR", str(ROOT / "input" / "pdf")))
NUL_PDF = os.getenv("TEST_PDF_FL", "sample_fl.pdf")
ECHARTS_PDF = os.getenv("TEST_PDF_ECHARTS", "sample_echarts.pdf")
STAT_PDF = os.getenv("TEST_PDF_STAT", "sample_stat.pdf")


def _missing_evidence(message):
    if os.getenv("TEST_REQUIRE_MONGO") == "1":
        pytest.fail(f"S4_MISSING_EVIDENCE: {message}", pytrace=False)
    pytest.skip(f"S4_MISSING_EVIDENCE: {message}")


def _missing_real_pdf(message):
    if os.getenv("TEST_REQUIRE_REAL_PDFS") == "1":
        pytest.fail(f"S4_MISSING_EVIDENCE: {message}", pytrace=False)
    pytest.skip(f"S4_MISSING_EVIDENCE: {message}")


@pytest.fixture
def real_mongo():
    url = os.getenv("TEST_MONGO_URL", "mongodb://127.0.0.1:57017")
    store = MongoDocumentStore(url, "paper_analyzer_test")
    collections = (IR_HEADERS, IR_PARAGRAPHS, ARTIFACTS, RENDER_BLOCKS)
    try:
        try:
            store.ping()
            if store.client.server_info()["versionArray"][:2] != [7, 0]:
                _missing_evidence("MongoDB 7.0 is required")
            for name in collections:
                store.db.drop_collection(name)
            store.ensure_indexes()
        except PyMongoError as exc:
            _missing_evidence(f"MongoDB unavailable: {type(exc).__name__}")
        try:
            yield store, url
        finally:
            for name in collections:
                store.db.drop_collection(name)
    finally:
        store.close()


@pytest.fixture
def s4_pg(request, monkeypatch, real_mongo):
    url = make_url(os.getenv("TEST_DATABASE_URL", settings.database_url))
    if url.get_backend_name() != "postgresql":
        _missing_evidence("PostgreSQL 18 is required")
    try:
        dsn = url.set(drivername="postgresql").render_as_string(hide_password=False)
        with psycopg.connect(dsn, connect_timeout=2) as conn:
            if conn.info.server_version // 10000 != 18:
                _missing_evidence("PostgreSQL 18 is required")
    except psycopg.OperationalError as exc:
        _missing_evidence(f"PostgreSQL unavailable: {type(exc).__name__}")
    monkeypatch.setenv("TEST_DATABASE_URL", url.render_as_string(hide_password=False))
    return request.getfixturevalue("db_engine")


@pytest.fixture
def s4_runtime(s4_pg, real_mongo, tmp_path, monkeypatch):
    store, url = real_mongo
    sessions = sessionmaker(s4_pg, expire_on_commit=False)
    monkeypatch.setattr(settings, "mongo_enabled", True)
    monkeypatch.setattr(settings, "mongo_url", url)
    monkeypatch.setattr(settings, "mongo_db", "paper_analyzer_test")
    monkeypatch.setattr(settings, "storage_dir", tmp_path / "paper")
    monkeypatch.setattr(settings, "render_assets_dir", tmp_path / "assets")
    monkeypatch.setattr(settings, "seed_demo_accounts", False)
    monkeypatch.setattr(settings, "s0_demo_password", "Demo@2026")
    monkeypatch.setattr(main, "SessionLocal", sessions)
    with sessions.begin() as db:
        seed_builtin_templates(db)
        seed_s0_demo_users(db)

    def db_session():
        with sessions() as db:
            yield db

    monkeypatch.setitem(main.app.dependency_overrides, get_db, db_session)
    with TestClient(main.app) as client:
        assert _json(client.get("/api/v1/health"))["mongodb"] == "connected"
        yield client, sessions, store


def _sample(name):
    path = SAMPLE_DIR / name
    if not path.is_file():
        _missing_real_pdf(f"missing real PDF: {name}")
    return path.read_bytes()


@pytest.fixture
def nul_pdf():
    return _sample(NUL_PDF)


@pytest.fixture
def chart_pdfs():
    return {name: _sample(name) for name in (ECHARTS_PDF, STAT_PDF)}


def _nul_count(value):
    if isinstance(value, str):
        return value.count("\x00")
    if isinstance(value, list):
        return sum(_nul_count(item) for item in value)
    if isinstance(value, dict):
        return sum(_nul_count(key) + _nul_count(item) for key, item in value.items())
    return 0


def _rich_docx():
    with pymupdf.open() as pdf:
        page = pdf.new_page(width=260, height=150)
        page.insert_text((24, 24), "Observed counts")
        for col, height in enumerate((26, 52, 79)):
            page.draw_rect((30 + col * 55, 118-height, 58 + col * 55, 118), fill=(.2, .4, .6))
        png = page.get_pixmap(dpi=120, alpha=False).tobytes("png")
    doc = Document()
    doc.add_heading("第一章 研究结果", 1)
    doc.add_paragraph("这是一份带原图和合并单元格的回归样本。")
    doc.add_paragraph("表 1-1 统计结果", style="Caption")
    table = doc.add_table(rows=3, cols=3)
    for row in table.rows[:2]:
        row._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
    table.cell(0, 0).merge(table.cell(1, 0)).text = "实验组"
    table.cell(0, 1).merge(table.cell(0, 2)).text = "测量结果"
    table.cell(1, 1).text, table.cell(1, 2).text = "均值", "样本数"
    for cell, value in zip(table.rows[2].cells, ("甲组", "74.2", "12")):
        cell.text = value
    doc.add_picture(BytesIO(png))
    doc.add_paragraph("图 1-1 观测计数", style="Caption")
    output = BytesIO()
    doc.save(output)
    return output.getvalue(), png


def _version_url(workspace, version):
    return f"{API}/workspaces/{workspace['id']}/versions/{version['version_id']}"


def _completed(client, headers, url, expected="completed"):
    deadline = monotonic() + 75
    while monotonic() < deadline:
        data = _json(client.get(url, headers=headers))
        if data["analysis_status"] in {"completed", "failed"}:
            assert data["analysis_status"] == expected, data.get("parse_error")
            return data
        sleep(.07)
    pytest.fail("Analysis did not reach a terminal status")


def _assert_invalid(client, url, headers, **kwargs):
    response = client.get(url, headers=headers, **kwargs)
    assert response.status_code == 422, f"S4_ORDINARY_REJECTION: {response.status_code} for {url}"


def _workspace(client):
    secretary, _ = login(client, "sec_lin")
    student, _ = login(client, "stu_zhang")
    task = _publish(client, secretary, _task(client, secretary))
    workspace = _json(_claim(client, student, task), 201)
    return student, workspace


def _assert_migration_roundtrip(engine):
    config = Config(BACKEND_DIR / "alembic.ini")
    with engine.begin() as conn:
        config.attributes["connection"] = conn
        for revision, pointers in (("0004_s0_platform_core", False), ("head", True)):
            if pointers:
                command.upgrade(config, revision)
            else:
                command.downgrade(config, revision)
            tables = inspect(conn)
            papers = {column["name"]: column for column in tables.get_columns("papers")}
            versions = {column["name"]: column for column in tables.get_columns("paper_versions")}
            assert "parsed_ir" in papers and "rulebook_summary" in versions
            for columns, names in ((papers, ["ir_doc_id"]), (versions, ["artifact_doc_id", "render_doc_id"])):
                for name in names:
                    assert (name in columns) is pointers
                    if pointers:
                        assert columns[name]["nullable"] and columns[name]["type"].length == 96


def _reject_third_pointer_commit(engine):
    # Reject the completed row in PostgreSQL after all three documents were published to MongoDB.
    with engine.begin() as db:
        db.exec_driver_sql("""
            CREATE FUNCTION s4_probe_reject_commit() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                IF NEW.version_no = 3 AND NEW.render_doc_id IS NOT NULL THEN
                    RAISE EXCEPTION 'S4 probe rejects PG pointer commit';
                END IF;
                RETURN NEW;
            END; $$;
        """)
        db.exec_driver_sql("""
            CREATE TRIGGER s4_probe_reject_commit BEFORE UPDATE ON paper_versions
            FOR EACH ROW EXECUTE FUNCTION s4_probe_reject_commit();
        """)


def test_polyglot_worm_and_nul_lossless(nul_pdf, s4_runtime, s4_pg):
    client, sessions, store = s4_runtime
    _assert_migration_roundtrip(s4_pg)
    data = nul_pdf
    raw = parse_document(data, NUL_PDF).model_dump(mode="json")
    assert _nul_count(raw) == 45
    student, workspace = _workspace(client)
    first = _upload(client, student, workspace, NUL_PDF, data)
    _completed(client, student, _version_url(workspace, first))
    second = _upload(client, student, workspace, "20000_同一原件.pdf", data)
    _completed(client, student, _version_url(workspace, second))
    with sessions() as db:
        versions = [db.get(PaperVersion, UUID(item["version_id"])) for item in (first, second)]
        papers = [db.get(Paper, version.paper_id) for version in versions]
        ir_id = papers[0].ir_doc_id
        assert ir_id == papers[1].ir_doc_id == f"ir:{sha256(data).hexdigest()}:v1"
        assert all(paper.parsed_ir is None for paper in papers)
        assert versions[0].render_doc_id == versions[1].render_doc_id
        assert versions[0].artifact_doc_id != versions[1].artifact_doc_id
        saved_ids = [version.artifact_doc_id for version in versions]
        render_id = versions[0].render_doc_id
    assert store.load_ir(ir_id) == raw
    assert store.db[IR_HEADERS].count_documents({"sha256": sha256(data).hexdigest()}) == 1
    for identity in saved_ids:
        artifact = store.db[ARTIFACTS].find_one({"_id": identity})
        assert artifact["ir_doc_id"] == ir_id and "violations" in artifact and artifact["rulebook_entries"]

    _reject_third_pointer_commit(sessions.kw["bind"])
    orphan_data, _ = _rich_docx()
    third = _upload(client, student, workspace, "20000_回滚.docx", orphan_data)
    failed = _completed(client, student, _version_url(workspace, third), "failed")
    assert failed["verdict"] == "error"
    orphan_sha = sha256(orphan_data).hexdigest()
    orphan_ir = f"ir:{orphan_sha}:v2"
    orphan_render = store.db[RENDER_BLOCKS].find_one(
        {"record": "manifest", "_id": {"$regex": f"^render:{orphan_sha}:v2-[0-9a-f]{{16}}$"}}
    )["_id"]
    orphan_artifact = f"artifact:{third['version_id']}:v2"
    assert store.load_ir(orphan_ir) and store.get_render_summary(orphan_render)
    assert store.db[ARTIFACTS].find_one({"_id": orphan_artifact})
    with sessions() as db:
        row = db.get(PaperVersion, UUID(third["version_id"]))
        assert row.artifact_doc_id is None and row.render_doc_id is None
        assert db.get(Paper, row.paper_id).ir_doc_id is None
        assert db.get(PaperWorkspace, row.workspace_id).latest_valid_version_id == UUID(second["version_id"])
    removed = gc_unreferenced_documents(sessions, store)
    assert removed[IR_HEADERS] == removed[ARTIFACTS] == 1 and removed[RENDER_BLOCKS] > 1
    assert store.load_ir(orphan_ir) is None and store.get_render_summary(orphan_render) is None
    assert store.db[ARTIFACTS].find_one({"_id": orphan_artifact}) is None
    assert store.load_ir(ir_id) == raw and store.get_render_summary(render_id)
    assert all(store.db[ARTIFACTS].find_one({"_id": identity}) for identity in saved_ids)


def test_polymorphic_blocks_and_asset_auth(chart_pdfs, s4_runtime):
    client, sessions, store = s4_runtime
    secretary, mentor, _, student, _, outsider, _, targeted, public = _actors_and_tasks(client)
    with sessions.begin() as db:
        db.add(User(username="s4_unassigned_mentor", display_name="其他导师", role="mentor",
                    password_hash=hash_password(settings.s0_demo_password)))
    other_mentor, _ = login(client, "s4_unassigned_mentor")
    workspace = _json(_claim(client, student, targeted), 201)
    other_workspace = _json(_claim(client, outsider, public), 201)
    generated, png = _rich_docx()
    uploaded = _upload(client, student, workspace, "20000_制图.docx", generated)
    url = _version_url(workspace, uploaded)
    detail = _completed(client, student, url)
    assert {"paragraphs", "ir_summary", "violations", "rulebook_summary", "render_summary"} <= detail.keys()
    assert detail["paragraphs"] and detail["ir_summary"]
    assert detail["render_summary"]["block_counts"]["table"] == 1
    table, = _json(client.get(url + "/blocks", params={"kind": "table", "page": 1}, headers=student))["items"]
    assert table["table"]["rows"][0][0]["rowspan"] == 2
    assert table["table"]["rows"][0][1]["colspan"] == 2
    assert table["caption"].startswith("表")
    by_section = _json(client.get(url + "/blocks", params={"section": table["section_key"], "limit": 1}, headers=student))
    assert by_section["total"] >= 1 and len(by_section["items"]) == 1
    figure, = _json(client.get(url + "/blocks", params={"kind": "figure"}, headers=mentor))["items"]
    assert figure["caption"].startswith("图")
    sha = figure["figure"]["asset_sha256"]
    assert sha == sha256(png).hexdigest()
    asset_path = url + "/assets/" + sha
    asset = client.get(asset_path, headers=mentor)
    assert asset.content == png and asset.headers["content-type"] == "image/png"
    assert asset.headers["cache-control"] == "private, max-age=3600"
    for endpoint in (url + "/blocks", asset_path):
        _json(client.get(endpoint), 401)
        for role in (outsider, other_mentor, secretary):
            _json(client.get(endpoint, headers=role), 403)
    for params in ({"page": 0}, {"page": 9999}, {"kind": "sound"}, {"limit": 501}, {"offset": -1}):
        _assert_invalid(client, url + "/blocks", student, params=params)
    _json(client.get(url + "/assets/../invalid", headers=student), 404)
    _assert_invalid(client, url + "/assets/" + sha.upper(), student)

    for name in (ECHARTS_PDF, STAT_PDF):
        pdf_version = _upload(client, student, workspace, name, chart_pdfs[name])
        pdf_url = _version_url(workspace, pdf_version)
        pdf_detail = _completed(client, student, pdf_url)
        summary = pdf_detail["render_summary"]
        assert summary["block_counts"]["figure"] > 0 and summary["block_counts"]["table"] > 0
        assert store.db[RENDER_BLOCKS].count_documents({"render_doc_id": summary["render_doc_id"], "record": "block"}) > 0
        crop = _json(client.get(pdf_url + "/blocks", params={"kind": "figure", "limit": 1}, headers=student))["items"][0]
        crop_response = client.get(pdf_url + "/assets/" + crop["figure"]["asset_sha256"], headers=student)
        assert crop_response.status_code == 200 and crop_response.content.startswith(b"\x89PNG\r\n\x1a\n")
        _json(client.get(pdf_url + "/assets/" + sha, headers=student), 404)
        wrong = _version_url(other_workspace, pdf_version)
        _json(client.get(wrong + "/blocks", headers=mentor), 403)
        _json(client.get(wrong + "/assets/" + sha, headers=outsider), 404)


def test_mongo_rejudge_and_aggregation(nul_pdf, s4_runtime):
    client, sessions, store = s4_runtime
    student, workspace = _workspace(client)
    data = nul_pdf
    uploaded = _upload(client, student, workspace, NUL_PDF, data)
    _completed(client, student, _version_url(workspace, uploaded))
    version_id = UUID(uploaded["version_id"])
    with sessions() as db:
        version = db.get(PaperVersion, version_id)
        artifact_id = version.artifact_doc_id
        ir_id = db.get(Paper, version.paper_id).ir_doc_id
        rules = db.get(SpecSnapshot, version.spec_snapshot_id).rules_payload
        rule_dims = (CheckViolation.rule_code, CheckViolation.category, CheckViolation.severity)
        sql = db.execute(
            select(*rule_dims, func.count().label("violation_count"),
                   func.count(func.distinct(CheckRun.workspace_version_id)).label("affected_version_count"))
            .join(CheckRun, CheckRun.id == CheckViolation.check_run_id)
            .where(CheckRun.workspace_version_id == version_id)
            .group_by(*rule_dims).order_by(*rule_dims)
        ).mappings().all()
    assert sql and store.aggregate_violation_stats([version_id]) == [dict(row) for row in sql]
    artifact = store.db[ARTIFACTS].find_one({"_id": artifact_id})
    modified = deepcopy(rules)
    next(item for item in modified if item["rule_code"] == "PAGE_SIZE_A4")["params"]["width_mm"] = 220
    for projection in (rules, modified):
        expected = analyze_snapshot(file_bytes=data, file_name=NUL_PDF, file_ext="pdf", spec_snapshot_rules=projection)
        actual = rejudge_version_from_mongo(store, ir_id, NUL_PDF, "pdf", projection)
        fields = {"duration_ms", "parsed_ir"}
        assert actual.model_dump(mode="json", exclude=fields) == expected.model_dump(mode="json", exclude=fields)
        if projection is rules:
            raw_result = expected.model_dump(mode="json", exclude=fields)
            assert {key: artifact[key] for key in raw_result} == raw_result
    test_render_boundary_is_pure()


def test_s4_synthetic_polyglot_and_rejudge_without_private_pdfs(request, tmp_path):
    # Resolve during the test so a missing required service fails this case.
    client, sessions, store = request.getfixturevalue("s4_runtime")
    _assert_migration_roundtrip(sessions.kw["bind"])
    secretary, mentor, _, student, _, outsider, _, targeted, _ = _actors_and_tasks(client)
    workspace = _json(_claim(client, student, targeted), 201)
    pdf = make_pku_pdf(tmp_path, violation="PAGE_SIZE_A4").read_bytes()
    docx, png = _rich_docx()
    samples = {"pdf": ("20000_合成论文.pdf", pdf), "docx": ("20000_合成图文.docx", docx)}
    originals = {}
    for ext, (name, data) in samples.items():
        version = _upload(client, student, workspace, name, data)
        url = _version_url(workspace, version)
        detail = _completed(client, student, url)
        counts = detail["render_summary"]["block_counts"]
        assert counts["table"] > 0 and counts["figure"] > 0
        assert detail["paragraphs"] and detail["ir_summary"] and detail["violations"]
        originals[ext] = version

    pdf_url = _version_url(workspace, originals["pdf"])
    docx_url = _version_url(workspace, originals["docx"])
    docx_grid = _json(client.get(docx_url + "/blocks", params={"page": 1, "kind": "table"}, headers=student))
    table, = docx_grid["items"]
    assert table["caption"].startswith("表")
    assert table["table"]["rows"][0][0]["rowspan"] == 2
    assert table["table"]["rows"][0][1]["colspan"] == 2
    figure, = _json(client.get(docx_url + "/blocks", params={"kind": "figure"}, headers=mentor))["items"]
    png_hash = sha256(png).hexdigest()
    assert figure["figure"]["asset_sha256"] == png_hash
    docx_asset = docx_url + "/assets/" + png_hash
    response = client.get(docx_asset, headers=mentor)
    assert response.status_code == 200 and response.content == png
    assert response.headers["content-type"] == "image/png"
    assert response.headers["cache-control"] == "private, max-age=3600"
    pdf_figure = _json(client.get(pdf_url + "/blocks", params={"kind": "figure"}, headers=student))["items"][0]
    pdf_hash = pdf_figure["figure"]["asset_sha256"]
    crop = client.get(pdf_url + "/assets/" + pdf_hash, headers=student)
    assert crop.status_code == 200 and crop.content.startswith(b"\x89PNG\r\n\x1a\n")
    assert sha256(crop.content).hexdigest() == pdf_hash
    _json(client.get(pdf_url + "/assets/" + png_hash, headers=student), 404)
    for endpoint in (docx_url + "/blocks", docx_asset):
        _json(client.get(endpoint), 401)
        for actor in (secretary, outsider):
            _json(client.get(endpoint, headers=actor), 403)
    for params in ({"page": 0}, {"kind": "sound"}, {"limit": 501}, {"offset": -1}):
        _assert_invalid(client, docx_url + "/blocks", student, params=params)
    _assert_invalid(client, docx_url + "/assets/" + png_hash.upper(), student)

    _reject_third_pointer_commit(sessions.kw["bind"])
    distinct = Document(BytesIO(docx))
    distinct.add_paragraph("这一段专门触发关系库回滚探针。")
    buffer = BytesIO()
    distinct.save(buffer)
    orphan_data = buffer.getvalue()
    rejected = _upload(client, student, workspace, "20000_合成回滚.docx", orphan_data)
    rejected_id = UUID(rejected["version_id"])
    failed = _completed(client, student, _version_url(workspace, rejected), "failed")
    assert failed["verdict"] == "error"
    orphan_sha = sha256(orphan_data).hexdigest()
    orphan_ir = store.db[IR_HEADERS].find_one({"sha256": orphan_sha})["_id"]
    orphan_render = store.db[RENDER_BLOCKS].find_one(
        {"record": "manifest", "_id": {"$regex": f"^render:{orphan_sha}:"}}
    )["_id"]
    orphan_artifact = store.db[ARTIFACTS].find_one({"version_id": str(rejected_id)})["_id"]
    assert store.load_ir(orphan_ir) and store.get_render_summary(orphan_render)
    with sessions() as db:
        version = db.get(PaperVersion, rejected_id)
        assert version.artifact_doc_id is None and version.render_doc_id is None
        assert db.get(Paper, version.paper_id).ir_doc_id is None
        run, = db.scalars(select(CheckRun).where(CheckRun.workspace_version_id == rejected_id)).all()
        assert run.verdict == "error" and run.artifact_doc_id is None
        assert db.get(PaperWorkspace, version.workspace_id).latest_valid_version_id == UUID(
            originals["docx"]["version_id"]
        )

    ids = []
    for ext, (name, data) in samples.items():
        duplicate_name = f"20000_同一合成原件.{ext}"
        duplicate = _upload(client, student, workspace, duplicate_name, data)
        _completed(client, student, _version_url(workspace, duplicate))
        pair = [UUID(item["version_id"]) for item in (originals[ext], duplicate)]
        ids.extend(pair)
        digest = sha256(data).hexdigest()
        with sessions() as db:
            first, replay = (db.get(PaperVersion, identity) for identity in pair)
            paper, copied_paper = (db.get(Paper, candidate.paper_id) for candidate in (first, replay))
            ir_id = paper.ir_doc_id
            assert ir_id == copied_paper.ir_doc_id and ir_id.startswith(f"ir:{digest}:")
            assert paper.parsed_ir is None and copied_paper.parsed_ir is None
            assert first.render_doc_id and first.render_doc_id == replay.render_doc_id
            assert first.artifact_doc_id and replay.artifact_doc_id and first.artifact_doc_id != replay.artifact_doc_id
            rules = db.get(SpecSnapshot, first.spec_snapshot_id).rules_payload
        assert store.db[IR_HEADERS].count_documents({"sha256": digest}) == 1
        assert store.load_ir(ir_id) == parse_document(data, name).model_dump(mode="json")
        assert store.get_render_summary(first.render_doc_id)
        assert store.load_artifact(first.artifact_doc_id)["ir_doc_id"] == ir_id
        assert store.load_artifact(replay.artifact_doc_id)["ir_doc_id"] == ir_id
        modified = deepcopy(rules)
        next(item for item in modified if item["rule_code"] == "PAGE_SIZE_A4")["params"]["width_mm"] = 220
        for rule_set in (rules, modified):
            expected = analyze_snapshot(file_bytes=data, file_name=name, file_ext=ext, spec_snapshot_rules=rule_set)
            actual = rejudge_version_from_mongo(store, ir_id, name, ext, rule_set)
            assert actual.model_dump(mode="json", exclude={"duration_ms"}) == expected.model_dump(
                mode="json", exclude={"duration_ms"}
            )

    removed = gc_unreferenced_documents(sessions, store)
    assert removed[IR_HEADERS] == removed[ARTIFACTS] == 1
    assert removed[IR_PARAGRAPHS] > 0 and removed[RENDER_BLOCKS] > 1
    assert store.load_ir(orphan_ir) is None and store.get_render_summary(orphan_render) is None
    assert store.db[ARTIFACTS].find_one({"_id": orphan_artifact}) is None
    with sessions() as db:
        for identity in ids:
            version = db.get(PaperVersion, identity)
            assert store.load_ir(db.get(Paper, version.paper_id).ir_doc_id)
            assert store.get_render_summary(version.render_doc_id)
            assert store.load_artifact(version.artifact_doc_id)
        dims = (CheckViolation.rule_code, CheckViolation.category, CheckViolation.severity)
        sql = db.execute(
            select(*dims, func.count().label("violation_count"),
                   func.count(func.distinct(CheckRun.workspace_version_id)).label("affected_version_count"))
            .join(CheckRun, CheckRun.id == CheckViolation.check_run_id)
            .where(CheckRun.workspace_version_id.in_(ids))
            .group_by(*dims).order_by(*dims)
        ).mappings().all()
    assert sql and store.aggregate_violation_stats(ids) == [dict(row) for row in sql]


def test_render_boundary_is_pure():
    tree = ast.parse((BACKEND_DIR / "app/engine/render_blocks.py").read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            assert not any(item.name.startswith(("app.modules", "poc")) for item in node.names)
        if isinstance(node, ast.ImportFrom):
            assert not (node.module or "").startswith(("app.modules", "poc"))
            assert not any(item.name == "PKU_RULES_BY_CODE" for item in node.names)


def test_offline_document_store_lossless_projections_and_replay():
    digest = "a" * 64
    document = DocumentIR(file_name="sample.pdf", file_ext="pdf", page_count=1,
                          paragraphs=[ParagraphIR(index=0, page_no=1, text="a\x00b")])
    raw = document.model_dump(mode="json")
    store = InMemoryDocumentStore()
    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = [job.result() for job in [pool.submit(store.save_ir, digest, raw),
                                                 pool.submit(store.save_ir, digest, raw | {"file_name": "copy.pdf"})]]
    assert first == second == f"ir:{digest}:v1"
    stored = store.load_ir(first)
    assert stored["paragraphs"] == raw["paragraphs"]
    assert store.load_paragraphs_preview(first) == [{"index": 0, "page_no": 1, "section_key": None,
                                                     "role": "other", "object_kind": None, "bbox": None,
                                                     "text": "a\x00b"}]
    assert store.load_ir_summary(first)["page_count"] == 1
    changed = raw | {"paragraphs": [raw["paragraphs"][0] | {"text": "changed"}]}
    with pytest.raises(DocumentStoreError, match="Immutable"):
        store.save_ir(digest, changed)
    artifact_id = store.save_artifact("a1", "w1", 1, first, "b" * 64, {
        "violations": [{"rule_code": "BODY", "category": "typography", "severity": "error",
                        "location": {"excerpt": "a\x00b"}}], "rulebook_entries": [{"actual": "a\x00b"}],
    })
    artifact = store._one(ARTIFACTS, {"_id": artifact_id})
    assert artifact["violations"][0]["location"]["excerpt"] == "a\x00b"
    assert artifact["rulebook_entries"][0]["actual"] == "a\x00b"


def test_offline_docx_render_contains_original_image_and_spans():
    data, png = _rich_docx()
    ir = parse_document(data, "render.docx")
    result = extract_render_blocks(data, "docx", ir)
    assert result.block_counts["table"] == result.block_counts["figure"] == 1
    table, = [block for block in result.blocks if block["kind"] == "table"]
    assert [(cell["colspan"], cell["rowspan"]) for cell in table["table"]["rows"][0]] == [(1, 2), (2, 1)]
    assert result.assets[sha256(png).hexdigest()] == png


def test_offline_workspace_render_and_legacy_fallback(s0_client, tmp_path, monkeypatch):
    client = s0_client
    student, workspace = _workspace(client)
    data, png = _rich_docx()
    legacy = _upload(client, student, workspace, "20000_旧版.docx", data)
    legacy_url = _version_url(workspace, legacy)
    detail = _completed(client, student, legacy_url)
    assert detail["render_summary"]["render_doc_id"] is None
    assert _json(client.get(legacy_url + "/blocks", headers=student))["items"]
    monkeypatch.setattr(settings, "render_assets_dir", tmp_path / "assets")
    monkeypatch.setattr(main.app.state, "document_store", InMemoryDocumentStore())
    current = _upload(client, student, workspace, "20000_新版.docx", data)
    url = _version_url(workspace, current)
    detail = _completed(client, student, url)
    assert detail["render_summary"]["render_doc_id"].startswith(f"render:{sha256(data).hexdigest()}:v2-")
    rows = _json(client.get(url + "/blocks", params={"page": 1, "kind": "table"}, headers=student))
    assert set(rows) == {"version_id", "render_doc_id", "page", "total", "page_count", "pages", "items"}
    assert rows["total"] == 1 and rows["items"][0]["table"]["rows"][0][1]["colspan"] == 2
    asset = f"/assets/{sha256(png).hexdigest()}"
    assert client.get(url + asset, headers=student).content == png
    _json(client.get(legacy_url + asset, headers=student), 404)
    # An upgrade must preserve the source version and enforce student ownership.
    mentor, _ = login(client, "mentor_chen")
    outsider, _ = login(client, "stu_li")
    for headers in (mentor, outsider):
        _json(client.post(legacy_url + "/reanalyze", headers=headers), 403)
    rebuilt = _json(client.post(legacy_url + "/reanalyze", headers=student), 202)
    upgraded = _completed(client, student, _version_url(workspace, rebuilt))
    assert upgraded["version_no"] == detail["version_no"] + 1
    assert upgraded["render_summary"]["render_doc_id"] == detail["render_summary"]["render_doc_id"]
    assert _json(client.get(legacy_url, headers=student))["render_summary"]["render_doc_id"] is None
