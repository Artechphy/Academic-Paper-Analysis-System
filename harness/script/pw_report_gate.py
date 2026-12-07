#!/usr/bin/env python3
"""Playwright G2 (discovery) & G3 (JSON report + cost/flaky gate) & safe-reuse helper.

Zero third-party dependencies (`/usr/bin/python3 -I` safe). Hardened against
Round-1 audit findings (`AUD-003`, `AUD-004`, `AUD-005`, `AUD-009`).
"""

from __future__ import annotations

import argparse
import base64
import datetime
import hashlib
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Optional

SCRIPT_DIR = str(Path(__file__).resolve().parent)
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from harness_image import valid_image

IMAGE_MIME_EXTENSIONS = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}
ALLOWED_REUSE_ENVS = {"test", "testing", "local", "dev", "development", "e2e"}
FORBIDDEN_DB_TOKENS = ("prod", "production", "live", "primary", "main", "staging", "stage")
REQUIRED_TEST_DB_TOKENS = ("test", "e2e", "local", "dev", "sandbox", "ephemeral", "tmp", "ci")
HEX_SHA_RE = re.compile(r"^[0-9a-fA-F]{7,40}$")
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def count_discovered_from_list(raw_text: str) -> int:
    stripped = raw_text.strip()
    if not stripped:
        return 0
    if stripped.startswith("{"):
        try:
            data = json.loads(stripped)
            return _count_specs_in_suites(data.get("suites") or [])
        except Exception:
            pass
    m = re.search(r"Total:\s*(\d+)\s+test", stripped, re.IGNORECASE)
    if m:
        return int(m.group(1))
    return len(re.findall(r"^\s*\[[^\]]+\]\s*[›>]", stripped, flags=re.M))


def _count_specs_in_suites(suites: list[dict[str, Any]]) -> int:
    total = 0
    for suite in suites:
        for spec in suite.get("specs") or []:
            tests = spec.get("tests") or []
            total += len(tests) if tests else 1
        total += _count_specs_in_suites(suite.get("suites") or [])
    return total


def _classify_test_outcome(test: dict[str, Any]) -> str:
    """Classify a Playwright JSON test record strictly from expectedStatus + actual attempt results.

    Returns one of: `passed_clean`, `flaky`, `expected_fail`, `skipped`, `failed`.
    """
    results = list(test.get("results") or [])
    expected_status = test.get("expectedStatus")
    raw_status = str(test.get("status") or "").lower()

    if not results:
        return "skipped"

    attempt_statuses = [str(r.get("status") or "").lower() for r in results]
    last_status = attempt_statuses[-1]

    if all(s == "skipped" for s in attempt_statuses) or raw_status == "skipped":
        return "skipped"

    # Playwright `test.fail()`: expectedStatus == "failed" — NEVER classify as clean_pass
    if expected_status == "failed":
        if last_status == "failed":
            return "expected_fail"
        return "failed"

    if last_status == "passed" and expected_status == "passed":
        return "flaky" if len(results) > 1 else "passed_clean"

    return "failed"


def _walk_report_suites(
    suites: list[dict[str, Any]],
    prefix: list[str],
    records: list[dict[str, Any]],
) -> None:
    for suite in suites:
        title = str(suite.get("title") or "").strip()
        next_prefix = [*prefix, title] if title else list(prefix)
        for spec in suite.get("specs") or []:
            spec_title = str(spec.get("title") or "").strip()
            spec_tags = [str(t) for t in (spec.get("tags") or [])]
            full_title = " › ".join([*next_prefix, spec_title])
            for test in spec.get("tests") or []:
                results = list(test.get("results") or [])
                bucket = _classify_test_outcome(test)
                project = str(test.get("projectName") or "")
                first_ms = int(results[0].get("duration") or 0) if results else 0
                retry_ms = sum(int(r.get("duration") or 0) for r in results[1:]) if len(results) > 1 else 0
                total_ms = first_ms + retry_ms
                errors: list[str] = []
                traces: list[str] = []
                acceptance = []
                for r in results:
                    err_obj = r.get("error")
                    if isinstance(err_obj, dict) and err_obj.get("message"):
                        errors.append(str(err_obj["message"]).splitlines()[0][:240])
                    for e_item in r.get("errors") or []:
                        if isinstance(e_item, dict) and e_item.get("message"):
                            errors.append(str(e_item["message"]).splitlines()[0][:240])
                    for att in r.get("attachments") or []:
                        if isinstance(att, dict) and str(att.get("name", "")).startswith("acceptance:"):
                            acceptance.append(att)
                        if isinstance(att, dict) and att.get("path") and att.get("name") in ("trace", "screenshot", "video"):
                            traces.append(f"{att['name']}:{att['path']}")

                is_smoke = bool(re.search(r"@smoke(?![A-Za-z0-9_-])", full_title)) or any(
                    t in ("@smoke", "smoke") for t in spec_tags
                )
                records.append(
                    {
                        "title": full_title,
                        "project": project,
                        "bucket": bucket,
                        "attempts": len(results),
                        "first_ms": first_ms,
                        "retry_ms": retry_ms,
                        "total_ms": total_ms,
                        "is_smoke": is_smoke,
                        "first_error": errors[0] if errors else "",
                        "artifacts": traces[:4],
                        "acceptance": acceptance,
                        "scope": " ".join([spec_title, *spec_tags, *(str(tag) for tag in test.get("tags") or [])]),
                        "annotations": [*(test.get("annotations") or []), *(
                            a for result in results for a in result.get("annotations") or []
                        )],
                        "checkpoints": set(),
                    }
                )
        _walk_report_suites(suite.get("suites") or [], next_prefix, records)


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")[:80]


def _acceptance_annotations(annotations: list[dict[str, Any]]) -> dict:
    checkpoints = {}
    for annotation in annotations:
        if not isinstance(annotation, dict) or annotation.get("type") != "harness-acceptance":
            continue
        try:
            data = json.loads(annotation.get("description") or "{}")
            if isinstance(data, dict) and isinstance(data.get("acc"), str) and isinstance(data.get("step"), str):
                checkpoints[data["acc"], data["step"]] = data
        except (TypeError, ValueError):
            continue
    return checkpoints


def _harvest_acceptance(records, artifacts_dir, report_dir, warnings, failures):
    assets = []
    ignored = 0
    seen = set()
    for record in records:
        if record["bucket"] != "passed_clean":
            ignored += len(record["acceptance"])
            continue
        annotations = _acceptance_annotations(record["annotations"])
        for att in record["acceptance"]:
            match = re.fullmatch(r"acceptance:(ACC-\d{3}):(.+)", att["name"])
            if not match:
                continue
            acc, step = match.groups()
            checkpoint = f"{acc}_{_slug(step) or 'step'}_{_slug(record['project']) or 'default'}"
            try:
                source = None
                if att.get("path"):
                    source = Path(att["path"])
                    if not source.is_absolute() and not source.is_file():
                        source = (report_dir or Path.cwd()) / source
                    source = source.resolve()
                    contents = source.read_bytes()
                else:
                    contents = base64.b64decode(att["body"], validate=True)
                ext = IMAGE_MIME_EXTENSIONS.get(att.get("contentType"))
                if not ext or not valid_image(ext, contents):
                    warnings.append(f"INVALID_ACCEPTANCE_IMAGE: {checkpoint}")
                    continue
                name = checkpoint + ext
                if checkpoint in seen:
                    failures.append(f"DUPLICATE_ACCEPTANCE_CHECKPOINT: {name}")
                    continue
                seen.add(checkpoint)
                if artifacts_dir is not None:
                    artifacts_dir.mkdir(parents=True, exist_ok=True)
                    dest = (artifacts_dir / name).absolute()
                    if source != dest:
                        dest.write_bytes(contents)
                    source = dest
            except (OSError, KeyError, ValueError, TypeError):
                warnings.append(f"UNREADABLE_ACCEPTANCE_ATTACHMENT: {checkpoint}")
                continue
            record["checkpoints"].add(acc)
            annotation = annotations.get((acc, step), {})
            assertion_ids = annotation.get("assertions")
            asset = {
                "acc_id": acc, "kind": "screenshot", "outcome": "passed_clean",
                "filename": name, "size_bytes": len(contents),
                "sha256": hashlib.sha256(contents).hexdigest(),
                "visual_observation": str(annotation.get("observe") or ""),
                "linked_assertions": [a for a in assertion_ids if isinstance(a, str)]
                if isinstance(assertion_ids, list) else [],
            }
            if source is not None:
                asset["path"] = str(source)
            if len(contents) > 307200:
                asset["budget_exceeded"] = True
                warnings.append(f"ACCEPTANCE_ASSET_BUDGET_EXCEEDED: {name} ({len(contents)} > 307200 bytes)")
            assets.append(asset)
    return assets, ignored


def _attributed_outcomes(records):
    acceptance = {}
    demands = {}
    buckets = ("total", "executed", "passed_clean", "failed", "flaky", "expected_fail", "skipped")
    for record in records:
        bucket = record["bucket"]
        acc_ids = set(re.findall(r"\bACC-\d{3}\b", record["scope"])) | record["checkpoints"]
        acc_ids.update(acc for (acc, _) in _acceptance_annotations(record["annotations"])
                       if re.fullmatch(r"ACC-\d{3}", acc))
        if bucket != "passed_clean":
            acc_ids.update(match[1] for att in record["acceptance"]
                           if (match := re.fullmatch(r"acceptance:(ACC-\d{3}):.+", att["name"])))
        demand_ids = set(re.findall(
            r"\b(?:(?:REQ|UC|BR|CON|NFR|FLOW|API|DB|GH)-\d{3}|MOD-[A-Z0-9]{2,8})\b", record["scope"]
        ))
        for outcomes, identifiers in ((acceptance, acc_ids), (demands, demand_ids)):
            for identifier in sorted(identifiers):
                counts = outcomes.setdefault(identifier, dict.fromkeys(buckets, 0))
                counts["total"] += 1
                counts["executed"] += bucket != "skipped"
                counts[bucket] += 1
    return acceptance, demands


def evaluate_report(
    report_data: dict[str, Any],
    tier: str,
    pw_exit_code: int,
    env_startup_ms: int = 0,
    data_setup_ms: int = 0,
    wall_test_ms: int = 0,
    diagnostic_overhead_ms: int = 0,
    budget_ms: int = 0,
    fail_on_flaky: bool = False,
    expected_min_discovered: int = 0,
    artifacts_dir: Optional[Path] = None,
    report_dir: Optional[Path] = None,
) -> tuple[int, dict[str, Any]]:
    t_eval_start = time.monotonic()
    records: list[dict[str, Any]] = []
    _walk_report_suites(report_data.get("suites") or [], [], records)

    passed_clean = [r for r in records if r["bucket"] == "passed_clean"]
    failed = [r for r in records if r["bucket"] == "failed"]
    flaky = [r for r in records if r["bucket"] == "flaky"]
    expected_fail = [r for r in records if r["bucket"] == "expected_fail"]
    skipped = [r for r in records if r["bucket"] == "skipped"]

    retry_overhead_ms = sum(r["retry_ms"] for r in records)
    measured_test_ms = wall_test_ms if wall_test_ms > 0 else sum(r["total_ms"] for r in records)
    executed_count = len(passed_clean) + len(failed) + len(flaky) + len(expected_fail)

    gate_failures: list[str] = []
    warnings: list[str] = []
    acceptance_assets, ignored_attachments = _harvest_acceptance(
        records, artifacts_dir, report_dir, warnings, gate_failures,
    )
    acc_outcomes, demand_outcomes = _attributed_outcomes(records)

    if len(records) == 0 or executed_count == 0:
        gate_failures.append("ZERO_TESTS_EXECUTED: Playwright executed 0 tests; empty runs cannot count as passing.")

    if len(failed) > 0:
        gate_failures.append(f"FAILED_TESTS: {len(failed)} test(s) failed.")

    # AUD-003: expected failures (`test.fail()`) cannot satisfy mandatory smoke pass or an all-xfail run
    xfail_smoke = [r["title"] for r in expected_fail if r["is_smoke"]]
    if tier == "smoke" and len(expected_fail) > 0:
        gate_failures.append(
            f"EXPECTED_FAIL_IN_MANDATORY_TIER: {len(expected_fail)} expected-fail (`test.fail()`) test(s) in `smoke` tier cannot count as passing."
        )
    elif xfail_smoke:
        gate_failures.append(
            f"EXPECTED_FAIL_IN_MANDATORY_TIER: {len(xfail_smoke)} `@smoke` test(s) marked expected-fail (`test.fail()`)."
        )
    elif len(expected_fail) > 0 and (len(passed_clean) + len(flaky)) == 0:
        gate_failures.append(
            "NO_PASSING_TESTS: all executed tests were expected failures (`test.fail()`); zero passing assertions."
        )
    elif len(expected_fail) > 0:
        warnings.append(
            f"EXPECTED_FAIL_PRESENT: {len(expected_fail)} test(s) ran as expected failure (`test.fail()`); tracked separately from clean passes."
        )

    # Mandatory tests skipped check
    skipped_smoke = [r["title"] for r in skipped if r["is_smoke"]]
    if tier == "smoke" and len(skipped) > 0:
        gate_failures.append(f"REQUIRED_TESTS_SKIPPED: {len(skipped)} test(s) skipped in `smoke` tier.")
    elif skipped_smoke:
        gate_failures.append(f"REQUIRED_TESTS_SKIPPED: {len(skipped_smoke)} `@smoke` test(s) skipped in `{tier}` tier.")
    elif len(skipped) > 0:
        warnings.append(f"SKIPPED_TESTS: {len(skipped)} non-smoke test(s) skipped; verify skip reason is valid.")

    # AUD-004: G2 discovered vs G3 reported completeness cross-check (on non-early-stop passing runs)
    if expected_min_discovered > 0 and len(failed) == 0 and len(records) < expected_min_discovered:
        gate_failures.append(
            f"REPORT_DISCOVERY_MISMATCH: G2 discovered {expected_min_discovered} test(s), but G3 report only contains {len(records)} "
            "(possible stale report or filtered JSON reporter)."
        )

    if len(flaky) > 0:
        msg = f"FLAKY_DETECTED: {len(flaky)} test(s) passed only after retry (recorded separately from clean passes)."
        if fail_on_flaky:
            gate_failures.append(msg)
        else:
            warnings.append(msg)

    # AUD-009: include actual diagnostic evaluation time BEFORE budget judgment so timings & warnings share one source
    self_diag_ms = int((time.monotonic() - t_eval_start) * 1000)
    final_diag_ms = diagnostic_overhead_ms + self_diag_ms
    total_ms = env_startup_ms + data_setup_ms + measured_test_ms + final_diag_ms
    if budget_ms > 0 and total_ms > budget_ms:
        warnings.append(
            f"TARGET_BUDGET_EXCEEDED: total={total_ms}ms > target_budget={budget_ms}ms "
            f"(env={env_startup_ms}ms, setup={data_setup_ms}ms, run={measured_test_ms}ms, retry={retry_overhead_ms}ms, diag={final_diag_ms}ms). "
            "Optimize setup/flakiness; NEVER weaken assertions or skip tests to fit budget."
        )

    if pw_exit_code != 0 and not gate_failures:
        gate_failures.append(f"PLAYWRIGHT_NONZERO_EXIT: Playwright exited with code {pw_exit_code}.")

    exit_code = pw_exit_code if pw_exit_code != 0 else (1 if gate_failures else 0)

    summary = {
        "ok": exit_code == 0,
        "tier": tier,
        "pw_exit_code": pw_exit_code,
        "exit_code": exit_code,
        "counts": {
            "total": len(records),
            "executed": executed_count,
            "passed_clean": len(passed_clean),
            "failed": len(failed),
            "flaky": len(flaky),
            "expected_fail": len(expected_fail),
            "skipped": len(skipped),
        },
        "timings_ms": {
            "env_startup_ms": env_startup_ms,
            "data_setup_ms": data_setup_ms,
            "test_run_ms": measured_test_ms,
            "retry_overhead_ms": retry_overhead_ms,
            "diagnostic_overhead_ms": final_diag_ms,
            "total_ms": total_ms,
            "target_budget_ms": budget_ms,
        },
        "gate_failures": gate_failures,
        "warnings": warnings,
        "acceptance_assets": acceptance_assets,
        "ignored_non_clean_attachments": ignored_attachments,
        "acc_outcomes": acc_outcomes,
        "demand_outcomes": demand_outcomes,
        "failed_tests": [
            {"title": r["title"], "error": r["first_error"], "artifacts": r["artifacts"]} for r in failed[:10]
        ],
        "flaky_tests": [
            {"title": r["title"], "attempts": r["attempts"], "retry_ms": r["retry_ms"]} for r in flaky[:10]
        ],
        "expected_fail_tests": [r["title"] for r in expected_fail[:10]],
        "skipped_tests": [r["title"] for r in skipped[:10]],
    }
    return exit_code, summary


def cmd_check_list(args: argparse.Namespace) -> int:
    raw = Path(args.file).read_text(encoding="utf-8") if args.file else sys.stdin.read()
    count = count_discovered_from_list(raw)
    if args.count_out:
        Path(args.count_out).write_text(f"{count}\n", encoding="utf-8")
    if count <= 0:
        print(f"[pw_report_gate:G2] FAIL: zero tests discovered for tier `{args.tier}`.", file=sys.stderr)
        return 1
    print(f"[pw_report_gate:G2] PASS: discovered {count} test(s) for tier `{args.tier}`.")
    return 0


def cmd_check_report(args: argparse.Namespace) -> int:
    t_cmd_start = time.monotonic()
    report_path = Path(args.report)
    error = ""
    if not report_path.is_file():
        error = f"JSON report not found at {report_path}."

    # AUD-004: verify report file was written during or after the current test run started
    if not error and args.started_after_ms > 0:
        mtime_ms = int(report_path.stat().st_mtime * 1000)
        if mtime_ms + 1000 < args.started_after_ms:
            error = (f"stale JSON report at {report_path} "
                     f"(mtime={mtime_ms}ms < run_start={args.started_after_ms}ms).")

    report_data = {}
    try:
        if not error:
            report_data = json.loads(report_path.read_text(encoding="utf-8"))
            if not isinstance(report_data, dict):
                raise ValueError("report must be a JSON object")
    except (OSError, ValueError) as exc:
        error = f"invalid JSON report ({exc})."
        report_data = {}

    read_diag_ms = int((time.monotonic() - t_cmd_start) * 1000)
    exit_code, summary = evaluate_report(
        report_data=report_data,
        tier=args.tier,
        pw_exit_code=args.pw_exit_code,
        env_startup_ms=args.env_startup_ms,
        data_setup_ms=args.data_setup_ms,
        wall_test_ms=args.wall_test_ms,
        diagnostic_overhead_ms=args.diagnostic_overhead_ms + read_diag_ms,
        budget_ms=args.budget_ms,
        fail_on_flaky=args.fail_on_flaky,
        expected_min_discovered=args.expected_min_discovered,
        artifacts_dir=Path(args.artifacts_dir) if args.artifacts_dir else None,
        report_dir=report_path.parent,
    )
    if error:
        summary["gate_failures"].insert(0, error)
    script_prefix = "harness/script" if Path(__file__).resolve().parent.parent.name == "harness" else "script"
    summary.update(
        git_sha=args.git_sha, run_id=args.run_id,
        script=f"{script_prefix}/verify_frontend_e2e.sh", args=[args.tier],
        ended_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
        worktree_clean=not args.worktree_dirty,
        env={
            "app_env": _env_tag("HARNESS_ENV_TAG") or _env_tag("APP_ENV"),
            "db_engine": _env_tag("DB_ENGINE"),
            "browser": _env_tag("HARNESS_BROWSER") or _env_tag("HARNESS_PW_BROWSER"),
            "runtime": _env_tag("HARNESS_RUNTIME"),
        },
    )

    if args.out_summary:
        out_p = Path(args.out_summary)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        temp = out_p.with_suffix(".tmp")
        temp.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temp.replace(out_p)

    c = summary["counts"]
    t = summary["timings_ms"]
    status = "PASS" if exit_code == 0 else "FAIL"
    print(
        f"[pw_report_gate:G3] {status} tier={args.tier} "
        f"clean_pass={c['passed_clean']} failed={c['failed']} flaky={c['flaky']} "
        f"expected_fail={c['expected_fail']} skipped={c['skipped']} "
        f"(env={t['env_startup_ms']}ms setup={t['data_setup_ms']}ms run={t['test_run_ms']}ms "
        f"retry={t['retry_overhead_ms']}ms diag={t['diagnostic_overhead_ms']}ms)"
    )
    for f in summary["gate_failures"]:
        print(f"  ERROR: {f}", file=sys.stderr)
    for w in summary["warnings"]:
        print(f"  WARN:  {w}")
    for ft in summary["failed_tests"][:3]:
        print(f"  FAILED_TEST: {ft['title']} -> {ft['error']}", file=sys.stderr)
    return exit_code


def cmd_probe_result(args: argparse.Namespace) -> int:
    """Adapt Playwright evidence to the registered check protocol."""
    summary = {}
    if args.summary:
        try:
            summary = json.loads(Path(args.summary).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    counts = summary.get("counts", {})
    found, executed = counts.get("total", 0), counts.get("executed", 0)
    clean = counts.get("passed_clean", 0)
    if found <= 0 or executed <= 0 or any(
        "REPORT_DISCOVERY_MISMATCH" in failure or "stale JSON report" in failure
        for failure in summary.get("gate_failures", [])
    ):
        code = 3
    elif args.raw_exit != 0:
        code = 1
    else:
        code = 0 if clean == executed and not counts.get("skipped") else 3
    rule, _, rev = os.environ.get("HARNESS_RULE", "").partition("@")
    observed = {"discovered": found, "executed": executed, "clean": clean,
                "playwright_exit": args.raw_exit, "gate_failures": summary.get("gate_failures", [])}
    payload = {"rule": rule, "rev": rev, "build": os.environ.get("HARNESS_BUILD_ID"),
               "spec_rev": os.environ.get("HARNESS_SPEC_REV"), "entry": "harness/script/verify_frontend_e2e.sh",
               "case": os.environ.get("HARNESS_CASE"), "exit": code, "observed": observed,
               "evidence": "Same-run Playwright discovery and report" if summary else "Missing Playwright report"}
    print(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
    return code


def _env_tag(name: str) -> str:
    value = os.environ.get(name, "")
    return value if re.fullmatch(r"[\w.,-]{1,64}", value, re.ASCII) else ""


def _extract_origin(url: str) -> Optional[tuple[str, str, int]]:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return None
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    host = parsed.hostname.lower()
    if host == "localhost":
        host = "127.0.0.1"
    return parsed.scheme.lower(), host, port


def verify_reuse_isolation(
    ci: bool,
    health_payload: dict[str, Any],
    expected_workspace: str = "",
    expected_sha: str = "",
    base_url: str = "",
    health_url: str = "",
) -> tuple[bool, list[str]]:
    """Validate 4-dimension server reuse isolation + origin binding (AUD-005)."""
    errors: list[str] = []
    if ci:
        errors.append("CI environment forbids reusing an unverified existing server.")

    # 1. Environment strict allowlist
    env_val = str(health_payload.get("env") or health_payload.get("app_env") or "").strip().lower()
    if not env_val:
        errors.append("Health endpoint missing `env`/`app_env` marker; refusing unverified reuse.")
    elif env_val not in ALLOWED_REUSE_ENVS:
        errors.append(f"Refusing reuse against non-test environment `{env_val}` (allowed: {sorted(ALLOWED_REUSE_ENVS)}).")

    # 2. Workspace binding (mandatory)
    ws_val = str(health_payload.get("workspace") or "").strip()
    if not expected_workspace:
        errors.append("Missing required `--expected-workspace` for reuse isolation check.")
    elif not ws_val:
        errors.append("Health endpoint missing `workspace` marker for reuse verification.")
    elif Path(ws_val).resolve() != Path(expected_workspace).resolve():
        errors.append(f"Server workspace `{ws_val}` does not match `{expected_workspace}`.")

    # 3. Substantive hex Git SHA binding (mandatory, >= 7 hex chars, never `nosha`)
    sha_val = str(health_payload.get("sha") or health_payload.get("git_sha") or "").strip().lower()
    exp_sha = expected_sha.strip().lower()
    if not HEX_SHA_RE.fullmatch(exp_sha):
        errors.append(f"Missing or invalid expected commit SHA (`{expected_sha or 'empty'}`); reuse requires a real >=7-char hex Git SHA.")
    elif not HEX_SHA_RE.fullmatch(sha_val):
        errors.append(f"Health endpoint returned invalid commit SHA (`{sha_val or 'empty'}`); must be >=7-char hex Git SHA.")
    elif not (exp_sha.startswith(sha_val) or sha_val.startswith(exp_sha)):
        errors.append(f"Server SHA `{sha_val}` does not match workspace HEAD `{exp_sha}`.")

    # 4. Isolated test DB check (reject prod/primary/staging AND require explicit test/local marker)
    db_val = str(health_payload.get("db_name") or health_payload.get("database") or health_payload.get("db") or "").strip().lower()
    if not db_val:
        errors.append("Health endpoint missing database isolation marker (`db_name`/`database`).")
    elif any(tok in db_val for tok in FORBIDDEN_DB_TOKENS):
        errors.append(f"Refusing reuse against shared/production-like database `{db_val}`.")
    elif not any(tok in db_val for tok in REQUIRED_TEST_DB_TOKENS):
        errors.append(
            f"Database `{db_val}` lacks an explicit test/local isolation marker ({', '.join(REQUIRED_TEST_DB_TOKENS)})."
        )

    # 5. Bind health_url to loopback and to Playwright's actual base_url origin when provided
    if health_url:
        h_orig = _extract_origin(health_url)
        if h_orig is None:
            errors.append(f"Invalid `--health-url`: `{health_url}`.")
        else:
            if h_orig[1] not in LOOPBACK_HOSTS:
                errors.append(f"Refusing reuse against non-loopback health host `{h_orig[1]}`.")
            if base_url:
                b_orig = _extract_origin(base_url)
                if b_orig is None:
                    errors.append(f"Invalid `--base-url`: `{base_url}`.")
                elif h_orig != b_orig:
                    errors.append(
                        f"Health endpoint origin `{h_orig[0]}://{h_orig[1]}:{h_orig[2]}` does not match "
                        f"Playwright target origin `{b_orig[0]}://{b_orig[1]}:{b_orig[2]}`."
                    )

    return len(errors) == 0, errors


def cmd_verify_reuse(args: argparse.Namespace) -> int:
    ci = bool(os.environ.get("CI")) or args.ci
    payload: dict[str, Any] = {}
    if args.health_file:
        payload = json.loads(Path(args.health_file).read_text(encoding="utf-8"))
    elif args.health_url:
        try:
            with urllib.request.urlopen(args.health_url, timeout=3) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            print(f"[pw_report_gate:reuse] FAIL: unable to verify health URL {args.health_url} ({exc}).", file=sys.stderr)
            return 1
    else:
        print("[pw_report_gate:reuse] ERROR: provide `--health-url` to verify live server isolation.", file=sys.stderr)
        return 1

    ok, errors = verify_reuse_isolation(
        ci=ci,
        health_payload=payload,
        expected_workspace=args.expected_workspace,
        expected_sha=args.expected_sha,
        base_url=args.base_url,
        health_url=args.health_url,
    )
    if not ok:
        for e in errors:
            print(f"[pw_report_gate:reuse] ERROR: {e}", file=sys.stderr)
        return 1
    print("[pw_report_gate:reuse] PASS: server isolation verified (env/workspace/version/db/origin).")
    return 0


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Playwright G2/G3 verification and safe-reuse gate.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("check-list", help="G2: ensure native `--list` discovered > 0 tests.")
    p_list.add_argument("--tier", required=True, choices=["smoke", "core", "deep"])
    p_list.add_argument("--file", default="", help="Optional path to captured `--list` output (defaults to stdin).")
    p_list.add_argument("--count-out", default="", help="Optional path to write discovered count.")
    p_list.set_defaults(func=cmd_check_list)

    p_rep = sub.add_parser("check-report", help="G3: validate Playwright JSON report, flakiness, skips, and timings.")
    p_rep.add_argument("--report", required=True, help="Path to Playwright JSON report file.")
    p_rep.add_argument("--tier", required=True, choices=["smoke", "core", "deep"])
    p_rep.add_argument("--pw-exit-code", type=int, default=0)
    p_rep.add_argument("--env-startup-ms", type=int, default=0)
    p_rep.add_argument("--data-setup-ms", type=int, default=0)
    p_rep.add_argument("--wall-test-ms", type=int, default=0)
    p_rep.add_argument("--diagnostic-overhead-ms", type=int, default=0)
    p_rep.add_argument("--budget-ms", type=int, default=0)
    p_rep.add_argument("--started-after-ms", type=int, default=0)
    p_rep.add_argument("--expected-min-discovered", type=int, default=0)
    p_rep.add_argument("--fail-on-flaky", action="store_true")
    p_rep.add_argument("--out-summary", default="", help="Optional path to write concise Level-1 summary JSON.")
    p_rep.add_argument("--git-sha", default="nosha")
    p_rep.add_argument("--run-id", default="")
    p_rep.add_argument("--artifacts-dir", default="")
    p_rep.add_argument("--worktree-dirty", action="store_true")
    p_rep.set_defaults(func=cmd_check_report)

    p_reuse = sub.add_parser("verify-reuse", help="Validate env/workspace/version/db/origin isolation before reusing server.")
    p_reuse.add_argument("--health-url", default="")
    p_reuse.add_argument("--health-file", default="")
    p_reuse.add_argument("--base-url", default="")
    p_reuse.add_argument("--expected-workspace", required=True)
    p_reuse.add_argument("--expected-sha", required=True)
    p_reuse.add_argument("--ci", action="store_true")
    p_reuse.set_defaults(func=cmd_verify_reuse)

    p_probe = sub.add_parser("probe-result", help="Emit one content-bound check-protocol result.")
    p_probe.add_argument("--summary", default="")
    p_probe.add_argument("--raw-exit", type=int, required=True)
    p_probe.set_defaults(func=cmd_probe_result)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
