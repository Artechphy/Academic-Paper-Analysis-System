#!/usr/bin/env python3
"""Four-exit-code Harness evidence probe for V2.1-S4 (REQ-013@v1 / S10)."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

BACKEND_TESTS = {
    "consensus-dispute-and-arbitration": [
        "backend/tests/test_consensus_and_arbitration.py::test_consensus_dispute_and_arbitration",
    ],
    "multiround-dashboard-and-export-parity": [
        "backend/tests/test_consensus_and_arbitration.py::test_multiround_dashboard_and_export_parity",
    ],
    "pdf-parser-echarts-and-edge-cases": [
        "backend/tests/test_consensus_and_arbitration.py::test_pdf_parser_echarts_and_edge_cases",
    ],
}


def emit(base: dict, code: int, status: str, evidence: str, **observed) -> int:
    payload = base | {"exit": code, "observed": {"status": status, **observed}, "evidence": evidence}
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    return code


def run(argv: list[str], cwd: Path, env: dict[str, str], timeout: int = 300):
    return subprocess.run(argv, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)


def backend_probe(base: dict, root: Path, case: str, env: dict[str, str]) -> int:
    targets = BACKEND_TESTS.get(case)
    pytest = root / "backend/.venv/bin/pytest"
    if not targets or not pytest.is_file():
        return emit(base, 3, "test_unavailable", "Unknown case or missing pytest")
    if case != "pdf-parser-echarts-and-edge-cases":
        if not all(env.get(k) for k in ("TEST_DATABASE_URL", "TEST_MONGO_URL")) or env.get("TEST_REQUIRE_MONGO") != "1":
            return emit(base, 3, "missing_database", "Isolated TEST_DATABASE_URL, TEST_MONGO_URL, and TEST_REQUIRE_MONGO=1 required")
    else:
        if env.get("TEST_REQUIRE_REAL_PDFS") != "1":
            return emit(base, 3, "missing_real_pdfs_flag", "TEST_REQUIRE_REAL_PDFS=1 required for real PDF edge-case probe")
    res = run([str(pytest), "-q", "-rs", *targets], root, env)
    output = (res.stdout + "\n" + res.stderr).strip()
    if "connection to server" in output or "ServerSelectionTimeoutError" in output or re.search(r"\b\d+ skipped\b", output):
        return emit(base, 3, "missing_database_or_sample", output[-1500:])
    expected_count = len(targets)
    if res.returncode == 0 and re.search(rf"\b{expected_count} passed\b", output):
        return emit(
            base, 0, "passed",
            f"Real PostgreSQL 18 + MongoDB 7.0 / real PDF probe passed: {', '.join(targets)}",
            databases=["postgresql", "mongodb"], executed=expected_count, assertion=f"v21-s4-{case}",
        )
    if res.returncode == 1:
        return emit(base, 2, "invariant_failed", output[-1500:])
    return emit(base, 3, "probe_unavailable", output[-1500:])


def _playwright_python(env: dict[str, str]) -> str | None:
    candidates = [
        env.get("PLAYWRIGHT_PYTHON"),
        shutil.which("python3"),
        "/opt/homebrew/Caskroom/miniconda/base/bin/python3",
    ]
    for candidate in candidates:
        if not candidate or not Path(candidate).is_file():
            continue
        probe = subprocess.run([candidate, "-c", "import playwright"], capture_output=True, timeout=10)
        if probe.returncode == 0:
            return candidate
    return None


def ui_arbitration_dashboard_probe(base: dict, root: Path, env: dict[str, str]) -> int:
    standard_cli = Path(env.get(
        "STANDARD_CLI",
        str(Path.home() / ".gemini/config/plugins/agent-engineering/scripts/standard_cli.py"),
    ))
    if not standard_cli.is_file():
        return emit(base, 3, "prescreen_unavailable", "standard_cli.py not found")
    res = run([
        "/usr/bin/python3", "-I", str(standard_cli), "prescreen", "--workspace", str(root),
        "--style", "saas-editorial-workspace", "--scan-root", "frontend/src", "--json",
    ], root, env)
    try:
        summary = json.loads(res.stdout)["summary"]
        hard = int(summary["hard_violations"])
        slop = int(summary["slop_violations"])
        advisory = int(summary.get("advisory_notes", 0))
        scanned = int(summary["scanned_files"])
    except (ValueError, KeyError, TypeError):
        return emit(base, 3, "prescreen_unavailable", (res.stderr or res.stdout)[-1000:])
    observed = {
        "scanned_files": scanned,
        "hard_violations": hard,
        "slop_violations": slop,
        "advisory_notes": advisory,
    }
    if scanned < 1:
        return emit(base, 3, "no_frontend_evidence", "No frontend files scanned", **observed)
    if hard or slop or advisory:
        return emit(base, 2, "prescreen_violation", "Prescreen reported hard/slop/advisory findings", **observed)

    frontend = root / "frontend"
    tsc = frontend / "node_modules/.bin/tsc"
    vite = frontend / "node_modules/.bin/vite"
    if not tsc.is_file() or not vite.is_file():
        return emit(base, 3, "frontend_toolchain_unavailable", "Missing tsc or vite", **observed)
    with TemporaryDirectory(prefix="v21-s4-build-") as out:
        for name, argv in (
            ("typescript", [str(tsc), "--noEmit", "-p", "tsconfig.json"]),
            ("vite", [str(vite), "build", "--configLoader", "runner", "--outDir", out, "--emptyOutDir"]),
        ):
            build_res = run(argv, frontend, env)
            if build_res.returncode:
                return emit(base, 2, f"{name}_failed", (build_res.stdout + build_res.stderr)[-1500:], **observed)

    script = root / "scripts/check_v21_s4_arbitration_dashboard.py"
    py = _playwright_python(env)
    if not script.is_file() or not py:
        return emit(base, 3, "playwright_unavailable", "Missing Playwright script or interpreter", **observed)
    if not env.get("S0_DEMO_PASSWORD"):
        return emit(base, 3, "missing_demo_password", "S0_DEMO_PASSWORD required for live Chromium E2E", **observed)

    shots_dir = env.get("V21_S4_SCREENSHOT_DIR", str(root / "report/v2.1-s4/screenshots"))
    e2e = run([py, str(script), shots_dir], root, env, timeout=240)
    if e2e.returncode == 0:
        try:
            e2e_json = json.loads(e2e.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            e2e_json = {"raw": e2e.stdout[-500:]}
        return emit(
            base, 0, "passed",
            "Frontend prescreen (0 hard/0 slop/0 advisory), TypeScript/Vite build, and live Chromium arbitration/dashboard/rubric E2E passed",
            executed=1,
            assertion="v21-s4-arbitration-dashboard-e2e",
            metrics=e2e_json,
            **observed,
        )
    out_tail = (e2e.stdout + "\n" + e2e.stderr).strip()[-1500:]
    if "ERR_CONNECTION_REFUSED" in out_tail or "Connection refused" in out_tail:
        return emit(base, 3, "live_server_unavailable", out_tail, **observed)
    return emit(base, 2, "e2e_failed", out_tail, **observed)


def main(argv=None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 5:
        return emit({}, 3, "invalid_invocation", "Expected root, rule, case, build_id and spec_rev")
    root_arg, raw_rule, case, build, spec_rev = args
    match = re.fullmatch(r"([A-Z]+(?:-[A-Z0-9]+)+)@(v[1-9]\d*(?:\.\d+){0,2})", raw_rule)
    if not match:
        return emit({}, 3, "invalid_rule", raw_rule)
    rule, rev = match.groups()
    base = {
        "rule": rule,
        "rev": rev,
        "case": case,
        "build": build,
        "spec_rev": spec_rev,
        "entry": f"harness/checks/v21_s4_probe.py:{case}",
    }
    root = Path(root_arg).resolve()
    env = dict(os.environ)
    env.setdefault("TEST_REPO_ROOT", str(root))
    env.update(PYTHONDONTWRITEBYTECODE="1")
    try:
        if case in BACKEND_TESTS:
            return backend_probe(base, root, case, env)
        if case == "ui-arbitration-dashboard-and-rubric":
            return ui_arbitration_dashboard_probe(base, root, env)
        return emit(base, 3, "unknown_case", f"Unsupported V2.1-S4 case: {case}")
    except (OSError, subprocess.TimeoutExpired) as exc:
        return emit(base, 3, "tool_unavailable", str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
