"""Formal UI check with an isolated demo DB. Use the same dependencies as check_workspace.py."""
from io import BytesIO
import os
from uuid import uuid4

from PIL import Image
from check_workspace import OUT, expect, login, sample, submit, sync_playwright


def run(browser):
    mentor, sec, student = [login(browser, name) for name in ("mentor_chen", "sec_lin", "stu_zhang")]
    suffix = uuid4().hex[:6]
    group_name, task_name = "资料班" + suffix, "论文资料核验" + suffix
    mentor.click(".ws-topbar .cta-primary")
    mentor.fill("#class-name-input", group_name)
    submit(mentor)
    group = mentor.locator(".action-row").filter(has_text=group_name)
    code = group.locator(".mono").filter(has_text="邀请码").inner_text().split("：")[1]
    student.click(".ws-topbar .cta-primary")
    student.fill("#invite-code-input", code)
    submit(student)
    sec.set_viewport_size(dict(width=1440, height=900))
    sec.reload()
    sec.locator(".ws-sidebar").get_by_text("规范配置库").click()
    sec.get_by_text("查看与调参").first.click()
    rule = sec.locator("tr").filter(has_text="PAGE_SIZE_A4")
    rule.get_by_text("调整参数").click()
    width = sec.locator('[name="param-width_mm"]')
    initial = width.input_value()
    changed = "211" if initial != "211" else "212"
    width.fill(changed)
    sec.get_by_text("保存规则", exact=True).click()
    expect(sec.locator("dialog[open]")).to_have_count(0)
    sec.locator(".ws-sidebar").get_by_text("论文任务管理").click()
    sec.click(".ws-topbar .cta-primary")
    sec.fill("#task-title", task_name)
    sec.fill("#task-description", "请在附录中标明数据来源")
    sec.fill("#task-deadline", "2035-03-20")
    sec.fill("#review-deadline", "2035-03-28")
    sec.get_by_role("checkbox", name=group_name, exact=False).check()
    submit(sec)
    row = sec.locator("tr").filter(has_text=task_name)
    row.get_by_text("任务资料").click()
    file = sample()
    sec.set_input_files("dialog[open] input[type=file]", file)
    sec.get_by_text("上传模板", exact=True).click()
    expect(sec.get_by_text("下载模板", exact=True)).to_be_visible()
    sec.keyboard.press("Escape")
    row.get_by_text("发布并冻结快照").click()
    expect(row).to_contain_text("已发布")
    sec.locator(".ws-sidebar").get_by_text("规范配置库").click()
    rule.get_by_text("调整参数").click()
    width.fill(initial)
    sec.get_by_text("保存规则", exact=True).click()
    expect(sec.locator("dialog[open]")).to_have_count(0)
    mentor.reload()
    mentor.locator(".material-actions").filter(has_text=task_name).get_by_text("任务资料").click()
    picture = BytesIO()
    Image.new("RGB", (200, 65), "teal").save(picture, "PNG")
    for text in ("先整理样本", "请补充采样方案"):
        mentor.get_by_label("选题建议正文").fill(text)
        mentor.set_input_files('dialog[open] input[type=file]', dict(name="preview.png", mimeType="image/png", buffer=picture.getvalue()))
        mentor.get_by_text("发布选题建议", exact=True).click()
        expect(mentor.locator(".task-materials article").first).to_contain_text(text)
    student.reload()
    student.locator(".action-row").filter(has_text=task_name).get_by_text("一键认领", exact=True).click()
    student.locator(".doc-page").get_by_text("任务资料", exact=True).click()
    panel = student.locator(".task-materials")
    expect(panel).to_contain_text("标明数据来源")
    expect(panel).to_contain_text("评审截止")
    expect(panel).to_contain_text("选题价值与综述")
    expect(panel).to_contain_text("请补充采样方案")
    expect(panel).to_contain_text('"width_mm":' + changed)
    image = panel.locator("img").first
    assert image.evaluate("async e => { await e.decode(); return e.naturalWidth === 200; }")
    panel.get_by_text("建议历史", exact=False).click()
    expect(panel.get_by_text("先整理样本", exact=True)).to_be_visible()
    with student.expect_download() as download:
        panel.get_by_text("下载模板", exact=True).click()
    assert download.value.path().read_bytes() == file["buffer"]
    for w, h in [(390, 844), (768, 1024), (1440, 900)]:
        student.set_viewport_size(dict(width=w, height=h))
        assert panel.evaluate("e => e.scrollWidth <= e.clientWidth && e.getBoundingClientRect().right <= innerWidth")
        student.locator("dialog[open]").screenshot(path=OUT / f"materials-{w}.png")
    print("PASS rule edit, frozen basis, template bytes, advice revisions, image decode, mobile/tablet/desktop")


if __name__ == "__main__":
    with sync_playwright() as pw:
        run(pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH")))
