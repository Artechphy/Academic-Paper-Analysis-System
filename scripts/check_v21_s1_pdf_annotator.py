"""Real Chromium E2E & 100-page PDF virtualization benchmark for V2.1-S1."""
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
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "report/v2.1-s1/screenshots"


def generate_synthetic_files(tmp_dir: Path) -> tuple[Path, Path]:
    code = (
        "import pathlib, sys; sys.path.insert(0, 'backend');"
        "from tests.fixtures_generator import make_fjnu_pdf, make_fjnu_docx;"
        "d = pathlib.Path(sys.argv[1]);"
        "print(make_fjnu_pdf(d / 'v2', violation='LINE_SPACING_MIN'));"
        "print(make_fjnu_docx(d / 'v3'))"
    )
    proc = subprocess.run([str(VENV_PYTHON), "-c", code, str(tmp_dir)], cwd=ROOT, check=True, capture_output=True, text=True)
    lines = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
    return Path(lines[0]), Path(lines[1])
OUT.mkdir(parents=True, exist_ok=True)
URL = os.getenv("V21_S1_BASE_URL", "http://127.0.0.1:5173")
REAL_100P_PDF = ROOT / "input/pdf/数据异质与设备异构下的可信联邦学习方法研究_吴立钊.pdf"
ROLES = {
    "stu_zhang": "今日待办事项",
    "mentor_chen": "指导与终评事项",
    "sec_lin": "任务运行与待办概览",
}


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


def heap_mb(page) -> float | None:
    val = page.evaluate(
        "() => (performance && performance.memory ? performance.memory.usedJSHeapSize / 1048576 : null)"
    )
    return round(val, 2) if isinstance(val, (int, float)) else None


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
    if not REAL_100P_PDF.is_file():
        print(json.dumps({"status": "missing_sample", "sample": str(REAL_100P_PDF)}))
        return 3
    if not os.getenv("S0_DEMO_PASSWORD"):
        print(json.dumps({"status": "missing_demo_password"}))
        return 3

    metrics: dict = {"sample_pdf": REAL_100P_PDF.name, "range_206_count": 0, "range_headers_ok": False}

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        try:
            mentor_ctx, mentor = login(browser, "mentor_chen")
            sec_ctx, sec = login(browser, "sec_lin")
            stu_ctx, stu = login(browser, "stu_zhang")

            suffix = uuid4().hex[:6]
            group_name = f"V21S1批注班{suffix}"
            task_title = f"V21S1原生PDF任务{suffix}"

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

            # 3. Student claims workspace and uploads real 100-page PDF as v1
            stu.reload()
            expect(stu.locator(".todo-list")).to_contain_text(task_title)
            stu.locator(".todo-card").filter(has_text=task_title).get_by_role("button", name="一键认领").click()
            expect(stu.locator(".ws-topbar .cta-primary", has_text="上传新版本")).to_be_visible()

            stu.locator(".ws-topbar .cta-primary", has_text="上传新版本").click()
            stu.set_input_files("#paper-file-input", str(REAL_100P_PDF))
            submit_dialog(stu)
            expect(stu.locator(".doc-eyebrow")).to_contain_text("v1")
            expect(stu.locator(".doc-pager")).to_contain_text("原生 PDF", timeout=90000)

            # Monitor /source-pdf network responses for 206 Partial Content & security headers
            source_pdf_responses = []

            def on_response(resp):
                if "/source-pdf" in resp.url:
                    source_pdf_responses.append({
                        "status": resp.status,
                        "method": resp.request.method,
                        "accept_ranges": resp.headers.get("accept-ranges"),
                        "cache_control": resp.headers.get("cache-control"),
                        "nosniff": resp.headers.get("x-content-type-options"),
                        "content_range": resp.headers.get("content-range"),
                    })

            stu.on("response", on_response)

            # 4. Student switches to Native PDF view and measures 100-page virtualization & memory
            t0 = time.perf_counter()
            stu.get_by_role("button", name="原生 PDF", exact=True).click()
            canvas_root = stu.locator('[data-pdf-canvas="true"]')
            expect(canvas_root).to_be_visible(timeout=20000)
            expect(stu.locator('[data-pdf-page="1"][data-pdf-rendered="true"]')).to_be_visible(timeout=20000)
            first_paint_ms = round((time.perf_counter() - t0) * 1000, 1)

            page_count = int(canvas_root.get_attribute("data-pdf-page-count") or "0")
            assert page_count == 100, f"expected 100 pages, got {page_count}"
            rendered_p1 = stu.locator('[data-pdf-canvas="true"] canvas').count()
            assert 1 <= rendered_p1 <= 12, f"virtualization failed at P1: {rendered_p1} canvases mounted"
            heap_p1 = heap_mb(stu)

            # Jump to P50 and P98 to verify bounded DOM canvas count & memory stability
            stu.get_by_label("跳转 PDF 页码").select_option("50")
            expect(stu.locator('[data-pdf-page="50"][data-pdf-rendered="true"]')).to_be_visible(timeout=15000)
            rendered_p50 = stu.locator('[data-pdf-canvas="true"] canvas').count()
            assert 1 <= rendered_p50 <= 12, f"virtualization failed at P50: {rendered_p50} canvases mounted"
            heap_p50 = heap_mb(stu)

            stu.get_by_label("跳转 PDF 页码").select_option("98")
            expect(stu.locator('[data-pdf-page="98"][data-pdf-rendered="true"]')).to_be_visible(timeout=15000)
            rendered_p98 = stu.locator('[data-pdf-canvas="true"] canvas').count()
            assert 1 <= rendered_p98 <= 12, f"virtualization failed at P98: {rendered_p98} canvases mounted"
            heap_p98 = heap_mb(stu)

            stu.get_by_label("跳转 PDF 页码").select_option("1")
            expect(stu.locator('[data-pdf-page="1"][data-pdf-rendered="true"]')).to_be_visible(timeout=15000)

            range_206 = [r for r in source_pdf_responses if r["status"] == 206]
            assert len(range_206) >= 1, f"expected 206 Partial Content range chunks, got {source_pdf_responses}"
            for r in source_pdf_responses:
                if r["status"] in (200, 206):
                    assert r["accept_ranges"] == "bytes", f"missing Accept-Ranges: {r}"
                    assert r["cache_control"] == "private, max-age=3600", f"bad Cache-Control: {r}"
                    assert r["nosniff"] == "nosniff", f"missing nosniff: {r}"

            # Check automatic violation overlays rendered on PDF pages
            auto_boxes = stu.locator('.pdf-annot-box[data-track="auto"]').count()

            # Check 3 viewports on Student Native PDF view
            stu_viewports = check_viewports(stu, "student-pdf-native")

            # 5. Mentor opens workspace, switches to Native PDF, drags box on P1 to create manual pdf_bbox Issue
            mentor.reload()
            mentor.locator(".ws-sidebar .nav-item", has_text="班级与学生进度").click()
            mentor.locator("tr").filter(has_text=task_title).get_by_role("button", name="查阅原文与检测").click()
            expect(mentor.locator(".doc-pager")).to_contain_text("原生 PDF", timeout=20000)
            mentor.get_by_role("button", name="原生 PDF", exact=True).click()
            expect(mentor.locator('[data-pdf-page="1"][data-pdf-rendered="true"]')).to_be_visible(timeout=20000)

            mentor.get_by_role("button", name="框选建批注").click()
            capture = mentor.locator('[data-pdf-page="1"] .pdf-draw-capture')
            expect(capture).to_be_visible()
            capture.scroll_into_view_if_needed()
            mentor.wait_for_timeout(150)
            box = capture.bounding_box()
            assert box is not None
            start_x = box["x"] + box["width"] * 0.16
            start_y = max(60.0, min(800.0, box["y"] + box["height"] * 0.18))
            end_x = box["x"] + box["width"] * 0.82
            end_y = max(start_y + 80.0, min(860.0, box["y"] + box["height"] * 0.34))
            mentor.mouse.move(start_x, start_y)
            mentor.mouse.down()
            mentor.mouse.move(end_x, end_y, steps=6)
            mentor.mouse.up()

            expect(mentor.locator("dialog[open]")).to_contain_text("新建第 1 页 PDF 批注")
            mentor.fill("#pdf-annot-title", "封面排版核对")
            mentor.fill("#pdf-annot-excerpt", "联邦学习封面标题区域")
            mentor.fill("#pdf-annot-body", "请核对封面标题行距与学校规范一致。")
            submit_dialog(mentor)

            # Verify manual teal overlay appears on P1 & Issue card activates in right inspector
            manual_box = mentor.locator('[data-pdf-page="1"] .pdf-annot-box[data-track="manual"]').first
            expect(manual_box).to_be_visible(timeout=10000)
            issue_id = manual_box.get_attribute("data-issue-id")
            assert issue_id
            expect(mentor.locator(f'[data-issue-card="{issue_id}"][data-active="true"]')).to_be_visible()

            # Bidirectional sync: switch inspector tab away, click overlay box -> inspector switches back & activates
            mentor.get_by_role("button", name="规则聚合").click()
            manual_box.click()
            expect(mentor.locator(f'[data-issue-card="{issue_id}"][data-active="true"]')).to_be_visible()

            # Jump to P50, then click "查看原文" on P1 issue card -> jumps back to P1
            mentor.get_by_label("跳转 PDF 页码").select_option("50")
            expect(mentor.locator('[data-pdf-page="50"][data-pdf-rendered="true"]')).to_be_visible(timeout=15000)
            mentor.locator(f'[data-issue-card="{issue_id}"]').get_by_role("button", name="查看原文").click()
            expect(mentor.locator('[data-pdf-page="1"][data-pdf-rendered="true"]')).to_be_visible(timeout=15000)

            mentor_viewports = check_viewports(mentor, "mentor-pdf-annotator")

            # 6. Cross-version guard: student uploads v2 PDF, v1 pdf_bbox must NOT fabricate geometry on v2
            with tempfile.TemporaryDirectory() as tmp:
                v2_pdf, v3_docx = generate_synthetic_files(Path(tmp))

                stu.locator(".ws-topbar .cta-primary", has_text="上传新版本").click()
                stu.set_input_files("#paper-file-input", str(v2_pdf))
                submit_dialog(stu)
                expect(stu.locator(".doc-eyebrow")).to_contain_text("v2", timeout=30000)
                expect(stu.locator(".doc-pager")).to_contain_text("原生 PDF", timeout=30000)
                stu.get_by_role("button", name="原生 PDF", exact=True).click()
                expect(stu.locator('[data-pdf-page="1"][data-pdf-rendered="true"]')).to_be_visible(timeout=15000)

                # v1 manual bbox must NOT appear on v2 canvas
                assert stu.locator(f'.pdf-annot-box[data-issue-id="{issue_id}"]').count() == 0
                # Open inspector Issues tab -> verify explicit cross-version hint & switch-back button
                stu.get_by_role("button", name="问题讨论").click()
                v1_card = stu.locator(f'[data-issue-card="{issue_id}"]')
                expect(v1_card).to_be_visible(timeout=10000)
                v1_card.locator(".issue-toggle").click()
                expect(v1_card).to_contain_text("原批注锚点属于 v1，当前查看 v2（不跨版本伪造坐标对齐）")
                v1_card.get_by_role("button", name="切回 v1 查看原文").click()
                expect(stu.locator(".doc-eyebrow")).to_contain_text("v1", timeout=15000)
                expect(stu.locator(f'[data-pdf-page="1"] .pdf-annot-box[data-issue-id="{issue_id}"]')).to_be_visible(timeout=15000)

                # 7. DOCX fallback check: upload v3 DOCX, confirm Native PDF toggle is absent
                stu.locator(".ws-topbar .cta-primary", has_text="上传新版本").click()
                stu.set_input_files("#paper-file-input", str(v3_docx))
                submit_dialog(stu)
                expect(stu.locator(".doc-eyebrow")).to_contain_text("v3", timeout=30000)
                expect(stu.locator(".doc-stream")).to_be_visible(timeout=30000)
                assert stu.get_by_role("button", name="原生 PDF", exact=True).count() == 0

            metrics.update({
                "status": "passed",
                "page_count": page_count,
                "first_paint_ms": first_paint_ms,
                "rendered_canvases": {"p1": rendered_p1, "p50": rendered_p50, "p98": rendered_p98},
                "js_heap_mb": {"p1": heap_p1, "p50": heap_p50, "p98": heap_p98},
                "range_206_count": len(range_206),
                "range_headers_ok": True,
                "auto_overlay_boxes_on_window": auto_boxes,
                "manual_issue_id": issue_id,
                "cross_version_isolated": True,
                "docx_structured_only": True,
                "viewports": {"student": stu_viewports, "mentor": mentor_viewports},
            })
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
