"""Exercise teacher and student discussions through independent browser contexts on local demo data."""
from io import BytesIO
import os
from uuid import uuid4

from docx import Document
from check_workspace import OUT, expect, login, sample, submit, sync_playwright


def prepare(browser):
    mentor, sec, student = [login(browser, name) for name in ("mentor_chen", "sec_lin", "stu_zhang")]
    suffix = uuid4().hex[:6]
    group_name, task = "评阅班" + suffix, "论文修改" + suffix
    mentor.click(".ws-topbar .cta-primary")
    mentor.fill("#class-name-input", group_name)
    submit(mentor)
    group = mentor.locator(".action-row").filter(has_text=group_name)
    code = group.locator(".mono").filter(has_text="邀请码").inner_text().split("：")[1]
    student.click(".ws-topbar .cta-primary")
    student.fill("#invite-code-input", code)
    submit(student)
    sec.reload()
    sec.click(".ws-topbar .cta-primary")
    sec.fill("#task-title", task)
    sec.fill("#task-deadline", "2035-03-20")
    sec.get_by_role("checkbox", name=group_name).check()
    submit(sec)
    row = sec.locator("tr").filter(has_text=task)
    row.get_by_text("任务资料").click()
    template = sample()
    sec.set_input_files("dialog[open] input[type=file]", template)
    sec.get_by_text("上传模板", exact=True).click()
    expect(sec.get_by_text("下载模板", exact=True)).to_be_visible()
    sec.keyboard.press("Escape")
    row.get_by_text("发布并冻结快照").click()
    expect(row).to_contain_text("已发布")
    for page in (student, mentor):
        page.set_viewport_size(dict(width=1440, height=900))
    student.reload()
    student.locator(".action-row").filter(has_text=task).get_by_text("一键认领", exact=True).click()
    student.locator(".doc-page").get_by_text("任务资料", exact=True).click()
    with student.expect_download() as download:
        student.get_by_text("下载模板", exact=True).click()
    assert download.value.path().read_bytes() == template["buffer"]
    student.keyboard.press("Escape")
    return mentor, student, task


def upload(student, n):
    file = sample()
    if n > 1:
        doc = Document(BytesIO(file["buffer"]))
        doc.add_paragraph(f"第{n}版已说明分层抽样方法。")
        out = BytesIO()
        doc.save(out)
        file.update(buffer=out.getvalue(), name="20260001_测试.docx")
    student.locator(".ws-topbar .cta-primary", has_text="上传新版本").click()
    student.set_input_files("#paper-file-input", file)
    submit(student)
    expect(student.locator(".doc-eyebrow")).to_contain_text(f"v{n}")
    expect(student.locator(".doc-stream")).to_contain_text("第一段", timeout=45000)


def enter(page, task, mentor):
    page.reload()
    row = page.locator("tr" if mentor else ".action-row").filter(has_text=task)
    row.get_by_text("查阅原文与检测" if mentor else "进入工作空间").click()
    expect(page.locator(".doc-stream")).to_contain_text("第一段")


def run(browser):
    mentor, student, task = prepare(browser)
    upload(student, 1)
    enter(mentor, task, True)
    mentor.locator(".doc-para").filter(has_text="第一段").get_by_text("提问").click()
    expect(mentor.locator(".discussion [data-source=auto]").first).to_be_visible()
    mentor.get_by_label("人工问题类别").select_option("方法")
    mentor.get_by_label("问题标题").fill("说明样本选择")
    mentor.get_by_label("修改建议").fill("请写明各组的抽样方式。")
    mentor.get_by_text("发布问题", exact=True).click()
    expect(mentor.locator(".discussion")).to_contain_text("说明样本选择")
    student.get_by_text("问题讨论", exact=True).click()
    auto = student.locator(".discussion [data-source=auto]").filter(has_text="原文第").first
    auto.locator(".issue-toggle").click()
    auto.get_by_text("查看原文", exact=True).click()
    expect(student.locator('.doc-stream [data-active=true]').first).to_be_in_viewport()
    student.get_by_label("问题来源").select_option("manual")
    student.get_by_label("问题类别", exact=True).select_option("方法")
    student.get_by_text("说明样本选择").click()
    expect(student.get_by_text("确认关闭")).to_have_count(0)
    student.get_by_label("评论", exact=True).fill("分组方法在新版末段。")
    student.get_by_text("发送评论").click()
    expect(student.locator(".discussion li")).to_have_count(2)
    upload(student, 2)
    student.get_by_text("已修改请复核", exact=True).click()
    expect(student.locator(".issue-toggle").filter(has_text="说明样本选择")).to_contain_text("待导师复核")
    upload(student, 3)
    student.get_by_label("问题来源").select_option("auto")
    student.get_by_label("问题类别", exact=True).select_option("")
    student.get_by_label("问题状态").select_option("closed")
    expect(student.locator(".discussion")).to_contain_text("论文文件命名")
    mentor.get_by_text("刷新讨论").click()
    mentor.locator(".discussion li").filter(has_text="已修改请复核").get_by_role("button").click()
    expect(mentor.locator(".doc-eyebrow")).to_contain_text("v2")
    mentor.get_by_label("下一页").click()
    expect(mentor.locator(".doc-stream")).to_contain_text("第2版已说明分层抽样方法")
    mentor.get_by_label("评论", exact=True).fill("采样方法已明确。")
    mentor.get_by_text("确认关闭").click()
    expect(mentor.locator(".issue-toggle").filter(has_text="说明样本选择")).to_contain_text("已关闭")
    for page, teacher in [(mentor, True), (student, False)]:
        enter(page, task, teacher)
        page.get_by_text("问题讨论", exact=True).click()
        page.get_by_label("问题来源").select_option("manual")
        page.get_by_text("说明样本选择").click()
        thread = page.locator(".discussion article")
        for text in ("已关闭", "采样方法已明确。", "分组方法在新版末段。", "v2"):
            expect(thread).to_contain_text(text)
        page.get_by_text("查看原文", exact=True).click()
        expect(page.locator(".doc-eyebrow")).to_contain_text("v1")
        expect(page.locator('.doc-para[data-active=true]')).to_contain_text("第一段")
        for width in (1440, 768, 390):
            page.set_viewport_size(dict(width=width, height=900))
            assert page.locator(".inspector-scroll").evaluate("e => e.scrollWidth <= e.clientWidth")
            if not teacher:
                page.screenshot(path=OUT / f"discussion-{width}.png")
    print("PASS concurrent discussions, v2 request during v3, auto closure, mentor verification, anchor and reload")


if __name__ == "__main__":
    with sync_playwright() as pw:
        run(pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH")))
