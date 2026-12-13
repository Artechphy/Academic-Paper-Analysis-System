#!/usr/bin/env python3
"""Four-exit-code evidence probe for the fixed S4 denominator."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

TESTS = {
    "polyglot-worm-and-nul-lossless": "test_polyglot_worm_and_nul_lossless",
    "polymorphic-blocks-and-asset-auth": "test_polymorphic_blocks_and_asset_auth",
    "mongo-rejudge-and-aggregation": "test_mongo_rejudge_and_aggregation",
}
DEFAULT_PG_URL = "postgresql+psycopg://paper_admin:paper_admin_dev@127.0.0.1:55432/paper_analyzer"
DEFAULT_MONGO_URL = "mongodb://127.0.0.1:57017"
TEST_FILE = "backend/tests/test_s4_polyglot_mongo_render.py"


def emit(base, code, status, evidence, **observed):
    payload = base | {"exit": code, "observed": {"status": status, **observed}, "evidence": evidence}
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    return code


def run(argv, cwd, env, timeout=300):
    return subprocess.run(argv, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)


def ui_probe(base, root, env):
    standard_cli = Path(env.get("STANDARD_CLI", str(Path.home()
                        / ".gemini/config/plugins/agent-engineering/scripts/standard_cli.py")))
    if not standard_cli.is_file():
        return emit(base, 3, "prescreen_unavailable", "standard_cli.py not found")
    result = run([
        "/usr/bin/python3", "-I", str(standard_cli), "prescreen", "--workspace", str(root),
        "--style", "saas-editorial-workspace", "--scan-root", "frontend/src",
    ], root, env)
    try:
        summary = json.loads(result.stdout)["summary"]
        hard = int(summary["hard_violations"])
        slop = int(summary["slop_violations"])
        scanned = int(summary["scanned_files"])
    except (ValueError, KeyError, TypeError):
        return emit(base, 3, "prescreen_unavailable", (result.stderr or result.stdout)[-1000:])
    observed = {
        "scanned_files": scanned,
        "hard_violations": hard,
        "slop_violations": slop,
        "assertion": f"ui-prescreen-{base['case']}",
    }
    if scanned < 1:
        return emit(base, 3, "no_frontend_evidence", "No frontend source files were scanned", **observed)
    if hard:
        return emit(base, 2, "prescreen_hard_violation", "Frontend prescreen found hard violations", **observed)
    if result.returncode and not slop:
        return emit(base, 3, "prescreen_failed", (result.stderr or result.stdout)[-1000:], **observed)

    frontend = root / "frontend"
    binaries = frontend / "node_modules" / ".bin"
    tsc, vite = binaries / "tsc", binaries / "vite"
    if not all(path.is_file() for path in (tsc, vite, frontend / "tsconfig.json")):
        return emit(base, 3, "frontend_toolchain_unavailable", "Local TypeScript or Vite tooling is missing", **observed)
    with TemporaryDirectory(prefix="s4-frontend-") as out:
        checks = [
            ("typescript", [str(tsc), "--noEmit", "-p", "tsconfig.json"]),
            ("vite", [str(vite), "build", "--configLoader", "runner", "--outDir", out, "--emptyOutDir"]),
        ]
        for name, argv in checks:
            result = run(argv, frontend, env)
            if result.returncode:
                return emit(base, 2, f"{name}_failed", (result.stdout + result.stderr)[-1500:], **observed)
    return emit(base, 1 if slop else 0, "slop" if slop else "passed",
                "Prescreen, TypeScript and production build checked. Browser E2E requires separate evidence.", **observed)


def backend_probe(base, root, case, env):
    test = TESTS.get(case)
    pytest = root / "backend" / ".venv" / "bin" / "pytest"
    if test is None or not (root / TEST_FILE).is_file() or not pytest.is_file():
        return emit(base, 3, "test_unavailable", "Unknown case or missing pytest/test module")
    result = run([str(pytest), "-q", "-rs", f"{TEST_FILE}::{test}"], root, env)
    output = result.stdout + "\n" + result.stderr
    if ("S4_MISSING_EVIDENCE:" in output or "connection to server" in output
            or "ServerSelectionTimeoutError" in output or re.search(r"\b\d+ skipped\b", output)):
        return emit(base, 3, "missing_database_or_sample", output.strip()[-1500:])
    if result.returncode == 0 and re.search(r"\b1 passed\b", output):
        return emit(base, 0, "passed", f"Real PostgreSQL and MongoDB probe passed: {test}",
                    databases=["postgresql", "mongodb"], executed=1, assertion=f"pg-mongo-s4-{case}")
    if result.returncode != 1:
        return emit(base, 3, "probe_unavailable", output.strip()[-1500:] or f"pytest exited {result.returncode}")
    if "S4_ORDINARY_REJECTION:" in output:
        return emit(base, 1, "ordinary_rejection_failed", output.strip()[-1500:])
    return emit(base, 2, "invariant_failed", output.strip()[-1500:])


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 5:
        return emit({}, 3, "invalid_invocation", "Expected root, rule, case, build_id and spec_rev")
    root_arg, raw_rule, case, build, spec_rev = args
    match = re.fullmatch(r"([A-Z]+(?:-[A-Z0-9]+)+)@(v[1-9]\d*(?:\.\d+){0,2})", raw_rule)
    if not match:
        return emit({}, 3, "invalid_rule", raw_rule)
    rule, rev = match.groups()
    base = {"rule": rule, "rev": rev, "case": case, "build": build, "spec_rev": spec_rev,
            "entry": f"harness/checks/s4_probe.py:{case}"}
    root = Path(root_arg).resolve()
    env = dict(os.environ)
    env.setdefault("TEST_DATABASE_URL", DEFAULT_PG_URL)
    env.setdefault("TEST_MONGO_URL", DEFAULT_MONGO_URL)
    env.update(TEST_REQUIRE_MONGO="1", TEST_REQUIRE_REAL_PDFS="1", PYTHONDONTWRITEBYTECODE="1")
    try:
        return (ui_probe(base, root, env) if case == "ui-reader-multimodal-blocks"
                else backend_probe(base, root, case, env))
    except (OSError, subprocess.TimeoutExpired) as exc:
        return emit(base, 3, "tool_unavailable", str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
