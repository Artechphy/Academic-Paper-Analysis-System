#!/usr/bin/env python3
"""Project Harness V3 workspace commands."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
sys.dont_write_bytecode = True

import harness_common as common


def add_workspace(parser):
    parser.add_argument("--workspace", default=argparse.SUPPRESS, type=Path)
    parser.add_argument("--json", dest="as_json", action="store_true", default=argparse.SUPPRESS)


def snapshot_flags(parser):
    view = parser.add_mutually_exclusive_group()
    view.add_argument("--staged", action="store_true")
    view.add_argument("--ref")


def apply_flags(parser):
    flags = parser.add_mutually_exclusive_group()
    flags.add_argument("--apply", action="store_true")
    flags.add_argument("--check", action="store_true")


def parser_for_cli():
    parser = argparse.ArgumentParser(description=__doc__)
    add_workspace(parser)
    subs = parser.add_subparsers(dest="command", required=True)
    commands = {name: subs.add_parser(name) for name in (
        "init", "status", "migrate", "upgrade", "enable", "index", "lint", "bind", "return", "rebind",
        "close", "check", "interface-diff", "acceptance", "visual")}
    for command in commands.values():
        add_workspace(command)

    init = commands["init"]
    init.add_argument("--mode", required=True, choices=("lite", "full"))
    init.add_argument("--project-name", default="")
    frontend = init.add_mutually_exclusive_group()
    frontend.add_argument("--with-frontend", action="store_true")
    frontend.add_argument("--no-frontend", action="store_true")
    init.add_argument("--frontend-dir", default="")
    init.add_argument("--pkg-manager", choices=("npm", "pnpm", "yarn"), default="")
    init.add_argument("--frontend-port", type=int, default=5173)
    init.add_argument("--pw-browser", default="chrome")
    init.add_argument("--skip-ci", action="store_true")
    init.add_argument("--skip-githooks", action="store_true")
    commands["upgrade"].add_argument("--to", required=True, choices=("full",))
    for name in ("upgrade", "migrate"):
        commands[name].add_argument("--apply", action="store_true")
    commands["enable"].add_argument("capability", choices=common.CAPABILITIES)
    for name in ("index", "lint", "interface-diff"):
        snapshot_flags(commands[name])
    apply_flags(commands["index"])
    commands["lint"].add_argument("--strict", action="store_true")
    commands["lint"].add_argument("--verify-release-sha")
    commands["lint"].add_argument("--base", help="Trusted parent revision for a candidate snapshot")
    for name in ("bind", "rebind", "return", "close"):
        commands[name].add_argument("slice")
    for name in ("bind", "rebind"):
        commands[name].add_argument("--scope", required=True)
    commands["bind"].add_argument("--gap", required=True)
    commands["return"].add_argument("--grade", required=True, choices=("B", "C", "D"))
    commands["return"].add_argument("--counterexample", required=True)
    check = commands["check"]
    check.add_argument("rule", nargs="?")
    check.add_argument("--case", default="default")
    check.add_argument("--tier", choices=("smoke", "core", "deep"))
    check.add_argument("--protocol", choices=("legacy",))
    interface = commands["interface-diff"]
    interface.add_argument("--base", required=True)
    interface.add_argument("--module")
    interface.add_argument("--apply", action="store_true")

    acceptance = commands["acceptance"].add_subparsers(dest="action", required=True)
    run = acceptance.add_parser("init-run")
    add_workspace(run)
    run.add_argument("--meta", required=True)
    run.add_argument("--scope", required=True)
    run.add_argument("--batch", default="")
    run.add_argument("--tasks", default="")
    run.add_argument("--output", default="")
    run.add_argument("--force", action="store_true")
    for action in ("build", "sync-doc"):
        command = acceptance.add_parser(action)
        add_workspace(command)
        apply_flags(command)
        command.add_argument("--candidate-ref", default="HEAD")
        command.add_argument("--baseline-tag")
        command.add_argument("--audit-report", type=Path)
    visual = commands["visual"]
    visual.add_argument("--purpose", required=True, choices=("regression",))
    visual.add_argument("--image", action="append", default=[])
    visual.add_argument("--baseline")
    visual.add_argument("--model")
    visual.add_argument("--profile")
    visual.add_argument("--prompt-stdin", action="store_true")
    visual.add_argument("--dry-run", action="store_true")
    visual.add_argument("--backend")
    visual.add_argument("--prompt")
    visual.add_argument("--prompt-file")
    output = visual.add_mutually_exclusive_group()
    output.add_argument("--output-file")
    output.add_argument("--output-dir")
    return parser


def visual(root, args):
    config = common.load_config(common.Snapshot(root))
    argv = config.get("visual_argv")
    override = os.environ.get("HARNESS_VISUAL_RUNNER")
    if override:
        argv = [sys.executable, "-I", override]
    if argv is None:
        runner = common.get_plugin_root().parent / "agent-engineering/scripts/visual_audit_runner.py"
        if runner.is_file() and SCRIPT_DIR.parent.name != "harness":
            argv = [sys.executable, "-I", str(runner)]
    if not isinstance(argv, list) or not argv or any(not isinstance(arg, str) for arg in argv):
        raise ValueError("Missing registered visual runner (visual_argv)")
    flags = ["run", "--purpose", "regression", "--workspace", str(root)]
    for name in ("image", "baseline", "backend", "model", "profile", "prompt", "prompt_file",
                 "output_file", "output_dir", "prompt_stdin", "dry_run"):
        values = getattr(args, name)
        flag = "--" + name.replace("_", "-")
        if values is True:
            flags.append(flag)
        else:
            for value in values if isinstance(values, list) else ([values] if values else []):
                flags.extend([flag, value])
    for output in (args.output_file, args.output_dir):
        if output:
            location = (root / output).resolve()
            if location.is_relative_to(root):
                raise ValueError("Visual outputs must be outside the repository")
    if not args.as_json:
        return subprocess.run([*argv, *flags], cwd=root).returncode
    result = subprocess.run([*argv, *flags], cwd=root, capture_output=True, text=True)
    if result.stderr:
        print(result.stderr, end="", file=sys.stderr)
    try:
        report = common.standard.strict_json(result.stdout)
    except ValueError:
        report = {"output": result.stdout.strip()}
    common.emit({"exit": result.returncode, "purpose": "regression", "result": report}, True)
    return result.returncode


def main(argv=None):
    parser = parser_for_cli()
    argv = list(sys.argv[1:] if argv is None else argv)
    remainder = []
    if "check" in argv and "--protocol" in argv and "--" in argv:
        divider = argv.index("--")
        argv, remainder = argv[:divider], argv[divider + 1:]
    args = parser.parse_args(argv)
    args.as_json = getattr(args, "as_json", False)
    root = getattr(args, "workspace", Path.cwd()).resolve()
    args.workspace = root
    try:
        if args.command in ("init", "migrate", "upgrade", "enable"):
            from harness_scaffold import scaffold_v3
            return scaffold_v3(args)
        if args.command == "status":
            snapshot = common.Snapshot(root)
            layout = common.detect_layout(snapshot)
            data = {"workspace": str(root), "layout": layout,
                    "legacy": common.legacy_layouts(snapshot), "standard": "bound" if snapshot.mode(common.STANDARD_LOCK)
                    else "unbound"}
            if layout in ("lite", "full"):
                from harness_slice import active_slice
                data.update(active=active_slice(snapshot),
                            enabled_capabilities=common.load_config(snapshot)["enabled_capabilities"])
            common.emit(data, args.as_json)
            return 0
        if args.command == "index":
            from harness_index import index_command
            return index_command(root, args)
        if args.command == "lint":
            from harness_lint import lint_command
            return lint_command(root, args)
        if args.command in ("bind", "return", "rebind", "close"):
            from harness_slice import transition
            return transition(root, args)
        if args.command == "check":
            from harness_check import main_command
            if args.rule and args.tier:
                raise ValueError("Select a rule or a tier")
            args.argv = remainder
            return main_command(root, args)
        if args.command == "interface-diff":
            from harness_interface import compare
            return compare(root, args)
        if args.command == "acceptance":
            from harness_acceptance import acceptance_command
            return acceptance_command(root, args)
        return visual(root, args)
    except (OSError, ValueError, TypeError, KeyError) as error:
        code = 3 if args.command in ("check", "interface-diff", "visual") else 1
        if args.as_json or args.command == "check":
            common.emit({"exit": code, "error": str(error)}, True)
        else:
            print(f"[harness {args.command}] {error}", file=sys.stderr)
        return code


if __name__ == "__main__":
    raise SystemExit(main())
