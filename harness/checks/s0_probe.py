#!/usr/bin/env python3
"""Four-exit-code Harness check probe for S0 (REQ-005@v1) fixed denominator."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

CASE_TO_PYTEST = {
    "snapshot-immutable": [
        "backend/tests/test_s0_platform_core.py::test_snapshot_immutable_and_generic_templates",
        "backend/tests/test_s0_platform_core.py::test_postgresql_s0_immutable_trigger_and_expand_round_trip",
    ],
    "independent-class": [
        "backend/tests/test_s0_platform_core.py::test_independent_class_join_and_import",
    ],
    "task-publish-and-discover": [
        "backend/tests/test_s0_platform_core.py::test_task_publish_and_discover",
    ],
    "claim-no-reentry": [
        "backend/tests/test_s0_platform_core.py::test_claim_no_reentry",
    ],
    "analyze-and-parse-error": [
        "backend/tests/test_s0_platform_core.py::test_analyze_and_parse_error",
    ],
    "role-isolation": [
        "backend/tests/test_s0_platform_core.py::test_role_isolation",
    ],
    "analyzer-subsystem-boundary": [
        "backend/tests/test_s0_platform_core.py::test_analyzer_subsystem_boundary",
    ],
}

DEFAULT_PG_URL = "postgresql+psycopg://paper_admin:paper_admin_dev@127.0.0.1:55432/paper_analyzer"


def emit(payload: dict) -> int:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")
    return payload["exit"]


def main() -> int:
    if len(sys.argv) < 6:
        return emit({"exit": 3, "evidence": "Expected root, rule, case, build_id, spec_rev"})

    root = Path(sys.argv[1]).resolve()
    raw_rule, case_name, build_id, spec_rev = sys.argv[2:6]
    match = re.fullmatch(r"(PR-(?:UI-)?[0-9]{2,})@(v[1-9][0-9]*(?:\.(?:0|[1-9][0-9]*)){0,2})", raw_rule)
    if not match:
        return emit({"exit": 3, "evidence": f"Invalid rule ref: {raw_rule}"})
    rule, rev = match.group(1), match.group(2)
    base = {
        "rule": rule,
        "rev": rev,
        "build": build_id,
        "spec_rev": spec_rev,
        "case": case_name,
        "entry": f"harness/checks/s0_probe.py:{case_name}",
    }

    if case_name == "ui-s0-workbench-tokens":
        prescreen_cmd = [
            "/usr/bin/python3",
            "-I",
            str(Path.home() / ".gemini/config/plugins/agent-engineering/scripts/standard_cli.py"),
            "prescreen",
            "--workspace",
            str(root),
            "--style",
            "saas-editorial-workspace",
            "--scan-root",
            "frontend/src",
        ]
        cp = subprocess.run(prescreen_cmd, cwd=root, capture_output=True, text=True)
        try:
            data = json.loads(cp.stdout)
        except json.JSONDecodeError:
            return emit(base | {"exit": 3, "observed": {"status": "prescreen_unavailable"}, "evidence": cp.stderr.strip() or cp.stdout.strip() or "prescreen returned non-JSON"})
        summary = data.get("summary", {})
        hard = int(summary.get("hard_violations", 0))
        slop = int(summary.get("slop_violations", 0))
        scanned = int(summary.get("scanned_files", 0))
        code = 2 if hard > 0 else (1 if slop > 0 else 0)
        return emit(base | {
            "exit": code,
            "observed": {
                "scanned_files": scanned,
                "hard_violations": hard,
                "slop_violations": slop,
                "assertion": f"ui-prescreen-{case_name}",
            },
            "evidence": f"prescreen status={data.get('status')} scanned={scanned} hard={hard} slop={slop}",
        })

    targets = CASE_TO_PYTEST.get(case_name)
    if not targets:
        return emit(base | {"exit": 3, "observed": {"status": "unknown_case"}, "evidence": f"No probe handler for {case_name}"})

    pytest_bin = root / "backend/.venv/bin/pytest"
    if not pytest_bin.is_file():
        return emit(base | {"exit": 3, "observed": {"status": "missing_venv"}, "evidence": "backend/.venv/bin/pytest not found"})

    env = dict(os.environ)
    env.setdefault("TEST_DATABASE_URL", DEFAULT_PG_URL)
    cp = subprocess.run([str(pytest_bin), "-q", *targets], cwd=root, env=env, capture_output=True, text=True)
    output = (cp.stdout + "\n" + cp.stderr).strip()
    if "OperationalError" in output or "connection to server" in output:
        return emit(base | {"exit": 3, "observed": {"status": "db_unreachable"}, "evidence": output[-400:]})
    if cp.returncode == 0:
        return emit(base | {
            "exit": 0,
            "observed": {
                "executed": len(targets),
                "database": "postgresql",
                "assertion": f"pg-s0-{case_name}",
            },
            "evidence": f"PostgreSQL probe passed ({len(targets)} target(s))",
        })
    return emit(base | {
        "exit": 2,
        "observed": {
            "executed": len(targets),
            "database": "postgresql",
            "assertion": {"assertion": f"pg-s0-{case_name}", "outcome": "fail"},
        },
        "evidence": output[-500:] or f"pytest exited with {cp.returncode}",
    })


if __name__ == "__main__":
    raise SystemExit(main())
