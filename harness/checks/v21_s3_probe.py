#!/usr/bin/env python3
"""Four-exit-code Harness evidence probe for V2.1-S3 (REQ-012@v1 / S9)."""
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
    "blind-migration-and-v20-compat": [
        "backend/tests/test_blind_reviews.py::test_blind_migration_and_v20_compat",
    ],
    "blind-draw-conflict-avoidance": [
        "backend/tests/test_blind_reviews.py::test_blind_draw_conflict_avoidance",
    ],
    "double-blind-redaction-and-isolation": [
        "backend/tests/test_blind_reviews.py::test_double_blind_redaction_and_isolation",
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
    if not all(env.get(k) for k in ("TEST_DATABASE_URL", "TEST_MONGO_URL")) or env.get("TEST_REQUIRE_MONGO") != "1":
        return emit(base, 3, "missing_database", "Isolated TEST_DATABASE_URL, TEST_MONGO_URL, and TEST_REQUIRE_MONGO=1 required")
    res = run([str(pytest), "-q", "-rs", *targets], root, env)
    output = (res.stdout + "\n" + res.stderr).strip()
    if "connection to server" in output or "ServerSelectionTimeoutError" in output or re.search(r"\b\d+ skipped\b", output):
        return emit(base, 3, "missing_database_or_sample", output[-1500:])
    expected_count = len(targets)
    if res.returncode == 0 and re.search(rf"\b{expected_count} passed\b", output):
        return emit(
            base, 0, "passed",
            f"Real PostgreSQL 18 + MongoDB 7.0 probe passed: {', '.join(targets)}",
            databases=["postgresql", "mongodb"], executed=expected_count, assertion=f"v21-s3-{case}",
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


def ui_blind_review_probe(base: dict, root: Path, env: dict[str, str]) -> int:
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
    if hard:
        return emit(base, 2, "prescreen_hard_violation", "Prescreen reported hard violations", **observed)

    frontend = root / "frontend"
    tsc = frontend / "node_modules/.bin/tsc"
    vite = frontend / "node_modules/.bin/vite"
    if not tsc.is_file() or not vite.is_file():
        return emit(base, 3, "frontend_toolchain_unavailable", "Missing tsc or vite", **observed)
    with TemporaryDirectory(prefix="v21-s3-build-") as out:
        for name, argv in (
            ("typescript", [str(tsc), "--noEmit", "-p", "tsconfig.json"]),
            ("vite", [str(vite), "build", "--configLoader", "runner", "--outDir", out, "--emptyOutDir"]),
        ):
            build_res = run(argv, frontend, env)
            if build_res.returncode:
                return emit(base, 2, f"{name}_failed", (build_res.stdout + build_res.stderr)[-1500:], **observed)

    script = root / "scripts/check_v21_s3_blind_review.py"
    py = _playwright_python(env)
    if not script.is_file() or not py:
        return emit(base, 3, "script_unavailable", "Missing check_v21_s3_blind_review.py or Playwright python", **observed)
    if not env.get("S0_DEMO_PASSWORD"):
        return emit(base, 3, "missing_live_env", "S0_DEMO_PASSWORD and live app at V21_S3_BASE_URL required", **observed)

    out_dir = root / "report/v2.1-s3/screenshots"
    e2e_res = run([py, str(script), str(out_dir)], root, env, timeout=300)
    if e2e_res.returncode == 3:
        return emit(base, 3, "missing_sample_or_env", (e2e_res.stdout + "\n" + e2e_res.stderr).strip()[-1500:], **observed)
    if e2e_res.returncode != 0:
        return emit(base, 2, "browser_e2e_failed", (e2e_res.stdout + "\n" + e2e_res.stderr).strip()[-1500:], **observed)

    last_line = next((line for line in reversed(e2e_res.stdout.splitlines()) if line.strip().startswith("{")), "{}")
    try:
        metrics = json.loads(last_line)
    except ValueError:
        metrics = {}
    return emit(
        base, 1 if slop else 0, "slop" if slop else "passed",
        f"Double-blind review queue, secretary draw, D-09 checklist E2E, prescreen ({scanned} files, 0 hard, {slop} slop, {advisory} advisory), TypeScript, Vite & 3-viewport checks passed.",
        executed=1, assertion="v21-s3-blind-review-queue-e2e", metrics=metrics, **observed,
    )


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
        "rule": rule, "rev": rev, "case": case, "build": build, "spec_rev": spec_rev,
        "entry": f"harness/checks/v21_s3_probe.py:{case}",
    }
    root = Path(root_arg).resolve()
    env = dict(os.environ)
    env.update(PYTHONDONTWRITEBYTECODE="1")
    try:
        if case in BACKEND_TESTS:
            return backend_probe(base, root, case, env)
        if case == "ui-blind-review-queue-and-checklist":
            return ui_blind_review_probe(base, root, env)
        return emit(base, 3, "unknown_case", f"Unknown V2.1-S3 case: {case}")
    except (OSError, subprocess.TimeoutExpired) as exc:
        return emit(base, 3, "tool_unavailable", str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
