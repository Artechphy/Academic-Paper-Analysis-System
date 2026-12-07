#!/usr/bin/env python3
"""Shared fail-safe utilities for Project Harness lifecycle hooks and CLI."""

from __future__ import annotations

import datetime
import fcntl
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import traceback
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from typing import Any, Optional

# Ensure sibling imports work even under `/usr/bin/python3 -I`
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import harness_lint  # noqa: E402
import standard_format as standard  # noqa: E402


def get_plugin_root() -> Path:
    env_root = os.environ.get("PLUGIN_ROOT")
    if env_root:
        return Path(os.path.expanduser(env_root)).resolve()
    return SCRIPT_DIR.parent.resolve()


def get_data_dir() -> Path:
    env_data = os.environ.get("PROJECT_HARNESS_DATA") or os.environ.get("PLUGIN_DATA")
    if env_data:
        return Path(os.path.expanduser(env_data)).resolve()
    return (Path.home() / ".gemini" / "antigravity" / "plugin_data" / "project-harness").resolve()


def utc_now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def normalize_path(raw: str, cwd: str = "") -> Path:
    expanded = os.path.expanduser(raw)
    if not os.path.isabs(expanded) and cwd:
        expanded = os.path.join(os.path.expanduser(cwd), expanded)
    return Path(os.path.abspath(expanded)).resolve()


def is_same_or_child(candidate: Path, parent: Path) -> bool:
    try:
        c = candidate.resolve()
        p = parent.resolve()
        return c == p or p in c.parents
    except Exception:
        return False


def is_harness_repo(repo_root: Path) -> bool:
    """Recognize V3 workspaces and historical V2 Harness repositories."""
    snapshot = Snapshot(repo_root)
    if snapshot.mode(CONFIG):
        return detect_layout(snapshot) in ("lite", "full")
    if snapshot.mode(STANDARD_LOCK):
        return False
    docs_dir = repo_root / "docs"
    if not docs_dir.is_dir():
        return False
    entries = harness_lint.exact_dir_entries(docs_dir)
    if "ARCHITECTURE.md" not in entries:
        return False
    try:
        raw = (docs_dir / "ARCHITECTURE.md").read_text(encoding="utf-8")
    except OSError:
        return False
    fm, _ = harness_lint.parse_frontmatter(raw)
    return (isinstance(fm, dict) and str(fm.get("doc_id") or "") == "ARCH"
            and (set(harness_lint.REQUIRED_DOCS) <= entries or snapshot.mode("script/harness_lint.py")))


def find_harness_repo(payload: dict[str, Any]) -> Optional[Path]:
    """Resolve active workspace/cwd up to repo root and return it if Harness-enabled."""
    candidates: list[Path] = []
    cwd = str(payload.get("cwd") or "").strip()
    if cwd:
        candidates.append(normalize_path(cwd))
    ws_paths = payload.get("workspacePaths") or []
    if isinstance(ws_paths, list):
        for p in ws_paths:
            if isinstance(p, str) and p.strip():
                candidates.append(normalize_path(p))

    seen: set[Path] = set()
    for index, start in enumerate(candidates):
        cur = start if start.is_dir() else start.parent
        for d in (cur, *cur.parents):
            if d in seen:
                continue
            seen.add(d)
            if is_harness_repo(d):
                return d
            if Snapshot(d).mode(STANDARD_LOCK) or (d / ".git").exists():
                if index == 0 and cwd:
                    return None
                break
    return None


def repo_state_file(repo_root: Path, conversation_id: str, data_dir: Optional[Path] = None) -> Path:
    base = (data_dir or get_data_dir()).resolve() / "state"
    key = hashlib.sha256(f"{repo_root.resolve()}::{conversation_id or 'default'}".encode("utf-8")).hexdigest()[:20]
    return base / f"{key}.json"


def load_turn_state(repo_root: Path, conversation_id: str, data_dir: Optional[Path] = None) -> dict[str, Any]:
    sf = repo_state_file(repo_root, conversation_id, data_dir=data_dir)
    if not sf.exists():
        return {
            "touched_docs": [],
            "touched_backend_contract": [],
            "touched_deploy_infra": [],
        }
    try:
        data = json.loads(sf.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {
                "touched_docs": list(data.get("touched_docs") or []),
                "touched_backend_contract": list(data.get("touched_backend_contract") or []),
                "touched_deploy_infra": list(data.get("touched_deploy_infra") or []),
                "standard_drift": list(data.get("standard_drift") or []),
            }
    except Exception:
        pass
    return {
        "touched_docs": [],
        "touched_backend_contract": [],
        "touched_deploy_infra": [],
    }


def save_turn_state(
    repo_root: Path, conversation_id: str, state: dict[str, Any], data_dir: Optional[Path] = None
) -> None:
    sf = repo_state_file(repo_root, conversation_id, data_dir=data_dir)
    atomic_json(sf, state)


def clear_turn_state(repo_root: Path, conversation_id: str, data_dir: Optional[Path] = None) -> None:
    sf = repo_state_file(repo_root, conversation_id, data_dir=data_dir)
    try:
        if sf.exists():
            sf.unlink()
    except OSError:
        pass


def extract_file_path(args: dict[str, Any]) -> str:
    for key in ("Path", "path", "TargetFile", "target_file", "filePath"):
        val = args.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def extract_written_text(args: dict[str, Any]) -> str:
    parts: list[str] = []
    for key in ("Content", "content", "Replacement", "replacement"):
        val = args.get(key)
        if isinstance(val, str) and val:
            parts.append(val)
    return "\n".join(parts)


def extract_command_line(args: dict[str, Any]) -> str:
    for key in ("CommandLine", "commandLine", "command"):
        val = args.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


BACKEND_CONTRACT_RE = re.compile(
    r"(?:^|/)(?:alembic|migrations|schemas|routers|api|models)(?:/|\.py$|\.ts$)|openapi\.(?:json|ya?ml)$",
    re.IGNORECASE,
)

DEPLOY_INFRA_RE = re.compile(
    r"(?:^|/)(?:\.github/workflows/|nginx|systemd|docker-compose|Dockerfile|script/ops_)",
    re.IGNORECASE,
)


def classify_repo_path(rel_posix: str) -> tuple[Optional[str], bool, bool]:
    """Return (doc_filename_if_harness_doc, is_backend_contract, is_deploy_infra)."""
    doc_name: Optional[str] = None
    if rel_posix.startswith("docs/"):
        candidate = rel_posix.split("/", 1)[1]
        if "/" not in candidate and candidate in harness_lint.REQUIRED_DOCS:
            doc_name = candidate
        elif "/" in candidate:
            subdir = candidate.split("/", 1)[0]
            sub_to_doc = {
                "requirement": "REQUIREMENT.md",
                "flow": "FLOW.md",
                "design": "DESIGN.md",
                "test": "TEST.md",
                "deployment": "DEPLOYMENT.md",
            }
            if subdir in sub_to_doc and candidate.endswith(".md"):
                doc_name = sub_to_doc[subdir]
    is_backend_contract = bool(BACKEND_CONTRACT_RE.search(rel_posix))
    is_deploy_infra = bool(DEPLOY_INFRA_RE.search(rel_posix))
    return doc_name, is_backend_contract, is_deploy_infra


def log_hook_error(data_dir: Optional[Path] = None) -> None:
    try:
        base = data_dir or get_data_dir()
        base.mkdir(parents=True, exist_ok=True)
        with (base / "hook-errors.log").open("a", encoding="utf-8") as fh:
            fh.write(f"[{utc_now_iso()}]\n{traceback.format_exc()}\n")
    except Exception:
        pass


# V3 paths are relative to one workspace view. Git views pin blob IDs up front,
# so later reads cannot mix an updated index with the original file listing.
CONFIG = "harness/config.json"
SEQUENCE = "harness/TASK_SEQUENCE.md"
PROGRESS = "harness/progress-log.md"
STANDARD_LOCK = "docs/standard.lock.json"
CAPABILITIES = {
    "test": ("harness/TEST.md", "harness/test/tasks/_template.md", "harness/test/runs/_template.md"),
    "acceptance": ("harness/ACCEPTANCE.md",),
    "deployment": ("harness/DEPLOYMENT.md",),
    "evidence": (),
}
BASE_FILES = (CONFIG, SEQUENCE, PROGRESS, "harness/INDEX.md", "harness/REVIEW.md",
              "harness/script/harness", "harness/checks/run.mjs")


def relative_path(raw):
    path = PurePosixPath(raw)
    if path.is_absolute() or not path.parts or path.as_posix() != raw or ".." in path.parts or "\\" in raw or "\0" in raw:
        raise ValueError(f"Invalid workspace path: {raw!r}")
    return path


def git_bytes(root, *args, optional=False):
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True)
    if result.returncode:
        if optional:
            return None
        raise ValueError(result.stderr.decode("utf-8", errors="replace").strip() or f"git {args[0]} failed")
    return result.stdout


class Snapshot:
    def __init__(self, root, ref=None, staged=False):
        self.root = Path(root).resolve()
        self.ref = ref
        self.staged = staged
        self.entries = None
        self.directory_names = {}
        if staged or ref is not None:
            self.entries = {}
            if staged:
                listing = git_bytes(self.root, "ls-files", "--stage", "-z")
            else:
                tree = git_bytes(self.root, "rev-parse", "--verify", "--end-of-options", ref + "^{tree}").strip()
                listing = git_bytes(self.root, "ls-tree", "-rz", tree.decode())
            for record in listing.split(b"\0"):
                if not record:
                    continue
                meta, path = record.split(b"\t", 1)
                first, second, third = meta.decode().split()
                if staged and int(third):
                    raise ValueError(f"Unmerged Git index path: {os.fsdecode(path)}")
                self.entries[os.fsdecode(path)] = (first, second if staged else third)

    def mode(self, path):
        relative_path(path)
        if self.entries is not None:
            return self.entries.get(path, ("", ""))[0]
        target = self.root / path
        if target.exists() or target.is_symlink():
            current = self.root
            for part in PurePosixPath(path).parts:
                if current not in self.directory_names:
                    self.directory_names[current] = {entry.name for entry in current.iterdir()}
                if part not in self.directory_names[current]:
                    return ""
                current /= part
        if target.is_symlink():
            return "120000"
        if target.resolve() != target:
            raise ValueError(f"Refusing symlink path: {path}")
        try:
            mode = target.stat().st_mode
        except (FileNotFoundError, NotADirectoryError):
            return ""
        if stat.S_ISREG(mode):
            return "100755" if mode & stat.S_IXUSR else "100644"
        return ""

    def read(self, path):
        mode = self.mode(path)
        if mode and mode not in ("100644", "100755"):
            raise ValueError(f"Expected regular file: {path} (mode {mode})")
        if not mode:
            raise FileNotFoundError(path)
        if self.entries is not None:
            return git_bytes(self.root, "cat-file", "blob", self.entries[path][1])
        return (self.root / path).read_bytes()

    def optional(self, path):
        try:
            return self.read(path)
        except FileNotFoundError:
            return None

    def text(self, path):
        return self.read(path).decode("utf-8")

    def files(self, *, build=False):
        if self.entries is not None:
            return sorted(self.entries)
        if build:
            listing = git_bytes(self.root, "ls-files", "--cached", "--others", "--exclude-standard", "-z",
                                optional=True)
            if listing is not None:
                return sorted({os.fsdecode(name) for name in listing.split(b"\0")
                               if name and self.mode(os.fsdecode(name))})
        paths = []
        for parent, dirs, files in os.walk(self.root):
            dirs[:] = [name for name in dirs if name != ".git"]
            for name in dirs[:]:
                path = Path(parent) / name
                if path.is_symlink():
                    paths.append(path.relative_to(self.root).as_posix())
                    dirs.remove(name)
            paths.extend((Path(parent) / name).relative_to(self.root).as_posix() for name in files)
        return sorted(paths)

    def directory(self, path):
        relative_path(path)
        if self.entries is not None:
            return any(name.startswith(path + "/") for name in self.entries)
        dest = self.root / path
        return dest.resolve() == dest and dest.is_dir()


def load_config(snapshot):
    config = standard.strict_json(snapshot.text(CONFIG))
    if not isinstance(config, dict) or type(config.get("layout_version")) is not int or config["layout_version"] != 3:
        raise ValueError(f"{CONFIG}: unsupported layout_version")
    if config.get("mode") not in ("lite", "full"):
        raise ValueError(f"{CONFIG}: expected mode lite or full")
    caps = config.get("enabled_capabilities", [])
    if (not isinstance(caps, list) or any(not isinstance(cap, str) or cap not in CAPABILITIES for cap in caps)
            or len(caps) != len(set(caps))):
        raise ValueError(f"{CONFIG}: invalid enabled_capabilities")
    return config


def legacy_layouts(snapshot):
    architecture = snapshot.optional("docs/ARCHITECTURE.md")
    layouts = []
    if architecture is not None:
        fm, _ = harness_lint.parse_frontmatter(architecture.decode("utf-8"))
        if fm and fm.get("doc_id") == "ARCH":
            layouts.append("v2")
    if snapshot.mode("reasoning/process.md") and (
        any(snapshot.mode(path) for path in ("reasoning/design.md", "reasoning/DESIGN.md"))
        or any(path.startswith("checks/run.") for path in snapshot.files())
    ):
        layouts.append("reasoning")
    return layouts


def detect_layout(snapshot):
    if snapshot.mode(CONFIG):
        return load_config(snapshot)["mode"]
    if snapshot.mode(STANDARD_LOCK):
        return "standard-only"
    return "legacy" if legacy_layouts(snapshot) else "unmanaged"


def read_standard(snapshot):
    if not snapshot.mode(STANDARD_LOCK):
        return None
    model = standard.parse_standard(lambda path: snapshot.read("docs/" + path))
    lock = standard.build_lock(model)
    outputs = standard.render_outputs(model, snapshot.read("docs/INDEX.md"))
    for path, expected in outputs.items():
        if snapshot.optional("docs/" + path) != expected:
            raise ValueError(f"docs/{path}: derived standard drift")
    return model, lock


def frozen_scope(snapshot, ref, bundle=None):
    bundle = bundle if bundle is not None else read_standard(snapshot)
    if bundle is None:
        raise ValueError("Missing docs/standard.lock.json")
    model, lock = bundle
    closure = standard.validate_scope(model, ref)
    draft = [member for member in closure if model.items[member].state != "frozen"]
    if draft:
        raise ValueError("Scope closure contains draft items: " + ", ".join(draft))
    return standard.scope_rev(lock, ref), model.scopes[ref]


def protect_frozen(previous, current, origin):
    active = {item["ref"]: item for item in current["items"]}
    for item in previous["items"]:
        if item["state"] == "frozen" and active.get(item["ref"]) != item:
            raise ValueError(f"{origin}: frozen standard changed or removed: {item['ref']}")


def excluded_build_path(path):
    parts = PurePosixPath(path).parts
    return (
        any(part in {".git", "__pycache__", ".DS_Store", "node_modules", ".venv", ".auth",
                     "playwright-report", "test-results"} for part in parts)
        or path in {".harness-migration.json", "README.md", "docs/INDEX.md", "harness/INDEX.md", SEQUENCE, PROGRESS,
                    "harness/ACCEPTANCE.md", "docs/ACCEPTANCE.md", "docs/TASK_SEQUENCE.md",
                    "harness/REVIEW.md", "harness/DEPLOYMENT.md", "harness/TEST.md"}
        or path.startswith(("harness/script/logs/", "script/logs/", "harness/interface/", "harness/test/",
                            "docs/test/runs/", "harness/evidence/", "harness/assets/acceptance/",
                            "docs/evidence/", "docs/assets/acceptance/", "harness/deployment/",
                            ".github/", ".githooks/", ".agent/"))
        or path.endswith((".log", ".pyc"))
    )


def compute_build_id(snapshot, inputs):
    import fnmatch

    if isinstance(inputs, list):
        inputs = {"include": inputs}
    if not isinstance(inputs, dict) or set(inputs) - {"include", "exclude"}:
        raise ValueError("build_inputs must be patterns or an include/exclude object")
    include, exclude = inputs.get("include", ["**"]), inputs.get("exclude", [])
    for patterns in (include, exclude):
        if not isinstance(patterns, list) or any(not isinstance(pattern, str) for pattern in patterns):
            raise ValueError("build_inputs patterns must be arrays of strings")
    records = []
    for path in snapshot.files(build=True):
        if excluded_build_path(path) or not any(fnmatch.fnmatchcase(path, pattern) for pattern in include):
            continue
        if any(fnmatch.fnmatchcase(path, pattern) for pattern in exclude):
            continue
        data = snapshot.read(path)
        if path.startswith(("docs/", "harness/")) and path.endswith(".md"):
            data = data.replace(b"\r\n", b"\n")
        if path == CONFIG:
            config = standard.strict_json(data.decode("utf-8"))
            data = standard.canonical_json({key: value for key, value in config.items()
                                            if key not in {"mode", "enabled_capabilities", "scaffold"}})
        records.append([path, snapshot.mode(path), standard.sha256(data)])
    if not records:
        raise ValueError("No files match required build inputs")
    return "build-" + standard.sha256(standard.canonical_json([inputs, records]))


def atomic_bytes(path, data, *, executable=False, exclusive=False):
    path = Path(path)
    if path.resolve() != path:
        raise ValueError(f"Refusing symlink path: {path}")
    if path.is_file() and path.read_bytes() == data and not exclusive:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent)
    temp = Path(name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        temp.chmod(0o755 if executable else 0o644)
        if exclusive:
            os.link(temp, path)
        else:
            temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def atomic_json(path, payload):
    atomic_bytes(path, standard.canonical_json(payload) + b"\n")


@contextmanager
def workspace_lock(root, *, exclusive=True):
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
        yield
    finally:
        os.close(fd)


def emit(payload, as_json=False):
    if as_json:
        print(standard.canonical_json(payload).decode("utf-8"))
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))


SLICE_COLS = ("切片", "GAP", "刻度", "状态", "基本流", "备用流", "范围", "start_build_id", "spec_rev", "回退点")
GAP_COLS = ("GAP", "状态", "缺口", "反例")
BATCH_COLS = ("批次", "风险", "状态", "依赖批次", "切片")
TASK_COLS = ("TST", "切片", "范围", "条款", "case", "PR", "GH", "任务路径")


def table(text, section, columns, path=SEQUENCE, *, optional=False):
    doc = standard.scan_markdown(path, text.encode("utf-8"))
    headings = [i for i, line in enumerate(doc.lines) if doc.outside[i] and line == f"## {section}"]
    if not headings and optional:
        return []
    if len(headings) != 1:
        raise ValueError(f"{path}: expected exactly one ## {section}")
    start = headings[0] + 1
    end = next((i for i in range(start, len(doc.lines))
                if doc.outside[i] and doc.lines[i].startswith("## ")), len(doc.lines))
    headers = [i for i in range(start, end) if doc.outside[i] and doc.lines[i].startswith("|")]
    if len(headers) < 2 or headers[1] != headers[0] + 1:
        raise ValueError(f"{path}:{start}: missing {section} table")
    def cells_at(i):
        line = doc.lines[i]
        if not line.startswith("|") or not line.endswith("|"):
            raise ValueError(f"{path}:{i + 1}: table rows require leading and trailing pipes")
        return tuple(cell.strip(" ") for cell in line[1:-1].split("|"))

    header = headers[0]
    if (cells_at(header) != columns
            or cells_at(header + 1) != ("---",) * len(columns)):
        raise ValueError(f"{path}:{header + 1}: invalid {section} table header")
    result = []
    seen = set()
    for i in range(header + 2, end):
        if not doc.outside[i] or not doc.lines[i].startswith("|"):
            break
        cells = cells_at(i)
        if len(cells) != len(columns) or cells[0] in seen or not cells[0]:
            raise ValueError(f"{path}:{i + 1}: invalid or duplicate table row")
        seen.add(cells[0])
        result.append((i, dict(zip(columns, cells))))
    if any(i >= header + 2 + len(result) for i in headers):
        raise ValueError(f"{path}:{header + 1}: disjoint or repeated {section} table")
    return result


def table_row(columns, row):
    return "| " + " | ".join(row[column] for column in columns) + " |"


def json_cell(value):
    return standard.canonical_json(value).decode().replace("|", r"\u007c")


class Overlay(Snapshot):
    """Preview a plan using the same readers as apply and lint."""
    def __init__(self, snapshot, changes):
        self.base = snapshot
        self.root, self.ref, self.staged = snapshot.root, snapshot.ref, snapshot.staged
        self.changes = changes

    def mode(self, path):
        if path in self.changes:
            _, executable = self.changes[path]
            return "100755" if executable else "100644"
        return self.base.mode(path)

    def read(self, path):
        if path in self.changes:
            return self.changes[path][0]
        return self.base.read(path)

    def files(self, *, build=False):
        return sorted(set(self.base.files(build=build)) | self.changes.keys())

    def directory(self, path):
        return self.base.directory(path) or any(name.startswith(path + "/") for name in self.changes)


def run_evidence(text):
    prefix = "<!-- HARNESS:RUN "
    doc = standard.scan_markdown("run card", text.encode())
    matches = [line[len(prefix):-len(" -->")] for i, line in enumerate(doc.lines)
               if doc.outside[i] and line.startswith(prefix) and line.endswith(" -->")]
    if len(matches) != 1:
        raise ValueError("Expected one HARNESS:RUN evidence record")
    data = standard.strict_json(matches[0])
    if not isinstance(data, dict):
        raise ValueError("Invalid HARNESS:RUN evidence record")
    return data


def forward_v3(argv, command, *, require_selector=False):
    """Keep historical script entry points usable in both layouts."""
    import argparse

    flags = list(sys.argv[1:] if argv is None else argv)
    options = argparse.ArgumentParser(add_help=False)
    options.add_argument("--workspace", type=Path, default=Path.cwd())
    options.add_argument("--ref")
    options.add_argument("--verify-release-sha")
    selector, _ = options.parse_known_args(flags)
    root = selector.workspace.resolve()
    requested = selector.verify_release_sha or selector.ref
    current = Snapshot(root)
    if requested and not current.mode(CONFIG) and not require_selector:
        try:
            current = Snapshot(root, requested)
        except ValueError:
            return None
    if require_selector or current.mode(CONFIG):
        from harness_cli import main as cli
        return cli([command, *flags])
    return None
