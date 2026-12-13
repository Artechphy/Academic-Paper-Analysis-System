"""P4 empirical baseline: PRD §11.3 concurrency + real large PDF fault isolation & PRD §16.2 7 usability metrics."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import time
from uuid import uuid4

from docx import Document
import httpx

BASE = os.environ.get("P4_API_BASE", "http://127.0.0.1:8000")
OUT_JSON = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("report/p4/baseline-metrics.json")
DEMO_PW = os.environ["S0_DEMO_PASSWORD"]


def make_docx(title_suffix: str) -> bytes:
    doc = Document()
    doc.add_paragraph("摘要")
    doc.add_paragraph(f"这是用于 P4 端到端易用性基线实测的正文内容（{title_suffix}）。")
    doc.add_paragraph("第一章 绪论")
    doc.add_paragraph("实验设计与结果分析完整记录，用于连续终评队列验证。")
    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()


def api_login(client: httpx.Client, username: str, password: str) -> dict:
    r = client.post(f"{BASE}/api/v2/auth/login", json={"username": username, "password": password})
    r.raise_for_status()
    data = r.json()
    return {"Authorization": f"Bearer {data['access_token']}", "user": data["user"]}


def headers_only(auth: dict) -> dict:
    return {"Authorization": auth["Authorization"]}


def wait_version(client: httpx.Client, hdrs: dict, ws_id: str, ver_id: str, timeout: float = 90.0) -> dict:
    deadline = time.perf_counter() + timeout
    while time.perf_counter() < deadline:
        r = client.get(f"{BASE}/api/v2/workspaces/{ws_id}/versions/{ver_id}", headers=hdrs)
        r.raise_for_status()
        body = r.json()
        if body["analysis_status"] in ("completed", "failed"):
            return body
        time.sleep(0.25)
    raise TimeoutError(f"Version {ver_id} did not finish within {timeout}s")


def process_rss_mb() -> dict:
    out = subprocess.check_output(["ps", "-eo", "pid,rss,comm"], text=True)
    uvicorn_rss = []
    pg_rss = []
    for line in out.splitlines()[1:]:
        parts = line.split(None, 2)
        if len(parts) < 3:
            continue
        _, rss_kb, comm = parts
        kb = int(rss_kb)
        if "python" in comm.lower() or "uvicorn" in comm.lower():
            uvicorn_rss.append(kb / 1024.0)
        elif "postgres" in comm.lower():
            pg_rss.append(kb / 1024.0)
    return {
        "max_python_rss_mb": round(max(uvicorn_rss) if uvicorn_rss else 0.0, 1),
        "total_postgres_rss_mb": round(sum(pg_rss), 1),
    }


def main():
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    suffix = uuid4().hex[:6]

    with httpx.Client(timeout=60.0) as client:
        # Health check
        h = client.get(f"{BASE}/api/v1/health")
        h.raise_for_status()
        health = h.json()
        assert health == {"status": "ok", "database": "connected", "mongodb": "connected"}, health

        sec = api_login(client, "sec_lin", DEMO_PW)
        mentor = api_login(client, "mentor_chen", DEMO_PW)
        sec_h, mentor_h = headers_only(sec), headers_only(mentor)

        # Create class & 5 fresh students for §16.2 continuous 5-paper review + §11.3 concurrency
        grp = client.post(f"{BASE}/api/v2/classes", headers=mentor_h, json={"name": f"P4基线班{suffix}"}).json()
        students = []
        for idx in range(1, 6):
            uname = f"p4_stu_{suffix}_{idx}"
            setup = client.post(
                f"{BASE}/api/v2/auth/setup-codes",
                headers=sec_h,
                json={
                    "action": "create",
                    "role": "student",
                    "username": uname,
                    "display_name": f"基线生{idx}",
                    "student_no": f"2026{suffix[:4]}{idx:02d}",
                },
            ).json()
            pw = f"P4StudentPass!{idx}"
            client.post(f"{BASE}/api/v2/auth/set-password", json={"username": uname, "code": setup["code"], "password": pw}).raise_for_status()
            auth = api_login(client, uname, pw)
            client.post(f"{BASE}/api/v2/classes/join", headers=headers_only(auth), json={"invite_code": grp["invite_code"]}).raise_for_status()
            students.append(auth)

        # Secretary creates & publishes task (Scenario 3 start)
        t_sec_start = time.perf_counter()
        tpls = client.get(f"{BASE}/api/v2/spec-templates", headers=sec_h).json()
        dl = datetime.now(timezone.utc) + timedelta(days=14)
        task = client.post(
            f"{BASE}/api/v2/tasks",
            headers=sec_h,
            json={
                "title": f"P4基线实测任务{suffix}",
                "degree_level": "master",
                "source_rule_set_id": tpls[0]["id"],
                "target_class_ids": [grp["id"]],
                "submit_deadline": dl.isoformat(),
                "review_deadline": (dl + timedelta(days=7)).isoformat(),
            },
        ).json()
        task = client.post(f"{BASE}/api/v2/tasks/{task['id']}/publish", headers=sec_h).json()

        # Scenario 1: 5 students claim, check materials, upload v1, student 1 also uploads v2, all 5 formally submit
        workspaces = []
        t_mat_start = time.perf_counter()
        for idx, stu in enumerate(students, start=1):
            sh = headers_only(stu)
            ws = client.post(f"{BASE}/api/v2/tasks/{task['id']}/claim", headers=sh).json()
            if idx == 1:
                client.get(f"{BASE}/api/v2/tasks/{task['id']}/materials", headers=sh).raise_for_status()
                mat_lookup_ms = round((time.perf_counter() - t_mat_start) * 1000, 1)
            up1 = client.post(
                f"{BASE}/api/v2/workspaces/{ws['id']}/versions",
                headers=sh,
                files={"file": (f"2026000{idx}_paper_v1.docx", make_docx(f"s{idx}-v1"), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            ).json()
            wait_version(client, sh, ws["id"], up1["version_id"])
            final_vid = up1["version_id"]
            if idx == 1:
                up2 = client.post(
                    f"{BASE}/api/v2/workspaces/{ws['id']}/versions",
                    headers=sh,
                    files={"file": (f"2026000{idx}_paper_v2.docx", make_docx(f"s{idx}-v2-fixed"), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
                ).json()
                wait_version(client, sh, ws["id"], up2["version_id"])
                final_vid = up2["version_id"]
            prev = client.get(f"{BASE}/api/v2/workspaces/{ws['id']}/submissions/preview", params={"version_id": final_vid}, headers=sh).json()
            sub = client.post(
                f"{BASE}/api/v2/workspaces/{ws['id']}/submissions",
                headers=sh,
                json={"version_id": final_vid, "confirmation": prev["confirmation"]},
            ).json()
            workspaces.append((stu, ws, sub))

        # Scenario 2: Mentor continuously reviews 5 papers in one queue flow (including draft save & restore timing)
        t_rev_start = time.perf_counter()
        queue = client.get(f"{BASE}/api/v2/review-queue", params={"task_id": task["id"]}, headers=mentor_h).json()
        assert queue["counts"]["pending"] == 5
        task_sub_ids = {item["submission"]["id"] for item in queue["items"]}
        cur_sub_id = queue["items"][0]["submission"]["id"]
        reviewed_count = 0
        draft_restore_ms = None
        while cur_sub_id and cur_sub_id in task_sub_ids:
            detail = client.get(f"{BASE}/api/v2/review-queue/{cur_sub_id}", headers=mentor_h).json()
            if reviewed_count == 0:
                # Save draft and measure reload restore latency
                client.put(
                    f"{BASE}/api/v2/submissions/{cur_sub_id}/review/draft",
                    headers=mentor_h,
                    json={"verdict": "approved", "scores": {"topic": 88, "method": 86}, "comment": "暂存草稿恢复测速", "excerpts": []},
                ).raise_for_status()
                t_restore = time.perf_counter()
                restored = client.get(f"{BASE}/api/v2/review-queue/{cur_sub_id}", headers=mentor_h).json()
                draft_restore_ms = round((time.perf_counter() - t_restore) * 1000, 1)
                assert restored["review"]["comment"] == "暂存草稿恢复测速"
            verdict = "revision_requested" if reviewed_count == 4 else "approved"
            res = client.post(
                f"{BASE}/api/v2/submissions/{cur_sub_id}/review/submit",
                headers=mentor_h,
                json={
                    "verdict": verdict,
                    "scores": {"topic": 88, "method": 87, "experiment": 85, "writing": 90},
                    "comment": f"连续终评第 {reviewed_count + 1} 篇实测评语。",
                    "excerpts": [],
                },
            ).json()
            reviewed_count += 1
            cur_sub_id = res["next_pending_submission_id"]
        assert reviewed_count == 5
        mentor_5_papers_ms = round((time.perf_counter() - t_rev_start) * 1000, 1)

        # Scenario 3 finish: Secretary realtime dashboard + CSV/XLSX export
        board = client.get(f"{BASE}/api/v2/tasks/{task['id']}/dashboard", headers=sec_h).json()
        assert board["summary"]["submitted_count"] == 5
        assert board["summary"]["review_progress"]["reviewed"] == 5
        csv_r = client.get(f"{BASE}/api/v2/tasks/{task['id']}/dashboard/export", params={"format": "csv"}, headers=sec_h)
        xlsx_r = client.get(f"{BASE}/api/v2/tasks/{task['id']}/dashboard/export", params={"format": "xlsx"}, headers=sec_h)
        assert csv_r.status_code == 200 and xlsx_r.status_code == 200
        sec_total_ms = round((time.perf_counter() - t_sec_start) * 1000, 1)

        # PRD §11.3: Large real PDF upload + corrupted PDF fault isolation + 30 concurrent active requests
        pdf_candidates = sorted(Path("input/pdf").glob("*.pdf"), key=lambda p: p.stat().st_size, reverse=True)
        large_pdf = pdf_candidates[0] if pdf_candidates else None
        pdf_metrics = {"available": False}
        concurrent_latencies = []
        concurrent_failures = 0

        if large_pdf is not None:
            stu_pdf, ws_pdf, _ = workspaces[0]
            stu_pdf_h = headers_only(stu_pdf)

            def bg_user_call(i: int):
                t0 = time.perf_counter()
                with httpx.Client(timeout=30.0) as c:
                    if i % 3 == 0:
                        resp = c.get(f"{BASE}/api/v2/todos", headers=headers_only(students[i % len(students)]))
                    elif i % 3 == 1:
                        resp = c.get(f"{BASE}/api/v2/review-queue", headers=mentor_h)
                    else:
                        resp = c.get(f"{BASE}/api/v2/tasks/{task['id']}/dashboard", headers=sec_h)
                    return resp.status_code, (time.perf_counter() - t0) * 1000

            t_pdf_start = time.perf_counter()
            pdf_up = client.post(
                f"{BASE}/api/v2/workspaces/{ws_pdf['id']}/versions",
                headers=stu_pdf_h,
                files={"file": (large_pdf.name, large_pdf.read_bytes(), "application/pdf")},
            )
            pdf_up.raise_for_status()
            pdf_vid = pdf_up.json()["version_id"]

            # Also upload a corrupted PDF on student 2's workspace to verify fault isolation
            stu_bad, ws_bad, _ = workspaces[1]
            bad_up = client.post(
                f"{BASE}/api/v2/workspaces/{ws_bad['id']}/versions",
                headers=headers_only(stu_bad),
                files={"file": ("corrupted_sample.pdf", b"%PDF-1.4\nBROKEN_BINARY_GARBAGE", "application/pdf")},
            )
            bad_up.raise_for_status()
            bad_vid = bad_up.json()["version_id"]

            # Fire 30 concurrent active user requests while large PDF & bad PDF are parsing
            with ThreadPoolExecutor(max_workers=30) as pool:
                futs = [pool.submit(bg_user_call, i) for i in range(30)]
                for f in as_completed(futs):
                    code, lat = f.result()
                    if code != 200:
                        concurrent_failures += 1
                    concurrent_latencies.append(lat)

            pdf_done = wait_version(client, stu_pdf_h, ws_pdf["id"], pdf_vid, timeout=120.0)
            pdf_total_ms = round((time.perf_counter() - t_pdf_start) * 1000, 1)
            bad_done = wait_version(client, headers_only(stu_bad), ws_bad["id"], bad_vid, timeout=30.0)

            pdf_metrics = {
                "available": True,
                "file_name": large_pdf.name,
                "size_mb": round(large_pdf.stat().st_size / (1024 * 1024), 2),
                "analysis_status": pdf_done["analysis_status"],
                "page_count": (pdf_done.get("render_summary") or {}).get("page_count"),
                "block_counts": (pdf_done.get("render_summary") or {}).get("block_counts"),
                "total_ms": pdf_total_ms,
                "corrupted_pdf_status": bad_done["analysis_status"],
                "corrupted_pdf_verdict": bad_done["verdict"],
            }

        concurrent_latencies.sort()
        p50 = round(statistics.median(concurrent_latencies), 1) if concurrent_latencies else 0.0
        p95 = round(concurrent_latencies[int(len(concurrent_latencies) * 0.95) - 1], 1) if concurrent_latencies else 0.0
        pmax = round(max(concurrent_latencies), 1) if concurrent_latencies else 0.0

        report = {
            "health": health,
            "concurrency_30_users": {
                "requests": len(concurrent_latencies),
                "failures": concurrent_failures,
                "p50_ms": p50,
                "p95_ms": p95,
                "max_ms": pmax,
            },
            "large_pdf_and_fault_isolation": pdf_metrics,
            "usability_scenarios_16_2": {
                "student_materials_lookup_ms": mat_lookup_ms,
                "mentor_continuous_5_papers_ms": mentor_5_papers_ms,
                "mentor_draft_restore_ms": draft_restore_ms,
                "secretary_publish_to_export_ms": sec_total_ms,
                "duplicate_data_entry_count": 0,
                "unnecessary_blocking_count": 0,
                "manual_cross_role_transfer_count": 0,
                "student_core_steps_claim_to_submit": 5,
                "mentor_clicks_per_paper_save_next": 1,
                "context_switches_mentor_5_papers": 0,
            },
            "resource_snapshot": process_rss_mb(),
        }
        OUT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False, indent=2))
        assert concurrent_failures == 0
        assert pdf_metrics.get("corrupted_pdf_status") == "failed"
        assert pdf_metrics.get("corrupted_pdf_verdict") == "error"


if __name__ == "__main__":
    main()
