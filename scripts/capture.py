#!/usr/bin/env python3
"""Deterministic multi-state Playwright capture & interaction verifier for blueprint-handoff."""

from __future__ import annotations

import functools
import http.server
import json
import os
import shutil
import socketserver
import subprocess
import sys
import threading
import time
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT_DIR = Path(__file__).resolve().parent.parent
PROTOTYPE_DIR = ROOT_DIR / "prototype"
HANDOFF_DIR = ROOT_DIR / "handoff"
SHOTS_DIR = HANDOFF_DIR / "screenshots"
ASSETS_DIR = HANDOFF_DIR / "assets"
TOAST_SETTLE_MS = 2350


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        pass


def start_static_server(directory: Path):
    handler = functools.partial(QuietHandler, directory=str(directory))
    httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd, f"http://127.0.0.1:{port}"


def load_meta() -> dict:
    raw = subprocess.check_output(["node", str(ROOT_DIR / "scripts" / "meta.mjs"), "--json"], text=True)
    return json.loads(raw)


def launch_chrome(p):
    mac_chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    try:
        return p.chromium.launch(channel="chrome", headless=True)
    except Exception:
        if os.path.exists(mac_chrome):
            return p.chromium.launch(executable_path=mac_chrome, headless=True)
        return p.chromium.launch(headless=True)


def append_capture_flag(route: str) -> str:
    sep = "&" if "?" in route else "?"
    return f"{route}{sep}capture=1"


def apply_capture_state(page, page_id: str, state_name: str) -> None:
    if state_name == "default":
        return

    if page_id == "student-workspace":
        if state_name == "auto-issue-sync":
            page.locator('[data-interaction-id="stu-ws-select-auto-issue"]').click()
            page.wait_for_timeout(450)
        elif state_name == "parse-error":
            page.locator('[data-interaction-id="stu-ws-upload-dialog"]').click()
            page.wait_for_timeout(200)
            page.locator('[data-interaction-id="stu-ws-sim-parse-error"]').click()
            page.wait_for_timeout(250)
        elif state_name == "submit-dialog":
            page.locator('[data-interaction-id="stu-ws-submit-dialog"]').click()
            page.wait_for_timeout(250)
    elif page_id == "mentor-todo":
        if state_name == "manual-issue-dialog":
            page.locator('[data-interaction-id="mnt-todo-new-issue"]').click()
            page.wait_for_timeout(250)
    elif page_id == "mentor-review":
        if state_name == "scored-draft":
            page.locator('[data-interaction-id="mnt-rev-quote-excerpt"]').click()
            page.locator('[data-score-dim="topic"][data-score-val="优秀"]').click()
            page.locator('[data-score-dim="method"][data-score-val="优秀"]').click()
            page.locator('[data-score-dim="experiment"][data-score-val="良好"]').click()
            page.locator('[data-score-dim="writing"][data-score-val="良好"]').click()
            page.locator('[data-set-verdict="通过"]').click()
            # Wait for toast triggered by quote button to fade completely before screenshot
            page.wait_for_timeout(TOAST_SETTLE_MS)
        elif state_name == "return-dialog":
            page.locator('[data-interaction-id="mnt-rev-return-dialog"]').click()
            page.wait_for_timeout(250)
    elif page_id == "secretary-board":
        if state_name == "filtered-pending":
            page.locator('[data-interaction-id="sec-board-filter-pending"]').click()
            page.wait_for_timeout(250)
        elif state_name == "grace-dialog":
            page.locator('[data-interaction-id="sec-board-grant-grace"]').click()
            page.wait_for_timeout(250)
    elif page_id == "secretary-specs":
        if state_name == "upgrade-dialog":
            page.locator('[data-interaction-id="sec-spec-upgrade-dialog"]').click()
            page.wait_for_timeout(250)


def extract_capture_metrics(page) -> dict:
    return page.evaluate(
        """() => {
          const root = document.querySelector('[data-capture-root]');
          const demoShellCount = document.querySelectorAll('[data-demo-harness]').length;
          if (!root) return { demoShellCount, elementCount: 0, zeroSizeCount: 0, interactions: [] };
          const els = Array.from(root.querySelectorAll('h1, h2, button, table, dialog[open], [popover]:popover-open, [data-interaction-id]'));
          let visibleCount = 0;
          let zeroSizeCount = 0;
          const interactions = [];
          for (const el of els) {
            const style = getComputedStyle(el);
            if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') continue;
            const r = el.getBoundingClientRect();
            if (r.width === 0 || r.height === 0) {
              zeroSizeCount += 1;
              continue;
            }
            visibleCount += 1;
            if (el.hasAttribute('data-interaction-id')) {
              interactions.push({
                id: el.getAttribute('data-interaction-id'),
                rect: { x: Math.round(r.x), y: Math.round(r.y), width: Math.round(r.width), height: Math.round(r.height) }
              });
            }
          }
          const overflowX = document.documentElement.scrollWidth > document.documentElement.clientWidth;
          return { demoShellCount, elementCount: visibleCount, zeroSizeCount, overflowX, interactions };
        }"""
    )


def verify_interaction(browser, base_url: str, page_spec: dict, inter: dict, vp: dict) -> dict:
    iid = inter["id"]
    ctx = browser.new_context(viewport=vp, device_scale_factor=1)
    page = ctx.new_page()
    ok = False
    evidence = ""
    try:
        page.goto(f"{base_url}{append_capture_flag(page_spec['route'])}", wait_until="networkidle")
        page.wait_for_timeout(200)

        if iid == "stu-todo-open-workspace":
            page.locator(f'[data-interaction-id="{iid}"]').click()
            page.wait_for_timeout(200)
            ok = "page=workspace" in page.url and page.locator(".doc-anchor").count() >= 5
            evidence = page.url
        elif iid == "stu-todo-open-materials":
            page.locator(f'[data-interaction-id="{iid}"]').click()
            page.wait_for_timeout(200)
            ok = "page=materials" in page.url
            evidence = page.url
        elif iid == "stu-ws-select-auto-issue":
            page.locator(f'[data-interaction-id="{iid}"]').click()
            page.wait_for_timeout(250)
            ok = page.locator('#thread-ISS-102[data-selected="true"]').count() == 1 and page.locator('#anchor-ISS-102[data-selected="true"]').count() == 1
            evidence = "ISS-102 synced on doc & inspector"
        elif iid == "stu-ws-filter-track":
            page.locator(f'[data-interaction-id="{iid}"]').click()
            page.wait_for_timeout(200)
            ok = page.locator('[data-thread-id][data-track="manual"]').count() == 0 and page.locator('[data-thread-id][data-track="auto"]').count() >= 3
            evidence = "filtered to auto-check issues"
        elif iid == "stu-ws-toggle-inspector":
            page.locator(f'[data-interaction-id="{iid}"]').click()
            page.wait_for_timeout(200)
            ok = page.locator('.ws-shell[data-inspector-collapsed="true"]').count() == 1
            evidence = "inspector collapsed"
        elif iid == "stu-ws-version-popover":
            page.locator(f'[data-interaction-id="{iid}"]').click()
            page.wait_for_timeout(200)
            ok = page.evaluate("() => document.getElementById('version-popover').matches(':popover-open')")
            evidence = "version-popover open"
        elif iid == "stu-ws-spec-popover":
            page.locator(f'[data-interaction-id="{iid}"]').click()
            page.wait_for_timeout(200)
            ok = page.evaluate("() => document.getElementById('spec-popover').matches(':popover-open')")
            evidence = "spec-popover open"
        elif iid == "stu-ws-upload-dialog":
            page.locator(f'[data-interaction-id="{iid}"]').click()
            page.wait_for_timeout(200)
            ok = page.locator("#ws-dialog[open]").count() == 1
            evidence = "upload dialog open"
        elif iid == "stu-ws-sim-parse-error":
            page.locator('[data-interaction-id="stu-ws-upload-dialog"]').click()
            page.wait_for_timeout(150)
            page.locator(f'[data-interaction-id="{iid}"]').click()
            page.wait_for_timeout(200)
            ok = page.locator("[data-parse-error-banner]").count() == 1 and page.locator("#thread-ISS-104").count() == 1
            evidence = "parse error banner shown without losing existing issues"
        elif iid == "stu-ws-submit-dialog":
            page.locator(f'[data-interaction-id="{iid}"]').click()
            page.wait_for_timeout(200)
            ok = page.locator("#ws-dialog[open]").count() == 1 and "确认正式提交" in page.locator("#ws-dialog").inner_text()
            evidence = "formal submit dialog open"
        elif iid == "stu-mat-download-template":
            page.locator(f'[data-interaction-id="{iid}"]').click()
            page.wait_for_timeout(200)
            ok = page.locator(".toast").count() >= 1
            evidence = "template download toast visible"
        elif iid == "mnt-todo-enter-review":
            page.locator(f'[data-interaction-id="{iid}"]').click()
            page.wait_for_timeout(200)
            ok = "page=review" in page.url and page.locator(".queue-item").count() >= 5
            evidence = page.url
        elif iid == "mnt-todo-new-issue":
            page.locator(f'[data-interaction-id="{iid}"]').click()
            page.wait_for_timeout(200)
            ok = page.locator("#ws-dialog[open]").count() == 1
            evidence = "manual issue dialog open"
        elif iid == "mnt-rev-quote-excerpt":
            page.locator(f'[data-interaction-id="{iid}"]').click()
            page.wait_for_timeout(200)
            val = page.locator("#mentor-review-comment").input_value()
            ok = "第 3 章" in val
            evidence = "excerpt inserted into comment"
        elif iid == "mnt-rev-score-dimension":
            page.locator(f'[data-interaction-id="{iid}"]').click()
            page.wait_for_timeout(200)
            ok = page.locator(f'[data-interaction-id="{iid}"][aria-pressed="true"]').count() == 1
            evidence = "dimension score pressed"
        elif iid == "mnt-rev-save-next":
            before = page.locator('.ws-sidebar .queue-item[data-active="true"] .queue-student').inner_text()
            page.locator(f'[data-interaction-id="{iid}"]').click()
            page.wait_for_timeout(200)
            after = page.locator('.ws-sidebar .queue-item[data-active="true"] .queue-student').inner_text()
            ok = before != after
            evidence = f"advanced {before} -> {after}"
        elif iid == "mnt-rev-return-dialog":
            page.locator(f'[data-interaction-id="{iid}"]').click()
            page.wait_for_timeout(200)
            ok = page.locator("#ws-dialog[open]").count() == 1 and "退回修改" in page.locator("#ws-dialog").inner_text()
            evidence = "return confirm dialog open"
        elif iid == "sec-board-filter-pending":
            before_rows = page.locator(".notion-table tbody tr").count()
            page.locator(f'[data-interaction-id="{iid}"]').click()
            page.wait_for_timeout(200)
            after_rows = page.locator(".notion-table tbody tr").count()
            ok = after_rows < before_rows and after_rows > 0
            evidence = f"rows filtered {before_rows} -> {after_rows}"
        elif iid == "sec-board-grant-grace":
            page.locator(f'[data-interaction-id="{iid}"]').click()
            page.wait_for_timeout(200)
            ok = page.locator("#ws-dialog[open]").count() == 1 and "宽限" in page.locator("#ws-dialog").inner_text()
            evidence = "grace period dialog open"
        elif iid == "sec-board-export-csv":
            page.locator(f'[data-interaction-id="{iid}"]').click()
            page.wait_for_timeout(200)
            ok = page.locator(".toast").count() >= 1
            evidence = "CSV export toast visible"
        elif iid == "sec-spec-upgrade-dialog":
            page.locator(f'[data-interaction-id="{iid}"]').click()
            page.wait_for_timeout(200)
            ok = page.locator("#ws-dialog[open]").count() == 1 and "v1.2" in page.locator("#ws-dialog").inner_text()
            evidence = "spec upgrade dialog open"
    finally:
        ctx.close()
    return {"id": iid, "label": inter["label"], "verified": ok, "evidence": evidence}


def main() -> int:
    meta = load_meta()
    ia = json.loads((ROOT_DIR / "specs" / "ia-routes.json").read_text(encoding="utf-8"))

    if HANDOFF_DIR.exists():
        shutil.rmtree(HANDOFF_DIR)
    SHOTS_DIR.mkdir(parents=True, exist_ok=True)
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)

    # Copy local static assets (zero external URLs)
    copied_assets: list[str] = []
    fav = PROTOTYPE_DIR / "favicon.svg"
    if fav.exists():
        shutil.copy2(fav, ASSETS_DIR / "favicon.svg")
        copied_assets.append("assets/favicon.svg")

    httpd, base_url = start_static_server(PROTOTYPE_DIR)
    manifest_pages = []
    checklist_modules: dict[str, dict] = {
        m["id"]: {"id": m["id"], "name": m["name"], "end": m["end"], "items": []}
        for m in ia["modules"]
    }

    try:
        with sync_playwright() as p:
            browser = launch_chrome(p)
            try:
                for page_spec in ia["pages"]:
                    vp = ia["viewports"][page_spec["end"]]
                    for state_name in page_spec["capture_states"]:
                        ctx = browser.new_context(viewport=vp, device_scale_factor=1)
                        page = ctx.new_page()
                        try:
                            url = f"{base_url}{append_capture_flag(page_spec['route'])}"
                            page.goto(url, wait_until="networkidle")
                            page.wait_for_timeout(250)
                            apply_capture_state(page, page_spec["page_id"], state_name)
                            metrics = extract_capture_metrics(page)

                            rel_shot = f"screenshots/{page_spec['page_id']}__{state_name}.png"
                            abs_shot = HANDOFF_DIR / rel_shot
                            page.screenshot(path=str(abs_shot), full_page=False)

                            manifest_pages.append(
                                {
                                    "page_id": page_spec["page_id"],
                                    "title": page_spec["title"],
                                    "module_id": page_spec["module_id"],
                                    "end": page_spec["end"],
                                    "route": page_spec["route"],
                                    "slice": page_spec["slice"],
                                    "state": state_name,
                                    "viewport": vp,
                                    "screenshot": rel_shot,
                                    "demo_shell_count": metrics["demoShellCount"],
                                    "element_count": metrics["elementCount"],
                                    "zero_size_count": metrics["zeroSizeCount"],
                                    "overflow_x": metrics["overflowX"],
                                    "interactions": metrics["interactions"],
                                }
                            )
                        finally:
                            ctx.close()

                    for inter in page_spec["interactions"]:
                        result = verify_interaction(browser, base_url, page_spec, inter, vp)
                        checklist_modules[page_spec["module_id"]]["items"].append(result)
            finally:
                browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()

    all_items = [it for mod in checklist_modules.values() for it in mod["items"]]
    total_declared = len(all_items)
    total_verified = sum(1 for it in all_items if it["verified"])
    coverage = round(total_verified / total_declared, 4) if total_declared else 1.0

    manifest = {
        "schema_version": "1.0",
        "project": ia["project"],
        "build_id": meta["build_id"],
        "spec_rev": meta["spec_rev"],
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "assets": copied_assets,
        "pages": manifest_pages,
    }
    checklist = {
        "schema_version": "1.0",
        "project": ia["project"],
        "build_id": meta["build_id"],
        "spec_rev": meta["spec_rev"],
        "total_declared": total_declared,
        "total_verified": total_verified,
        "overall_coverage": coverage,
        "modules": list(checklist_modules.values()),
    }

    (HANDOFF_DIR / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (HANDOFF_DIR / "acceptance-checklist.json").write_text(json.dumps(checklist, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(
        json.dumps(
            {
                "ok": total_verified == total_declared,
                "build_id": meta["build_id"],
                "spec_rev": meta["spec_rev"],
                "screenshots": len(manifest_pages),
                "verified": total_verified,
                "declared": total_declared,
                "overall_coverage": coverage,
            },
            ensure_ascii=False,
        )
    )
    return 0 if total_verified == total_declared else 2


if __name__ == "__main__":
    sys.exit(main())
