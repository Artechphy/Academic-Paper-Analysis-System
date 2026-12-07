"""Persist V3 slice transitions in the task sequence, with an append-only history."""

from __future__ import annotations

import re

import harness_common as common

SLICE_ID = re.compile(r"S(?:0|[1-9][0-9]*)", re.ASCII)
GAP_ID = re.compile(r"GAP-[0-9]{2,}", re.ASCII)
COUNTEREXAMPLE = {"触发输入", "环境条件", "独立观测事实", "被击穿条目"}


def state(text):
    return (common.table(text, "切片", common.SLICE_COLS),
            common.table(text, "缺口", common.GAP_COLS))


def flows(row):
    base = row["基本流"]
    alternates = common.standard.strict_json(row["备用流"])
    if (base in {"", "-"} or not isinstance(alternates, list) or len(alternates) > 3
            or any(not isinstance(value, str) or not value.strip() for value in alternates)):
        raise ValueError(f"{row['切片']}: expected one basic flow and up to three alternate flows")
    return base, alternates


def active_slice(snapshot):
    rows, _ = state(snapshot.text(common.SEQUENCE))
    active = [row for _, row in rows if row["状态"] == "RUNNING"]
    if len(active) > 1:
        raise ValueError(f"{common.SEQUENCE}: WIP exceeds 1")
    return active[0] if active else None


def counterexample(path, model, scope):
    obj = common.standard.strict_json(path.read_text(encoding="utf-8"))
    if not isinstance(obj, dict) or set(obj) != COUNTEREXAMPLE:
        raise ValueError("Counterexample requires exactly the four standard fields")
    for key in COUNTEREXAMPLE - {"被击穿条目"}:
        if not isinstance(obj[key], (dict, str)) or not obj[key]:
            raise ValueError(f"Counterexample field {key} must contain evidence")
    refs = obj["被击穿条目"]
    closure = common.standard.validate_scope(model, scope)
    if not isinstance(refs, list) or not refs or any(not isinstance(ref, str) or ref not in closure for ref in refs):
        raise ValueError("Counterexample references must belong to the bound scope closure")
    return obj


def batch_for(sequence, slice_id):
    rows = common.table(sequence, "批次", common.BATCH_COLS)
    matches = [row for _, row in rows if slice_id in row["切片"].replace(",", " ").split()]
    if len(matches) != 1:
        raise ValueError(f"{slice_id}: a Full slice requires one batch")
    return matches[0]


def progress_completion(snapshot, row, history, cases):
    path = common.PROGRESS
    text = snapshot.text(path)
    marker = "<!-- HARNESS:COMPLETE " + row["切片"] + " -->"
    if marker in text:
        return text.encode()
    columns = ("切片", "可见能力", "已通过", "固定分母", "状态")
    lines = text.splitlines()
    records = common.table(text, "总体完成进度", columns, path)
    report = dict(zip(columns, (row["切片"], row["基本流"], str(len(cases)), str(len(cases)), "DONE")))
    matching = next((i for i, progress in records if progress["切片"] == row["切片"]), None)
    if matching is None:
        separator = next(i for i, line in enumerate(lines) if line == common.table_row(
            columns, {key: "---" for key in columns}))
        lines.insert(separator + len(records) + 1, common.table_row(columns, report))
    else:
        lines[matching] = common.table_row(columns, report)
    counter = history.get("counterexample")
    note = "按固定分母核对闭片条件。"
    if counter:
        note = "此前反例已保存在切片历史。"
    details = {key: history[key] for key in ("slice", "build_id", "spec_rev", "evidence", "untested")}
    lines.extend(["", marker, "### " + row["切片"], "",
                  "- 用户可见能力：" + row["基本流"], "- 本轮问题与处理：" + note,
                  "- 证据：" + ", ".join(history["evidence"]), "- 下一步：在候选树提交并复核证据。", "",
                  "<details>", "<summary>闭片记录</summary>", "", "`" + common.json_cell(details) + "`", "",
                  "</details>", ""])
    return ("\n".join(lines)).encode()


def validate_module_bindings(snapshot, config, model, scope):
    configured = config.get("modules", {})
    for member in common.standard.validate_scope(model, scope):
        if not member.startswith("MOD-"):
            continue
        binding = configured.get(member, configured.get(member.partition("@")[0]))
        path = binding.get("path") if isinstance(binding, dict) else binding
        if not isinstance(path, str) or not path:
            raise ValueError(f"{member}: missing module path in config.modules")
        if path != ".":
            path = str(common.relative_path(path.rstrip("/")))
            if not (snapshot.directory(path) or snapshot.mode(path) in ("100644", "100755")) and (
                    not isinstance(binding, dict) or binding.get("state") != "planned"):
                raise ValueError(f"{member}: missing module path {path}; register it as planned until created")


def transition(root, args):
    from pathlib import Path

    with common.workspace_lock(root):
        snapshot = common.Snapshot(root)
        config = common.load_config(snapshot)
        sequence = snapshot.text(common.SEQUENCE)
        slice_rows, gap_rows = state(sequence)
        if not SLICE_ID.fullmatch(args.slice):
            raise ValueError("Invalid slice ID")
        slices = {row["切片"]: (i, row) for i, row in slice_rows}
        gaps = {row["GAP"]: (i, row) for i, row in gap_rows}
        if args.slice not in slices:
            raise ValueError(f"{args.slice}: add the OPEN slice and GAP to {common.SEQUENCE} first")
        i, row = slices[args.slice]
        j, gap = gaps.get(row["GAP"], (None, None))
        if gap is None or not GAP_ID.fullmatch(row["GAP"]):
            raise ValueError(f"{args.slice}: missing registered GAP")
        if sum(candidate["GAP"] == row["GAP"] for _, candidate in slice_rows) != 1:
            raise ValueError(f"{row['GAP']}: GAP must belong to exactly one slice")
        action = args.command
        expected = {"bind": "OPEN", "rebind": "NEEDS_SPEC", "return": "RUNNING", "close": "RUNNING"}
        if row["状态"] != expected[action]:
            raise ValueError(f"{args.slice}: expected {expected[action]}, found {row['状态']}")
        if action == "bind" and (args.gap != row["GAP"] or gap["状态"] != "OPEN"):
            raise ValueError(f"{args.slice}: expected OPEN {row['GAP']}")
        if action == "rebind" and gap["状态"] != "NEEDS_SPEC":
            raise ValueError(f"{row['GAP']}: missing paused GAP state")
        active = active_slice(snapshot)
        before = dict(row)
        history = {"event": action, "slice": args.slice, "gap": row["GAP"], "previous": before}
        if action in ("bind", "rebind"):
            if active is not None:
                raise ValueError(f"WIP=1: {active['切片']} is RUNNING")
            if config["mode"] == "full":
                batch_for(sequence, args.slice)
            flows(row)
            bundle = common.read_standard(snapshot)
            revision, _ = common.frozen_scope(snapshot, args.scope, bundle)
            model, lock = bundle
            candidate_head = common.git_bytes(root, "rev-parse", "--verify", "HEAD", optional=True)
            if candidate_head:
                parent_lock = common.Snapshot(root, candidate_head.decode().strip()).optional(common.STANDARD_LOCK)
                if parent_lock is not None:
                    common.protect_frozen(common.standard.strict_json(parent_lock.decode()), lock, "HEAD")
            validate_module_bindings(snapshot, config, model, args.scope)
            if action == "rebind":
                if revision == row["spec_rev"] or args.scope == row["范围"]:
                    raise ValueError("Rebind requires a new frozen scope version")
                if args.scope.partition("@")[0] != row["范围"].partition("@")[0]:
                    raise ValueError("Rebind must preserve the logical scope ID")
                old, _ = common.frozen_scope(snapshot, row["范围"])
                if old != row["spec_rev"]:
                    raise ValueError("Prior frozen scope has drifted")
                if gap["反例"] in ("", "-"):
                    raise ValueError("Missing prior counterexample")
            build = common.compute_build_id(snapshot, config.get("build_inputs", ["**"]))
            head = candidate_head
            row.update({"状态": "RUNNING", "范围": args.scope, "start_build_id": build, "spec_rev": revision,
                        "回退点": head.decode().strip() if head else build})
            gap["状态"] = "RUNNING"
        elif action == "return":
            model, _ = common.read_standard(snapshot)
            evidence_path = Path(args.counterexample)
            evidence = counterexample(root / evidence_path, model, row["范围"])
            row["状态"] = gap["状态"] = "NEEDS_SPEC"
            gap["反例"] = common.json_cell(evidence)
            history.update(grade=args.grade, counterexample=evidence)
        else:
            from harness_check import close_evidence
            from harness_lint import validate_as_built

            revision, cases = common.frozen_scope(snapshot, row["范围"])
            if revision != row["spec_rev"]:
                raise ValueError("Active scope revision changed")
            validate_as_built(snapshot, config, closing=True)
            build = common.compute_build_id(snapshot, config.get("build_inputs", ["**"]))
            if len(cases) < 1 + len(flows(row)[1]):
                raise ValueError("Fixed denominator does not include a case for each selected flow")
            model, _ = common.read_standard(snapshot)
            for ref in common.standard.validate_scope(model, row["范围"]):
                if not ref.startswith("MOD-"):
                    continue
                binding = config.get("modules", {}).get(ref, config.get("modules", {}).get(ref.partition("@")[0]))
                if isinstance(binding, dict) and binding.get("state") == "planned":
                    raise ValueError(f"{ref}: unresolved planned module")
            validate_module_bindings(snapshot, config, model, row["范围"])
            evidence = close_evidence(snapshot, row, cases, build)
            row["状态"] = gap["状态"] = "DONE"
            history.update(build_id=build, spec_rev=revision, evidence=evidence, untested=[])
        history["current"] = row
        lines = sequence.splitlines()
        lines[i] = common.table_row(common.SLICE_COLS, row)
        lines[j] = common.table_row(common.GAP_COLS, gap)
        # History accompanies the state in the very same atomic replacement.
        lines.extend(["", "<!-- HARNESS:SLICE " + common.json_cell(history).replace("-->", "--\\u003e") + " -->"])
        if action == "close":
            common.atomic_bytes(root / common.PROGRESS, progress_completion(snapshot, row, history, cases))
        common.atomic_bytes(root / common.SEQUENCE, ("\n".join(lines) + "\n").encode())
    common.emit(history, args.as_json)
    return 0
