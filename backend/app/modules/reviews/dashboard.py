"""Secretary realtime task dashboard and unified CSV/Excel export."""
import csv
from datetime import UTC, datetime
from io import BytesIO, StringIO
from typing import Literal
from urllib.parse import quote
from uuid import UUID
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile

from fastapi import APIRouter, Query, Response
from sqlalchemy import func, select

from app.db.models import (
    ClassGroup, ClassMembership, FinalReview, FormalSubmission, PaperTask, PaperWorkspace, ReviewRound, SpecSnapshot,
    SubmissionGraceGrant, User,
)
from app.modules.auth.router import Actor, Database, require_role
from app.modules.reviews.consensus import (
    CONSENSUS_STATUS_LABELS,
    ROUND_MODE_LABELS_ZH,
    evaluate_task_consensus,
)
from app.modules.tasks.router import get_task

router = APIRouter(tags=["教秘汇总"])

StageFilter = Literal[
    "all",
    "unclaimed",
    "not_submitted",
    "submitted",
    "pending_review",
    "draft_review",
    "disputed",
    "arbitrated",
    "reviewed",
    "approved",
    "revision_requested",
    "rejected",
]

SUBMISSION_LABELS = {
    "unclaimed": "未认领",
    "not_submitted": "已认领未提交",
    "submitted": "已正式提交",
}
AUTO_LABELS = {"pass": "通过", "fail": "未通过", "error": "解析失败"}
REVIEW_STATUS_LABELS = {
    "not_ready": "未进入终评",
    "pending": "待终评",
    "draft": "评审中(草稿)",
    "disputed": "分歧待仲裁",
    "reviewed": "已终评",
}
VERDICT_LABELS = {
    "approved": "通过",
    "revision_requested": "退回修改",
    "rejected": "不通过",
}

EXPORT_COLUMNS = [
    ("student_no", "学号"),
    ("student_name", "学生姓名"),
    ("class_name", "所属班级"),
    ("mentor_name", "指导老师"),
    ("reviewer_name", "终评老师"),
    ("submission_status_label", "交付状态"),
    ("submission_sequence", "交付序号"),
    ("submitted_at_str", "正式提交时间"),
    ("overdue_label", "是否逾期"),
    ("spec_version", "规范快照版本"),
    ("auto_verdict_label", "自动检测结论"),
    ("error_count", "未解决Error数"),
    ("manual_open", "未关闭人工Issue数"),
    ("review_status_label", "终评进度"),
    ("review_verdict_label", "终评结论"),
    ("weighted_score_str", "终评加权分"),
    ("review_comment", "终评评语"),
    ("reviewed_at_str", "终评提交时间"),
    ("round_no_str", "评审轮次"),
    ("round_mode_label", "评审模式"),
    ("effective_reviewer_count_str", "有效评委数"),
    ("submitted_review_count_str", "已提交评委数"),
    ("consensus_status_label", "聚合状态"),
    ("arbitration_label", "仲裁标记"),
    ("reviewer_summary", "评委意见摘要"),
]


def _col_letter(idx: int) -> str:
    letters = []
    n = idx + 1
    while n > 0:
        n, rem = divmod(n - 1, 26)
        letters.append(chr(65 + rem))
    return "".join(reversed(letters))


def _safe_csv(value: str) -> str:
    if value and value[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def _build_xlsx(headers: list[str], rows: list[list[object]], sheet_name: str = "汇总") -> bytes:
    all_rows = [headers, *rows]
    sheet_xml_parts = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>',
    ]
    for r_idx, row in enumerate(all_rows, start=1):
        sheet_xml_parts.append(f'<row r="{r_idx}">')
        for c_idx, val in enumerate(row):
            ref = f"{_col_letter(c_idx)}{r_idx}"
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                sheet_xml_parts.append(f'<c r="{ref}" t="n"><v>{val}</v></c>')
            else:
                text_val = "" if val is None else str(val)
                sheet_xml_parts.append(f'<c r="{ref}" t="inlineStr"><is><t>{escape(text_val)}</t></is></c>')
        sheet_xml_parts.append("</row>")
    sheet_xml_parts.append("</sheetData></worksheet>")
    sheet_xml = "".join(sheet_xml_parts).encode("utf-8")

    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '</Types>'
    ).encode("utf-8")
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        '</Relationships>'
    ).encode("utf-8")
    workbook = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<sheets><sheet name="{escape(sheet_name[:31])}" sheetId="1" r:id="rId1"/></sheets>'
        '</workbook>'
    ).encode("utf-8")
    wb_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        '</Relationships>'
    ).encode("utf-8")

    buf = BytesIO()
    with ZipFile(buf, "w", ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", root_rels)
        zf.writestr("xl/workbook.xml", workbook)
        zf.writestr("xl/_rels/workbook.xml.rels", wb_rels)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    return buf.getvalue()


def _build_dashboard(
    db,
    task: PaperTask,
    *,
    class_id: UUID | None = None,
    mentor_id: UUID | None = None,
    stage: StageFilter = "all",
    q: str | None = None,
) -> dict:
    # 1. Load all claimed workspaces for this task along with their latest formal submission & review.
    latest_seq_sq = (
        select(
            FormalSubmission.workspace_id,
            func.max(FormalSubmission.sequence).label("max_seq"),
        )
        .where(FormalSubmission.task_id == task.id)
        .group_by(FormalSubmission.workspace_id)
        .subquery()
    )
    ws_rows = db.execute(
        select(PaperWorkspace, User, FormalSubmission, FinalReview)
        .join(User, User.id == PaperWorkspace.student_id)
        .outerjoin(latest_seq_sq, latest_seq_sq.c.workspace_id == PaperWorkspace.id)
        .outerjoin(
            FormalSubmission,
            (FormalSubmission.workspace_id == PaperWorkspace.id)
            & (FormalSubmission.sequence == latest_seq_sq.c.max_seq),
        )
        .outerjoin(
            FinalReview,
            (FinalReview.submission_id == FormalSubmission.id) & FinalReview.assignment_id.is_(None),
        )
        .where(PaperWorkspace.task_id == task.id)
    ).all()

    # Track whether any workspace with a latest submission has an earlier unsubmitted draft (EX-05).
    carried_draft_ws: set[UUID] = set()
    ws_ids_without_review = [ws.id for ws, _, sub, rev in ws_rows if sub is not None and rev is None]
    if ws_ids_without_review:
        carried_draft_ws = set(
            db.scalars(
                select(FinalReview.workspace_id)
                .where(FinalReview.workspace_id.in_(ws_ids_without_review), FinalReview.status == "draft")
                .distinct()
            ).all()
        )

    # Collect class / user names in bulk.
    target_uuids = [UUID(cid) for cid in (task.target_class_ids or [])]
    class_ids = set(target_uuids) | {ws.class_id for ws, _, _, _ in ws_rows if ws.class_id}
    classes = {g.id: g for g in db.scalars(select(ClassGroup).where(ClassGroup.id.in_(class_ids))).all()} if class_ids else {}

    user_ids = {g.mentor_id for g in classes.values()}
    for ws, _, _, rev in ws_rows:
        if ws.mentor_id:
            user_ids.add(ws.mentor_id)
        if ws.reviewer_id:
            user_ids.add(ws.reviewer_id)
        if rev:
            user_ids.add(rev.reviewer_id)
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(user_ids))).all()} if user_ids else {}

    # Load multi-round consensus evaluations for all latest submissions in O(1) queries.
    latest_sub_ids = [sub.id for _, _, sub, _ in ws_rows if sub is not None]
    consensus_map = evaluate_task_consensus(db, task.id, latest_sub_ids)
    total_locked_rounds = db.scalar(
        select(func.count(ReviewRound.id)).where(
            ReviewRound.task_id == task.id,
            ReviewRound.status.in_(("locked", "completed")),
        )
    ) or 0

    by_student: dict[UUID, dict] = {}
    for ws, student, sub, rev in ws_rows:
        grp = classes.get(ws.class_id) if ws.class_id else None
        eff_reviewer_id = (rev.reviewer_id if rev else None) or ws.reviewer_id or ws.mentor_id
        mentor = users.get(ws.mentor_id) if ws.mentor_id else None
        reviewer = users.get(eff_reviewer_id) if eff_reviewer_id else None

        snap = sub.snapshot if sub else {}
        published_rev = rev if (rev is not None and rev.status == "submitted") else None
        cons = consensus_map.get(sub.id) if sub is not None else None
        multi_active = cons is not None and cons.get("consensus_status") != "not_applicable"

        if sub is None:
            sub_status = "not_submitted"
            rev_status = "not_ready"
            eff_verdict = None
            eff_score = None
            eff_comment = None
            eff_reviewed_at = None
            round_no = None
            round_mode = None
            eff_reviewer_cnt = 0
            sub_review_cnt = 0
            consensus_status = "not_applicable"
            dispute_reason = None
            score_spread = None
            arbitration_triggered = False
            arbitration_round_no = None
            reviewer_summary = ""
        elif multi_active and cons is not None:
            sub_status = "submitted"
            consensus_status = cons["consensus_status"]
            if consensus_status in ("agreed", "arbitrated"):
                rev_status = "reviewed"
            elif consensus_status == "disputed":
                rev_status = "disputed"
            elif cons["submitted_review_count"] > 0 or cons.get("has_in_progress_draft"):
                rev_status = "draft"
            else:
                rev_status = "pending"
            eff_verdict = cons["final_verdict"]
            eff_score = cons["final_weighted_score"]
            eff_reviewed_at = cons.get("finalized_at_dt")
            round_no = cons["round_no"]
            round_mode = cons["round_mode"]
            eff_reviewer_cnt = cons["effective_reviewer_count"]
            sub_review_cnt = cons["submitted_review_count"]
            dispute_reason = cons["dispute_reason"]
            score_spread = cons["score_spread"]
            arbitration_triggered = bool(cons["arbitration_triggered"])
            arbitration_round_no = cons["arbitration_round_no"]
            reviewer_summary = cons["reviewer_summary"] or ""
            submitted_comments = [
                f"{item['reviewer_name']}：{item['comment']}"
                for item in cons.get("reviewer_breakdown", [])
                if item.get("status") == "submitted" and item.get("comment")
            ]
            eff_comment = " ｜ ".join(submitted_comments) if submitted_comments else None
        else:
            sub_status = "submitted"
            if rev is not None and rev.status == "submitted":
                rev_status = "reviewed"
            elif (rev is not None and rev.status == "draft") or ws.id in carried_draft_ws:
                rev_status = "draft"
            else:
                rev_status = "pending"
            eff_verdict = published_rev.verdict if published_rev else None
            eff_score = (
                float(published_rev.weighted_score)
                if published_rev and published_rev.weighted_score is not None
                else None
            )
            eff_comment = published_rev.comment if published_rev else None
            eff_reviewed_at = published_rev.submitted_at if published_rev else None
            round_no = 1 if published_rev else None
            round_mode = "mentor_default" if published_rev else None
            eff_reviewer_cnt = 1
            sub_review_cnt = 1 if published_rev else 0
            consensus_status = "not_applicable"
            dispute_reason = None
            score_spread = None
            arbitration_triggered = False
            arbitration_round_no = None
            reviewer_summary = ""

        by_student[student.id] = {
            "student_id": student.id,
            "student_no": student.student_no,
            "student_name": student.display_name,
            "class_id": ws.class_id,
            "class_name": grp.name if grp else None,
            "mentor_id": ws.mentor_id,
            "mentor_name": mentor.display_name if mentor else None,
            "reviewer_id": eff_reviewer_id,
            "reviewer_name": reviewer.display_name if reviewer else None,
            "workspace_id": ws.id,
            "workspace_status": ws.status,
            "claimed": True,
            "claimed_at": ws.claimed_at,
            "submission_status": sub_status,
            "submission_id": sub.id if sub else None,
            "submission_sequence": sub.sequence if sub else None,
            "submitted_at": sub.submitted_at if sub else None,
            "is_overdue": bool(sub.is_overdue) if sub else False,
            "file_name": sub.file_name if sub else None,
            "spec_version": snap.get("spec_version") if sub else None,
            "auto_verdict": snap.get("verdict") if sub else None,
            "auto_score": snap.get("score") if sub else None,
            "error_count": snap.get("error_count") if sub else None,
            "manual_open": snap.get("manual_open") if sub else None,
            "review_status": rev_status,
            "review_verdict": eff_verdict,
            "weighted_score": eff_score,
            "review_comment": eff_comment,
            "reviewed_at": eff_reviewed_at,
            "round_no": round_no,
            "round_mode": round_mode,
            "effective_reviewer_count": eff_reviewer_cnt,
            "submitted_review_count": sub_review_cnt,
            "consensus_status": consensus_status,
            "dispute_reason": dispute_reason,
            "score_spread": score_spread,
            "arbitration_triggered": arbitration_triggered,
            "arbitration_round_no": arbitration_round_no,
            "reviewer_summary": reviewer_summary,
        }

    # 2. Add eligible students from target classes who have not claimed yet.
    if target_uuids:
        member_rows = db.execute(
            select(ClassMembership, User)
            .join(User, User.id == ClassMembership.student_id)
            .where(
                ClassMembership.class_id.in_(target_uuids),
                ClassMembership.status == "active",
            )
            .order_by(ClassMembership.joined_at, ClassMembership.id)
        ).all()
        for membership, student in member_rows:
            if student.id in by_student:
                continue
            grp = classes.get(membership.class_id)
            mentor = users.get(grp.mentor_id) if grp else None
            by_student[student.id] = {
                "student_id": student.id,
                "student_no": student.student_no,
                "student_name": student.display_name,
                "class_id": membership.class_id,
                "class_name": grp.name if grp else None,
                "mentor_id": grp.mentor_id if grp else None,
                "mentor_name": mentor.display_name if mentor else None,
                "reviewer_id": grp.mentor_id if grp else None,
                "reviewer_name": mentor.display_name if mentor else None,
                "workspace_id": None,
                "workspace_status": None,
                "claimed": False,
                "claimed_at": None,
                "submission_status": "unclaimed",
                "submission_id": None,
                "submission_sequence": None,
                "submitted_at": None,
                "is_overdue": False,
                "file_name": None,
                "spec_version": None,
                "auto_verdict": None,
                "auto_score": None,
                "error_count": None,
                "manual_open": None,
                "review_status": "not_ready",
                "review_verdict": None,
                "weighted_score": None,
                "review_comment": None,
                "reviewed_at": None,
                "round_no": None,
                "round_mode": None,
                "effective_reviewer_count": 0,
                "submitted_review_count": 0,
                "consensus_status": "not_applicable",
                "dispute_reason": None,
                "score_spread": None,
                "arbitration_triggered": False,
                "arbitration_round_no": None,
                "reviewer_summary": "",
            }

    # Load active grace grants per student for this task.
    ts_now = datetime.now(UTC)
    active_grants: dict[UUID, dict] = {}
    for g in db.scalars(
        select(SubmissionGraceGrant)
        .where(
            SubmissionGraceGrant.task_id == task.id,
            SubmissionGraceGrant.revoked_at.is_(None),
            SubmissionGraceGrant.consumed_submission_id.is_(None),
            SubmissionGraceGrant.expires_at >= ts_now,
        )
        .order_by(SubmissionGraceGrant.expires_at.desc())
    ):
        active_grants.setdefault(
            g.student_id,
            {"id": g.id, "expires_at": g.expires_at, "reason": g.reason},
        )

    all_rows = sorted(
        (row | {"active_grace_grant": active_grants.get(row["student_id"])} for row in by_student.values()),
        key=lambda r: (r["class_name"] or "", r["student_no"] or "", r["student_name"] or "", str(r["student_id"])),
    )

    # 3. Compute task-wide summary from all_rows (exact same source of truth).
    mentor_map: dict[UUID, dict] = {}
    for row in all_rows:
        rid = row["reviewer_id"]
        if rid is None:
            continue
        bucket = mentor_map.setdefault(
            rid,
            {
                "reviewer_id": rid,
                "reviewer_name": row["reviewer_name"] or "未命名导师",
                "total": 0,
                "submitted": 0,
                "pending": 0,
                "draft": 0,
                "reviewed": 0,
            },
        )
        bucket["total"] += 1
        if row["submission_status"] == "submitted":
            bucket["submitted"] += 1
            if row["review_status"] in ("pending", "draft", "reviewed"):
                bucket[row["review_status"]] += 1

    summary = {
        "total_students": len(all_rows),
        "claimed_count": sum(1 for r in all_rows if r["claimed"]),
        "unclaimed_count": sum(1 for r in all_rows if not r["claimed"]),
        "submitted_count": sum(1 for r in all_rows if r["submission_status"] == "submitted"),
        "not_submitted_count": sum(1 for r in all_rows if r["submission_status"] != "submitted"),
        "overdue_count": sum(1 for r in all_rows if r["is_overdue"]),
        "compliance": {
            "pass": sum(1 for r in all_rows if r["auto_verdict"] == "pass"),
            "fail": sum(1 for r in all_rows if r["auto_verdict"] == "fail"),
            "error": sum(1 for r in all_rows if r["auto_verdict"] == "error"),
            "unsubmitted": sum(1 for r in all_rows if r["submission_status"] != "submitted"),
        },
        "review_progress": {
            "not_ready": sum(1 for r in all_rows if r["review_status"] == "not_ready"),
            "pending": sum(1 for r in all_rows if r["review_status"] == "pending"),
            "draft": sum(1 for r in all_rows if r["review_status"] == "draft"),
            "disputed": sum(1 for r in all_rows if r["review_status"] == "disputed"),
            "reviewed": sum(1 for r in all_rows if r["review_status"] == "reviewed"),
        },
        "multi_round": {
            "total_rounds": int(total_locked_rounds),
            "agreed_count": sum(1 for r in all_rows if r["consensus_status"] == "agreed"),
            "disputed_count": sum(1 for r in all_rows if r["consensus_status"] == "disputed"),
            "arbitrated_count": sum(1 for r in all_rows if r["consensus_status"] == "arbitrated"),
        },
        "verdicts": {
            "approved": sum(1 for r in all_rows if r["review_verdict"] == "approved"),
            "revision_requested": sum(1 for r in all_rows if r["review_verdict"] == "revision_requested"),
            "rejected": sum(1 for r in all_rows if r["review_verdict"] == "rejected"),
        },
        "mentor_progress": sorted(mentor_map.values(), key=lambda m: m["reviewer_name"]),
    }

    # 4. Apply filters for rows & export identically.
    filtered = all_rows
    if class_id is not None:
        filtered = [r for r in filtered if r["class_id"] == class_id]
    if mentor_id is not None:
        filtered = [r for r in filtered if r["mentor_id"] == mentor_id or r["reviewer_id"] == mentor_id]
    if stage == "unclaimed":
        filtered = [r for r in filtered if r["submission_status"] == "unclaimed"]
    elif stage == "not_submitted":
        filtered = [r for r in filtered if r["submission_status"] != "submitted"]
    elif stage == "submitted":
        filtered = [r for r in filtered if r["submission_status"] == "submitted"]
    elif stage == "pending_review":
        filtered = [r for r in filtered if r["review_status"] == "pending"]
    elif stage == "draft_review":
        filtered = [r for r in filtered if r["review_status"] == "draft"]
    elif stage == "disputed":
        filtered = [r for r in filtered if r["consensus_status"] == "disputed"]
    elif stage == "arbitrated":
        filtered = [r for r in filtered if r["consensus_status"] == "arbitrated"]
    elif stage == "reviewed":
        filtered = [r for r in filtered if r["review_status"] == "reviewed"]
    elif stage in ("approved", "revision_requested", "rejected"):
        filtered = [r for r in filtered if r["review_verdict"] == stage]
    if q and q.strip():
        needle = q.strip().lower()
        filtered = [
            r for r in filtered
            if any(
                needle in (str(r[k] or "").lower())
                for k in ("student_name", "student_no", "class_name", "mentor_name", "reviewer_name")
            )
        ]

    spec = db.get(SpecSnapshot, task.active_spec_snapshot_id) if task.active_spec_snapshot_id else None
    filter_options = {
        "classes": sorted(
            [{"id": g.id, "name": g.name} for g in classes.values()],
            key=lambda x: x["name"],
        ),
        "mentors": sorted(
            [
                {"id": m["reviewer_id"], "name": m["reviewer_name"]}
                for m in summary["mentor_progress"]
            ],
            key=lambda x: x["name"],
        ),
    }

    return {
        "task": {
            "id": task.id,
            "title": task.title,
            "status": task.status,
            "degree_level": task.degree_level,
            "submit_deadline": task.submit_deadline,
            "review_deadline": task.review_deadline,
            "active_spec_version": spec.version if spec else None,
        },
        "summary": summary,
        "filters": filter_options,
        "rows": filtered,
    }


def _format_export_row(row: dict) -> dict:
    def fmt_dt(dt):
        return dt.strftime("%Y-%m-%d %H:%M:%S") if dt else ""

    return {
        "student_no": row["student_no"] or "",
        "student_name": row["student_name"] or "",
        "class_name": row["class_name"] or "",
        "mentor_name": row["mentor_name"] or "",
        "reviewer_name": row["reviewer_name"] or "",
        "submission_status_label": SUBMISSION_LABELS.get(row["submission_status"], row["submission_status"]),
        "submission_sequence": row["submission_sequence"] if row["submission_sequence"] is not None else "",
        "submitted_at_str": fmt_dt(row["submitted_at"]),
        "overdue_label": "逾期" if row["is_overdue"] else ("正常" if row["submission_status"] == "submitted" else ""),
        "spec_version": row["spec_version"] or "",
        "auto_verdict_label": AUTO_LABELS.get(row["auto_verdict"], "") if row["auto_verdict"] else "",
        "error_count": row["error_count"] if row["error_count"] is not None else "",
        "manual_open": row["manual_open"] if row["manual_open"] is not None else "",
        "review_status_label": REVIEW_STATUS_LABELS.get(row["review_status"], row["review_status"]),
        "review_verdict_label": VERDICT_LABELS.get(row["review_verdict"], "") if row["review_verdict"] else "",
        "weighted_score_str": (
            f"{row['weighted_score']:g}" if row["weighted_score"] is not None else ""
        ),
        "review_comment": row["review_comment"] or "",
        "reviewed_at_str": fmt_dt(row["reviewed_at"]),
        "round_no_str": f"第 {row['round_no']} 轮" if row["round_no"] is not None else "",
        "round_mode_label": ROUND_MODE_LABELS_ZH.get(row["round_mode"], "") if row["round_mode"] else "",
        "effective_reviewer_count_str": (
            row["effective_reviewer_count"] if row["effective_reviewer_count"] else ""
        ),
        "submitted_review_count_str": (
            row["submitted_review_count"] if row["effective_reviewer_count"] else ""
        ),
        "consensus_status_label": (
            CONSENSUS_STATUS_LABELS.get(row["consensus_status"], row["consensus_status"])
            if row["submission_status"] == "submitted"
            else ""
        ),
        "arbitration_label": (
            f"已仲裁(第{row['arbitration_round_no']}轮)"
            if row["consensus_status"] == "arbitrated" and row["arbitration_round_no"]
            else (
                f"仲裁中(第{row['arbitration_round_no']}轮)"
                if row["arbitration_triggered"] and row["arbitration_round_no"]
                else ("待仲裁" if row["consensus_status"] == "disputed" else "否")
            )
        )
        if row["submission_status"] == "submitted"
        else "",
        "reviewer_summary": row["reviewer_summary"] or "",
    }


@router.get("/tasks/{task_id}/dashboard")
def task_dashboard(
    task_id: UUID,
    actor: Actor,
    db: Database,
    class_id: UUID | None = Query(default=None),
    mentor_id: UUID | None = Query(default=None),
    stage: StageFilter = Query(default="all"),
    q: str | None = Query(default=None),
):
    require_role(actor, "secretary")
    task = get_task(db, task_id)
    return _build_dashboard(db, task, class_id=class_id, mentor_id=mentor_id, stage=stage, q=q)


@router.get("/tasks/{task_id}/dashboard/export")
def export_task_dashboard(
    task_id: UUID,
    actor: Actor,
    db: Database,
    format: Literal["csv", "xlsx"] = Query(default="csv"),
    class_id: UUID | None = Query(default=None),
    mentor_id: UUID | None = Query(default=None),
    stage: StageFilter = Query(default="all"),
    q: str | None = Query(default=None),
):
    require_role(actor, "secretary")
    task = get_task(db, task_id)
    data = _build_dashboard(db, task, class_id=class_id, mentor_id=mentor_id, stage=stage, q=q)
    headers = [label for _, label in EXPORT_COLUMNS]
    formatted = [_format_export_row(r) for r in data["rows"]]
    base_name = f"{task.title}-汇总"

    if format == "csv":
        out = StringIO()
        writer = csv.writer(out)
        writer.writerow(headers)
        for row in formatted:
            writer.writerow([_safe_csv(str(row[key])) for key, _ in EXPORT_COLUMNS])
        payload = ("\ufeff" + out.getvalue()).encode("utf-8")
        return Response(
            payload,
            media_type="text/csv; charset=utf-8",
            headers={
                "Cache-Control": "private, no-store",
                "X-Content-Type-Options": "nosniff",
                "Content-Disposition": f"attachment; filename*=UTF-8''{quote(base_name + '.csv', safe='')}",
            },
        )

    xlsx_rows = [
        [
            row["weighted_score"] if key == "weighted_score_str" and row["weighted_score"] is not None
            else (formatted_row[key] if formatted_row[key] != "" else "")
            for key, _ in EXPORT_COLUMNS
        ]
        for row, formatted_row in zip(data["rows"], formatted)
    ]
    payload = _build_xlsx(headers, xlsx_rows, sheet_name="终评汇总")
    return Response(
        payload,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(base_name + '.xlsx', safe='')}",
        },
    )
