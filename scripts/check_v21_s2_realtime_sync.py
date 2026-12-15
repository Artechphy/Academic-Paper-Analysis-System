"""Real Chromium dual-session E2E real-time sync probe for V2.1-S2 (REQ-011@v1)."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
VENV_PYTHON = ROOT / "backend/.venv/bin/python"
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "report/v2.1-s2/screenshots"
OUT.mkdir(parents=True, exist_ok=True)
URL = os.getenv("V21_S2_BASE_URL", "http://127.0.0.1:5173")

ROLES = {
    "stu_zhang": "今日待办事项",
    "mentor_chen": "指导与终评事项",
    "sec_lin": "任务运行与待办概览",
}


def generate_pdf(tmp_dir: Path) -> Path:
    code = (
        "import pathlib, sys; sys.path.insert(0, 'backend');"
        "from tests.fixtures_generator import make_fjnu_pdf;"
        "d = pathlib.Path(sys.argv[1]);"
        "print(make_fjnu_pdf(d / 'realtime_v1', violation='LINE_SPACING_MIN'))"
    )
    proc = subprocess.run([str(VENV_PYTHON), "-c", code, str(tmp_dir)], cwd=ROOT, check=True, capture_output=True, text=True)
    lines = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
    return Path(lines[0])


def login(browser, username: str):
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.set_default_timeout(15000)
    page.goto(URL)
    page.fill("#login-username", username)
    page.fill("#login-password", os.environ["S0_DEMO_PASSWORD"])
    page.click("button[type=submit]")
    expect(page.locator(".ws-main h1")).to_have_text(ROLES[username])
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
    if not os.getenv("S0_DEMO_PASSWORD"):
        print(json.dumps({"status": "missing_demo_password"}))
        return 3

    sse_responses: dict[str, list[dict]] = {"student": [], "mentor": []}

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        try:
            mentor_ctx, mentor = login(browser, "mentor_chen")
            sec_ctx, sec = login(browser, "sec_lin")
            stu_ctx, stu = login(browser, "stu_zhang")

            def attach_sse_watcher(page, role_key: str):
                def on_resp(resp):
                    if "/events/stream" in resp.url:
                        sse_responses[role_key].append({
                            "url": resp.url,
                            "status": resp.status,
                            "content_type": resp.headers.get("content-type"),
                            "cache_control": resp.headers.get("cache-control"),
                            "x_accel_buffering": resp.headers.get("x-accel-buffering"),
                        })
                page.on("response", on_resp)

            attach_sse_watcher(stu, "student")
            attach_sse_watcher(mentor, "mentor")

            suffix = uuid4().hex[:6]
            group_name = f"V21S2实时班{suffix}"
            task_title = f"V21S2实时同步任务{suffix}"

            # 1. Mentor creates class, student joins
            mentor.locator(".ws-sidebar .nav-item", has_text="班级与学生进度").click()
            mentor.locator(".ws-topbar .cta-primary", has_text="新建班级").click()
            mentor.fill("#class-name-input", group_name)
            submit_dialog(mentor)
            group_row = mentor.locator(".action-row").filter(has_text=group_name)
            invite = group_row.locator(".mono").filter(has_text="邀请码").inner_text().split("：")[1].strip()

            stu.locator(".ws-topbar .cta-primary", has_text="加入班级").click()
            stu.fill("#invite-code-input", invite)
            submit_dialog(stu)

            # 2. Secretary creates & publishes task
            sec.reload()
            sec.locator(".ws-topbar .cta-primary", has_text="新建论文任务").click()
            sec.fill("#task-title", task_title)
            sec.fill("#task-deadline", "2035-06-20")
            sec.get_by_role("checkbox", name=group_name).check()
            submit_dialog(sec)
            task_row = sec.locator("tr").filter(has_text=task_title)
            task_row.get_by_text("发布并冻结快照").click()
            expect(task_row).to_contain_text("已发布")

            # 3. Student claims workspace, uploads PDF v1, switches to Native PDF view
            stu.reload()
            expect(stu.locator(".todo-list")).to_contain_text(task_title)
            stu.locator(".todo-card").filter(has_text=task_title).get_by_role("button", name="一键认领").click()
            expect(stu.locator(".ws-topbar .cta-primary", has_text="上传新版本")).to_be_visible()

            with tempfile.TemporaryDirectory() as tmp:
                pdf_file = generate_pdf(Path(tmp))
                stu.locator(".ws-topbar .cta-primary", has_text="上传新版本").click()
                stu.set_input_files("#paper-file-input", str(pdf_file))
                submit_dialog(stu)

            expect(stu.locator(".doc-eyebrow")).to_contain_text("v1")
            expect(stu.locator(".doc-pager")).to_contain_text("原生 PDF", timeout=30000)
            stu.get_by_role("button", name="原生 PDF", exact=True).click()
            expect(stu.locator('[data-pdf-page="1"][data-pdf-rendered="true"]')).to_be_visible(timeout=20000)
            expect(stu.locator('[data-realtime-state="live"]')).to_be_visible(timeout=10000)
            # Open Student's right inspector Issues tab so real-time card sync is immediately observable
            stu.get_by_role("button", name="问题讨论").click()

            # 4. Mentor opens the SAME workspace and switches to Native PDF view simultaneously
            mentor.reload()
            mentor.locator(".ws-sidebar .nav-item", has_text="班级与学生进度").click()
            mentor.locator("tr").filter(has_text=task_title).get_by_role("button", name="查阅原文与检测").click()
            expect(mentor.locator(".doc-pager")).to_contain_text("原生 PDF", timeout=20000)
            mentor.get_by_role("button", name="原生 PDF", exact=True).click()
            expect(mentor.locator('[data-pdf-page="1"][data-pdf-rendered="true"]')).to_be_visible(timeout=20000)
            expect(mentor.locator('[data-realtime-state="live"]')).to_be_visible(timeout=10000)

            # Verify SSE stream responses on both sessions (headers + no query token)
            for role_key in ("student", "mentor"):
                assert sse_responses[role_key], f"missing SSE response for {role_key}"
                last_sse = sse_responses[role_key][-1]
                assert last_sse["status"] == 200, f"bad SSE status for {role_key}: {last_sse}"
                assert "text/event-stream" in (last_sse["content_type"] or "").lower()
                assert last_sse["cache_control"] == "no-cache, no-transform"
                assert last_sse["x_accel_buffering"] == "no"
                assert "token=" not in last_sse["url"]

            # 5. Real-time Action 1: Mentor draws box annotation on Page 1 -> Student receives WITHOUT reload!
            mentor.get_by_role("button", name="框选建批注").click()
            capture = mentor.locator('[data-pdf-page="1"] .pdf-draw-capture')
            expect(capture).to_be_visible()
            capture.scroll_into_view_if_needed()
            mentor.wait_for_timeout(120)
            box = capture.bounding_box()
            assert box is not None
            start_x = box["x"] + box["width"] * 0.16
            start_y = max(60.0, min(780.0, box["y"] + box["height"] * 0.20))
            end_x = box["x"] + box["width"] * 0.80
            end_y = max(start_y + 72.0, min(840.0, box["y"] + box["height"] * 0.36))
            mentor.mouse.move(start_x, start_y)
            mentor.mouse.down()
            mentor.mouse.move(end_x, end_y, steps=6)
            mentor.mouse.up()

            expect(mentor.locator("dialog[open]")).to_contain_text("新建第 1 页 PDF 批注")
            issue_title = f"实时同步批注{suffix}"
            mentor.fill("#pdf-annot-title", issue_title)
            mentor.fill("#pdf-annot-excerpt", "第 1 页实时批注框选区域")
            mentor.fill("#pdf-annot-body", "请核对实验参数与行距设定，修改后直接回复。")

            t_create = time.perf_counter()
            submit_dialog(mentor)

            mentor_box = mentor.locator('[data-pdf-page="1"] .pdf-annot-box[data-track="manual"]').first
            expect(mentor_box).to_be_visible(timeout=10000)
            issue_id = mentor_box.get_attribute("data-issue-id")
            assert issue_id

            # Student MUST see both the PDF canvas manual overlay AND inspector card WITHOUT calling reload()!
            stu_box = stu.locator(f'[data-pdf-page="1"] .pdf-annot-box[data-issue-id="{issue_id}"]')
            expect(stu_box).to_be_visible(timeout=5000)
            stu_card = stu.locator(f'[data-issue-card="{issue_id}"]')
            expect(stu_card).to_be_visible(timeout=5000)
            expect(stu_card).to_contain_text(issue_title)
            create_sync_ms = round((time.perf_counter() - t_create) * 1000, 1)

            # 6. Real-time Action 2: Student expands card & replies -> Mentor sees reply WITHOUT reload!
            stu_card.locator(".issue-toggle").click()
            reply_text = f"学生实时回复：已核对并准备调整参数（{suffix}）"
            stu_card.locator('textarea[aria-label="评论"]').fill(reply_text)
            t_comment = time.perf_counter()
            stu_card.get_by_role("button", name="发送评论").click()

            mentor_card = mentor.locator(f'[data-issue-card="{issue_id}"]')
            expect(mentor_card).to_contain_text(reply_text, timeout=5000)
            comment_sync_ms = round((time.perf_counter() - t_comment) * 1000, 1)

            # 7. Real-time Action 3: Mentor closes the manual issue -> Student sees "已关闭" WITHOUT reload!
            t_close = time.perf_counter()
            mentor_card.get_by_role("button", name="确认关闭").click()

            expect(stu_card).to_contain_text("已关闭", timeout=5000)
            close_sync_ms = round((time.perf_counter() - t_close) * 1000, 1)

            # 8. Capture 3-viewport zero horizontal overflow screenshots for both sessions
            stu_viewports = check_viewports(stu, "student-realtime-pdf")
            mentor_viewports = check_viewports(mentor, "mentor-realtime-pdf")

            metrics = {
                "status": "passed",
                "issue_id": issue_id,
                "sync_latency_ms": {
                    "create_pdf_bbox_to_student": create_sync_ms,
                    "student_comment_to_mentor": comment_sync_ms,
                    "mentor_close_to_student": close_sync_ms,
                },
                "sse_headers_verified": {
                    "student": sse_responses["student"][-1],
                    "mentor": sse_responses["mentor"][-1],
                },
                "viewports": {
                    "student": stu_viewports,
                    "mentor": mentor_viewports,
                },
            }
            (OUT.parent / "e2e-metrics.json").write_text(
                json.dumps(metrics, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            print(json.dumps(metrics, ensure_ascii=False))

            mentor_ctx.close()
            sec_ctx.close()
            stu_ctx.close()
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
