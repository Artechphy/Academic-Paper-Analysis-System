"""Phase 3 tests: two-stage L1/L2 cross-version automatic Issue reconciliation."""
from __future__ import annotations

from dataclasses import dataclass, field
from uuid import uuid4

from sqlalchemy import select

from app.db.models import Issue, IssueEvent, Paper, PaperVersion, PaperWorkspace
from app.modules.issues.service import sync_issues, trigram_jaccard
from app.schemas.ir import DocumentIR, ParagraphIR
from tests.test_s0_platform_core import s0_client, s0_db  # noqa: F401


@dataclass
class _StubVersion:
    id: object
    workspace_id: object
    version_no: int
    check_run_id: object
    rulebook_summary: list[dict]


@dataclass
class _StubResult:
    parsed_ir: DocumentIR
    evaluated_codes: set[str]
    parse_status: str = "success"
    verdict: str = "fail"


def _make_entry(rule_code: str, para_idx: int, text: str, section: str = "body") -> dict:
    return {
        "rule_code": rule_code,
        "rule_name": "正文排版",
        "category": "typography",
        "scope": "point",
        "total_count": 1,
        "guidance": "请调整正文字体为宋体小四号",
        "representative_anchors": [
            {"paragraph_index": para_idx, "page": 1, "section": section, "excerpt": text[:80]}
        ],
    }


def _seed_workspace_and_versions(db, count: int = 2):
    """Create minimal workspace + version rows for foreign-key-safe Issue/IssueEvent testing."""
    from tests.test_s0_platform_core import _seed_minimal_workspace_fixture
    return _seed_minimal_workspace_fixture(db, count)


def test_trigram_jaccard_similarity_bounds():
    orig = "本文提出了一种基于自适应联邦聚合的异构模型训练方法并在真实数据集上进行了验证。"
    minor_edit = "本文提出了一种基于自适应联邦聚合的异构模型训练方法，并在真实数据集上进行了充分验证。"
    rewritten = "实验硬件环境采用四张高性能计算卡与高速互联网络，所有对比算法均运行十轮取均值。"
    assert trigram_jaccard(orig, minor_edit) >= 0.65
    assert trigram_jaccard(orig, rewritten) < 0.2


def test_cross_version_l1_shift_l2_fuzzy_and_rewrite_honesty(s0_client, s0_db, tmp_path):
    """Verify L1 shifted index close, L2 local-edit close/in-place update, and honest pending_confirmation."""
    from tests.fixtures_generator import make_fjnu_docx
    from tests.test_api import _json
    from tests.test_s0_platform_core import _analysis, _claim, _publish, _task, _upload, login

    client = s0_client
    sec, _ = login(client, "sec_lin")
    stu, _ = login(client, "stu_zhang")
    task = _publish(client, sec, _task(client, sec))
    ws = _json(_claim(client, stu, task), 201)
    ws_id = ws["id"]

    # Upload 2 real compliant versions to obtain valid FK rows for version_id / check_run_id
    p1 = make_fjnu_docx(tmp_path / "r1")
    v1_acc = _upload(client, stu, ws, p1.name, p1.read_bytes())
    v1_det = _analysis(client, stu, ws, v1_acc)
    p2 = make_fjnu_docx(tmp_path / "r2")
    v2_acc = _upload(client, stu, ws, p2.name, p2.read_bytes())
    v2_det = _analysis(client, stu, ws, v2_acc)

    orig_a = "本文针对联邦学习中的数据异质性问题，提出了一种自适应特征对齐与动态加权聚合算法。"
    orig_b = "在多中心医疗影像分类实验中，所提方法在通信开销降低三成的前提下提升了准确率。"
    orig_c = "本节首先回顾传统同步优化框架在掉队设备场景下的收敛瓶颈与梯度偏差问题。"
    orig_d = "最后我们对超参数敏感性展开系统消融分析，验证了核心正则项的有效性与稳定性。"

    # Version 1: 4 point issues on paragraphs 0, 1, 2, 3
    ir_v1 = DocumentIR(
        file_name="v1.docx", file_ext="docx", page_count=1,
        paragraphs=[
            ParagraphIR(index=0, page_no=1, section_key="body", text=orig_a),
            ParagraphIR(index=1, page_no=1, section_key="body", text=orig_b),
            ParagraphIR(index=2, page_no=1, section_key="body", text=orig_c),
            ParagraphIR(index=3, page_no=1, section_key="body", text=orig_d),
        ],
    )

    # Version 2:
    # - Insert a new paragraph at index 0 (shifting all indices by +1)
    # - orig_a (now index 1): exact text preserved, formatting FIXED -> L1 auto-close!
    # - orig_b (now index 2): locally edited (sim >= 0.65), formatting FIXED -> L2 auto-close!
    # - orig_c (now index 3): locally edited (sim >= 0.65), formatting STILL BROKEN -> L2 in-place update (no dup)!
    # - orig_d (now index 4): completely rewritten (sim < 0.65), no longer triggers -> honest pending_confirmation!
    edited_b = "在多中心医疗影像分类实验中，所提方法在通信开销降低三成的前提下显著提升了分类准确率。"
    edited_c = "本节首先回顾传统同步优化框架在掉队设备场景下的收敛瓶颈与梯度偏移问题。"
    rewritten_d = "附录列出了全部开源代码仓库地址、随机种子设置以及硬件平台的详细能耗监测日志。"

    ir_v2 = DocumentIR(
        file_name="v2.docx", file_ext="docx", page_count=1,
        paragraphs=[
            ParagraphIR(index=0, page_no=1, section_key="body", text="新增的前置背景介绍段落用于测试段落序号整体偏移。"),
            ParagraphIR(index=1, page_no=1, section_key="body", text=orig_a),
            ParagraphIR(index=2, page_no=1, section_key="body", text=edited_b),
            ParagraphIR(index=3, page_no=1, section_key="body", text=edited_c),
            ParagraphIR(index=4, page_no=1, section_key="body", text=rewritten_d),
        ],
    )

    from uuid import UUID
    ws_uuid = UUID(ws_id)
    v1_uuid, r1_uuid = UUID(v1_det["id"]), UUID(v1_det["run_id"])
    v2_uuid, r2_uuid = UUID(v2_det["id"]), UUID(v2_det["run_id"])

    with s0_db() as db:
        stub_v1 = _StubVersion(
            id=v1_uuid, workspace_id=ws_uuid, version_no=1, check_run_id=r1_uuid,
            rulebook_summary=[
                _make_entry("BODY_TYPOGRAPHY", 0, orig_a),
                _make_entry("HEADING_TYPOGRAPHY", 1, orig_b),
                _make_entry("FIGURE_TABLE_CAPTION", 2, orig_c),
                _make_entry("REFERENCE_GBT7714", 3, orig_d),
            ],
        )
        sync_issues(
            db, stub_v1,
            _StubResult(ir_v1, {"BODY_TYPOGRAPHY", "HEADING_TYPOGRAPHY", "FIGURE_TABLE_CAPTION", "REFERENCE_GBT7714"}),
            digest="digest_v1",
        )
        db.commit()

        stub_v2 = _StubVersion(
            id=v2_uuid, workspace_id=ws_uuid, version_no=2, check_run_id=r2_uuid,
            rulebook_summary=[
                _make_entry("FIGURE_TABLE_CAPTION", 3, edited_c),
            ],
        )
        sync_issues(
            db, stub_v2,
            _StubResult(ir_v2, {"BODY_TYPOGRAPHY", "HEADING_TYPOGRAPHY", "FIGURE_TABLE_CAPTION", "REFERENCE_GBT7714"}),
            digest="digest_v2",
        )
        db.commit()

        issues = list(db.scalars(select(Issue).where(Issue.workspace_id == ws_uuid, Issue.source == "auto")))
        assert len(issues) == 4, f"Expected 4 issues (no duplicate on L2 in-place update), got {len(issues)}"
        by_code = {i.rule_code: i for i in issues}

        # Case 1 (L1 shifted index + fixed): closed
        assert by_code["BODY_TYPOGRAPHY"].status == "closed"
        assert by_code["BODY_TYPOGRAPHY"].remaining == 0

        # Case 2 (L2 fuzzy local edit + fixed): closed with match_mode=fuzzy
        assert by_code["HEADING_TYPOGRAPHY"].status == "closed"
        assert by_code["HEADING_TYPOGRAPHY"].anchor.get("match_mode") == "fuzzy"
        assert by_code["HEADING_TYPOGRAPHY"].anchor.get("match_similarity", 0) >= 0.65

        # Case 3 (L2 fuzzy local edit + still broken): updated in-place to new index 3, remains open
        assert by_code["FIGURE_TABLE_CAPTION"].status == "open"
        assert by_code["FIGURE_TABLE_CAPTION"].anchor.get("paragraph_index") == 3
        assert by_code["FIGURE_TABLE_CAPTION"].anchor.get("match_mode") == "fuzzy"

        # Case 4 (complete rewrite): honestly pending_confirmation
        assert by_code["REFERENCE_GBT7714"].status == "pending_confirmation"
