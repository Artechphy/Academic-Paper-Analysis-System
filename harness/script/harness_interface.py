"""Compare public interface records for a candidate and a Git baseline."""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
from pathlib import Path

import harness_common as common
from harness_check import one_object

MOD = re.compile(r"MOD-[A-Z0-9]{2,8}")
EXTRACTOR = re.compile(r"[a-z][a-z0-9_-]*")


def symbol_key(item):
    if not isinstance(item, dict) or set(item) != {"kind", "public_name", "signature"}:
        raise ValueError("Invalid public symbol record")
    key = tuple(item[k] for k in ("kind", "public_name", "signature"))
    if any(not isinstance(value, str) or not value for value in key):
        raise ValueError("Public symbols require kind, name and signature")
    return key


def module_inputs(snapshot, entry, module, config):
    inputs = entry.get("inputs", [])
    if isinstance(inputs, dict):
        inputs = inputs.get(module, [])
    if not inputs:
        mapping = config.get("modules", {}).get(module, {})
        inputs = mapping.get("inputs", []) if isinstance(mapping, dict) else []
    if not isinstance(inputs, list) or any(not isinstance(item, str) for item in inputs) or not inputs:
        raise ValueError(f"{module}: no declared public input files")
    for rel in inputs:
        common.relative_path(rel)
    return inputs


def snapshot_sources(snapshot, target, paths):
    for rel in paths:
        if snapshot.mode(rel) not in ("100644", "100755"):
            continue
        dest = target / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(snapshot.read(rel))


def extract(snapshot, definition, module, config, tool_root, executable_root):
    inputs = module_inputs(snapshot, definition, module, config)
    argv = definition.get("argv")
    if not isinstance(argv, list) or not argv or any(not isinstance(arg, str) or not arg for arg in argv):
        raise ValueError("Extractor argv must be an array of nonempty strings")
    if not isinstance(definition.get("tool_version"), str) or not definition["tool_version"]:
        raise ValueError("Extractor tool_version is required")
    argv = [str(executable_root / arg.removeprefix("./"))
            if arg.startswith(("harness/checks/", "./harness/checks/")) else arg for arg in argv]
    with tempfile.TemporaryDirectory(prefix="harness-interface-") as directory:
        isolated = Path(directory).resolve()
        # Preserve module resolution and compiler config without reading candidate
        # sources through the live tree. Dependencies for tooling stay at tool_root.
        paths = [path for path in snapshot.files(build=True) if not common.excluded_build_path(path)
                 and not path.startswith(("harness/", "docs/"))]
        snapshot_sources(snapshot, isolated, sorted(set(paths) | set(inputs)))
        request = {"module": module, "root": str(isolated), "inputs": inputs,
                   "tool_root": str(tool_root), "tool_version": definition["tool_version"]}
        cp = subprocess.run(argv, cwd=isolated, input=common.standard.canonical_json(request) + b"\n",
                            capture_output=True, timeout=definition.get("timeout", 120),
                            env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
        payload = one_object(cp.stdout)
        if type(payload.get("exit")) is not int or payload["exit"] != cp.returncode or cp.returncode not in (0, 3):
            raise ValueError("Extractor exit protocol mismatch")
        symbols, coverage, unresolved = (payload.get(key) for key in ("symbols", "coverage", "unresolved"))
        if not isinstance(symbols, list) or not isinstance(coverage, list) or not isinstance(unresolved, list):
            raise ValueError("Extractor must report symbols, covered paths and unresolved items")
        if cp.returncode == 3 or unresolved or set(inputs) - set(coverage):
            message = ", ".join(map(str, unresolved)) or cp.stderr.decode(errors="replace").strip()
            raise ValueError(message or "Incomplete public interface coverage")
        keyed = [symbol_key(item) for item in symbols]
        if len(keyed) != len(set(keyed)):
            raise ValueError("Duplicate public symbols")
        return {"module": module, "extractor": definition["name"], "tool_version": definition["tool_version"],
                "coverage": sorted(set(coverage)), "symbols": sorted(symbols, key=symbol_key)}


def semantic_diff(base, candidate):
    def by_name(snapshot):
        values = {}
        for symbol in snapshot["symbols"]:
            kind, name, signature = symbol_key(symbol)
            values.setdefault((kind, name), []).append(signature)
        return values

    before, after = by_name(base), by_name(candidate)
    return {
        "added": [{"kind": kind, "public_name": name, "signatures": after[kind, name]}
                  for kind, name in sorted(after.keys() - before.keys())],
        "removed": [{"kind": kind, "public_name": name, "signatures": before[kind, name]}
                    for kind, name in sorted(before.keys() - after.keys())],
        "changed": [{"kind": kind, "public_name": name, "before": before[kind, name], "after": after[kind, name]}
                    for kind, name in sorted(before.keys() & after.keys()) if before[kind, name] != after[kind, name]],
    }


def compare(root, args):
    if args.apply and (args.staged or args.ref is not None):
        raise ValueError("--apply requires the worktree")
    with common.workspace_lock(root, exclusive=args.apply), tempfile.TemporaryDirectory(
            prefix="harness-extractor-tools-") as tool_directory:
        candidate = common.Snapshot(root, args.ref, args.staged)
        baseline = common.Snapshot(root, args.base)
        config = common.load_config(candidate)
        executable_root = Path(tool_directory)
        snapshot_sources(candidate, executable_root, [path for path in candidate.files()
                                                      if path.startswith("harness/checks/")])
        for target in executable_root.rglob("*"):
            if target.is_file() and candidate.mode(target.relative_to(executable_root).as_posix()) == "100755":
                target.chmod(0o755)
        base_config = common.load_config(baseline) if baseline.mode(common.CONFIG) else {}
        definitions = config.get("extractors", [])
        previous_defs = {definition["name"]: definition for definition in base_config.get("extractors", [])}
        results, outputs, errors, selected = [], {}, [], set()
        for definition in definitions:
            name = definition.get("name", "")
            if not EXTRACTOR.fullmatch(name):
                raise ValueError("Invalid extractor name")
            modules = definition.get("modules", [])
            if not isinstance(modules, list):
                raise ValueError("Extractor modules must be an array")
            for module in modules:
                if args.module and args.module != module:
                    continue
                if not MOD.fullmatch(module) or (module, name) in selected:
                    raise ValueError("Invalid or duplicate extractor/module pair")
                selected.add((module, name))
                try:
                    prior = previous_defs.get(name, definition)
                    if prior.get("tool_version") != definition["tool_version"]:
                        raise ValueError("Extractor tool changed; rebuild a comparable baseline")
                    before = extract(baseline, dict(definition, inputs=prior.get("inputs", [])), module,
                                     base_config or config, root, executable_root)
                    after = extract(candidate, definition, module, config, root, executable_root)
                    path = f"harness/interface/{module}.{name}.json"
                    encoded = common.standard.canonical_json(after) + b"\n"
                    drift = candidate.optional(path) != encoded
                    outputs[path] = encoded
                    results.append({"module": module, "extractor": name, "path": path, "sync_drift": drift,
                                    "semantic": semantic_diff(before, after)})
                except (ValueError, OSError, KeyError, TypeError, subprocess.TimeoutExpired) as error:
                    errors.append(f"{module}/{name}: {error}")
        if not selected:
            errors.append("No matching interface extractor configured")
        if args.apply and not errors:
            for path in outputs:
                if (root / path).resolve() != root / path:
                    raise ValueError(f"Unsafe interface output: {path}")
            for path, data in outputs.items():
                common.atomic_bytes(root / path, data)
        sensitivity = any(any(item["semantic"].values()) for item in results)
        drift = any(item["sync_drift"] for item in results)
        status = 3 if errors else int(sensitivity or (drift and not args.apply))
        common.emit({"exit": status, "sensitive": sensitivity, "results": results, "errors": errors,
                     "applied": args.apply and not errors}, args.as_json)
        return status
