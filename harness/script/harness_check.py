"""Execute registered boundary probes and publish content-bound four-code evidence."""

from __future__ import annotations

import os
import platform
import re
import subprocess
import sys
import uuid

import harness_common as common
from harness_slice import active_slice

LOGS = "harness/script/logs"
PRIORITY = {0: 0, 3: 1, 1: 2, 2: 3}
TIERS = ("smoke", "core", "deep")


def one_object(raw):
    line = raw.decode("utf-8")
    if line.endswith("\n"):
        line = line[:-1]
        if line.endswith("\r"):
            line = line[:-1]
    if not line.strip() or "\n" in line or "\r" in line:
        raise ValueError("Expected exactly one UTF-8 JSON line")
    obj = common.standard.strict_json(line)
    if not isinstance(obj, dict):
        raise ValueError("Expected a JSON object")
    return obj


def check_reply(raw, code, rule, case, build, revision):
    obj = one_object(raw)
    name, rev = rule.split("@")
    if type(obj.get("exit")) is not int or obj["exit"] != code or code not in PRIORITY:
        raise ValueError("Probe exit field and process exit code disagree or are outside 0–3")
    reported = obj.get("rev")
    if type(reported) is int:
        reported = f"v{reported}"
    if (obj.get("rule"), reported, obj.get("case")) != (name, rev, case):
        raise ValueError("Probe rule revision or case mismatch")
    if obj.get("build") != build or obj.get("build_id", build) != build or obj.get("spec_rev") != revision:
        raise ValueError("Probe build_id/spec_rev mismatch")
    observed = obj.get("observed")
    if not isinstance(observed, dict) or not observed or not obj.get("entry") or not obj.get("evidence"):
        raise ValueError("Probe is missing required observations or evidence")
    if code != 3:
        discoveries = [observed[k] for k in ("discovered", "scanned_files", "executed") if k in observed]
        if any(type(count) is not int or count <= 0 for count in discoveries):
            raise ValueError("Probe discovered or executed no observations")
        if not discoveries and not observed.get("assertions") and not observed.get("assertion"):
            raise ValueError("Probe did not report an assertion or discovery count")
    return obj


def registered_checks(config, args):
    records = config.get("checks", [])
    if not isinstance(records, list) or any(not isinstance(item, dict) for item in records):
        raise ValueError("config.checks must contain objects")
    if args.rule:
        rule = args.rule
        case = args.case
        matched = [entry for entry in records if (entry.get("rule"), entry.get("case", "default")) == (rule, case)]
        if len(matched) > 1:
            raise ValueError(f"Duplicate registered probe for {rule}/{case}")
        if matched:
            return [dict(matched[0], case=case)]
        if rule.partition("@")[0] in ("PR-UI-01", "PR-UI-02"):
            argv = ["node", "harness/checks/run.mjs", "{root}", "{rule}", "{case}", "{build_id}", "{spec_rev}"]
            argv.extend(config.get("ui_scan_roots", ["src"]))
            return [{"rule": rule, "case": case, "argv": argv}]
        return [{"rule": rule, "case": case, "argv": []}]
    tier = args.tier or "smoke"
    return [dict(entry, case=entry.get("case", "default")) for entry in records
            if entry.get("tier", "smoke") in TIERS[:TIERS.index(tier) + 1]]


def probe_argv(record, binding):
    argv = record.get("argv", [])
    if not isinstance(argv, list) or any(not isinstance(value, str) or not value for value in argv):
        raise ValueError("Probe argv must be an array of non-empty strings")
    return [binding.get(value[1:-1], value) if value.startswith("{") and value.endswith("}") else value
            for value in argv]


def bind_assertions(record, result, model, scope):
    observed = result.get("observed", {})
    assertions = observed.get("assertions", [])
    if isinstance(observed.get("assertion"), str):
        assertions = [observed["assertion"], *assertions]
    if not isinstance(assertions, list):
        raise ValueError("Probe assertions must be a list")
    candidates = [item for item in model.scopes[scope]
                  if item["case"] == record["case"] and (not record.get("ref") or item["ref"] == record["ref"])]
    if len(candidates) != 1:
        return []
    attributed = []
    for assertion in assertions:
        outcome = "pass" if result["exit"] == 0 else "fail"
        if isinstance(assertion, dict):
            outcome = assertion.get("outcome", "pass" if result["exit"] == 0 else "fail")
            assertion = assertion.get("assertion")
        if (not isinstance(assertion, str) or not assertion.strip()
                or outcome not in ("pass", "fail", "skip", "flaky")):
            raise ValueError("Invalid attributed assertion")
        item = {"scope": scope, "standard": candidates[0]["ref"], "case": record["case"],
                "rule": record["rule"], "assertion": assertion, "outcome": outcome}
        for key in ("task", "acceptance"):
            if record.get(key):
                item[key] = record[key]
        attributed.append(item)
    return attributed


def run_check(root, args):
    snapshot = common.Snapshot(root)
    config = common.load_config(snapshot)
    active = active_slice(snapshot)
    revision = scope = build = None
    preflight = None
    build_inputs = config.get("build_inputs", ["**"])
    try:
        build = common.compute_build_id(snapshot, build_inputs)
        if active is None:
            raise ValueError("No RUNNING slice with a frozen scope")
        scope = active["范围"]
        model, lock = common.read_standard(snapshot)
        revision, _ = common.frozen_scope(snapshot, scope, (model, lock))
        if revision != active["spec_rev"]:
            raise ValueError("Active slice spec_rev has drifted")
        closed = common.standard.validate_scope(model, scope)
    except (ValueError, OSError) as error:
        preflight = str(error)
    records = registered_checks(config, args)
    if not records:
        records = [{"rule": None, "case": None, "argv": []}]
    run_id = "run-" + uuid.uuid4().hex
    log_dir = root / LOGS
    common.atomic_bytes(log_dir / ".gitignore", b"*\n")
    started = common.utc_now_iso()
    worktree = common.git_bytes(root, "status", "--porcelain", "-z", optional=True)
    results, commands, logs, assertions = [], [], [], []
    for index, record in enumerate(records):
        rule, case = record.get("rule"), record.get("case")
        report = {"rule": rule, "case": case, "exit": 3, "raw_exit": None}
        if any(item["exit"] == 2 for item in results):
            results.append(dict(report, status="not_run"))
            continue
        try:
            if preflight:
                raise ValueError(preflight)
            if not rule:
                raise ValueError("No registered probe for this tier")
            if not common.standard.REF.fullmatch(rule) or not rule.startswith("PR-"):
                raise ValueError("Expected an exact versioned PR rule")
            if rule not in closed or model.items[rule].state != "frozen":
                raise ValueError("Rule is outside the frozen active closure")
            if not isinstance(case, str) or not common.standard.KEY.fullmatch(case):
                raise ValueError("Expected a valid case key")
            if not any(item["case"] == case for item in model.scopes[scope]):
                raise ValueError(f"{case}: case outside the frozen denominator")
            binding = {"root": str(root), "rule": rule, "case": case, "build_id": build, "spec_rev": revision,
                       "run_id": run_id}
            argv = probe_argv(record, binding)
            if not argv:
                raise ValueError(f"No handler registered for {rule}/{case}")
            commands.append(argv)
            wrapper = root / "harness/script/_run_with_log.sh"
            snapshot.read("harness/script/_run_with_log.sh")
            env = dict(os.environ, **{"HARNESS_" + key.upper(): value for key, value in binding.items()})
            cp = subprocess.run([str(wrapper), "--protocol", "check", "--", *argv], cwd=root, env=env,
                                capture_output=True, timeout=record.get("timeout", 300))
            report["raw_exit"] = cp.returncode
            log = f"{LOGS}/{run_id}.{index}.stderr.log"
            stdout = f"{LOGS}/{run_id}.{index}.stdout.log"
            for path, data in ((log, cp.stderr), (stdout, cp.stdout)):
                common.atomic_bytes(root / path, data)
                logs.append({"path": path, "sha256": common.standard.sha256(data)})
            if cp.stderr and os.environ.get("HARNESS_VERBOSE") == "1":
                sys.stderr.buffer.write(cp.stderr)
            reply = check_reply(cp.stdout, cp.returncode, rule, case, build, revision)
            attributed = bind_assertions(record, reply, model, scope) if reply["exit"] != 3 else []
            report.update(reply, stderr=log)
            assertions.extend(attributed)
        except subprocess.TimeoutExpired as error:
            for suffix, data in (("stderr", error.stderr), ("stdout", error.stdout)):
                if data:
                    path = f"{LOGS}/{run_id}.{index}.{suffix}.log"
                    common.atomic_bytes(root / path, data)
                    logs.append({"path": path, "sha256": common.standard.sha256(data)})
            report.update(exit=3, error=f"Probe exceeded its {error.timeout}s timeout")
        except (ValueError, OSError, TypeError) as error:
            report.update(exit=3, error=str(error))
        results.append(report)
    code = max((item["exit"] for item in results if item.get("status") != "not_run"), key=PRIORITY.get)
    if not preflight:
        try:
            final = common.Snapshot(root)
            end_inputs = common.load_config(final).get("build_inputs", ["**"])
            end_revision, _ = common.frozen_scope(final, scope)
            if (common.compute_build_id(final, end_inputs), end_revision, active_slice(final)) != (build, revision, active):
                raise ValueError("Build inputs or active standard binding changed during execution")
        except (ValueError, OSError) as error:
            code = 3
            assertions = []
            results.append({"exit": 3, "error": str(error)})
    meta = {"run_id": run_id, "scope": scope, "slice": active["切片"] if active else None,
            "argv": commands, "environment": {"platform": platform.system(), "python": platform.python_version()},
            "started_at": started, "finished_at": common.utc_now_iso(), "build_id": build, "spec_rev": revision,
            "raw_exit": [item.get("raw_exit") for item in results], "worktree_dirty": bool(worktree),
            "worktree_status": "unknown" if worktree is None else ("dirty" if worktree else "clean"),
            "logs": logs}
    executed = {tuple(item[k] for k in ("scope", "standard", "case"))
                for item in assertions if item["outcome"] != "skip"}
    clean = {tuple(item[k] for k in ("scope", "standard", "case")) for item in assertions
             if item["outcome"] == "pass"} - {tuple(item[k] for k in ("scope", "standard", "case"))
                                                for item in assertions if item["outcome"] != "pass"}
    summary = {key: meta[key] for key in ("run_id", "scope", "slice", "build_id", "spec_rev")}
    summary.update(exit=code, results=results, assertions=assertions,
                   first_assertion=assertions[0] if assertions else None, executed=len(executed),
                   discovered=sum(item.get("observed", {}).get("discovered",
                                  item.get("observed", {}).get("scanned_files", 0)) or 0
                                  for item in results if item["exit"] != 3),
                   clean_passed=len(clean) if code == 0 else 0)
    meta_path = log_dir / (run_id + ".meta.json")
    common.atomic_json(meta_path, meta)
    summary["meta_sha256"] = common.standard.sha256(meta_path.read_bytes())
    common.atomic_json(log_dir / (run_id + ".summary.json"), summary)
    return code, summary


def read_local_run(snapshot, run_id):
    if not re.fullmatch(r"run-[a-f0-9]{32}", run_id):
        raise ValueError("Invalid check run_id")
    prefix = f"{LOGS}/{run_id}"
    meta_bytes = snapshot.read(prefix + ".meta.json")
    meta = common.standard.strict_json(meta_bytes.decode())
    summary = common.standard.strict_json(snapshot.text(prefix + ".summary.json"))
    for key in ("run_id", "scope", "slice", "build_id", "spec_rev"):
        if meta.get(key) != summary.get(key):
            raise ValueError(f"{prefix}: inconsistent {key}")
    if meta["run_id"] != run_id or summary["meta_sha256"] != common.standard.sha256(meta_bytes):
        raise ValueError(f"{prefix}: incomplete or stale metadata")
    for log in meta["logs"]:
        if not log["path"].startswith(prefix + ".") or common.standard.sha256(snapshot.read(log["path"])) != log["sha256"]:
            raise ValueError(f"{prefix}: raw log digest mismatch")
    return meta, summary


def close_evidence(snapshot, row, cases, build):
    local = snapshot.root / LOGS
    matching = []
    if local.is_dir():
        for path in sorted(local.glob("run-*.summary.json")):
            _, summary = read_local_run(snapshot, path.name.removesuffix(".summary.json"))
            if (summary["slice"], summary["scope"], summary["build_id"], summary["spec_rev"]) == (
                    row["切片"], row["范围"], build, row["spec_rev"]):
                matching.append(summary)
    if any(item["exit"] != 0 for item in matching):
        raise ValueError("Current build still has a failing or incomplete check")
    passing = {(item["standard"], item["case"]) for summary in matching for item in summary["assertions"]
               if item["outcome"] == "pass"}
    required = {(item["ref"], item["case"]) for item in cases}
    if not required <= passing:
        raise ValueError(f"Fixed scope coverage is {len(required & passing)}/{len(required)}")
    return [item["run_id"] for item in matching]


def main_command(root, args):
    if args.protocol:
        if args.protocol != "legacy" or not args.argv:
            raise ValueError("Use --protocol legacy -- SCRIPT [ARGS …]")
        argv = args.argv[1:] if args.argv[0] == "--" else args.argv
        if not argv:
            raise ValueError("Missing legacy script")
        result = subprocess.run([str(root / "harness/script/_run_with_log.sh"), *argv], cwd=root)
        return result.returncode
    code, summary = run_check(root, args)
    print(common.standard.canonical_json(summary).decode("utf-8"))
    return code
