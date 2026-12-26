"""Unified real-time todo home derived strictly from live database records (REQ-008 / UX-02 / UX-10)."""
from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import APIRouter
from sqlalchemy import func, select

from app.db.models import (
    ClassGroup, CommentDraft, CommentImport, FinalReview, FormalSubmission, Issue, PaperTask, PaperVersion, PaperWorkspace,
    SpecSnapshot, SubmissionGraceGrant, TaskSpecUpgrade, User,
)
from app.modules.auth.guidance import pending_guidance
from app.modules.auth.router import Actor, Database
from app.modules.reviews.consensus import submission_conclusions
from app.modules.reviews.dashboard import BEIJING, _build_dashboard
from app.modules.reviews.queue import _queue_entries
from app.modules.tasks.router import _access_context, _task_visible

router = APIRouter(tags=["统一待办"])


def _now() -> datetime:
    return datetime.now(UTC)


def _fmt_deadline(dt: datetime | None) -> str:
    if dt is None:
        return "未设截止"
    return dt.astimezone(BEIJING).strftime("%Y-%m-%d %H:%M")


def _student_todos(db, actor: User) -> dict:
    ts = _now()
    groups, claimed = _access_context(db, actor)
    all_tasks = db.scalars(select(PaperTask).order_by(PaperTask.submit_deadline.asc(), PaperTask.id)).all()
    visible_tasks = [t for t in all_tasks if _task_visible(t, actor, groups, claimed)]
    task_map = {t.id: t for t in visible_tasks}

    workspaces = db.scalars(
        select(PaperWorkspace).where(PaperWorkspace.student_id == actor.id).order_by(PaperWorkspace.updated_at.desc())
    ).all()
    ws_ids = [w.id for w in workspaces]

    # Batch load opinions, latest versions, submissions, published reviews, active grace grants, and upgrades.
    open_issues: dict[UUID, list[Issue]] = {wid: [] for wid in ws_ids}
    if ws_ids:
        for issue in db.scalars(
            select(Issue).where(Issue.workspace_id.in_(ws_ids), Issue.source == "manual", Issue.status != "closed")
        ):
            open_issues[issue.workspace_id].append(issue)

    latest_versions: dict[UUID, PaperVersion] = {}
    if ws_ids:
        for version in db.scalars(
            select(PaperVersion)
            .where(PaperVersion.workspace_id.in_(ws_ids), PaperVersion.is_void.is_(False))
            .order_by(PaperVersion.version_no.desc())
        ):
            latest_versions.setdefault(version.workspace_id, version)

    latest_subs: dict[UUID, FormalSubmission] = {}
    latest_revs: dict[UUID, FinalReview] = {}
    conclusions: dict[UUID, dict] = {}
    if ws_ids:
        for sub in db.scalars(
            select(FormalSubmission)
            .where(FormalSubmission.workspace_id.in_(ws_ids))
            .order_by(FormalSubmission.sequence.desc())
        ):
            latest_subs.setdefault(sub.workspace_id, sub)
        sub_ids = [s.id for s in latest_subs.values()]
        if sub_ids:
            conclusions = submission_conclusions(db, sub_ids)
            # The review that settled the conclusion: the arbitrator's or the last reviewer's, or else the mentor's.
            for rev in db.scalars(
                select(FinalReview)
                .where(FinalReview.submission_id.in_(sub_ids), FinalReview.status == "submitted")
                .order_by(FinalReview.submitted_at.asc(), FinalReview.id)
            ):
                conclusion = conclusions[rev.submission_id]
                if conclusion["state"] == "final" and (rev.assignment_id is not None) == (conclusion["by"] == "round"):
                    latest_revs[rev.workspace_id] = rev

    active_grants: dict[UUID, SubmissionGraceGrant] = {}
    for grant in db.scalars(
        select(SubmissionGraceGrant)
        .where(
            SubmissionGraceGrant.student_id == actor.id,
            SubmissionGraceGrant.revoked_at.is_(None),
            SubmissionGraceGrant.consumed_submission_id.is_(None),
            SubmissionGraceGrant.expires_at >= ts,
        )
        .order_by(SubmissionGraceGrant.expires_at.desc())
    ):
        active_grants.setdefault(grant.task_id, grant)

    latest_upgrades: dict[UUID, TaskSpecUpgrade] = {}
    if task_map:
        for upg in db.scalars(
            select(TaskSpecUpgrade)
            .where(TaskSpecUpgrade.task_id.in_(list(task_map)))
            .order_by(TaskSpecUpgrade.created_at.desc())
        ):
            latest_upgrades.setdefault(upg.task_id, upg)

    snap_ids = {t.active_spec_snapshot_id for t in visible_tasks if t.active_spec_snapshot_id}
    snaps = {s.id: s for s in db.scalars(select(SpecSnapshot).where(SpecSnapshot.id.in_(snap_ids)))} if snap_ids else {}

    items: list[dict] = []

    # 1. Highest priority: revision_requested (returned for revision)
    for ws in workspaces:
        task = task_map.get(ws.task_id) or db.get(PaperTask, ws.task_id)
        if task is None or task.status == "archived":
            continue
        if ws.status == "revision_requested":
            rev = latest_revs.get(ws.id)
            excerpt = (rev.comment[:80] + ("…" if len(rev.comment) > 80 else "")) if rev and rev.comment else "论文已退回修改，请查看终评意见"
            items.append({
                "id": f"resubmit:{ws.id}",
                "kind": "resubmit_revision",
                "priority": "high",
                "title": f"按退回意见修改并重新交付《{task.title}》",
                "why": f"终评退回修改：{excerpt}",
                "context": f"当前版本 v{ws.latest_version_no} · 提交截止 {_fmt_deadline(task.submit_deadline)}",
                "action_label": "进入空间修改重交",
                "completion_hint": "上传修订稿并重新执行正式提交",
                "outcome_hint": "重交后将生成新交付序号并自动回到导师终评队列",
                "task_id": task.id,
                "workspace_id": ws.id,
                "submission_id": latest_subs[ws.id].id if ws.id in latest_subs else None,
                "issue_id": None,
                "meta": {"latest_version_no": ws.latest_version_no},
            })

    # 2. Active overdue grace grant waiting for submission
    for ws in workspaces:
        task = task_map.get(ws.task_id) or db.get(PaperTask, ws.task_id)
        if task is None or task.status not in {"published", "closed"}:
            continue
        grant = active_grants.get(task.id)
        if grant and ws.status in {"in_progress", "revision_requested"} and (task.status == "closed" or ts > task.submit_deadline):
            items.append({
                "id": f"grace:{grant.id}",
                "kind": "grace_submit",
                "priority": "high",
                "title": f"在宽限期内正式提交《{task.title}》",
                "why": f"已获教秘逾期宽限（原因：{grant.reason}），宽限截止 {_fmt_deadline(grant.expires_at)}",
                "context": f"当前版本 v{ws.latest_version_no} · 提交记录将标记「逾期」",
                "action_label": "前往正式提交",
                "completion_hint": "在宽限截止前确认版本并正式提交",
                "outcome_hint": "提交后显示“已提交”，教秘看板同步更新",
                "task_id": task.id,
                "workspace_id": ws.id,
                "submission_id": None,
                "issue_id": None,
                "meta": {"grant_id": str(grant.id), "expires_at": grant.expires_at.isoformat()},
            })

    # 3. The specification changed after the newest draft was uploaded
    for ws in workspaces:
        task = task_map.get(ws.task_id) or db.get(PaperTask, ws.task_id)
        if task is None or task.status != "published" or ws.status not in {"in_progress", "revision_requested"}:
            continue
        ver = latest_versions.get(ws.id)
        if ver is None or task.active_spec_snapshot_id in (None, ver.spec_snapshot_id):
            continue
        snap = snaps.get(task.active_spec_snapshot_id)
        upg = latest_upgrades.get(task.id)
        items.append({
            "id": f"spec:{ws.id}",
            "kind": "spec_changed",
            "priority": "high",
            "title": f"《{task.title}》的规范已更新到 v{snap.version if snap else ''}",
            "why": f"教秘的变更说明：{upg.summary if upg else '请查看新的提交前清单'}",
            "context": f"v{ver.version_no} 是按旧规范上传的，正式提交时以新规范为准",
            "action_label": "查看变更",
            "completion_hint": "对照变更说明检查论文，需要修改时上传新版本",
            "outcome_hint": "平台只告知变化，不判断论文是否符合新规范",
            "task_id": task.id,
            "workspace_id": ws.id,
            "submission_id": None,
            "issue_id": None,
            "meta": {"version_id": str(ver.id), "version_no": ver.version_no, "new_spec_version": snap.version if snap else None},
        })

    # 4. Open opinions in active workspaces
    for ws in workspaces:
        task = task_map.get(ws.task_id) or db.get(PaperTask, ws.task_id)
        if task is None or task.status == "archived" or ws.status == "reviewed":
            continue
        issues = open_issues.get(ws.id, [])
        manual_open = sum(1 for i in issues if i.status != "awaiting_review")
        awaiting = sum(1 for i in issues if i.status == "awaiting_review")
        if manual_open > 0:
            items.append({
                "id": f"issues:{ws.id}",
                "kind": "fix_issues",
                "priority": "high" if (task.submit_deadline - ts) <= timedelta(days=3) else "normal",
                "title": f"处理《{task.title}》中的 {manual_open} 条未解决意见",
                "why": f"提交截止 {_fmt_deadline(task.submit_deadline)}" + (f"（另有 {awaiting} 项待导师复核，不阻塞改稿）" if awaiting else ""),
                "context": f"当前版本 v{ws.latest_version_no}",
                "action_label": "打开工作空间改稿",
                "completion_hint": "修改后上传新版本，逐条写明已改或未改",
                "outcome_hint": "导师复核后关闭意见",
                "task_id": task.id,
                "workspace_id": ws.id,
                "submission_id": None,
                "issue_id": None,
                "meta": {"manual_open": manual_open, "awaiting_review": awaiting},
            })
        # Not an alternative to the opinions above: the page no longer shows those (ADR-011).
        if ws.status == "in_progress" and ws.latest_version_no == 0 and task.status == "published":
            items.append({
                "id": f"upload:{ws.id}",
                "kind": "upload_draft",
                "priority": "normal",
                "title": f"上传《{task.title}》首版论文草稿",
                "why": f"已认领任务但尚未上传稿件 · 截止 {_fmt_deadline(task.submit_deadline)}",
                "context": "支持 .docx 或 .pdf 格式",
                "action_label": "进入空间上传",
                "completion_hint": "上传首稿",
                "outcome_hint": "生成 v1，可以在线阅读；Word 稿可以自查格式",
                "task_id": task.id,
                "workspace_id": ws.id,
                "submission_id": None,
                "issue_id": None,
                "meta": {},
            })
        # A paper returned before reviews were retired shows as submitted, so it needs a newer version to be asked for again.
        elif (submitted := latest_subs.get(ws.id)) and submitted.version_id == ws.latest_valid_version_id:
            continue
        elif ws.status in {"in_progress", "revision_requested"} and ws.latest_valid_version_id is not None and task.status == "published" and ts <= task.submit_deadline:
            items.append({
                "id": f"submit:{ws.id}",
                "kind": "submit_paper",
                "priority": "normal",
                "title": f"正式提交《{task.title}》定稿",
                "why": f"已上传 v{ws.latest_version_no}，{'还没有提交这一版' if submitted else '尚未正式提交'} · 截止 {_fmt_deadline(task.submit_deadline)}",
                "context": "正式提交固化不可变快照，之后仍可保留后续草稿",
                "action_label": "核对并正式提交",
                "completion_hint": "选定版本，核对规范后提交",
                "outcome_hint": "提交后显示“已提交”，导师检查这个版本",
                "task_id": task.id,
                "workspace_id": ws.id,
                "submission_id": None,
                "issue_id": None,
                "meta": {"latest_version_no": ws.latest_version_no},
            })

    # 5. Unclaimed applicable published tasks
    for task in visible_tasks:
        if task.status == "published" and task.id not in claimed:
            snap = snaps.get(task.active_spec_snapshot_id) if task.active_spec_snapshot_id else None
            items.append({
                "id": f"claim:{task.id}",
                "kind": "claim_task",
                "priority": "normal",
                "title": f"认领论文任务《{task.title}》",
                "why": f"新发布的适用任务 · 提交截止 {_fmt_deadline(task.submit_deadline)}",
                "context": f"规范 v{snap.version if snap else '1.0'} · 认领自动继承学号与班级导师信息",
                "action_label": "一键认领",
                "completion_hint": "点击一键认领创建个人论文工作空间",
                "outcome_hint": "立即查看统一资料与模板并开始上传稿件",
                "task_id": task.id,
                "workspace_id": None,
                "submission_id": None,
                "issue_id": None,
                "meta": {},
            })

    # 6. Recent published final reviews (informational feedback)
    for ws in workspaces:
        if ws.status == "reviewed" and ws.id in latest_revs:
            rev = latest_revs[ws.id]
            task = task_map.get(ws.task_id) or db.get(PaperTask, ws.task_id)
            if task is None:
                continue
            conclusion = conclusions[rev.submission_id]
            verdict_text = "终评通过" if conclusion["verdict"] == "approved" else "终评不通过"
            by_round = conclusion["by"] == "round"
            items.append({
                "id": f"result:{rev.id}",
                "kind": "view_result",
                "priority": "low",
                "title": f"查看《{task.title}》最终评审结果（{verdict_text}）",
                "why": f"{'评委' if by_round else '导师'}已给出终评结论（加权分 {conclusion['weighted_score']:g}）",
                "context": rev.comment[:80] if rev.comment else "点击进入空间查看完整评审意见",
                "action_label": "查看终评结论",
                "completion_hint": "查阅评分明细与评语",
                "outcome_hint": "历史交付快照与评语永久留档可查",
                "task_id": task.id,
                "workspace_id": ws.id,
                "submission_id": rev.submission_id,
                "issue_id": None,
                "meta": {"verdict": conclusion["verdict"], "weighted_score": conclusion["weighted_score"]},
            })

    return {
        "role": "student",
        "summary": {
            "total_todos": len(items),
            "high_priority": sum(1 for i in items if i["priority"] == "high"),
            "workspace_count": len(workspaces),
            "unclaimed_tasks": sum(1 for i in items if i["kind"] == "claim_task"),
        },
        "items": items,
    }


def _mentor_todos(db, actor: User) -> dict:
    items: list[dict] = []
    queue = _queue_entries(db, actor.id, None)
    pending_items = [e for e in queue if e["review_state"] != "submitted"]
    draft_count = sum(1 for e in pending_items if e["review_state"] == "draft")

    # 1. Continuous final review queue entry (always derived from live queue counts)
    if pending_items:
        first = pending_items[0]
        items.append({
            "id": "mentor:review-queue",
            "kind": "review_queue",
            "priority": "high",
            "title": f"终评待办：还有 {len(pending_items)} 篇正式交付待评",
            "why": f"其中 {draft_count} 篇有已暂存评审草稿，首篇为 {first['student_name']}《{first['task_title']}》",
            "context": f"共 {len(queue)} 篇已交付（已评 {len(queue) - len(pending_items)} 篇 / 待评 {len(pending_items)} 篇）",
            "action_label": "继续连续终评",
            "completion_hint": "完成四维打分、评语并点击「保存并进入下一篇」",
            "outcome_hint": "提交后实时同步学生端与教秘汇总看板，零人工填表",
            "task_id": first["task_id"],
            "workspace_id": first["workspace_id"],
            "submission_id": first["submission"]["id"],
            "issue_id": None,
            "meta": {
                "total_count": len(queue),
                "pending_count": len(pending_items),
                "draft_count": draft_count,
                "reviewed_count": len(queue) - len(pending_items),
            },
        })

    # 2. Manual issues awaiting mentor review
    awaiting_rows = db.execute(
        select(Issue, PaperWorkspace, PaperTask, User)
        .join(PaperWorkspace, PaperWorkspace.id == Issue.workspace_id)
        .join(PaperTask, PaperTask.id == PaperWorkspace.task_id)
        .join(User, User.id == PaperWorkspace.student_id)
        .where(
            (PaperWorkspace.mentor_id == actor.id) | (PaperWorkspace.reviewer_id == actor.id),
            Issue.source == "manual",
            Issue.status == "awaiting_review",
        )
        .order_by(Issue.created_at.desc(), Issue.id)
    ).all()
    for issue, ws, task, student in awaiting_rows:
        items.append({
            "id": f"review-issue:{issue.id}",
            "kind": "review_issue",
            "priority": "high",
            "title": f"复核 {student.display_name} 的修改申请：{issue.title}",
            "why": "学生已说明这条意见改好了，等你复核",
            "context": f"任务《{task.title}》 · 当前版本 v{ws.latest_version_no}",
            "action_label": "查阅并确认复核",
            "completion_hint": "核对修订后的正文，确认关闭，或写明原因退回待修改",
            "outcome_hint": "关闭人工问题并留存验证版本历史",
            "task_id": task.id,
            "workspace_id": ws.id,
            "submission_id": None,
            "issue_id": issue.id,
            "meta": {"student_name": student.display_name, "version_no": ws.latest_version_no},
        })

    # 3. Imported drafts that this mentor has not decided on
    draft_rows = db.execute(
        select(PaperVersion, func.count().label("drafts"), PaperWorkspace, PaperTask, User)
        .select_from(CommentDraft)
        .join(CommentImport, CommentImport.id == CommentDraft.import_id)
        .join(PaperVersion, PaperVersion.id == CommentImport.version_id)
        .join(PaperWorkspace, PaperWorkspace.id == CommentImport.workspace_id)
        .join(PaperTask, PaperTask.id == PaperWorkspace.task_id)
        .join(User, User.id == PaperWorkspace.student_id)
        .where(
            (PaperWorkspace.mentor_id == actor.id) | (PaperWorkspace.reviewer_id == actor.id),
            CommentImport.mentor_id == actor.id,
            CommentDraft.review_status == "pending",
        )
        .group_by(PaperVersion.id, PaperWorkspace.id, PaperTask.id, User.id)
        .order_by(func.max(CommentImport.created_at).desc(), PaperVersion.id)
    ).all()
    for version, drafts, ws, task, student in draft_rows:
        items.append({
            "id": f"review-drafts:{version.id}",
            "kind": "review_drafts",
            "priority": "high",
            "title": f"审核 {drafts} 条导入的意见草稿：{student.display_name} v{version.version_no}",
            "why": "逐条通过之前，学生看不到这些草稿",
            "context": f"任务《{task.title}》",
            "action_label": "逐条审核",
            "completion_hint": "每条通过、修改后通过，或驳回",
            "outcome_hint": "通过的意见和回复会标明 AI 辅助，学生即时可见",
            "task_id": task.id,
            "workspace_id": ws.id,
            "submission_id": None,
            "issue_id": None,
            "meta": {"student_name": student.display_name, "version_no": version.version_no,
                     "version_id": version.id, "draft_count": drafts},
        })

    # 4. Active supervised workspaces without formal submission yet (recent progress)
    active_ws = db.execute(
        select(PaperWorkspace, PaperTask, User)
        .join(PaperTask, PaperTask.id == PaperWorkspace.task_id)
        .join(User, User.id == PaperWorkspace.student_id)
        .where(
            (PaperWorkspace.mentor_id == actor.id) | (PaperWorkspace.reviewer_id == actor.id),
            PaperWorkspace.status.in_(("in_progress", "revision_requested")),
            PaperTask.status == "published",
        )
        .order_by(PaperWorkspace.updated_at.desc())
        .limit(5)
    ).all()
    for ws, task, student in active_ws:
        items.append({
            "id": f"guide:{ws.id}",
            "kind": "guide_student",
            "priority": "normal",
            "title": f"跟进 {student.display_name} 的论文写作（v{ws.latest_version_no}）",
            "why": "学生正在改稿中" if ws.latest_version_no > 0 else "学生已认领但尚未上传首稿",
            "context": f"任务《{task.title}》 · 截止 {_fmt_deadline(task.submit_deadline)}",
            "action_label": "进入协作空间",
            "completion_hint": "查阅正文，必要时在原文上提意见",
            "outcome_hint": "学生即时收到指导意见，不阻塞其继续改稿",
            "task_id": task.id,
            "workspace_id": ws.id,
            "submission_id": None,
            "issue_id": None,
            "meta": {"student_name": student.display_name, "version_no": ws.latest_version_no},
        })

    classes_count = db.scalar(
        select(func.count(ClassGroup.id)).where(ClassGroup.mentor_id == actor.id, ClassGroup.status == "active")
    ) or 0
    return {
        "role": "mentor",
        "summary": {
            "total_todos": len(items),
            "pending_reviews": len(pending_items),
            "draft_reviews": draft_count,
            "awaiting_issues": len(awaiting_rows),
            "pending_drafts": sum(row.drafts for row in draft_rows),
            "active_classes": classes_count,
        },
        "items": items,
    }


def _secretary_todos(db, actor: User) -> dict:
    ts = _now()
    items: list[dict] = []

    # 1. Pending guidance assignments
    unassigned_count = len(db.execute(pending_guidance()).all())
    if unassigned_count > 0:
        items.append({
            "id": "sec:pending-guidance",
            "kind": "assign_guidance",
            "priority": "high",
            "title": f"为 {unassigned_count} 个待分配工作空间指定指导班级",
            "why": "学生所属适用班级不唯一或未自动匹配，需教秘显式确认归属",
            "context": "仅指定班级与导师，不开放过程草稿查看权限",
            "action_label": "前往指定归属",
            "completion_hint": "在任务管理页的待分配队列中确认目标班级",
            "outcome_hint": "确认后对应导师可以查看和检查论文",
            "task_id": None,
            "workspace_id": None,
            "submission_id": None,
            "issue_id": None,
            "meta": {"unassigned_count": unassigned_count},
        })

    # 2. Live task overview cards for all active/published/closed tasks
    tasks = db.scalars(
        select(PaperTask)
        .where(PaperTask.status.in_(("published", "closed", "draft")))
        .order_by(PaperTask.submit_deadline.asc(), PaperTask.created_at.desc())
    ).all()

    total_submitted = total_reviewed = total_pending_review = 0
    for task in tasks:
        if task.status == "draft":
            items.append({
                "id": f"sec-draft:{task.id}",
                "kind": "publish_task",
                "priority": "normal",
                "title": f"发布草稿任务《{task.title}》并冻结规范快照",
                "why": f"当前仍为草稿，学生尚不可见 · 计划截止 {_fmt_deadline(task.submit_deadline)}",
                "context": "发布时自动固化不可变规范快照",
                "action_label": "前往发布任务",
                "completion_hint": "核对规范、模板附件与截止时间后点击发布",
                "outcome_hint": "适用学生首页立即出现该任务并可一键认领",
                "task_id": task.id,
                "workspace_id": None,
                "submission_id": None,
                "issue_id": None,
                "meta": {"status": task.status},
            })
            continue

        board = _build_dashboard(db, task)
        s = board["summary"]
        total_submitted += s["submitted_count"]
        total_reviewed += s["review_progress"]["reviewed"]
        total_pending_review += s["review_progress"]["pending"] + s["review_progress"]["draft"]
        near_deadline = task.submit_deadline <= ts + timedelta(days=3)
        is_past = ts > task.submit_deadline
        urgency = (
            f"已过提交截止（仍有 {s['not_submitted_count']} 人未提交，可按人授宽限）"
            if is_past and s["not_submitted_count"] > 0
            else (
                f"临近提交截止 {_fmt_deadline(task.submit_deadline)}"
                if near_deadline
                else f"提交截止 {_fmt_deadline(task.submit_deadline)}"
            )
        )
        items.append({
            "id": f"sec-task:{task.id}",
            "kind": "task_board",
            "priority": "high" if (is_past and s["not_submitted_count"] > 0) or near_deadline else "normal",
            "title": f"查看《{task.title}》的认领与提交进度",
            "why": urgency,
            "context": (
                f"认领 {s['claimed_count']}/{s['total_students']} · "
                f"提交 {s['submitted_count']}/{s['total_students']}"
            ),
            "action_label": "进入实时看板",
            "completion_hint": "核对缺口名单、处理宽限/升版或一键导出汇总表",
            "outcome_hint": "导出 CSV/Excel 与页面口径一致，零人工统计",
            "task_id": task.id,
            "workspace_id": None,
            "submission_id": None,
            "issue_id": None,
            "meta": {
                "status": task.status,
                "total_students": s["total_students"],
                "claimed_count": s["claimed_count"],
                "submitted_count": s["submitted_count"],
                "not_submitted_count": s["not_submitted_count"],
                "reviewed_count": s["review_progress"]["reviewed"],
                "overdue_count": s["overdue_count"],
                "active_spec_version": board["task"]["active_spec_version"],
            },
        })

    return {
        "role": "secretary",
        "summary": {
            "total_todos": len(items),
            "active_tasks": sum(1 for t in tasks if t.status in {"published", "closed"}),
            "unassigned_guidance": unassigned_count,
            "total_submitted": total_submitted,
            "total_reviewed": total_reviewed,
            "pending_review": total_pending_review,
        },
        "items": items,
    }


@router.get("/todos")
def get_role_todos(actor: Actor, db: Database):
    if actor.role == "student":
        return _student_todos(db, actor)
    if actor.role == "mentor":
        return _mentor_todos(db, actor)
    return _secretary_todos(db, actor)
