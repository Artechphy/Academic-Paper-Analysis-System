"""Exercise formal submission, continuous mentor review queue, and secretary realtime export in real Chromium."""
import csv
from io import BytesIO, StringIO
import os
from uuid import uuid4
from zipfile import ZipFile

from docx import Document
from check_workspace import OUT, expect, login, sample, submit, sync_playwright


def make_passing_docx(extra_text="终评验证正文内容。"):
    file = sample()
    doc = Document(BytesIO(file["buffer"]))
    doc.add_paragraph(extra_text)
    out = BytesIO()
    doc.save(out)
    return {"name": "20220101_终评论文.docx", "mimeType": file["mimeType"], "buffer": out.getvalue()}


def upload_draft(page, file, expected_ver):
    page.locator(".ws-topbar .cta-primary", has_text="上传新版本").click()
    page.set_input_files("#paper-file-input", file)
    submit(page)
    expect(page.locator(".doc-eyebrow")).to_contain_text(f"v{expected_ver}")
    expect(page.locator(".doc-stream")).to_contain_text("第一段", timeout=45000)


def check_viewports(page, prefix):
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

    suffix = uuid4().hex[:6]
    group_name = f"终评班{suffix}"
    task_title = f"终评任务{suffix}"

    # 1. Mentor creates class; both students join.
    mentor.click(".ws-topbar .cta-primary")
    mentor.fill("#class-name-input", group_name)
    submit(mentor)
    group_row = mentor.locator(".action-row").filter(has_text=group_name)
    code = group_row.locator(".mono").filter(has_text="邀请码").inner_text().split("：")[1]

    for student in (stu1, stu2):
        student.click(".ws-topbar .cta-primary")
        student.fill("#invite-code-input", code)
        submit(student)

    # 2. Secretary creates and publishes task targeting this class.
    sec.reload()
    sec.click(".ws-topbar .cta-primary")
    sec.fill("#task-title", task_title)
    sec.fill("#task-deadline", "2035-04-20")
    sec.get_by_role("checkbox", name=group_name).check()
    submit(sec)
    task_row = sec.locator("tr").filter(has_text=task_title)
    task_row.get_by_text("发布并冻结快照").click()
    expect(task_row).to_contain_text("已发布")

    # 3. Both students claim, upload v1, verify BR-001 (auto-pass does not mark final review approved), and submit formally.
    for student, extra in ((stu1, "张明首稿实验分析。"), (stu2, "李华首稿对照实验。")):
        student.reload()
        student.locator(".action-row").filter(has_text=task_title).get_by_text("一键认领", exact=True).click()
        upload_draft(student, make_passing_docx(extra), 1)
        expect(student.locator(".doc-header .prop-sheet")).to_contain_text("草稿阶段（未正式提交）")
        student.get_by_text("正式提交定稿", exact=True).click()
        expect(student.locator("dialog[open]")).to_contain_text("正式提交 #1")
        student.locator("dialog[open] .cta-primary").click()
        expect(student.locator(".submission-history")).to_contain_text("正式提交 #1")
        expect(student.locator(".doc-header .prop-sheet")).to_contain_text("已正式提交（#1 · 待导师终评）")

    # 4. Student 1 uploads a new draft v2 after formal submission -> #1 stays immutable (AC-09).
    upload_draft(stu1, make_passing_docx("张明后续草稿修订内容。"), 2)
    expect(stu1.locator(".submission-history")).to_contain_text("v1 · 20220101_终评论文.docx")
    check_viewports(stu1, "student-submission")

    # 5. Mentor opens continuous review queue, saves draft, reloads page to verify UX-05 restore.
    mentor.reload()
    mentor.locator(".ws-sidebar .nav-item").filter(has_text="终评队列").click()
    expect(mentor.locator(".review-queue-list")).to_contain_text("张明")
    expect(mentor.locator(".review-queue-list")).to_contain_text("李华")

    mentor.locator(".queue-item-btn").filter(has_text="张明").click()
    expect(mentor.locator(".review-stage")).to_contain_text("张明")
    expect(mentor.locator(".review-stage")).to_contain_text("不替代终评")

    # Quote a paragraph excerpt and enter 4 rubric scores + draft comment.
    mentor.locator(".review-para-item button", has_text="引用").first.click()
    expect(mentor.locator(".excerpt-chips")).to_contain_text("移除")
    score_inputs = mentor.locator(".rubric-grid input[type=number]")
    for idx, val in enumerate(("88", "90", "85", "92")):
        score_inputs.nth(idx).fill(val)
    expect(mentor.locator(".rubric-total-bar")).to_contain_text("88.3 / 100")
    mentor.fill("#final-review-comment", "方法严谨，数据详实，拟同意通过。")
    mentor.get_by_text("暂存草稿", exact=True).click()
    expect(mentor.locator(".review-save-status")).to_contain_text("草稿已暂存")

    # Verify draft is hidden from student (A-04) and shown as 评审中(草稿) on secretary board.
    stu1.reload()
    stu1.locator(".ws-sidebar .nav-item").filter(has_text=task_title).click()
    expect(stu1.locator(".submission-history")).not_to_contain_text("方法严谨")

    sec.locator("tr").filter(has_text=task_title).get_by_text("实时看板", exact=True).click()
    expect(sec.locator(".notion-table")).to_contain_text("评审中(草稿)")

    # Reload mentor browser -> verifies queue view, active paper, scores, comment, and excerpt restore (UX-05).
    mentor.reload()
    expect(mentor.locator(".review-stage")).to_contain_text("张明")
    expect(mentor.locator("#final-review-comment")).to_have_value("方法严谨，数据详实，拟同意通过。")
    expect(mentor.locator(".rubric-total-bar")).to_contain_text("88.3 / 100")
    check_viewports(mentor, "mentor-review-queue")

    # 6. One-click Save & Next (AC-10): submits Student 1 and immediately loads Student 2.
    mentor.locator(".review-form-panel .cta-primary", has_text="保存并进入下一篇").click()
    expect(mentor.locator(".review-stage")).to_contain_text("李华", timeout=15000)

    # 7. Mentor returns Student 2 for revision (D-02).
    score_inputs2 = mentor.locator(".rubric-grid input[type=number]")
    for idx, val in enumerate(("75", "72", "70", "76")):
        score_inputs2.nth(idx).fill(val)
    mentor.get_by_role("radio", name="退回修改").click()
    mentor.fill("#final-review-comment", "实验对照组不够完整，请补充后重交。")
    mentor.locator(".review-form-panel .cta-primary", has_text="提交终评结论").click()
    expect(mentor.locator(".review-save-status")).to_contain_text("终评已提交")

    # Student 1 sees approved result; Student 2 sees revision_requested and resubmit button.
    stu1.reload()
    stu1.locator(".ws-sidebar .nav-item").filter(has_text=task_title).click()
    expect(stu1.locator(".submission-history")).to_contain_text("终评通过")
    expect(stu1.locator(".submission-history")).to_contain_text("88.3")

    stu2.reload()
    stu2.locator(".ws-sidebar .nav-item").filter(has_text=task_title).click()
    expect(stu2.locator(".doc-header .prop-sheet")).to_contain_text("退回修改")
    expect(stu2.get_by_text("重新正式提交", exact=True)).to_be_visible()

    # 8. Secretary dashboard reflects live results without manual entry & exports CSV + XLSX (AC-11).
    sec.get_by_text("刷新", exact=True).click()
    expect(sec.locator(".metric-grid")).to_contain_text("已终评 2")
    expect(sec.locator(".metric-grid")).to_contain_text("通过 1")
    expect(sec.locator(".metric-grid")).to_contain_text("退回 1")
    check_viewports(sec, "secretary-dashboard")

    with sec.expect_download() as csv_dl:
        sec.locator(".dashboard-toolbar-actions .cta-primary", has_text="导出 CSV").click()
    csv_text = csv_dl.value.path().read_bytes().decode("utf-8-sig")
    csv_rows = list(csv.DictReader(StringIO(csv_text)))
    assert len(csv_rows) == 2
    by_name = {r["学生姓名"]: r for r in csv_rows}
    assert by_name["张明"]["终评结论"] == "通过" and by_name["张明"]["终评加权分"] == "88.3"
    assert by_name["李华"]["终评结论"] == "退回修改"

    with sec.expect_download() as xlsx_dl:
        sec.get_by_text("导出 Excel", exact=True).click()
    with ZipFile(BytesIO(xlsx_dl.value.path().read_bytes())) as zf:
        assert "xl/worksheets/sheet1.xml" in zf.namelist()

    print("PASS formal submission snapshot, draft reload restore, save-and-next queue, return-for-revision, realtime board & CSV/XLSX export")


if __name__ == "__main__":
    with sync_playwright() as pw:
        run(pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH")))
