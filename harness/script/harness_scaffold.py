#!/usr/bin/env python3
"""CLI scaffolder for Project Harness repositories (init / status).

Hardened against Round-1 audit findings (`AUD-008`, `AUD-009`, `AUD-010`):
- Aligns generated `verify_frontend_e2e.sh` default directory with protected root Playwright configs.
- Uses `shlex.quote` for safe shell template substitutions (paths with spaces/quotes).
- Verifies effective `.gitignore` coverage via real `git check-ignore -q` (handles comments,
  negation rules like `!playwright/.auth/`, and custom frontend dirs) and reports any already-tracked
  sensitive files.
"""

from __future__ import annotations

import argparse
import base64
import datetime
import json
import re
import shlex
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from typing import Optional

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import harness_common  # noqa: E402
import harness_index  # noqa: E402
import harness_lint  # noqa: E402

GITIGNORE_MARKER = "# Project Harness runtime, logs & sensitive test artifacts"


def render_template(src: Path, replacements: dict[str, str]) -> str:
    content = src.read_text(encoding="utf-8")
    for k, v in replacements.items():
        content = content.replace(k, v)
    return content


def make_executable(path: Path) -> None:
    try:
        mode = path.stat().st_mode
        path.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    except OSError:
        pass


def detect_has_frontend(repo_root: Path, flag_with: bool, flag_without: bool) -> bool:
    if flag_without:
        return False
    if flag_with:
        return True
    has_fe_marker = (
        (repo_root / "frontend").is_dir()
        or (repo_root / "package.json").is_file()
        or any((repo_root / f"playwright.config.{ext}").is_file() for ext in ("ts", "js", "mjs", "cjs"))
    )
    if has_fe_marker:
        return True
    has_only_non_fe = any(
        (repo_root / m).exists()
        for m in ("pyproject.toml", "setup.py", "go.mod", "Cargo.toml", "pom.xml", "build.gradle", "backend")
    )
    if has_only_non_fe:
        return False
    return True


def detect_frontend_dir(repo_root: Path, explicit: str) -> str:
    if explicit:
        return explicit.strip().rstrip("/") or "."
    if (repo_root / "frontend").is_dir():
        return "frontend"
    if (repo_root / "package.json").is_file():
        return "."
    return "frontend"


def detect_pkg_manager(repo_root: Path, frontend_dir: str, explicit: str) -> str:
    if explicit:
        return explicit.strip()
    search_dirs = [repo_root / frontend_dir, repo_root] if frontend_dir != "." else [repo_root]
    for d in search_dirs:
        if (d / "pnpm-lock.yaml").is_file():
            return "pnpm"
        if (d / "yarn.lock").is_file():
            return "yarn"
        if (d / "package-lock.json").is_file():
            return "npm"
    return "pnpm"


def find_existing_pw_config(repo_root: Path, frontend_dir: str) -> Optional[Path]:
    dirs = [repo_root]
    if frontend_dir and frontend_dir != ".":
        dirs.insert(0, repo_root / frontend_dir)
    for d in dirs:
        for ext in ("ts", "js", "mjs", "cjs"):
            cand = d / f"playwright.config.{ext}"
            if cand.is_file():
                return cand
    return None


def build_sensitive_ignore_rules(frontend_dir: str, has_frontend: bool) -> list[tuple[str, str]]:
    """Return list of `(gitignore_pattern, concrete_probe_path)` pairs."""
    rules: list[tuple[str, str]] = [
        ("/script/logs/*", "script/logs/__probe__/example.png"),
        ("/script/logs/*", "script/logs/example.csv"),
        ("/script/logs/*", "script/logs/__probe__.log"),
        ("/script/logs/*", "script/logs/__probe__.meta.json"),
        ("/script/logs/*", "script/logs/__probe__.summary.json"),
        ("/script/logs/*", "script/logs/__probe__.report.json"),
        (".agent/.harness-state.json", ".agent/.harness-state.json"),
    ]
    if has_frontend:
        rules.extend(
            [
                ("playwright/.auth/", "playwright/.auth/user.json"),
                ("test-results/", "test-results/trace.zip"),
                ("playwright-report/", "playwright-report/index.html"),
            ]
        )
        norm_fe = frontend_dir.strip().rstrip("/")
        if norm_fe and norm_fe != ".":
            rules.extend(
                [
                    (f"{norm_fe}/playwright/.auth/", f"{norm_fe}/playwright/.auth/user.json"),
                    (f"{norm_fe}/test-results/", f"{norm_fe}/test-results/trace.zip"),
                    (f"{norm_fe}/playwright-report/", f"{norm_fe}/playwright-report/index.html"),
                ]
            )
    return rules


def _git_is_ignored(repo_root: Path, rel_probe: str) -> bool:
    cp = subprocess.run(
        ["git", "-C", str(repo_root), "check-ignore", "-q", "--no-index", rel_probe],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return cp.returncode == 0


def ensure_gitignore(repo_root: Path, frontend_dir: str, has_frontend: bool) -> tuple[str, list[str]]:
    """Ensure every sensitive artifact probe path is effectively ignored by Git (AUD-010)."""
    gi = repo_root / ".gitignore"
    existed = gi.exists()
    existing = gi.read_text(encoding="utf-8") if existed else ""
    in_git = harness_lint.is_git_repo(repo_root)
    rules = build_sensitive_ignore_rules(frontend_dir, has_frontend)

    active_lines = {
        ln.strip() for ln in existing.splitlines() if ln.strip() and not ln.strip().startswith("#")
    }

    missing_patterns: list[str] = []
    for pattern, probe in rules:
        if in_git:
            if not _git_is_ignored(repo_root, probe):
                missing_patterns.append(pattern)
        else:
            if pattern not in active_lines:
                missing_patterns.append(pattern)

    tracked_sensitive: list[str] = []
    if in_git:
        cp = subprocess.run(
            ["git", "-C", str(repo_root), "ls-files"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        if cp.returncode == 0:
            for tf in cp.stdout.splitlines():
                p = tf.strip()
                if any(
                    seg in p
                    for seg in ("playwright/.auth/", "test-results/", "playwright-report/", ".harness-state.json")
                ) or (p.startswith("script/logs/") and p != "script/logs/.gitkeep"):
                    tracked_sensitive.append(p)

    if not missing_patterns:
        return "skipped", tracked_sensitive

    missing_patterns = list(dict.fromkeys(missing_patterns))
    if "/script/logs/*" in missing_patterns:
        missing_patterns.append("!/script/logs/.gitkeep")
    prefix = "\n" if existing and not existing.endswith("\n") else ""
    header = "" if GITIGNORE_MARKER in existing else f"{GITIGNORE_MARKER}\n"
    block = prefix + ("\n" if existing else "") + header + "\n".join(missing_patterns) + "\n"
    gi.write_text(existing + block, encoding="utf-8")
    return ("updated" if existed else "created"), tracked_sensitive


def cmd_init(args: argparse.Namespace) -> int:
    repo_root = Path(args.workspace).resolve()
    repo_root.mkdir(parents=True, exist_ok=True)
    plugin_root = harness_common.get_plugin_root()
    tmpl_root = plugin_root / "templates"

    project_name = args.project_name or repo_root.name or "MyProject"
    today = datetime.date.today().isoformat()
    has_frontend = detect_has_frontend(repo_root, args.with_frontend, args.no_frontend)
    frontend_dir = detect_frontend_dir(repo_root, args.frontend_dir) if has_frontend else "frontend"

    # AUD-008: If an existing Playwright config sits at repo root (and not inside frontend_dir), align cwd to `.`
    existing_pw = find_existing_pw_config(repo_root, frontend_dir) if has_frontend else None
    if has_frontend and existing_pw is not None and not args.frontend_dir:
        if existing_pw.parent.resolve() == repo_root.resolve():
            frontend_dir = "."

    pkg_manager = detect_pkg_manager(repo_root, frontend_dir, args.pkg_manager) if has_frontend else "pnpm"

    replacements = {
        "{{PROJECT_NAME}}": project_name,
        "{{DATE}}": today,
        "{{FRONTEND_DIR}}": frontend_dir,
        "{{FRONTEND_DIR_SH}}": shlex.quote(frontend_dir),
        "{{PKG_MANAGER}}": pkg_manager,
        "{{PKG_MANAGER_SH}}": shlex.quote(pkg_manager),
        "{{FRONTEND_PORT}}": str(args.frontend_port),
        "{{PW_BROWSER}}": args.pw_browser,
    }

    mapping: list[tuple[Path, Path, bool]] = []
    for doc_name in harness_lint.REQUIRED_DOCS:
        mapping.append((tmpl_root / "docs" / f"{doc_name}.tmpl", repo_root / "docs" / doc_name, False))
    mapping.append((tmpl_root / "docs" / "INDEX.md.tmpl", repo_root / "docs" / "INDEX.md", False))
    mapping.append(
        (tmpl_root / "docs" / "test" / "tasks" / "_template.md.tmpl", repo_root / "docs" / "test" / "tasks" / "_template.md", False)
    )
    mapping.append(
        (tmpl_root / "docs" / "test" / "runs" / "_template.md.tmpl", repo_root / "docs" / "test" / "runs" / "_template.md", False)
    )
    mapping.append((tmpl_root / "README.md.tmpl", repo_root / "README.md", False))
    mapping.append(
        (tmpl_root / "agent" / "rules" / "harness-routing.md.tmpl", repo_root / ".agent" / "rules" / "harness-routing.md", False)
    )
    mapping.append(
        (
            tmpl_root / "agent" / "skills" / "project-acceptance" / "SKILL.md.tmpl",
            repo_root / ".agent" / "skills" / "project-acceptance" / "SKILL.md",
            False,
        )
    )
    mapping.append((tmpl_root / "script" / "_run_with_log.sh.tmpl", repo_root / "script" / "_run_with_log.sh", True))
    mapping.append((tmpl_root / "script" / "verify_smoke.sh.tmpl", repo_root / "script" / "verify_smoke.sh", True))

    created: list[str] = []
    skipped: list[str] = []
    overwritten: list[str] = []
    protected_configs: list[str] = []

    if has_frontend:
        helper = Path("e2e/helpers/acceptance.ts")
        mapping.append((tmpl_root / "frontend" / helper.with_suffix(".ts.tmpl"),
                        repo_root / frontend_dir / helper, False))
        mapping.append(
            (tmpl_root / "script" / "verify_frontend_e2e.sh.tmpl", repo_root / "script" / "verify_frontend_e2e.sh", True)
        )
        pw_dst = (repo_root / "playwright.config.ts") if frontend_dir == "." else (repo_root / frontend_dir / "playwright.config.ts")
        if existing_pw is not None and not args.force:
            rel_existing = str(existing_pw.relative_to(repo_root))
            protected_configs.append(rel_existing)
            skipped.append(rel_existing)
        else:
            mapping.append((tmpl_root / "frontend" / "playwright.config.ts.tmpl", pw_dst, False))

    if not args.skip_githooks:
        mapping.append((tmpl_root / "githooks" / "pre-commit.tmpl", repo_root / ".githooks" / "pre-commit", True))
        mapping.append((tmpl_root / "githooks" / "commit-msg.tmpl", repo_root / ".githooks" / "commit-msg", True))

    if not args.skip_ci:
        mapping.append(
            (tmpl_root / "github" / "harness-gate.yml.tmpl", repo_root / ".github" / "workflows" / "harness-gate.yml", False)
        )

    for src, dst, is_exec in mapping:
        rel = str(dst.relative_to(repo_root))
        if dst.exists() and not args.force:
            skipped.append(rel)
            continue
        existed = dst.exists()
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(render_template(src, replacements), encoding="utf-8")
        if is_exec:
            make_executable(dst)
        (overwritten if existed else created).append(rel)

    standalone_scripts = [
        "harness_index.py",
        "harness_lint.py",
        "harness_acceptance.py",
        "harness_image.py",
        "harness_vp8.py",
    ]
    if has_frontend:
        standalone_scripts.append("pw_report_gate.py")
    for sname in standalone_scripts:
        src = SCRIPT_DIR / sname
        dst = repo_root / "script" / sname
        rel = f"script/{sname}"
        if not dst.exists() or args.force:
            existed = dst.exists()
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
            if sname not in {"harness_image.py", "harness_vp8.py"}:
                make_executable(dst)
            (overwritten if existed else created).append(rel)
        else:
            skipped.append(rel)

    gitkeep = repo_root / "script" / "logs" / ".gitkeep"
    if not gitkeep.exists():
        gitkeep.parent.mkdir(parents=True, exist_ok=True)
        gitkeep.write_text("", encoding="utf-8")
        created.append("script/logs/.gitkeep")

    gi_status, tracked_sensitive = ensure_gitignore(repo_root, frontend_dir, has_frontend)

    if "docs/INDEX.md" in created or "docs/INDEX.md" in overwritten:
        harness_index.refresh_index(repo_root, apply=True)

    lint_res = harness_lint.lint_workspace(repo_root, strict=True)
    summary = {
        "workspace": str(repo_root),
        "project_name": project_name,
        "has_frontend": has_frontend,
        "frontend_dir": frontend_dir if has_frontend else None,
        "pkg_manager": pkg_manager if has_frontend else None,
        "created": created,
        "overwritten": overwritten,
        "skipped": skipped,
        "protected_configs": protected_configs,
        "gitignore": gi_status,
        "tracked_sensitive_files": tracked_sensitive,
        "lint": lint_res.to_dict(),
    }
    if args.as_json:
        sys.stdout.write(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    else:
        print(f"[harness_scaffold] Initialized Project Harness for `{project_name}` at {repo_root} (frontend={has_frontend})")
        print(
            f"  created={len(created)} overwritten={len(overwritten)} skipped={len(skipped)} "
            f"protected_configs={len(protected_configs)} gitignore={gi_status}"
        )
        if tracked_sensitive:
            print(f"  WARN: sensitive files are already tracked in Git (run `git rm --cached`): {', '.join(tracked_sensitive[:5])}")
        print(f"  lint={'PASS' if lint_res.ok else 'FAIL'} (errors={len(lint_res.errors)}, warnings={len(lint_res.warnings)})")
        for err in lint_res.errors:
            print(f"  ERROR: {err}")
    return 0 if lint_res.ok else 1


def cmd_status(args: argparse.Namespace) -> int:
    repo_root = Path(args.workspace).resolve()
    lint_res = harness_lint.lint_workspace(repo_root, strict=True)
    info = {
        "workspace": str(repo_root),
        "harness_enabled": harness_common.is_harness_repo(repo_root),
        "has_script_logger": (repo_root / "script" / "_run_with_log.sh").is_file(),
        "has_script_linter": (repo_root / "script" / "harness_lint.py").is_file(),
        "has_index_doc": (repo_root / "docs" / "INDEX.md").is_file(),
        "has_index_script": (repo_root / "script" / "harness_index.py").is_file(),
        "has_pw_runner": (repo_root / "script" / "verify_frontend_e2e.sh").is_file(),
        "has_pw_gate": (repo_root / "script" / "pw_report_gate.py").is_file(),
        "has_dot_agent": (repo_root / ".agent").is_dir(),
        "has_githooks": (repo_root / ".githooks" / "pre-commit").is_file(),
        "has_ci_gate": (repo_root / ".github" / "workflows" / "harness-gate.yml").is_file(),
        "lint": lint_res.to_dict(),
    }
    if args.as_json:
        sys.stdout.write(json.dumps(info, ensure_ascii=False, indent=2) + "\n")
    else:
        print(f"[harness_scaffold] status workspace={repo_root} enabled={info['harness_enabled']}")
        print(
            f"  docs={len(lint_res.checked_docs)}/8 script_logger={info['has_script_logger']} "
            f"pw_runner={info['has_pw_runner']} dot_agent={info['has_dot_agent']} ci_gate={info['has_ci_gate']}"
        )
        print(f"  lint={'PASS' if lint_res.ok else 'FAIL'} errors={len(lint_res.errors)} warnings={len(lint_res.warnings)}")
        for err in lint_res.errors:
            print(f"  ERROR: {err}")
    return 0


def main(argv: Optional[list[str]] = None) -> int:
    flags = list(sys.argv[1:] if argv is None else argv)
    if flags and (flags[0] in {"upgrade", "migrate", "enable"} or
                  any(flag == "--mode" or flag.startswith("--mode=") for flag in flags)):
        from harness_cli import main as cli
        return cli(flags)
    if flags and flags[0] == "status":
        from harness_common import forward_v3
        forwarded = forward_v3(flags[1:], "status")
        if forwarded is not None:
            return forwarded
    parser = argparse.ArgumentParser(description="Scaffold and inspect Project Harness repositories.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Initialize Project Harness files in a workspace.")
    p_init.add_argument("--workspace", default=".", help="Target repository directory.")
    p_init.add_argument("--project-name", default="", help="Project display name.")
    p_init.add_argument("--with-frontend", action="store_true", help="Force-include Playwright E2E runner & config template.")
    p_init.add_argument("--no-frontend", action="store_true", help="Skip frontend Playwright files (non-frontend projects).")
    p_init.add_argument("--frontend-dir", default="", help="Frontend directory relative to repo root (default: auto-detect).")
    p_init.add_argument("--pkg-manager", default="", choices=["", "pnpm", "npm", "yarn"], help="Frontend package manager.")
    p_init.add_argument("--frontend-port", type=int, default=5173, help="Frontend dev server port (default: 5173).")
    p_init.add_argument("--pw-browser", default="chrome", help="Playwright browser channel (default: chrome).")
    p_init.add_argument("--skip-ci", action="store_true", help="Skip .github/workflows/harness-gate.yml.")
    p_init.add_argument("--skip-githooks", action="store_true", help="Skip .githooks/ files.")
    p_init.add_argument("--force", action="store_true", help="Overwrite existing files (use with caution).")
    p_init.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output.")
    p_init.set_defaults(func=cmd_init)

    p_status = sub.add_parser("status", help="Inspect Harness completeness and lint status.")
    p_status.add_argument("--workspace", default=".", help="Target repository directory.")
    p_status.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output.")
    p_status.set_defaults(func=cmd_status)

    args = parser.parse_args(argv)
    return args.func(args)



def template_root():
    bundled = SCRIPT_DIR / "_templates"
    return bundled if bundled.is_dir() else harness_common.get_plugin_root() / "templates"


def new_config(root, args=None):
    def option(name, default):
        return getattr(args, name, default)

    has_frontend = detect_has_frontend(root, option("with_frontend", False), option("no_frontend", False))
    directory = detect_frontend_dir(root, option("frontend_dir", ""))
    existing = find_existing_pw_config(root, directory) if has_frontend else None
    if existing and not option("frontend_dir", ""):
        directory = existing.parent.relative_to(root).as_posix()
    if directory != ".":
        harness_common.relative_path(directory)
    return {
        "layout_version": 3, "mode": "lite", "enabled_capabilities": [],
        "build_inputs": {"include": ["**"]}, "modules": {}, "extractors": [],
        "checks": [], "scaffold": {
            "project_name": option("project_name", "") or root.name,
            "date": datetime.date.today().isoformat(),
            "frontend": has_frontend, "frontend_dir": directory,
            "pkg_manager": detect_pkg_manager(root, directory, option("pkg_manager", "")),
            "frontend_port": option("frontend_port", 5173), "pw_browser": option("pw_browser", "chrome"),
            "ci": not option("skip_ci", False), "githooks": not option("skip_githooks", False),
        },
    }


def render_v3(source, config):
    scaffold = config["scaffold"]
    fields = {
        "PROJECT_NAME": scaffold["project_name"], "DATE": scaffold["date"],
        "FRONTEND_DIR": scaffold["frontend_dir"], "PKG_MANAGER": scaffold["pkg_manager"],
        "FRONTEND_PORT": str(scaffold["frontend_port"]), "PW_BROWSER": scaffold["pw_browser"],
        "FRONTEND_DIR_SH": shlex.quote(scaffold["frontend_dir"]),
        "PKG_MANAGER_SH": shlex.quote(scaffold["pkg_manager"]),
    }
    return render_template(template_root() / source, {
        "{{" + key + "}}": value for key, value in fields.items()
    }).encode("utf-8")


def capability_files(config, capabilities):
    files = {}
    dirs = set()
    for capability in capabilities:
        for target in harness_common.CAPABILITIES[capability]:
            files[target] = (render_v3(target + ".tmpl", config), False)
        if capability == "deployment":
            dirs.add("harness/deployment")
            files["harness/deployment/.gitkeep"] = (b"", False)
        if capability == "evidence":
            dirs.update({"harness/evidence", "harness/assets/acceptance"})
            files["harness/evidence/.gitkeep"] = (b"", False)
            files["harness/assets/acceptance/.gitkeep"] = (b"", False)
    return files, dirs


def lite_files(config):
    files = {}
    for name in ("INDEX.md", "TASK_SEQUENCE.md", "progress-log.md", "REVIEW.md"):
        target = "harness/" + name
        files[target] = (render_v3(target + ".tmpl", config), False)
    for name in ("harness", "_run_with_log.sh", "verify_smoke.sh", "verify_frontend_e2e.sh"):
        files["harness/script/" + name] = (render_v3("script/" + name + ".tmpl", config), True)
    for name in ("run.mjs", "extractors/python_ast.py", "extractors/typescript.mjs"):
        files["harness/checks/" + name] = (render_v3("checks/" + name + ".tmpl", config), False)
    for source in sorted(SCRIPT_DIR.glob("*.py")):
        if source.name.startswith(("test_", "hook_")):
            continue
        files["harness/script/" + source.name] = (source.read_bytes(), False)
    # Installed-project commands must also support enable and upgrade offline.
    source_root = template_root()
    for pattern in ("harness/**/*.tmpl", "github/*.tmpl", "githooks/*.tmpl", "agent/**/*.tmpl", "frontend/**/*.tmpl"):
        for source in source_root.glob(pattern):
            rel = source.relative_to(source_root).as_posix()
            files["harness/script/_templates/" + rel] = (source.read_bytes(), False)
    return files


def full_files(root, config):
    files, dirs = capability_files(config, set(harness_common.CAPABILITIES) - set(config["enabled_capabilities"]))
    settings = config["scaffold"]
    integrations = {}
    files[".agent/rules/harness-routing.md"] = (
        "# Project Harness\n\n"
        "Read [the execution index](../../harness/INDEX.md) for the active slice and its frozen standard.\n"
        "Use `harness/script/harness lint` and `harness/script/harness check` from the repository.\n"
        "While a slice is RUNNING, changes to the standard follow the recorded B/C/D return.\n".encode(), False)
    files[".agent/skills/project-acceptance/SKILL.md"] = (
        "---\nname: project-acceptance\n"
        "description: Package and verify the Full Harness release for this repository.\n---\n\n"
        "Use `harness/script/harness acceptance` for run cards and candidate evidence.\n"
        "Follow the repository's `harness/ACCEPTANCE.md` for human sign-off and verify the actual tag target "
        "with `harness/script/harness lint --verify-release-sha REF`.\n".encode(), False)
    if settings["ci"]:
        integrations.update({
            ".github/workflows/harness-gate.yml": "github/harness-gate.yml.tmpl",
            ".github/PULL_REQUEST_TEMPLATE.md": "github/PULL_REQUEST_TEMPLATE.md.tmpl",
        })
    if settings["githooks"]:
        for name in ("pre-commit", "commit-msg"):
            integrations[".githooks/" + name] = "githooks/" + name + ".tmpl"
    for target, source in integrations.items():
        files[target] = (render_v3(source, config), target.startswith(".githooks/"))
    if settings["frontend"] and (root / settings["frontend_dir"]).is_dir():
        directory = Path(settings["frontend_dir"])
        helper = (directory / "e2e/helpers/acceptance.ts").as_posix()
        files[helper] = (render_v3("frontend/e2e/helpers/acceptance.ts.tmpl", config), False)
        if not find_existing_pw_config(root, settings["frontend_dir"]):
            target = (directory / "playwright.config.ts").as_posix()
            files[target] = (render_v3("frontend/playwright.config.ts.tmpl", config), False)
    return files, dirs


def plan_files(root, files, dirs, replacements=None):
    replacements = replacements or {}
    planned, conflicts = [], []
    for target in sorted(dirs | files.keys()):
        path = root / target
        try:
            if path.resolve() != path:
                raise ValueError("symlink boundary")
            for parent in path.parents:
                if parent == root:
                    break
                if parent.exists() and not parent.is_dir():
                    raise ValueError(f"parent is not a directory: {parent.relative_to(root)}")
            if target in dirs:
                if not path.is_dir():
                    if path.exists():
                        raise ValueError("expected directory")
                    planned.append(target)
            elif path.exists():
                if not path.is_file():
                    raise ValueError("expected regular file")
                proposed, executable = files[target]
                current = path.read_bytes()
                if current == proposed and bool(path.stat().st_mode & stat.S_IXUSR) == executable:
                    continue
                if replacements.get(target) != current:
                    raise ValueError("existing content or file mode differs")
                planned.append(target)
            else:
                planned.append(target)
        except (OSError, ValueError) as error:
            conflicts.append({"path": target, "reason": str(error)})
    return planned, conflicts


def publish_files(root, files, dirs, plan, *, last=(), replacements=None):
    replacements = replacements or {}
    for rel in [name for name in plan if name not in last] + [name for name in last if name in plan]:
        path = root / rel
        if rel in dirs:
            path.mkdir(parents=True, exist_ok=True)
            continue
        data, executable = files[rel]
        if rel in replacements and path.read_bytes() != replacements[rel]:
            raise ValueError(f"{rel}: changed after preflight")
        harness_common.atomic_bytes(path, data, executable=executable, exclusive=rel not in replacements)


def add_batches(sequence):
    rows = harness_common.table(sequence, "批次", harness_common.BATCH_COLS, optional=True)
    if rows or "\n## 批次\n" in sequence:
        return sequence
    columns = harness_common.BATCH_COLS
    lines = ["## 批次", "", "| " + " | ".join(columns) + " |",
             "| " + " | ".join(["---"] * len(columns)) + " |"]
    slices = harness_common.table(sequence, "切片", harness_common.SLICE_COLS)
    if slices:
        lines.append("| BATCH-01 | UNASSESSED | OPEN | - | "
                     + ", ".join(row["切片"] for _, row in slices) + " |")
    return sequence.rstrip("\n") + "\n\n" + "\n".join(lines) + "\n"


def scaffold_v3(args):
    common = harness_common
    root = Path(args.workspace).resolve()
    if args.command == "init":
        root.mkdir(parents=True, exist_ok=True)
    if not root.is_dir():
        raise ValueError(f"Workspace does not exist: {root}")
    with common.workspace_lock(root):
        snapshot = common.Snapshot(root)
        layout = common.detect_layout(snapshot)
        if args.command == "migrate":
            return migrate_v3(root, snapshot, args)
        if args.command == "init":
            if layout in ("lite", "full"):
                if layout != args.mode:
                    raise ValueError("Existing Harness mode differs; use upgrade to switch from lite to full")
                plan = {"layout": layout, "plan": [], "conflicts": []}
                common.emit(plan, args.as_json)
                return 0
            if layout == "legacy":
                raise ValueError("Legacy layout detected; use migrate")
            config = new_config(root, args)
            files, dirs, replacements = lite_files(config), set(), {}
        else:
            config = common.load_config(snapshot)
            files, dirs = {}, set()
            replacements = {common.CONFIG: snapshot.read(common.CONFIG)}
        if args.command == "enable":
            if args.capability not in config["enabled_capabilities"]:
                files, dirs = capability_files(config, [args.capability])
                config["enabled_capabilities"] = sorted([*config["enabled_capabilities"], args.capability])
        full = (args.command == "upgrade" or (args.command == "init" and args.mode == "full"))
        if full and config["mode"] != "full":
            additions, full_dirs = full_files(root, config)
            files.update(additions)
            dirs.update(full_dirs)
            if common.SEQUENCE in files:
                sequence = files[common.SEQUENCE][0]
            else:
                sequence = snapshot.read(common.SEQUENCE)
                replacements[common.SEQUENCE] = sequence
            files[common.SEQUENCE] = (add_batches(sequence.decode()).encode(), False)
            config.update(mode="full", enabled_capabilities=sorted(common.CAPABILITIES))
        files[common.CONFIG] = (common.standard.canonical_json(config) + b"\n", False)
        index_path = harness_index.V3_INDEX
        if args.command == "init" or (full and layout == "lite"):
            if index_path in files:
                current_index = files[index_path][0]
            else:
                current_index = snapshot.read(index_path)
                replacements[index_path] = current_index
            preview = common.Overlay(snapshot, files)
            files[index_path] = (harness_index.render_v3_index(preview, current_index.decode()), False)
        plan, conflicts = plan_files(root, files, dirs, replacements)
        apply = args.command in ("init", "enable") or args.apply
        if apply and not conflicts:
            publish_files(root, files, dirs, plan, last=(common.SEQUENCE, common.CONFIG),
                          replacements=replacements)
            if full and config["scaffold"]["githooks"]:
                current = common.git_bytes(root, "config", "--get", "core.hooksPath", optional=True)
                if current is None and common.git_bytes(root, "rev-parse", "--show-toplevel", optional=True) is not None:
                    common.git_bytes(root, "config", "--local", "core.hooksPath", ".githooks")
        common.emit({"layout": layout, "mode": config["mode"], "plan": plan, "conflicts": conflicts,
                     "applied": apply and not conflicts, "standard": "bound" if snapshot.mode(common.STANDARD_LOCK)
                     else "unbound"}, args.as_json)
        return int(bool(conflicts))


def legacy_visible(text):
    for number, line in harness_index.iter_visible_lines(text):
        yield number, line


MIGRATION_JOURNAL = ".harness-migration.json"


def migrate_publish(root, journal, *, apply):
    common = harness_common
    decode = base64.b64decode
    files = {path: (decode(value[0], validate=True), value[1]) for path, value in journal["files"].items()}
    replacements = {path: decode(value, validate=True) for path, value in journal["replacements"].items()}
    removals = {path: decode(value, validate=True) for path, value in journal["removals"].items()}
    for path in [*files, *replacements, *removals, *journal["dirs"]]:
        common.relative_path(path)
    dirs = set(journal["dirs"])
    plan, conflicts = plan_files(root, files, dirs, replacements)
    remaining_removals = []
    for path, original in removals.items():
        target = root / path
        if target.resolve() != target or (target.exists() and not target.is_file()):
            conflicts.append({"path": path, "reason": "migration source is not a regular file"})
        elif target.is_file():
            if target.read_bytes() != original:
                conflicts.append({"path": path, "reason": "migration source changed after preflight"})
            else:
                remaining_removals.append(path)
    for source, expected in journal["sources"].items():
        if source not in files and source not in removals:
            live = common.Snapshot(root).optional(source)
            if live is None or common.standard.sha256(live) != expected:
                conflicts.append({"path": source, "reason": "migration input changed after preflight"})
    if apply and not conflicts:
        lock = root / MIGRATION_JOURNAL
        common.atomic_json(lock, journal)
        finish = [common.STANDARD_LOCK, common.CONFIG]
        publish_files(root, files, dirs, [path for path in plan if path not in finish],
                      replacements=replacements)
        for path in remaining_removals:
            target = root / path
            if target.read_bytes() != removals[path]:
                raise ValueError(f"{path}: changed after migration preflight")
            target.unlink()
        publish_files(root, files, dirs, [path for path in finish if path in plan],
                      replacements=replacements)
        lock.unlink()
    return plan + remaining_removals, conflicts


def migrate_v3(root, snapshot, args):
    common = harness_common
    journal_data = snapshot.optional(MIGRATION_JOURNAL)
    if journal_data is not None:
        journal = common.standard.strict_json(journal_data.decode())
        plan, conflicts = migrate_publish(root, journal, apply=args.apply)
        common.emit({"layout": "legacy", "legacy": journal["legacy"], "plan": plan,
                     "transforms": journal["transforms"], "conflicts": conflicts, "resumed": True,
                     "applied": args.apply and not conflicts}, args.as_json)
        return int(bool(conflicts))
    layout = common.detect_layout(snapshot)
    origins = common.legacy_layouts(snapshot)
    if layout in ("lite", "full"):
        common.emit({"layout": layout, "plan": [], "conflicts": []}, args.as_json)
        return 0
    if layout == "standard-only" or not origins:
        common.emit({"layout": layout, "plan": [], "conflicts": []}, args.as_json)
        return 0
    config = new_config(root)
    files, dirs = lite_files(config), set()
    config["enabled_capabilities"] = ["test"] if snapshot.mode("docs/TEST.md") else []
    config["scaffold"]["legacy_migration"] = origins
    additions, cap_dirs = capability_files(config, config["enabled_capabilities"])
    files.update(additions)
    dirs.update(cap_dirs)
    source_paths = {"docs/" + filename: filename for filename in common.standard.SOURCE_FILES
                    if filename != "CRITERIA.md"}
    for name, target in (("requirements", "REQUIREMENT.md"), ("design", "DESIGN.md"),
                         ("flow", "FLOW.md")):
        source_paths[f"reasoning/{name}.md"] = target
    sources = {}
    replacements, conflicts, items, traces, removals = {}, [], {}, [], {}
    old_ref = re.compile(r"(?P<id>(?:REQ|UC|BR|CON|NFR|FLOW|API|DB|ADR|DES)-\d{2,3}|"
                         r"MOD-[A-Z0-9]{2,8}|M[1-9]\d*|PR-(?:UI-)?\d{2,})(?:[ @/]v(?P<ver>[1-9]\d*(?:\.\d+){0,2}))?")

    def normalize(match):
        identifier = match["id"]
        if re.fullmatch(r"M[1-9]\d*", identifier):
            identifier = f"MOD-M{int(identifier[1:]):02d}"
        kind, _, number = identifier.rpartition("-")
        if kind == "DES":
            kind = "ADR"
        if kind in {"REQ", "UC", "BR", "CON", "NFR", "FLOW", "API", "DB", "ADR"}:
            identifier = f"{kind}-{int(number):03d}"
        return f"{identifier}@v{match['ver'] or '1'}"

    def register(ref, source, line_no, payload, writer=None):
        location = f"{source}:{line_no}"
        if ref in items:
            previous, old_payload, old_writer = items[ref]
            if (old_payload, old_writer) != (payload, writer):
                conflicts.append({"target": ref, "source": location, "conflict": previous})
            return
        items[ref] = (location, payload, writer)

    for source, target in source_paths.items():
        raw = snapshot.optional(source)
        if raw is None:
            continue
        text = raw.decode("utf-8")
        sources[source] = raw
        if source.startswith("docs/"):
            replacements[source] = raw
        else:
            removals[source] = raw
        for number, line in legacy_visible(text):
            title = re.match(r"^#{2,4}\s+`?" + old_ref.pattern + r"(?=[`\s])", line)
            table_item = re.match(r"^\|\s*`?" + old_ref.pattern + r"(?=[`\s|])", line)
            matched = title or table_item
            if not matched:
                continue
            ref = normalize(matched)
            if table_item and target == "FLOW.md" and ref in items and items[ref][0].startswith(source + ":"):
                # The legacy flow map repeats IDs that are defined by headings above it.
                continue
            kind = common.standard.ref_kind(ref)
            if kind not in common.standard.SOURCE_KINDS[target] and kind != "MOD":
                continue
            writer = None
            if table_item:
                values = [cell.strip() for cell in line.strip("|").split("|")]
                payload = " · ".join(values[1:])
                if kind == "MOD" and source.startswith("reasoning/") and len(values) >= 4:
                    writer = values[3]
                    config["modules"][ref] = {"path": values[1].strip("`"), "state": "planned"}
            else:
                payload = line[matched.end():].strip("` ·")
            register(ref, source, number, payload, writer)

    criteria = []
    test_sections = []
    if snapshot.mode("docs/TEST.md"):
        source = "docs/TEST.md"
        original_bytes = snapshot.read(source)
        removals[source] = original_bytes
        original = original_bytes.decode()
        section = ""
        execution = []
        for number, line in legacy_visible(original):
            if line.startswith("## "):
                section = line
            if line.startswith("|") and "追溯 ID" not in line and section.startswith("## 1."):
                cells = [cell.strip() for cell in re.split(r"(?<!\\)\|", line)[1:-1]]
                if len(cells) == 7 and cells[0] != "---" and cells[2] not in {"", "-", "—"}:
                    refs = [normalize(match) for match in old_ref.finditer(cells[0])]
                    if not refs or not cells[4]:
                        conflicts.append({"source": f"{source}:{number}",
                                          "conflict": "Missing clause or independent observation in legacy RTM"})
                        continue
                    for ref in dict.fromkeys(refs):
                        if ref not in items:
                            register(ref, source, number, cells[1])
                        observation = cells[4].replace("docs/test/", "harness/test/").replace("script/", "harness/script/")
                        criteria.append((ref, ref, f"legacy-rtm-{number}", cells[2], observation))
                    execution.append("| " + " | ".join([", ".join(refs), f"legacy-rtm-{number}",
                                                         cells[3], cells[4], cells[5], cells[6]]) + " |")
        test_sections.append("## 迁移的执行 RTM\n\n"
                             "| 条款 | case | 验证层级与方式 | 测试锚点 | GH | 豁免 |\n"
                             "| --- | --- | --- | --- | --- | --- |\n" + "\n".join(execution))
        tail = re.search(r"(?m)^## 2\. ", original)
        if tail:
            test_sections.append(original[tail.start():])
        traces.append({"source": source, "selector": "§1 RTM / §2–6", "target": ["docs/CRITERIA.md", "harness/TEST.md"],
                       "old_hash": common.standard.sha256(original.encode()), "action": "split", "conflict": None})
        test = files["harness/TEST.md"][0].decode()
        migrated = "\n\n".join(test_sections).replace("docs/test/", "harness/test/")
        migrated = re.sub(r"(?<![\w/])script/", "harness/script/", migrated)
        # Legacy batch names remain history until reconciled with V3 batch ownership.
        files["harness/TEST.md"] = ((test.rstrip() + "\n\n" + migrated.rstrip() + "\n").encode(), False)

    for origin, target in (("reasoning/progress-log.md", common.PROGRESS),
                           ("reasoning/REVIEW.md", "harness/REVIEW.md"),
                           ("reasoning/process.md", common.SEQUENCE),
                           ("docs/TASK_SEQUENCE.md", common.SEQUENCE),
                           ("docs/ACCEPTANCE.md", "harness/history/v2-acceptance.md"),
                           ("docs/DEPLOYMENT.md", "harness/history/v2-deployment.md"),
                           ("reasoning/acceptance-plan.md", "harness/history/acceptance-plan.md")):
        raw = snapshot.optional(origin)
        if raw is None:
            continue
        traces.append({"source": origin, "selector": "document", "target": target,
                       "old_hash": common.standard.sha256(raw), "action": "preserve history", "conflict": None})
        if origin == "reasoning/process.md":
            pending = []
            for _, line in legacy_visible(raw.decode()):
                match = re.match(r"^\|\s*`?(GAP-\d{2,})`?\s*\|\s*`?(S\d+)`?\s*\|\s*([^|]+)\|\s*`?(L[0-3])`?\s*\|", line)
                if match:
                    pending.append(tuple(value.strip() for value in match.groups()))
            seq = files[common.SEQUENCE][0].decode()
            heading = "\n## 切片\n"
            gap_table, slice_table = seq.split(heading)
            gap_table = gap_table.rstrip() + "\n" + "\n".join(
                f"| {gid} | OPEN | {note} | - |" for gid, _, note, _ in pending) + "\n"
            slice_table = slice_table.rstrip() + "\n" + "\n".join(
                f"| {sid} | {gid} | {scale} | OPEN | {note} | [] | - | - | - | - |"
                for gid, sid, note, scale in pending) + "\n"
            files[common.SEQUENCE] = ((gap_table + heading + slice_table).encode(), False)
        archive = (target if target.startswith("harness/history/") else
                   f"harness/history/{origin.replace('/', '-')}")
        files[archive] = (raw, False)
        removals[origin] = raw

    for source in snapshot.files():
        if source.startswith(("docs/test/tasks/", "docs/test/runs/", "reasoning/", "checks/")):
            if Path(source).name in {"_template.md", "README.md"} or source.endswith("/.gitignore"):
                continue
            if source.startswith("docs/test/tasks/"):
                target = source.replace("docs/test/tasks/", "harness/test/tasks/", 1)
            elif source.startswith("docs/test/runs/"):
                target = source.replace("docs/test/runs/", "harness/history/v2-runs/", 1)
            elif source.startswith("checks/"):
                target = source.replace("checks/", "harness/checks/legacy/", 1)
            else:
                continue
            data = snapshot.read(source)
            files[target] = (data, snapshot.mode(source) == "100755")
            if source.startswith("docs/test/"):
                removals[source] = data
            traces.append({"source": source, "selector": "file", "target": target,
                           "old_hash": common.standard.sha256(data), "action": "copy", "conflict": None})

    for name, kinds in common.standard.SOURCE_KINDS.items():
        path = "docs/" + name
        if name == "CRITERIA.md":
            lines = ["# 固定验收判据", "", "## 固定分母", "",
                     "| 范围 | 条款 | case | 判据 | 独立读口 |", "| --- | --- | --- | --- | --- |"]
            lines.extend("| " + " | ".join(value.replace("|", "&#124;") for value in entry) + " |"
                         for entry in criteria)
        else:
            lines = [f"# {name.removesuffix('.md')}", ""]
            for source, target in source_paths.items():
                if target == name and source in sources:
                    # Keep the original prose for review as indented history. Its
                    # unversioned headings cannot define V3 clauses or UML.
                    lines.extend([f"迁移来源：{source}", ""])
                    lines.extend("    " + raw for raw in sources[source].decode().splitlines())
                    lines.append("")
                    traces.append({"source": source, "selector": "legacy definitions", "target": path,
                                   "old_hash": common.standard.sha256(sources[source]), "action": "draft",
                                   "conflict": None})
            for ref, (location, description, writer) in sorted(items.items()):
                if common.standard.ref_kind(ref) not in kinds:
                    continue
                lines.extend([f"## {ref} 迁移条款", f'<a id="{common.standard.anchor_for(ref)}"></a>',
                              "状态：draft", "依赖：-", f"来源：{location}", f"旧条款：{description}"])
                if writer:
                    lines.append(f"权威写者：{writer}")
                lines.append("")
        files[path] = (("\n".join(lines).rstrip() + "\n").encode(), False)
    index = "# Standard INDEX\n\n" + "\n\n".join(
        f"<!-- HARNESS:SLOT:{name}:START -->\n<!-- HARNESS:SLOT:{name}:END -->" for name in common.standard.SLOTS
    ) + "\n"
    if snapshot.mode("docs/INDEX.md"):
        replacements["docs/INDEX.md"] = snapshot.read("docs/INDEX.md")
    if not conflicts:
        view = common.Overlay(snapshot, files)
        model = common.standard.parse_standard(lambda path: view.read("docs/" + path))
        for path, data in common.standard.render_outputs(model, index).items():
            files["docs/" + path] = (data, False)
        files["harness/INDEX.md"] = (harness_index.render_v3_index(
            common.Overlay(snapshot, files), files["harness/INDEX.md"][0].decode()), False)
    files[common.CONFIG] = (common.standard.canonical_json(config) + b"\n", False)
    encode = lambda data: base64.b64encode(data).decode("ascii")
    journal = {"files": {path: [encode(data), executable] for path, (data, executable) in files.items()},
               "dirs": sorted(dirs), "replacements": {path: encode(data) for path, data in replacements.items()},
               "removals": {path: encode(data) for path, data in removals.items()},
               "sources": {item["source"]: item["old_hash"] for item in traces},
               "legacy": origins, "transforms": traces}
    plan, collisions = migrate_publish(root, journal, apply=args.apply and not conflicts)
    conflicts.extend(collisions)
    common.emit({"layout": layout, "legacy": origins, "plan": plan, "transforms": traces, "conflicts": conflicts,
                 "applied": args.apply and not conflicts}, args.as_json)
    return int(bool(conflicts))

if __name__ == "__main__":
    raise SystemExit(main())
