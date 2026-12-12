"""Run against a fresh local demo DB. Requires playwright, Chromium, python-docx and Pillow."""
import json
import os
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)
URL = "http://127.0.0.1:5173"
ROLES = {
    "stu_zhang": "论文任务与班级",
    "mentor_chen": "指导班级与学生论文进度",
    "sec_lin": "论文任务与规范快照",
}


def login(browser, name):
    page = browser.new_page(viewport={"width": 768, "height": 1024})
    page.set_default_timeout(6000)
    page.goto(URL)
    page.fill("#login-username", name)
    page.fill("#login-password", os.environ["S0_DEMO_PASSWORD"])
    page.click("button[type=submit]")
    expect(page.locator(".ws-main h1")).to_have_text(ROLES["stu_zhang" if name == "stu_li" else name])
    return page


def home(page, name):
    rows = []
    for width in [390, 759, 760, 768, 1024, 1080, 1081, 1440]:
        height = {390: 844, 1440: 900}.get(width, 1024)
        page.set_viewport_size(dict(width=width, height=height))
        main = page.locator(".ws-main")
        page.screenshot(path=OUT / f"{name}-{width}.png")
        metrics = main.evaluate("""m => {
            const box = m.getBoundingClientRect()
            const inside = el => {
                const r = el.getBoundingClientRect()
                return r.width > 0 && r.height > 0 && r.left >= box.left &&
                    r.right <= box.right && r.top >= 0 && r.bottom <= innerHeight
            }
            return {main: box.width, height: box.height,
                fits: document.documentElement.scrollWidth <= innerWidth &&
                    m.scrollWidth <= m.clientWidth && box.right <= innerWidth &&
                    inside(m.querySelector('h1')) && inside(m.querySelector('.ws-topbar .cta-primary'))}
        }""")
        ok = metrics["main"] >= width * .6 and metrics["height"] == height and metrics["fits"]
        if ok:
            main.locator(".ws-topbar .cta-primary").click()
            expect(page.locator("dialog[open]")).to_be_visible()
            page.keyboard.press("Escape")
            expect(page.locator("dialog[open]")).to_have_count(0)
        rows.append(dict(role=name, width=width, **metrics, passed=ok))
    page.set_viewport_size(dict(width=768, height=1024))
    return rows


def sample():
    from io import BytesIO

    from docx import Document
    from docx.oxml import OxmlElement
    from docx.shared import Pt
    from PIL import Image

    doc = Document()
    doc.add_paragraph("摘要")
    run = doc.add_paragraph().add_run("平板回归样本第一段。")
    run.font.size = Pt(28)
    run._r.append(OxmlElement("w:lastRenderedPageBreak"))
    doc.add_paragraph("第一章 绪论")
    doc.add_paragraph("平板回归样本第二段。").runs[0].font.size = Pt(26)
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).merge(table.cell(0, 1)).text = "合并标题"
    table.cell(1, 0).text = "甲"
    table.cell(1, 1).text = "乙"
    picture = BytesIO()
    Image.new("RGB", (144, 68), "teal").save(picture, format="PNG")
    doc.add_picture(picture)
    stream = BytesIO()
    doc.save(stream)
    return dict(name="sample.docx", mimeType="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                buffer=stream.getvalue())


def submit(page):
    page.click("dialog[open] button[type=submit]")
    expect(page.locator("dialog[open]")).to_have_count(0)


def workflow(student, mentor, secretary):
    mentor.click(".ws-topbar .cta-primary")
    mentor.fill("#class-name-input", "平板回归班")
    submit(mentor)
    code = mentor.locator(".action-row-meta .mono").filter(has_text="邀请码").inner_text().split("：")[1]
    secretary.reload()
    secretary.click(".ws-topbar .cta-primary")
    secretary.fill("#task-title", "平板回归任务")
    secretary.fill("#task-deadline", "2035-05-01")
    secretary.locator("dialog[open] input[type=checkbox]:not([aria-label])").check()
    submit(secretary)
    secretary.get_by_text("发布并冻结快照").click()
    expect(secretary.locator("main")).to_contain_text("已发布")
    student.click(".ws-topbar .cta-primary")
    student.fill("#invite-code-input", code)
    submit(student)
    student.get_by_text("一键认领", exact=True).click()
    student.locator(".ws-topbar .cta-primary", has_text="上传新版本").click()
    student.set_input_files("#paper-file-input", sample())
    submit(student)
    reader(student, "student")
    mentor.reload()
    mentor.get_by_text("查阅原文与检测").click()
    reader(mentor, "mentor")


def reader(page, role):
    expect(page.locator(".doc-stream")).to_contain_text("第一段", timeout=45000)
    for width, height in [(390, 844), (1440, 900), (768, 1024)]:
        page.set_viewport_size(dict(width=width, height=height))
        expect(page.locator(".ws-inspector")).to_be_in_viewport()
        page.get_by_label("收起右侧检查器").click()
        expect(page.locator(".doc-stream")).to_be_in_viewport()
        assert page.locator(".ws-main").evaluate("m => m.clientWidth >= innerWidth * .75")
        page.get_by_label("展开右侧检查器").click()
        expect(page.locator(".ws-inspector")).to_be_in_viewport()
        assert page.locator(".ws-main").evaluate("m => m.clientWidth === m.scrollWidth")
    expect(page.locator(".doc-stream")).to_be_in_viewport()
    page.get_by_label("下一页").click()
    expect(page.locator('.doc-stream [colspan="2"]')).to_have_text("合并标题")
    img = page.locator(".doc-stream img").first
    img.scroll_into_view_if_needed()
    assert img.evaluate("async el => {await el.decode(); return el.naturalWidth > 0}")
    page.screenshot(path=OUT / f"{role}-visuals.png")
    page.get_by_text("逐条定位", exact=False).click()
    para = page.locator('.doc-para[data-has-issue="true"]').first
    para.click()
    card = page.locator('.issue-card[data-active="true"]')
    expect(card).to_have_count(1)
    index = card.evaluate("el => [...document.querySelectorAll('button.issue-card')].indexOf(el)")
    card.click()
    page.get_by_label("上一页").click()
    expect(page.locator(".doc-stream")).to_contain_text("第一段")
    page.locator("button.issue-card").nth(index).click()
    expect(page.locator('.doc-stream [data-active="true"]')).to_be_in_viewport()
    expect(page.locator(".doc-stream")).to_contain_text("第二段")
    page.screenshot(path=OUT / f"{role}-location.png")
    print("PASS reader", role)


def late_membership(browser):
    mentor, sec, student = [login(browser, name) for name in ("mentor_chen", "sec_lin", "stu_li")]
    code = mentor.locator(".action-row-meta .mono").filter(has_text="邀请码").inner_text().split("：")[1]
    sec.click(".ws-topbar .cta-primary")
    sec.fill("#task-title", "先认领后入班")
    sec.fill("#task-deadline", "2035-05-01")
    submit(sec)
    sec.get_by_text("发布并冻结快照").click()
    expect(sec.get_by_text("已发布", exact=True)).to_have_count(2)
    student.reload()
    student.get_by_text("一键认领", exact=True).click()
    student.locator(".ws-topbar .cta-primary", has_text="上传新版本").click()
    student.set_input_files("#paper-file-input", sample())
    submit(student)
    expect(student.locator(".doc-stream")).to_contain_text("第一段", timeout=45000)
    student.reload()
    student.click(".ws-topbar .cta-primary")
    student.fill("#invite-code-input", code)
    submit(student)
    student.reload()
    expect(student.get_by_text("进入工作空间", exact=True)).to_be_visible()
    mentor.reload()
    expect(mentor.locator(".ws-main h1")).to_have_text(ROLES["mentor_chen"])
    row = mentor.locator("tr").filter(has_text="先认领后入班")
    expect(row).to_have_count(1)
    row.get_by_text("查阅原文与检测").click()
    expect(mentor.locator(".doc-stream")).to_contain_text("第一段")
    mentor.screenshot(path=OUT / "late-mentor.png")
    print("PASS late membership")


def manage_guidance(browser):
    mentor, sec, student = [login(browser, name) for name in ("mentor_chen", "sec_lin", "stu_li")]
    mentor.click(".ws-topbar .cta-primary")
    mentor.fill("#class-name-input", "第二指导班")
    submit(mentor)
    group = mentor.locator(".action-row").filter(has_text="第二指导班")
    invite = group.locator(".mono").filter(has_text="邀请码")
    old = invite.inner_text()
    mentor.once("dialog", lambda dialog: dialog.accept())
    group.get_by_text("重置邀请码").click()
    expect(invite).not_to_have_text(old)
    student.click(".ws-topbar .cta-primary")
    student.fill("#invite-code-input", invite.inner_text().split("：")[1])
    submit(student)
    sec.click(".ws-topbar .cta-primary")
    sec.fill("#task-title", "多班级分配验证")
    sec.fill("#task-deadline", "2035-05-01")
    submit(sec)
    sec.get_by_text("发布并冻结快照").click()
    expect(sec.get_by_text("已发布", exact=True)).to_have_count(3)
    student.reload()
    student.locator(".action-row").filter(has_text="多班级分配验证").get_by_text("一键认领", exact=True).click()
    expect(student.locator(".ws-topbar .cta-primary")).to_contain_text("上传新版本")
    mentor.reload()
    expect(mentor.locator("tr").filter(has_text="先认领后入班")).to_have_count(1)
    expect(mentor.locator("tr").filter(has_text="多班级分配验证")).to_have_count(0)
    sec.get_by_text("刷新分配名单").click()
    queue = sec.get_by_role("region", name="指导班级分配")
    choice = queue.get_by_role("combobox")
    expect(choice.locator("option")).to_have_count(3)
    choice.select_option(label="第二指导班 · 陈教授")
    sec.screenshot(path=OUT / "guidance.png")
    sec.once("dialog", lambda dialog: dialog.accept())
    queue.get_by_text("指定班级", exact=True).click()
    expect(queue.get_by_role("status")).to_contain_text("已为李华指定第二指导班")
    mentor.reload()
    expect(mentor.locator("tr").filter(has_text="多班级分配验证")).to_have_count(1)
    group.get_by_text("查看成员").click()
    expect(mentor.locator(".section-title").filter(has_text="第二指导班")).to_contain_text("成员名单 (1)")
    mentor.once("dialog", lambda dialog: dialog.accept())
    mentor.get_by_text("移出成员", exact=True).click()
    expect(mentor.locator(".section-title").filter(has_text="第二指导班")).to_contain_text("成员名单 (0)")
    mentor.reload()
    expect(mentor.locator("tr").filter(has_text="多班级分配验证")).to_have_count(1)
    print("PASS rotation, secretary selection and member removal")


def onboarding(browser):
    import secrets

    mentor = login(browser, "mentor_chen")
    sec = login(browser, "sec_lin")
    mentor.get_by_text("导入名单", exact=True).first.click()
    mentor.fill("#import-csv-input", "20990101,new_student,新生甲")
    submit(mentor)
    expect(mentor.locator("tr").filter(has_text="new_student")).to_have_count(1)
    student = browser.new_page(viewport={"width": 390, "height": 844})
    student.set_default_timeout(6000)
    for attempt in range(2):
        sec.get_by_text("开通账号与重置密码").click()
        dialog = sec.locator("dialog[open]")
        dialog.locator('[name=account]').fill("new_student")
        dialog.locator('[name=display_name]').fill("新生甲")
        dialog.locator('[name=student_no]').fill("20990101")
        dialog.get_by_role("checkbox").check()
        dialog.get_by_text("签发一次性设置码").click()
        code = dialog.locator("output").inner_text()
        dialog.get_by_text("完成并清除").click()
        expect(sec.locator("output")).to_have_count(0)
        password = secrets.token_urlsafe(20)
        if attempt:
            previous = student
            student = browser.new_page(viewport={"width": 390, "height": 844})
        student.goto(URL)
        student.get_by_text("首次设置或重置密码", exact=True).click()
        student.fill("#login-username", "new_student")
        student.fill("[name=code]", code)
        student.fill("#login-password", password)
        student.fill("[name=confirm]", password)
        student.get_by_text("确认设置密码").click()
        expect(student.get_by_role("status")).to_contain_text("密码已设置")
        student.fill("#login-password", password)
        student.click("button[type=submit]")
        expect(student.locator(".ws-main h1")).to_have_text(ROLES["stu_zhang"])
        expect(student.locator("main")).to_contain_text("已加入班级 (1)")
        if attempt:
            previous.reload()
            expect(previous.locator("#login-username")).to_be_visible()
    print("PASS imported student activation, reset and session revocation")


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        pages = {user: login(browser, user) for user in ROLES}
        rows = [row for user, page in pages.items() for row in home(page, user)]
        (OUT / "layout.json").write_text(json.dumps(rows, indent=2))
        failures = [row for row in rows if not row["passed"]]
        assert not failures, failures
        print("PASS", len(rows), "home layouts", browser.version)
        workflow(*pages.values())
        late_membership(browser)
        manage_guidance(browser)
        onboarding(browser)


if __name__ == "__main__":
    main()
