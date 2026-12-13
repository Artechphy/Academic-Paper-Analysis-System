"""Exercise S3 (P3.1 spec upgrade IR rejudge, P3.2 overdue grace/audit/archive, P3.3 role todo homes & DOCX assistant) in real Chromium."""
from io import BytesIO
from uuid import uuid4

from docx import Document
from check_workspace import OUT, expect, login, sample, submit, sync_playwright


def make_docx(name: str, extra_text: str):
    file = sample()
    doc = Document(BytesIO(file["buffer"]))
    doc.add_paragraph(extra_text)
    out = BytesIO()
    doc.save(out)
    return {"name": name, "mimeType": file["mimeType"], "buffer": out.getvalue()}


def upload_draft(page, file, expected_ver: int):
    page.locator(".ws-topbar .cta-primary", has_text="上传新版本").click()
    page.set_input_files("#paper-file-input", file)
    submit(page)
    expect(page.locator(".doc-eyebrow")).to_contain_text(f"v{expected_ver}")
    expect(page.locator(".doc-stream")).to_contain_text("第一段", timeout=45000)


def check_viewports(page, prefix: str):
    for width, height in ((1440, 900), (768, 1024), (390, 844)):
        page.set_viewport_size({"width": width, "height": height})
        page.wait_for_timeout(150)
        overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        assert overflow <= 1, f"{prefix} horizontal overflow {overflow}px at {width}x{height}"
        page.screenshot(path=OUT / f"{prefix}-{width}.png")
    page.set_viewport_size({"width": 1440, "height": 900})


def run(browser):
    mentor, sec, stu1, stu2 = [login(browser, name) for name in ("mentor_chen", "sec_lin", "stu_zhang", "stu_li")]
    for p in (mentor, sec, stu1, stu2):
        p.set_viewport_size({"width": 1440, "height": 900})

    # Verify all 3 roles land on unified Todo Home (P3.3)
    expect(stu1.locator(".doc-title")).to_contain_text("今日待办事项")
    expect(mentor.locator(".doc-title")).to_contain_text("指导与终评事项")
    expect(sec.locator(".doc-title")).to_contain_text("任务运行与待办概览")

    suffix = uuid4().hex[:6]
    group_name = f"S3联调班{suffix}"
    task_title = f"S3升版任务{suffix}"
    late_task_title = f"S3宽限任务{suffix}"

    # 1. Mentor creates class; both students join via invite code.
    mentor.locator(".ws-sidebar .nav-item", has_text="班级与学生进度").click()
    mentor.locator(".ws-topbar .cta-primary", has_text="新建班级").click()
    mentor.fill("#class-name-input", group_name)
    submit(mentor)
    group_row = mentor.locator(".action-row").filter(has_text=group_name)
    code = group_row.locator(".mono").filter(has_text="邀请码").inner_text().split("：")[1]

    for student in (stu1, stu2):
        student.locator(".ws-topbar .cta-primary", has_text="加入班级").click()
        student.fill("#invite-code-input", code)
        submit(student)

    # 2. Secretary creates & publishes main task for P3.1 + P3.3
    sec.reload()
    sec.locator(".ws-topbar .cta-primary", has_text="新建论文任务").click()
    sec.fill("#task-title", task_title)
    sec.fill("#task-deadline", "2035-06-20")
    sec.get_by_role("checkbox", name=group_name).check()
    submit(sec)
    task_row = sec.locator("tr").filter(has_text=task_title)
    task_row.get_by_text("发布并冻结快照").click()
    expect(task_row).to_contain_text("已发布")

    # 3. Student 1 claims from unified Todo Home, uploads v1, submits #1 under v1.0.0; Mentor approves #1
    stu1.reload()
    expect(stu1.locator(".todo-list")).to_contain_text(task_title)
    check_viewports(stu1, "student-home")
    stu1.locator(".todo-card").filter(has_text=task_title).get_by_role("button", name="一键认领").click()
    upload_draft(stu1, make_docx("bad_s3_s1.docx", "学生一旧规范定稿。"), 1)
    stu1.get_by_text("正式提交定稿", exact=True).click()
    expect(stu1.locator("dialog[open]")).to_contain_text("正式提交 #1")
    stu1.locator("dialog[open] .cta-primary").click()
    expect(stu1.locator(".submission-history")).to_contain_text("正式提交 #1")

    mentor.reload()
    mentor.locator(".ws-sidebar .nav-item", has_text="今日待办").click()
    expect(mentor.locator(".todo-list")).to_contain_text("终评待办")
    check_viewports(mentor, "mentor-home")
    mentor.locator(".todo-card").filter(has_text="终评待办").get_by_role("button", name="继续连续终评").click()
    mentor.locator(".queue-item-btn").filter(has_text=task_title).filter(has_text="张明").click()
    expect(mentor.locator(".review-stage")).to_contain_text(task_title)
    score_inputs = mentor.locator(".rubric-grid input[type=number]")
    for idx, val in enumerate(("88", "89", "87", "90")):
        score_inputs.nth(idx).fill(val)
    mentor.locator(".verdict-group [role=radio]").first.click()
    mentor.fill("#final-review-comment", "依据初始规范终评通过。")
    mentor.locator(".review-form-panel .cta-primary").click()
    expect(mentor.locator(".queue-item-btn").filter(has_text=task_title).filter(has_text="张明")).to_contain_text("已终评", timeout=15000)

    # 4. Student 2 claims from Todo Home and uploads unsubmitted draft v1 with violating filename
    stu2.reload()
    stu2.locator(".todo-card").filter(has_text=task_title).get_by_role("button", name="一键认领").click()
    upload_draft(stu2, make_docx("bad_s3_s2.docx", "学生二未交草稿正文。"), 1)
    expect(stu2.locator(".ws-inspector")).to_contain_text("论文文件命名", timeout=15000)

    # 5. P3.1 Secretary upgrades spec snapshot to v1.1.0 relaxing FILE_NAME_PATTERN
    sec.locator(".ws-sidebar .nav-item", has_text="论文任务管理").click()
    task_row = sec.locator("tr").filter(has_text=task_title)
    task_row.get_by_text("规范升版", exact=True).click()
    dlg = sec.locator("dialog[open]")
    dlg.locator("#spec-upgrade-version").fill("1.1.0")
    dlg.locator("#spec-upgrade-summary").fill("放宽论文文件名正则，兼容下划线命名。")
    dlg.locator("#spec-upgrade-rule").select_option("FILE_NAME_PATTERN")
    dlg.locator("#spec-upgrade-params").fill('{"pattern": "^[\\\\w.-]+\\\\.(docx|pdf)$"}')
    dlg.locator(".cta-primary", has_text="确认发布新规范快照").click()
    expect(dlg).to_contain_text("FILE_NAME_PATTERN", timeout=15000)
    expect(dlg).to_contain_text("1 篇")
    dlg.get_by_text("关闭", exact=True).click()

    # 6. Student 2 sees spec upgrade todo on Home -> opens workspace -> views diff -> rejudges without re-upload
    stu2.locator(".ws-sidebar .nav-item", has_text="今日待办").click()
    expect(stu2.locator(".todo-list")).to_contain_text("按新规范 v1.1.0 免重传重判", timeout=15000)
    stu2.locator(".todo-card").filter(has_text=task_title).filter(has_text="免重传重判").get_by_role("button", name="查看变更并重判").click()
    expect(stu2.locator(".doc-pager[role=status]")).to_contain_text("规范已更新", timeout=15000)
    stu2.get_by_text("查看变更", exact=True).click()
    diff_dlg = stu2.locator("dialog[open]")
    expect(diff_dlg).to_contain_text("FILE_NAME_PATTERN")
    diff_dlg.locator(".cta-primary", has_text="立即按新规范免重传重判").click()
    expect(stu2.locator(".doc-header .prop-sheet")).to_contain_text("共 1 版", timeout=15000)

    # Verify Student 1 historical formal submission STILL shows old spec v1.0.0
    stu1.reload()
    stu1.locator(".ws-sidebar .nav-item").filter(has_text=task_title).click()
    expect(stu1.locator(".submission-history")).to_contain_text("规范 v1.0.0")

    # 7. P3.3 Student-only isolated DOCX assistant (D-03) -> auto-fix & import as v2
    stu2.get_by_text("DOCX 辅助修订", exact=True).click()
    assist_dlg = stu2.locator("dialog[open]")
    expect(assist_dlg).to_contain_text("独立辅助修订副本", timeout=15000)
    assist_dlg.get_by_text("一键格式微调", exact=True).click()
    expect(assist_dlg).to_contain_text("修订次 #", timeout=15000)
    assist_dlg.locator(".cta-primary", has_text="作为新草稿版本导入").click()
    expect(stu2.locator(".doc-eyebrow")).to_contain_text("v2", timeout=30000)
    expect(stu2.locator(".doc-header .prop-sheet")).to_contain_text("共 2 版")

    # Verify Mentor does NOT see student-only DOCX assistant button
    mentor.reload()
    mentor.locator(".ws-sidebar .nav-item").filter(has_text=task_title).filter(has_text="李华").first.click()
    expect(mentor.locator(".doc-header")).to_contain_text("李华")
    assert mentor.get_by_text("DOCX 辅助修订", exact=True).count() == 0

    # 8. P3.2 Overdue default reject -> Secretary per-student grace grant -> overdue submit -> audit & archive
    sec.locator(".ws-sidebar .nav-item", has_text="论文任务管理").click()
    sec.locator(".ws-topbar .cta-primary", has_text="新建论文任务").click()
    sec.fill("#task-title", late_task_title)
    sec.fill("#task-deadline", "2020-01-01")
    sec.fill("#review-deadline", "2020-01-10")
    sec.get_by_role("checkbox", name=group_name).check()
    submit(sec)
    late_row = sec.locator("tr").filter(has_text=late_task_title)
    late_row.get_by_text("发布并冻结快照").click()
    expect(late_row).to_contain_text("已发布")

    # Student 2 claims expired task, uploads v1, tries formal submit -> rejected
    stu2.locator(".ws-sidebar .nav-item", has_text="今日待办").click()
    expect(stu2.locator(".todo-list")).to_contain_text(late_task_title, timeout=15000)
    stu2.locator(".todo-card").filter(has_text=late_task_title).get_by_role("button", name="一键认领").click()
    upload_draft(stu2, make_docx("20220102_late.docx", "逾期宽限测试正文。"), 1)
    stu2.get_by_text("正式提交定稿", exact=True).click()
    expect(stu2.locator("dialog[open]")).to_contain_text("已超过提交截止时间")
    stu2.locator("dialog[open]").get_by_text("关闭", exact=True).click()

    # Secretary opens realtime dashboard & grants grace to Student 2 only
    late_row.get_by_text("实时看板", exact=True).click()
    stu2_row = sec.locator("tr").filter(has_text="李华")
    stu2_row.get_by_text("授宽限", exact=True).click()
    grace_dlg = sec.locator("dialog[open]")
    grace_dlg.locator("#grace-reason-input").fill("因病医院证明批准宽限 48 小时")
    grace_dlg.locator(".cta-primary", has_text="确认授予宽限权限").click()
    expect(grace_dlg).to_contain_text("因病医院证明批准宽限 48 小时", timeout=15000)
    grace_dlg.get_by_text("取消", exact=True).click()
    expect(stu2_row).to_contain_text("宽限至")
    check_viewports(sec, "secretary-grace-board")

    # Student 2 reloads Todo Home -> sees grace_submit todo -> submits with is_overdue=True
    stu2.locator(".ws-sidebar .nav-item", has_text="今日待办").click()
    expect(stu2.locator(".todo-list")).to_contain_text("在宽限期内正式提交", timeout=15000)
    stu2.locator(".todo-card").filter(has_text="宽限期内正式提交").get_by_role("button", name="前往正式提交").click()
    stu2.get_by_text("正式提交定稿", exact=True).click()
    submit_dlg = stu2.locator("dialog[open]")
    expect(submit_dlg).to_contain_text("逾期宽限提交")
    expect(submit_dlg).to_contain_text("因病医院证明批准宽限 48 小时")
    submit_dlg.locator(".cta-primary").click()
    expect(stu2.locator(".submission-history")).to_contain_text("逾期提交", timeout=15000)

    # Secretary dashboard shows overdue submission + audit log + archive
    sec.get_by_text("刷新", exact=True).click()
    expect(sec.locator(".metric-grid")).to_contain_text("逾期 1")
    expect(sec.locator("tr").filter(has_text="李华")).to_contain_text("逾期提交")
    sec.get_by_text("延期/审计", exact=True).click()
    audit_dlg = sec.locator("dialog[open]")
    expect(audit_dlg).to_contain_text("授予逾期宽限")
    audit_dlg.locator("#manage-task-status").select_option("archived")
    audit_dlg.locator("#manage-task-reason").fill("测试结束归档留存")
    audit_dlg.locator(".cta-primary", has_text="确认归档任务").click()

    # Secretary Todo Home screenshot
    sec.locator(".ws-sidebar .nav-item", has_text="任务概览").click()
    expect(sec.locator(".doc-title")).to_contain_text("任务运行与待办概览")
    check_viewports(sec, "secretary-home")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        try:
            run(browser)
        finally:
            browser.close()
    print("S3 LIFECYCLE BROWSER E2E PASSED")
