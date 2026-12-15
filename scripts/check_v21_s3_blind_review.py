"""Real Chromium E2E probe for V2.1-S3 (REQ-012@v1): secretary blind draw, D-09 student checklist & double-blind continuous queue."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from urllib import request as urllib_request
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
VENV_PYTHON = ROOT / "backend/.venv/bin/python"
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "report/v2.1-s3/screenshots"
OUT.mkdir(parents=True, exist_ok=True)
URL = os.getenv("V21_S3_BASE_URL", "http://127.0.0.1:5173")
API_BASE = f"{URL.rstrip('/')}/api/v2"

ROLES = {
    "stu_zhang": "今日待办事项",
    "stu_li": "今日待办事项",
    "mentor_chen": "指导与终评事项",
    "sec_lin": "任务运行与待办概览",
}


def generate_two_pdfs(tmp_dir: Path) -> tuple[Path, Path]:
    code = (
        "import pathlib, sys; sys.path.insert(0, 'backend');"
        "from tests.fixtures_generator import make_fjnu_pdf;"
        "d = pathlib.Path(sys.argv[1]);"
        "print(make_fjnu_pdf(d / '20220101_张明_原稿', violation='LINE_SPACING_MIN'));"
        "print(make_fjnu_pdf(d / '20220102_李华_原稿', violation='LINE_SPACING_MIN'))"
    )
    proc = subprocess.run([str(VENV_PYTHON), "-c", code, str(tmp_dir)], cwd=ROOT, check=True, capture_output=True, text=True)
    lines = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
    return Path(lines[0]), Path(lines[1])


def api_post(path: str, payload: dict, token: str | None = None) -> dict:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib_request.Request(
        f"{API_BASE}{path}",
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with urllib_request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def provision_blind_mentor(admin_password: str, suffix: str) -> tuple[str, str, str]:
    sec_login = api_post("/auth/login", {"username": "sec_lin", "password": admin_password})
    sec_token = sec_login["access_token"]
    username = f"mentor_blind_{suffix}"
    display_name = f"盲审专家{suffix}"
    mentor_password = f"{admin_password}#Blind2026"
    setup = api_post(
        "/auth/setup-codes",
        {
            "action": "create",
            "role": "mentor",
            "username": username,
            "student_no": None,
            "display_name": display_name,
        },
        token=sec_token,
    )
    api_post("/auth/set-password", {"username": username, "code": setup["code"], "password": mentor_password})
    return username, display_name, mentor_password


def login(browser, username: str, expected_heading: str | None = None, password: str | None = None):
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.set_default_timeout(15000)
    page.goto(URL)
    page.fill("#login-username", username)
    page.fill("#login-password", password or os.environ["S0_DEMO_PASSWORD"])
    page.click("button[type=submit]")
    expect(page.locator(".ws-main h1")).to_have_text(expected_heading or ROLES[username])
    return ctx, page


def submit_dialog(page):
    page.locator("dialog[open] button[type=submit]").click()
    expect(page.locator("dialog[open]")).to_have_count(0, timeout=20000)


def check_viewports(page, prefix: str) -> list[dict]:
    results = []
    for width, height in ((1440, 900), (768, 1024), (390, 844)):
        page.set_viewport_size({"width": width, "height": height})
        page.wait_for_timeout(200)
        overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        assert overflow <= 1, f"{prefix} overflow {overflow}px at {width}x{height}"
        shot = OUT / f"{prefix}-{width}.png"
        page.screenshot(path=shot)
        results.append({"viewport": f"{width}x{height}", "overflow_px": overflow, "screenshot": str(shot)})
    page.set_viewport_size({"width": 1440, "height": 900})
    return results


def main() -> int:
    password = os.getenv("S0_DEMO_PASSWORD")
    if not password:
        print(json.dumps({"status": "missing_demo_password"}))
        return 3

    suffix = uuid4().hex[:6]
    blind_username, blind_display, blind_password = provision_blind_mentor(password, suffix)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        try:
            mentor_ctx, mentor = login(browser, "mentor_chen")
            sec_ctx, sec = login(browser, "sec_lin")
            stu1_ctx, stu1 = login(browser, "stu_zhang")
            stu2_ctx, stu2 = login(browser, "stu_li")
            blind_ctx, blind = login(browser, blind_username, expected_heading="指导与终评事项", password=blind_password)

            group_name = f"V21S3盲审班{suffix}"
            task_title = f"V21S3双盲评审任务{suffix}"

            # 1. Mentor creates class; stu_zhang and stu_li join
            mentor.locator(".ws-sidebar .nav-item", has_text="班级与学生进度").click()
            mentor.locator(".ws-topbar .cta-primary", has_text="新建班级").click()
            mentor.fill("#class-name-input", group_name)
            submit_dialog(mentor)
            group_row = mentor.locator(".action-row").filter(has_text=group_name)
            invite = group_row.locator(".mono").filter(has_text="邀请码").inner_text().split("：")[1].strip()

            for stu_page in (stu1, stu2):
                stu_page.locator(".ws-topbar .cta-primary", has_text="加入班级").click()
                stu_page.fill("#invite-code-input", invite)
                submit_dialog(stu_page)

            # 2. Secretary creates & publishes task, then configures double-blind round (draft) BEFORE submissions
            sec.reload()
            sec.locator(".ws-topbar .cta-primary", has_text="新建论文任务").click()
            sec.fill("#task-title", task_title)
            sec.fill("#task-deadline", "2035-06-20")
            sec.get_by_role("checkbox", name=group_name).check()
            submit_dialog(sec)
            task_row = sec.locator("tr").filter(has_text=task_title)
            task_row.get_by_text("发布并冻结快照").click()
            expect(task_row).to_contain_text("已发布")

            task_row.get_by_role("button", name="盲审抽签").click()
            dlg = sec.locator('dialog[open] [data-blind-rounds-dialog="true"]')
            expect(dlg).to_be_visible()
            sec.select_option("#blind-round-mode", "double_blind")
            sec.fill("#blind-reviewers-per-paper", "1")
            sec.fill("#blind-draw-seed", f"e2e-seed-{suffix}")
            # Restrict pool to blind_display + mentor_chen so mentor_chen is excluded and blind_display gets both papers
            dlg.get_by_role("checkbox", name=blind_display).check()
            dlg.get_by_role("checkbox", name="陈教授").check()
            dlg.get_by_role("button", name="创建评审轮次").click()
            expect(dlg.locator('[data-round-row="1"]')).to_be_visible(timeout=10000)
            dlg.get_by_role("button", name="关闭").click()

            # 3. Both students claim, upload PDF, and confirm submission with D-09 blind self-checklist!
            with tempfile.TemporaryDirectory() as tmp:
                pdf1, pdf2 = generate_two_pdfs(Path(tmp))
                for idx, (stu_page, pdf_file) in enumerate(((stu1, pdf1), (stu2, pdf2)), start=1):
                    stu_page.reload()
                    expect(stu_page.locator(".todo-list")).to_contain_text(task_title)
                    stu_page.locator(".todo-card").filter(has_text=task_title).get_by_role("button", name="一键认领").click()
                    expect(stu_page.locator(".ws-topbar .cta-primary", has_text="上传新版本")).to_be_visible()
                    stu_page.locator(".ws-topbar .cta-primary", has_text="上传新版本").click()
                    stu_page.set_input_files("#paper-file-input", str(pdf_file))
                    submit_dialog(stu_page)
                    expect(stu_page.get_by_role("button", name="正式提交定稿")).to_be_visible(timeout=30000)
                    stu_page.get_by_role("button", name="正式提交定稿").click()
                    checklist = stu_page.locator('dialog[open] [data-blind-checklist="true"]')
                    expect(checklist).to_be_visible(timeout=10000)
                    confirm_btn = stu_page.locator('dialog[open] button.cta-primary')
                    expect(confirm_btn).to_be_disabled()
                    checkboxes = checklist.locator('input[type="checkbox"]')
                    assert checkboxes.count() >= 3
                    for c_idx in range(checkboxes.count()):
                        checkboxes.nth(c_idx).check()
                    expect(confirm_btn).to_be_enabled()
                    confirm_btn.click()
                    expect(stu_page.locator("dialog[open]")).to_have_count(0, timeout=15000)

            # 4. Secretary previews deterministic draw & locks dispatch
            task_row.get_by_role("button", name="盲审抽签").click()
            dlg = sec.locator('dialog[open] [data-blind-rounds-dialog="true"]')
            expect(dlg.locator('[data-round-row="1"]')).to_be_visible()
            dlg.locator('[data-round-row="1"]').get_by_role("button", name="抽签预览").click()
            expect(dlg.locator('[data-draw-preview="true"]')).to_contain_text("全部满足 4 项硬回避约束")
            dlg.locator('[data-round-row="1"]').get_by_role("button", name="锁定并派发").click()
            expect(dlg.locator('[data-round-row="1"]')).to_contain_text("已锁定派发")
            expect(dlg).to_contain_text("R1-0001")
            expect(dlg).to_contain_text("R1-0002")
            sec_viewports = check_viewports(sec, "secretary-blind-draw")
            dlg.get_by_role("button", name="关闭").click()

            # 5. Blind reviewer opens continuous blind queue, verifies ZERO identity leakage, draft refresh restore & submit -> next!
            blind.locator(".ws-sidebar .nav-item", has_text="终评队列").click()
            blind.get_by_role("tab", name="盲审指派队列").click()
            expect(blind.locator('[data-blind-card="R1-0001"]')).to_be_visible(timeout=10000)
            expect(blind.locator('[data-blind-card="R1-0002"]')).to_be_visible(timeout=10000)
            expect(blind.locator('[data-blind-detail="true"]')).to_contain_text("匿名论文 R1-0001")

            # Assert ZERO student/mentor/class/original filename leakage anywhere on the blind queue DOM!
            body_text = blind.locator(".ws-main").inner_text()
            for secret in ("张明", "李华", "20220101", "20220102", "陈教授", group_name, "原稿"):
                assert secret not in body_text, f"Identity leak detected in blind UI: {secret!r}"

            # Fill scores & draft comment, save draft, RELOAD page, and verify persistence
            for label, val in (
                ("盲审评分-选题价值与综述", "90"),
                ("盲审评分-研究方法与深度", "88"),
                ("盲审评分-实验与数据分析", "92"),
                ("盲审评分-学术规范与写作", "86"),
            ):
                blind.get_by_label(label).fill(val)
            draft_comment = f"双盲草稿恢复验证意见-{suffix}"
            blind.fill("#blind-review-comment", draft_comment)
            blind.get_by_role("button", name="立即暂存草稿").click()
            expect(blind.locator('[data-blind-card="R1-0001"]')).to_contain_text("草稿")

            blind.reload()
            expect(blind.locator('[data-blind-detail="true"]')).to_contain_text("匿名论文 R1-0001", timeout=15000)
            expect(blind.locator("#blind-review-comment")).to_have_value(draft_comment)

            # Submit R1-0001 and auto-advance to R1-0002!
            blind.get_by_role("button", name="提交盲审并进入下一篇").click()
            expect(blind.locator('[data-blind-detail="true"]')).to_contain_text("匿名论文 R1-0002", timeout=15000)
            expect(blind.locator('[data-blind-card="R1-0001"]')).to_contain_text("已提交")

            reviewer_viewports = check_viewports(blind, "reviewer-blind-queue")

            metrics = {
                "status": "passed",
                "blind_codes_verified": ["R1-0001", "R1-0002"],
                "d09_self_checklist_enforced": True,
                "zero_identity_leak_in_dom": True,
                "draft_restored_after_reload": True,
                "auto_advanced_to_next": True,
                "viewports": {
                    "secretary": sec_viewports,
                    "blind_reviewer": reviewer_viewports,
                },
            }
            (OUT.parent / "e2e-metrics.json").write_text(
                json.dumps(metrics, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            print(json.dumps(metrics, ensure_ascii=False))

            mentor_ctx.close()
            sec_ctx.close()
            stu1_ctx.close()
            stu2_ctx.close()
            blind_ctx.close()
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
