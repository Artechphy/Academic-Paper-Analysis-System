"""Real Chromium E2E probe for V2.1-S4 (REQ-013@v1): custom rubric editor, disputed multi-reviewer blind round, arbitration workflow, and multi-round dashboard/export."""
from __future__ import annotations

import csv
from io import StringIO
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
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "report/v2.1-s4/screenshots"
OUT.mkdir(parents=True, exist_ok=True)
URL = os.getenv("V21_S4_BASE_URL", "http://127.0.0.1:5173")
API_BASE = f"{URL.rstrip('/')}/api/v2"

ROLES = {
    "stu_zhang": "今日待办事项",
    "stu_li": "今日待办事项",
    "mentor_chen": "指导与终评事项",
    "sec_lin": "任务运行与待办概览",
}


def generate_pdf(tmp_dir: Path, stem: str) -> Path:
    code = (
        "import pathlib, sys; sys.path.insert(0, 'backend');"
        "from tests.fixtures_generator import make_fjnu_pdf;"
        "print(make_fjnu_pdf(pathlib.Path(sys.argv[1]) / sys.argv[2], violation='LINE_SPACING_MIN'))"
    )
    proc = subprocess.run([str(VENV_PYTHON), "-c", code, str(tmp_dir), stem], cwd=ROOT, check=True, capture_output=True, text=True)
    return Path(proc.stdout.strip().splitlines()[-1])


def api_req(method: str, path: str, *, payload: dict | None = None, token: str | None = None) -> tuple[int, bytes]:
    headers: dict[str, str] = {}
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib_request.Request(f"{API_BASE}{path}", data=data, headers=headers, method=method)
    with urllib_request.urlopen(req, timeout=20) as resp:
        return resp.status, resp.read()


def api_json(method: str, path: str, *, payload: dict | None = None, token: str | None = None) -> dict:
    _, raw = api_req(method, path, payload=payload, token=token)
    return json.loads(raw.decode("utf-8"))


def provision_mentor(sec_token: str, admin_password: str, suffix: str, label: str) -> tuple[str, str, str, str]:
    username = f"mentor_s4_{suffix}"
    display_name = f"{label}{suffix}"
    password = f"{admin_password}#Arb2026"
    setup = api_json(
        "POST",
        "/auth/setup-codes",
        payload={"action": "create", "role": "mentor", "username": username, "student_no": None, "display_name": display_name},
        token=sec_token,
    )
    api_json("POST", "/auth/set-password", payload={"username": username, "code": setup["code"], "password": password})
    logged = api_json("POST", "/auth/login", payload={"username": username, "password": password})
    return username, display_name, logged["access_token"], logged["user"]["id"]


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


def check_viewports(page, prefix: str) -> list[dict]:
    results = []
    for label, width, height in (("desktop", 1440, 900), ("tablet", 768, 1024), ("mobile", 390, 844)):
        page.set_viewport_size({"width": width, "height": height})
        page.wait_for_timeout(180)
        overflow = page.evaluate("() => Math.max(0, document.documentElement.scrollWidth - window.innerWidth)")
        shot = OUT / f"{prefix}_{label}.png"
        page.screenshot(path=str(shot), full_page=False)
        results.append({"viewport": f"{width}x{height}", "overflow": overflow, "screenshot": str(shot)})
        assert overflow == 0, f"{prefix} {label} horizontal overflow: {overflow}px"
    page.set_viewport_size({"width": 1440, "height": 900})
    page.wait_for_timeout(120)
    return results


def main() -> None:
    admin_password = os.environ["S0_DEMO_PASSWORD"]
    tag = uuid4().hex[:6]
    task_title = f"V2.1-S4 仲裁与自定义权重实测-{tag}"
    sec_login = api_json("POST", "/auth/login", payload={"username": "sec_lin", "password": admin_password})
    sec_token = sec_login["access_token"]
    mentor_login = api_json("POST", "/auth/login", payload={"username": "mentor_chen", "password": admin_password})
    mentor_token = mentor_login["access_token"]
    stu_login = api_json("POST", "/auth/login", payload={"username": "stu_zhang", "password": admin_password})
    stu_token = stu_login["access_token"]

    # Provision 3 extra blind/arbitration mentors
    _, b1_name, b1_token, b1_uid = provision_mentor(sec_token, admin_password, f"b1_{tag}", "盲审甲")
    _, b2_name, b2_token, b2_uid = provision_mentor(sec_token, admin_password, f"b2_{tag}", "盲审乙")
    _, arb_name, arb_token, arb_uid = provision_mentor(sec_token, admin_password, f"arb_{tag}", "仲裁丙")

    # Create class and join stu_zhang via API for fast deterministic setup
    cls = api_json("POST", "/classes", payload={"name": f"2026届仲裁实测班-{tag}"}, token=mentor_token)
    api_json("POST", "/classes/join", payload={"invite_code": cls["invite_code"]}, token=stu_token)

    with tempfile.TemporaryDirectory(prefix="v21-s4-e2e-") as tmp:
        pdf_path = generate_pdf(Path(tmp), f"s4_e2e_{tag}")
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=True)
            sec_ctx, sec_page = login(browser, "sec_lin")
            try:
                # 1. Custom rubric editor UI: verify invalid sum blocked + valid custom rubric 40/30/20/10 creates task
                sec_page.locator(".ws-sidebar .nav-item", has_text="论文任务管理").click()
                expect(sec_page.locator(".ws-main h1")).to_contain_text("论文任务")
                sec_page.get_by_role("button", name="新建论文任务").click()
                dialog = sec_page.locator("dialog[open]")
                expect(dialog).to_be_visible()
                dialog.locator("#task-title").fill(task_title)

                # Test invalid rubric sum (45+30+30+15 = 120)
                weight_inputs = dialog.locator("[data-rubric-editor='true'] input[type='number']")
                expect(weight_inputs).to_have_count(4)
                weight_inputs.nth(0).fill("45")
                dialog.locator("button[type='submit']").click()
                expect(dialog.locator("[role='alert']")).to_contain_text("100%")

                # Fix weights to valid 40/30/20/10 = 100%
                weight_inputs.nth(0).fill("40")
                weight_inputs.nth(1).fill("30")
                weight_inputs.nth(2).fill("20")
                weight_inputs.nth(3).fill("10")
                expect(dialog.locator("[data-rubric-editor='true']")).to_contain_text("合计 100%")

                # Select our test class checkbox
                dialog.locator("label", has_text=cls["name"]).locator("input[type='checkbox']").check()
                dialog.locator("button[type='submit']").click()
                expect(sec_page.locator("dialog[open]")).to_have_count(0, timeout=20000)

                # Locate created task & publish via API, upload & submit via API, create & lock 2-reviewer double_blind round
                tasks = api_json("GET", "/tasks", token=sec_token)
                created_task = next(t for t in tasks if t["title"] == task_title)
                assert sum(d["weight"] for d in created_task["rubric_config"]) == 100
                assert created_task["rubric_config"][0]["weight"] == 40
                task_id = created_task["id"]
                api_json("POST", f"/tasks/{task_id}/publish", token=sec_token)
                ws = api_json("POST", f"/tasks/{task_id}/claim", token=stu_token)

                # Upload PDF via multipart curl-like helper using python requests/urllib
                boundary = f"----V21S4{uuid4().hex}"
                file_bytes = pdf_path.read_bytes()
                body = (
                    f"--{boundary}\r\n"
                    f'Content-Disposition: form-data; name="file"; filename="{pdf_path.name}"\r\n'
                    f"Content-Type: application/pdf\r\n\r\n"
                ).encode("utf-8") + file_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")
                up_req = urllib_request.Request(
                    f"{API_BASE}/workspaces/{ws['id']}/versions",
                    data=body,
                    headers={
                        "Authorization": f"Bearer {stu_token}",
                        "Content-Type": f"multipart/form-data; boundary={boundary}",
                    },
                    method="POST",
                )
                with urllib_request.urlopen(up_req, timeout=30) as resp:
                    ver = json.loads(resp.read().decode("utf-8"))
                # Wait for analysis completion
                for _ in range(40):
                    detail = api_json("GET", f"/workspaces/{ws['id']}/versions/{ver['version_id']}", token=stu_token)
                    if detail["analysis_status"] == "completed":
                        break
                    sec_page.wait_for_timeout(250)
                preview = api_json(
                    "GET",
                    f"/workspaces/{ws['id']}/submissions/preview?version_id={ver['version_id']}",
                    token=stu_token,
                )
                sub = api_json(
                    "POST",
                    f"/workspaces/{ws['id']}/submissions",
                    payload={"version_id": ver["version_id"], "confirmation": preview["confirmation"]},
                    token=stu_token,
                )

                # Round 1: double_blind, 2 reviewers (b1, b2), spread threshold = 15
                r1 = api_json(
                    "POST",
                    f"/tasks/{task_id}/review-rounds",
                    payload={
                        "mode": "double_blind",
                        "reviewers_per_paper": 2,
                        "reviewer_pool_ids": [b1_uid, b2_uid],
                        "draw_seed": f"e2e-s4-r1-{tag}",
                        "consensus_policy": {"mode": "unanimous", "max_score_spread": 15},
                    },
                    token=sec_token,
                )
                api_json("POST", f"/tasks/{task_id}/review-rounds/{r1['id']}/lock", token=sec_token)

                # Both blind reviewers submit conflicting verdicts -> triggers disputed!
                q_b1 = api_json("GET", f"/blind-reviews/queue?task_id={task_id}", token=b1_token)
                q_b2 = api_json("GET", f"/blind-reviews/queue?task_id={task_id}", token=b2_token)
                api_json(
                    "POST",
                    f"/blind-reviews/{q_b1['items'][0]['assignment_id']}/submit",
                    payload={
                        "verdict": "approved",
                        "scores": {"topic": 92, "method": 90, "experiment": 88, "writing": 90},
                        "comment": "论证完整，建议通过。",
                        "excerpts": [],
                    },
                    token=b1_token,
                )
                api_json(
                    "POST",
                    f"/blind-reviews/{q_b2['items'][0]['assignment_id']}/submit",
                    payload={
                        "verdict": "revision_requested",
                        "scores": {"topic": 70, "method": 68, "experiment": 72, "writing": 75},
                        "comment": "实验对比偏少，建议退回修改。",
                        "excerpts": [],
                    },
                    token=b2_token,
                )

                # 2. Secretary opens Realtime Dashboard -> inspects disputed state + 3-viewport zero overflow
                sec_page.reload()
                expect(sec_page.locator(".ws-main h1")).to_be_visible()
                sec_page.locator(".ws-sidebar .nav-item", has_text="实时汇总看板").click()
                expect(sec_page.locator(".ws-main h1")).to_contain_text("汇总看板")
                sec_page.locator("select[aria-label='选择论文任务']").select_option(value=task_id)
                expect(sec_page.locator("[data-multiround-metric='true']")).to_contain_text("待仲裁 1")
                expect(sec_page.locator(".board-page .notion-table tbody")).to_contain_text("分歧待仲裁")
                expect(sec_page.locator(".board-page .notion-table tbody")).to_contain_text(b1_name)
                expect(sec_page.locator(".board-page .notion-table tbody")).to_contain_text(b2_name)

                # Filter by disputed
                sec_page.locator("select[aria-label='按阶段筛选']").select_option(value="disputed")
                expect(sec_page.locator(".board-page .notion-table tbody tr")).to_have_count(1)
                disputed_viewports = check_viewports(sec_page, "01_dashboard_disputed")

                # 3. Click 发起仲裁 directly from the disputed dashboard row -> preview & lock arbitration round in modal!
                sec_page.locator(".board-page .notion-table tbody button", has_text="发起仲裁").click()
                arb_dialog = sec_page.locator("dialog[open]")
                expect(arb_dialog.locator("[data-blind-rounds-dialog='true']")).to_be_visible()
                expect(arb_dialog.locator("#blind-round-mode")).to_have_value("arbitration")
                arb_dialog.locator("#blind-draw-seed").fill(f"e2e-arb-{tag}")
                # Select arb_name in candidate pool
                arb_dialog.locator(".checkbox-list label", has_text=arb_name).locator("input[type='checkbox']").check()
                arb_dialog.get_by_role("button", name="创建评审轮次").click()
                arb_row = arb_dialog.locator("[data-round-row='2']")
                expect(arb_row).to_contain_text("仲裁轮")
                arb_row.get_by_role("button", name="抽签预览").click()
                expect(arb_dialog.locator("[data-draw-preview='true']")).to_contain_text("满足 4 项硬回避约束")
                expect(arb_dialog.locator("[data-draw-preview='true']")).to_contain_text(arb_name)
                arb_row.get_by_role("button", name="锁定并派发").click()
                expect(arb_row).to_contain_text("已锁定派发")
                arb_dialog_shot = OUT / "02_arbitration_locked_dialog.png"
                sec_page.screenshot(path=str(arb_dialog_shot), full_page=False)
                arb_dialog.get_by_role("button", name="关闭", exact=True).click()

                # 4. Arbitrator submits final verdict -> refresh dashboard -> verify arbitrated & CSV/XLSX parity
                q_arb = api_json("GET", f"/blind-reviews/queue?task_id={task_id}", token=arb_token)
                assert len(q_arb["items"]) == 1
                api_json(
                    "POST",
                    f"/blind-reviews/{q_arb['items'][0]['assignment_id']}/submit",
                    payload={
                        "verdict": "approved",
                        "scores": {"topic": 88, "method": 85, "experiment": 84, "writing": 90},
                        "comment": "仲裁专家复核通过。",
                        "excerpts": [],
                    },
                    token=arb_token,
                )

                sec_page.locator("select[aria-label='按阶段筛选']").select_option(value="arbitrated")
                sec_page.get_by_role("button", name="刷新").click()
                expect(sec_page.locator(".board-page .notion-table tbody tr")).to_have_count(1)
                expect(sec_page.locator(".board-page .notion-table tbody")).to_contain_text("仲裁已定稿")
                expect(sec_page.locator(".board-page .notion-table tbody")).to_contain_text(arb_name)
                arbitrated_viewports = check_viewports(sec_page, "03_dashboard_arbitrated")

                # Verify CSV export directly matches UI arbitrated filter
                _, csv_bytes = api_req(
                    "GET",
                    f"/tasks/{task_id}/dashboard/export?format=csv&stage=arbitrated",
                    token=sec_token,
                )
                csv_rows = list(csv.reader(StringIO(csv_bytes.decode("utf-8-sig"))))
                assert len(csv_rows) == 2
                assert "仲裁已定稿" in csv_rows[1]
                assert any(arb_name in cell for cell in csv_rows[1])

                summary = {
                    "ok": True,
                    "task_id": task_id,
                    "custom_rubric_weights": [d["weight"] for d in created_task["rubric_config"]],
                    "disputed_viewports": disputed_viewports,
                    "arbitrated_viewports": arbitrated_viewports,
                    "arbitration_dialog_screenshot": str(arb_dialog_shot),
                    "csv_columns": len(csv_rows[0]),
                }
                print(json.dumps(summary, ensure_ascii=False))
            finally:
                sec_ctx.close()
                browser.close()


if __name__ == "__main__":
    main()
