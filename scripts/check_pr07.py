#!/usr/bin/env python3
"""PR-07: 3-viewport (390x844 / 768x1024 / 1440x900) responsive zero-overflow matrix checker."""

from __future__ import annotations

import functools
import http.server
import json
import os
import socketserver
import sys
import threading
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT_DIR = Path(__file__).resolve().parent.parent
PROTOTYPE_DIR = ROOT_DIR / "prototype"


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        pass


def start_server():
    handler = functools.partial(QuietHandler, directory=str(PROTOTYPE_DIR))
    httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, f"http://127.0.0.1:{port}"


def launch_chrome(p):
    mac_chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    try:
        return p.chromium.launch(channel="chrome", headless=True)
    except Exception:
        if os.path.exists(mac_chrome):
            return p.chromium.launch(executable_path=mac_chrome, headless=True)
        return p.chromium.launch(headless=True)


def main() -> int:
    ia = json.loads((ROOT_DIR / "specs" / "ia-routes.json").read_text(encoding="utf-8"))
    matrix = ia.get(
        "responsive_matrix",
        [
            {"id": "compact", "width": 390, "height": 844},
            {"id": "medium", "width": 768, "height": 1024},
            {"id": "expanded", "width": 1440, "height": 900},
        ],
    )

    httpd, base_url = start_server()
    failures = []
    passed = 0

    try:
        with sync_playwright() as p:
            browser = launch_chrome(p)
            try:
                for page_spec in ia["pages"]:
                    for vp in matrix:
                        ctx = browser.new_context(viewport={"width": vp["width"], "height": vp["height"]}, device_scale_factor=1)
                        page = ctx.new_page()
                        try:
                            sep = "&" if "?" in page_spec["route"] else "?"
                            page.goto(f"{base_url}{page_spec['route']}{sep}capture=1", wait_until="networkidle")
                            page.wait_for_timeout(180)
                            res = page.evaluate(
                                """() => ({
                                  scrollWidth: document.documentElement.scrollWidth,
                                  clientWidth: document.documentElement.clientWidth,
                                  demoShellCount: document.querySelectorAll('[data-demo-harness]').length,
                                  visibleButtons: Array.from(document.querySelectorAll('[data-capture-root] button')).filter(b => {
                                    const r = b.getBoundingClientRect();
                                    return r.width > 0 && r.height > 0;
                                  }).length
                                })"""
                            )
                            if res["scrollWidth"] > res["clientWidth"] or res["demoShellCount"] != 0 or res["visibleButtons"] == 0:
                                failures.append(
                                    {
                                        "page_id": page_spec["page_id"],
                                        "viewport": f"{vp['width']}x{vp['height']}",
                                        **res,
                                    }
                                )
                            else:
                                passed += 1
                        finally:
                            ctx.close()
            finally:
                browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()

    total = len(ia["pages"]) * len(matrix)
    ok = len(failures) == 0
    print(json.dumps({"check": "PR-07", "ok": ok, "exit_code": 0 if ok else 2, "passed": passed, "total": total, "failures": failures}, ensure_ascii=False))
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
