#!/usr/bin/env python3
"""Assemble existing execution evidence and synchronize the acceptance report."""

from __future__ import annotations

import argparse
import datetime as dt
import fnmatch
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

SCRIPT_DIR = str(Path(__file__).resolve().parent)
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from harness_image import valid_image

DOC = "docs/ACCEPTANCE.md"
INDEX_DOC = "docs/INDEX.md"
MANIFEST = "docs/evidence/manifest.json"
ASSET_DIR = "docs/assets/acceptance/"
ASSET_PLACEHOLDER = ASSET_DIR + ".gitkeep"
RUNS_DIR = "docs/test/runs/"
LOG_DIR = "script/logs/"
ASSET_LIMIT = 307200
IMAGE_EXTENSIONS = {".png", ".webp", ".jpg", ".jpeg"}
EXTENSIONS = IMAGE_EXTENSIONS | {".csv", ".json", ".txt"}
SLOTS = {"READINESS": 1, "AUTO_BACKED": 4, "BUSINESS_EVIDENCE": 5, "TECH_EVIDENCE": 6, "DEPLOY_EVIDENCE": 7}
SIGNOFF_FILES = {DOC, MANIFEST, "docs/TASK_SEQUENCE.md", INDEX_DOC, "README.md"}
SHA = re.compile(r"[0-9a-f]{7,40}")
DIGEST = re.compile(r"[0-9a-f]{64}")
ACC = re.compile(r"\bACC-\d{3}\b")
CONTRACT = re.compile(r"\b(?:(?:REQ|UC|BR|CON|NFR|FLOW|API|DB|GH)-\d{3}|MOD-[A-Z0-9]{2,8})\b")
CONTRACT_DOCS = ("REQUIREMENT.md", "FLOW.md", "DESIGN.md", "TEST.md")
CONTRACT_SUBDIRS = ("docs/requirement/", "docs/flow/", "docs/design/", "docs/test/tasks/", "docs/test/standards/")
RUN_FILE_RE = re.compile(r"^docs/test/runs/[A-Za-z0-9][A-Za-z0-9._-]*\.md$")
RUN_VERDICTS = {"pending_analysis", "verified", "goodhart_risk", "needs_audit", "blocked"}
RUN_EXEC_RESULTS = {"pass", "fail", "partial"}
IGNORED_SUBDOC_NAMES = {"_template.md", "README.md"}
LOCKFILES = {"uv.lock", "pnpm-lock.yaml", "package-lock.json", "yarn.lock", "pom.xml",
             "go.sum", "Cargo.lock", "pyproject.toml", "package.json"}
PASS = re.compile(r"\[[xX]\]\s*PASS\b")
FAIL = re.compile(r"\[[xX]\]\s*FAIL\b")
RETEST = re.compile(r"\[[xX]\]\s*打回人工重测")
BIND = re.compile(r"<!--\s*human_bind:\s*sha=(\S+) criteria=([0-9a-f]{64})\s*-->")
WATCH = re.compile(r"<!--\s*acc_watch:\s*(.*?)\s*-->")
RETEST_MARKER = "<!-- acc_retest -->"
RESET_NOTE = "[待复核: 候选已变更]"
SLOT_MARK = re.compile(r"^\s*<!--\s*HARNESS:SLOT:([A-Z_]+):(START|END)\s*-->\s*$")
SECTION_HEADING = re.compile(r"^ {0,3}##[ \t]+(\d+)(?:\.(?=[ \t]|$)|[ \t]+|$)")
SAFE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
FRONTMATTER = re.compile(r"\A---(\r?\n)(.*?)\r?\n---(?:\r?\n|$)", re.S)


class EvidenceError(ValueError):
    pass


def git(root: Path, *args: str) -> bytes | None:
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True)
    return result.stdout if result.returncode == 0 else None


def commit(root: Path, ref: str) -> str | None:
    value = git(root, "rev-parse", "--verify", "--end-of-options", ref + "^{commit}")
    return value.decode().strip() if value else None


def recorded_commit(root: Path, value: object) -> str | None:
    return commit(root, value) if isinstance(value, str) and SHA.fullmatch(value) else None


def ancestor(root: Path, older: str, newer: str) -> bool:
    return older == newer or git(root, "merge-base", "--is-ancestor", older, newer) is not None


def diff_paths(root: Path, older: str, newer: str) -> set[str]:
    if older == newer:
        return set()
    data = git(root, "diff", "--name-only", "-z", "--no-renames", older, newer, "--")
    if data is None:
        raise EvidenceError(f"Cannot compare {older} and {newer}")
    return {os.fsdecode(path) for path in data.split(b"\0") if path}


def is_test_run_path(path: str) -> bool:
    return bool(RUN_FILE_RE.fullmatch(path)) and Path(path).name not in IGNORED_SUBDOC_NAMES


def signoff_path(path: str) -> bool:
    return path in SIGNOFF_FILES or path.startswith(("docs/evidence/", ASSET_DIR)) or is_test_run_path(path)


def candidate_clean(root: Path, candidate: str) -> bool:
    head = commit(root, "HEAD")
    if not head or not ancestor(root, candidate, head) or any(
        not signoff_path(path) for path in diff_paths(root, candidate, head)
    ):
        return False
    data = git(root, "status", "--porcelain", "-z", "--no-renames", "--untracked-files=all")
    return data is not None and all(
        signoff_path(path) or path.startswith(LOG_DIR)
        for path in (os.fsdecode(entry[3:]) for entry in data.split(b"\0") if entry)
    )


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def json_object(data: bytes | str, label: str) -> dict:
    value = json.loads(data)
    if not isinstance(value, dict):
        raise EvidenceError(f"{label} must be a JSON object")
    return value


@dataclass
class Snapshot:
    root: Path
    ref: str | None = None  # "" selects the index; None selects the worktree

    def read(self, rel: str) -> bytes | None:
        if self.ref is not None:
            return git(self.root, "show", f"{self.ref}:{rel}")
        path = self.root / rel
        return path.read_bytes() if path.is_file() else None

    def text(self, rel: str) -> str:
        return (self.read(rel) or b"").decode("utf-8")

    def files(self, directory: str) -> set[str]:
        directory = directory.rstrip("/")
        if self.ref is None:
            base = self.root / directory
            if base.is_symlink() or base.is_file():
                return {directory}
            return {p.relative_to(self.root).as_posix() for p in base.rglob("*")
                    if p.is_file() or p.is_symlink()}
        args = ("ls-files", "-z", "--", directory) if not self.ref else (
            "ls-tree", "-r", "-z", "--name-only", self.ref, "--", directory)
        return {os.fsdecode(p) for p in (git(self.root, *args) or b"").split(b"\0") if p}

    def safe_asset(self, rel: str) -> bool:
        if self.ref is not None:
            args = ("ls-files", "--stage", "--", rel) if not self.ref else ("ls-tree", self.ref, "--", rel)
            entry = git(self.root, *args) or b""
            return bool(re.fullmatch(rb"100644 [^\t\n]+\t" + re.escape(os.fsencode(rel)) + rb"\n", entry))
        path = self.root / rel
        return (path.resolve() == path and path.is_file()
                and not path.stat().st_mode & (stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH))

    def asset_size(self, rel: str) -> int:
        if self.ref is None:
            return (self.root / rel).stat().st_size
        size = git(self.root, "cat-file", "-s", f"{self.ref}:{rel}")
        return int(size) if size else -1


def markdown_lines(text: str):
    fence = None
    comment = False
    for line in text.splitlines(keepends=True):
        line_suffix = line.rstrip("\r\n")
        delimiter = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line_suffix)
        if delimiter and not comment:
            token, suffix = delimiter.groups()
            if not fence:
                fence = token
            elif token[0] == fence[0] and len(token) >= len(fence) and not suffix.strip():
                fence = None
        hidden = fence is not None or comment
        if not fence:
            for marker in re.finditer(r"<!--|-->", line):
                comment = marker[0] == "<!--"
        yield line, hidden


def slots(text: str, required: bool = False) -> dict[str, tuple[int, int]]:
    ranges = {}
    opened = None
    owner = None
    sections = []
    for index, (raw, fenced) in enumerate(markdown_lines(text)):
        line = raw.rstrip("\r\n")
        if not fenced and re.match(r"^ {0,3}##(?:[ \t]|$)", line):
            if opened:
                raise EvidenceError(f"Unclosed HARNESS:SLOT:{opened[0]} before section heading")
            heading = SECTION_HEADING.match(line)
            owner = int(heading[1]) if heading else None
            if owner is not None:
                sections.append(owner)
        if "HARNESS:SLOT:" not in line:
            continue
        match = SLOT_MARK.fullmatch(line)
        if not match or match[1] not in SLOTS:
            raise EvidenceError(f"Invalid or unknown HARNESS:SLOT marker on line {index + 1}")
        name, action = match.groups()
        if fenced or owner != SLOTS[name]:
            raise EvidenceError(f"HARNESS:SLOT:{name} must be inside section §{SLOTS[name]}")
        if action == "START":
            if opened or name in ranges:
                raise EvidenceError(f"Nested or duplicate HARNESS:SLOT:{name} on line {index + 1}")
            opened = (name, index)
        else:
            if not opened or opened[0] != name:
                raise EvidenceError(f"Unexpected or mismatched HARNESS:SLOT:{name}:END on line {index + 1}")
            ranges[name] = (opened[1], index)
            opened = None
    if opened:
        raise EvidenceError(f"Unclosed HARNESS:SLOT:{opened[0]}")
    if sections != list(range(1, 10)):
        raise EvidenceError("ACCEPTANCE.md must contain exactly one top-level section §1 through §9 in order")
    if required or ranges:
        missing = set(SLOTS) - ranges.keys()
        if missing:
            raise EvidenceError(f"Missing HARNESS:SLOT blocks: {', '.join(sorted(missing))}")
    return ranges


def section(text: str, number: int) -> str:
    lines = []
    found = False
    for line, fenced in markdown_lines(text):
        if not fenced and re.match(r"^ {0,3}##(?:[ \t]|$)", line):
            if found:
                break
            heading = SECTION_HEADING.match(line)
            found = bool(heading and int(heading[1]) == number)
        elif found:
            lines.append(line)
    return "".join(lines)


def _clean_fm_value(raw: str) -> str:
    val = raw.strip()
    if val.startswith('"'):
        m = re.match(r'^"([^"]*)"(?:\s+#.*)?$', val)
        if m:
            return m.group(1)
    elif val.startswith("'"):
        m = re.match(r"^'([^']*)'(?:\s+#.*)?$", val)
        if m:
            return m.group(1)
    elif not val.startswith("[") and " #" in val:
        val = val.split(" #", 1)[0].strip()
    return val.strip("\"'")


def frontmatter(text: str) -> dict[str, str]:
    match = FRONTMATTER.match(text)
    return {key: _clean_fm_value(value) for key, value in
            re.findall(r"(?m)^([\w-]+):[ \t]*(.*)$", match[2])} if match else {}


def set_frontmatter(text: str, **values: str) -> str:
    match = FRONTMATTER.match(text)
    if not match:
        raise EvidenceError("Missing ACCEPTANCE.md frontmatter")
    newline, fm = match.groups()
    for key, value in values.items():
        pattern = rf"(?m)^{key}:[^\r\n]*"
        line = f'{key}: "{value}"'
        fm = re.sub(pattern, lambda _: line, fm) if re.search(pattern, fm) else fm + newline + line
    return newline.join(("---", fm, "---", text[match.end():]))


@dataclass
class Row:
    line: str
    cells: list[str]
    acc: str

    @classmethod
    def parse(cls, line: str) -> Row | None:
        if not re.match(r"^\s*\|", line):
            return None
        # Preserve escaped pipes and inline code in criteria and human notes.
        cells = re.split(r"(?<!\\)\|(?![^`]*`(?:[^`]*`[^`]*`)*[^`]*$)", line.strip())[1:]
        if len(cells) < 5 or not ACC.fullmatch(cells[0].strip().strip("`")):
            return None
        return cls(line, cells, cells[0].strip().strip("`"))

    @property
    def signed(self) -> bool:
        return bool(PASS.search(self.cells[4]) and not FAIL.search(self.cells[4]))

    def bound(self, candidate: str, criteria: str, reset: bool, retest: bool) -> Row:
        cells = self.cells[:]
        cells[4] = BIND.sub("", cells[4]).strip()
        cells[5:] = [BIND.sub("", cell) for cell in cells[5:]]
        if reset:
            cells[4] = PASS.sub("[ ] PASS", cells[4])
            if not cells[3].strip().startswith(RESET_NOTE):
                cells[3] = f" {RESET_NOTE} {cells[3].strip()} "
        cells[4] = f" {cells[4]} <!-- human_bind: sha={candidate} criteria={criteria} --> "
        line = "|" + "|".join(cells)
        if retest and RETEST_MARKER not in line:
            line = line.rstrip() + " " + RETEST_MARKER
        return Row(line, cells, self.acc)


def human_rows(text: str) -> dict[str, Row]:
    block = re.split(r"(?m)^###\s+4\.2\b|^.*HARNESS:SLOT:AUTO_BACKED:START.*$", section(text, 4), maxsplit=1)[0]
    rows = {}
    for line in block.splitlines():
        row = Row.parse(line)
        if not row:
            continue
        if row.acc in rows:
            raise EvidenceError(f"Duplicate human acceptance row {row.acc}")
        rows[row.acc] = row
    return rows


def retests(text: str) -> set[str]:
    return {match[0] for line in section(text, 4).splitlines()
            if RETEST.search(line) and (match := ACC.search(line))}


def normalized_prose(text: str) -> str:
    text = "\n".join(line.rstrip() for line in text.splitlines()).strip("\n")
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def procedure(text: str, acc: str | None) -> str:
    blocks = []
    owner = set()
    depth = 0
    for line in section(text, 3).splitlines():
        heading = re.match(r"^\s*(#{3,6})\s+(.*)$", line)
        entry = re.match(r"^\s*[-*]\s+[\x60*]*(ACC-\d{3})\b", line)
        if heading:
            level = len(heading[1])
            heading_ids = set(ACC.findall(heading[2]))
            if heading_ids or level <= depth:
                owner, depth = heading_ids, level
        elif entry:
            owner, depth = {entry[1]}, 7
        if acc in owner or (acc is None and not owner):
            blocks.append(line)
    return normalized_prose("\n".join(blocks))


def criteria_digest(text: str, row: Row) -> str:
    refs, _, _ = item_context(text, row)
    payload = [procedure(text, None), procedure(text, row.acc), row.cells[2].strip(), refs]
    return sha256(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def item_context(text: str, row: Row) -> tuple[list[str], list[str], bool]:
    source = "\n".join([*row.cells[:3], procedure(text, row.acc)])
    # A row-level watch/override can also follow the trailing table delimiter.
    controls = source + "\n" + row.line
    refs = set(CONTRACT.findall(source))
    for prefix, first, rest in re.findall(
        r"\b(REQ|UC|BR|CON|NFR|FLOW|API|DB|GH)-(\d{3})((?:/\d{3})+)", source
    ):
        refs.update(f"{prefix}-{number}" for number in (first + rest).split("/"))
    watch = [glob for match in WATCH.findall(controls) for glob in re.split(r"[\s,]+", match) if glob]
    return sorted(refs), sorted(set(watch)), bool(re.search(r"\bALWAYS_HUMAN\b", controls))


def contract_blocks(text: str) -> tuple[str, dict[str, list[str]]]:
    """Partition contract prose by its nearest Markdown heading and explicit IDs."""
    attributed: dict[str, list[str]] = {}
    unattributed = []
    headings: list[tuple[int, set[str], bool]] = []
    list_stack: list[tuple[int, set[str], bool]] = []
    in_open_list_paragraph = False
    for raw, fenced in markdown_lines(text):
        line = raw.rstrip()
        explicit = set() if fenced else set(CONTRACT.findall(line))
        heading = None if fenced else re.match(r"^ {0,3}(#{1,6})(?:[ \t]|$)", line)
        if heading:
            level = len(heading[1])
            while headings and headings[-1][0] >= level:
                headings.pop()
            _, parent_ids, parent_ambiguous = headings[-1] if headings else (0, set(), False)
            ambiguous = not explicit and (parent_ambiguous or len(parent_ids) > 1)
            headings.append((level, explicit or (parent_ids if not ambiguous else set()), ambiguous))
            list_stack.clear()
        _, heading_ids, ambiguous = headings[-1] if headings else (0, set(), False)
        stripped = line.lstrip()
        indent = len(line[:len(line) - len(stripped)].expandtabs(4))
        thematic = bool(re.fullmatch(r"(?:\*[ \t]*){3,}|(?:-[ \t]*){3,}|(?:_[ \t]*){3,}", stripped))
        item = None if fenced or thematic else re.match(r"^([-*+]|\d+[.)])([ \t]+|$)(.*)", stripped)
        block_boundary = (fenced or thematic or item or re.match(r"^#{1,6}(?:[ \t]|$)", stripped)
                          or stripped.startswith(("|", ">", "```", "~~~")))
        lazy = bool(line and not block_boundary and in_open_list_paragraph)
        if line and not lazy:
            while list_stack and list_stack[-1][0] > indent:
                list_stack.pop()
        if item:
            marker, gap, prose = item.groups()
            column = indent + len(marker)
            tab_offset = column % 4
            padding = len((" " * tab_offset + gap).expandtabs(4)) - tab_offset
            content_indent = column + (padding if 1 <= padding <= 4 else 1)
            parent_scope = list_stack[-1][1] if list_stack else set()
            list_stack.append((content_indent, explicit or parent_scope, bool(explicit)))
            in_open_list_paragraph = bool(prose)
        else:
            in_open_list_paragraph = bool(line and list_stack and not block_boundary
                                          and (lazy or indent < list_stack[-1][0] + 4))
        list_ids = next((scope for _, scope, labeled in reversed(list_stack) if labeled), set())
        ids = heading_ids | explicit | list_ids
        if ambiguous or not ids:
            unattributed.append(line)
        if line:
            for name in ids:
                attributed.setdefault(name, []).append(line)
    return normalized_prose("\n".join(unattributed)), attributed


def is_contract_path(path: str) -> bool:
    if path in {f"docs/{doc}" for doc in CONTRACT_DOCS}:
        return True
    if not path.endswith(".md") or Path(path).name in IGNORED_SUBDOC_NAMES:
        return False
    if path.startswith("docs/test/"):
        return not path.startswith(RUNS_DIR)
    return path.startswith(("docs/requirement/", "docs/flow/", "docs/design/"))


def item_changed(root: Path, old: str, new: str, refs: list[str], watch: list[str], *, human: bool) -> bool:
    changed = {path for path in diff_paths(root, old, new) if not signoff_path(path)}
    changed_contracts = sorted(path for path in changed if is_contract_path(path))
    if changed_contracts:
        old_snapshot, new_snapshot = Snapshot(root, old), Snapshot(root, new)
        for doc_path in changed_contracts:
            before, after = (FRONTMATTER.sub("", snapshot.text(doc_path), count=1)
                             for snapshot in (old_snapshot, new_snapshot))
            before_prose, before_blocks = contract_blocks(before)
            after_prose, after_blocks = contract_blocks(after)
            if (before_prose != after_prose or any(before_blocks.get(ref) != after_blocks.get(ref) for ref in refs)
                    or (not refs and before_blocks != after_blocks)):
                return True
    if watch:
        if any(fnmatch.fnmatchcase(path, glob) for path in changed for glob in watch):
            return True
    elif any(path.startswith("frontend/") for path in changed):
        return True
    # With a path watch, unrelated UI edits do not invalidate this item's human check.
    return human and any(not path.startswith("frontend/") and not is_contract_path(path) for path in changed)


def historical_signoff(root: Path, tag: str, acc: str) -> tuple[str, str, list[str], list[str]] | None:
    tagged = commit(root, f"refs/tags/{tag}")
    if not tagged:
        return None
    snapshot = Snapshot(root, tagged)
    text = snapshot.text(DOC)
    fm = frontmatter(text)
    candidate = recorded_commit(root, fm.get("candidate_sha"))
    row = human_rows(text).get(acc)
    if fm.get("acceptance_status") != "signed_off" or not row or not row.signed or acc in retests(text):
        return None
    if not candidate or not ancestor(root, candidate, tagged):
        return None
    if any(not signoff_path(path) for path in diff_paths(root, candidate, tagged)):
        return None
    frozen = Snapshot(root, candidate)
    frozen_text = frozen.text(DOC)
    history = read_manifest(snapshot)
    criteria = criteria_digest(text, row)
    if managed_release(snapshot, text, frozen_text):
        if history is None:
            return None
        item = next((item for item in history.get("acc_items", []) if item["acc_id"] == acc), {})
        if item.get("tier") != "HUMAN_REQUIRED" or recorded_commit(root, history["candidate_sha"]) != candidate:
            return None
        try:
            if sync_text(text, history) != text:
                return None
            check_human_binding(root, text, row, candidate, required=True)
        except EvidenceError:
            return None
        if item.get("criteria_sha256") != criteria:
            return None
        if frozen_acceptance(text, history) != frozen_acceptance(frozen_text, read_manifest(frozen)):
            return None
    elif frozen_legacy_acceptance(text) != frozen_legacy_acceptance(frozen_text):
        return None
    refs, watch, _ = item_context(text, row)
    return candidate, criteria, refs, watch


def inherited_signoff(root: Path, tag: str, acc: str, history: dict) -> str | None:
    direct = historical_signoff(root, tag, acc)
    if direct:
        return f"{tag}@{direct[0]}"
    item = history.get(acc, {})
    entry = item.get("last_human_signoff")
    return entry if isinstance(entry, str) and entry.count("@") == 1 else None


def valid_signoff(root: Path, signoff: str | None, candidate: str, row: Row, criteria: str,
                  refs: list[str], watch: list[str]) -> bool:
    if not signoff or "@" not in signoff:
        return False
    tag, bound = signoff.rsplit("@", 1)
    original = historical_signoff(root, tag, row.acc)
    if not original:
        return False
    old, old_criteria, old_refs, old_watch = original
    return (recorded_commit(root, bound) == old and ancestor(root, old, candidate)
            and old_criteria == criteria and old_refs == refs and old_watch == watch
            and not item_changed(root, old, candidate, refs, watch, human=False))


def env_hint() -> dict[str, str]:
    return {
        "app_env": os.environ.get("HARNESS_ENV_TAG") or os.environ.get("APP_ENV", ""),
        "db_engine": os.environ.get("DB_ENGINE", ""),
        "runtime": os.environ.get("HARNESS_RUNTIME", ""),
        "browser": os.environ.get("HARNESS_BROWSER") or os.environ.get("HARNESS_PW_BROWSER", ""),
    }


def frontend_only(paths: set[str]) -> bool:
    return all(
        path.startswith("frontend/") and PurePosixPath(path).name not in LOCKFILES
        and not {"script", "migrations", ".github"}.intersection(PurePosixPath(path).parts)
        and not PurePosixPath(path).name.startswith(("Dockerfile", "docker-compose"))
        and PurePosixPath(path).stem not in {
            "ARCHITECTURE", "REQUIREMENT", "FLOW", "DESIGN", "TEST", "DEPLOYMENT"
        }
        for path in paths
    )


def run_freshness(root: Path, run: dict, candidate: str, clean: bool, target_env: dict,
                  changes: dict[str, set[str]]) -> tuple[str, str]:
    if not clean or run.get("worktree_clean") is False:
        return "STALE", "The run or candidate worktree has uncommitted verification inputs"
    env = run.get("env", {})
    recorded = env if isinstance(env, dict) else {}
    different = [key for key, expected in target_env.items() if expected and recorded.get(key) != expected
                 and (key in {"app_env", "db_engine"} or recorded.get(key))]
    if different:
        return "STALE", f"Environment changed or unrecorded: {', '.join(different)}"
    return version_freshness(root, run, candidate, changes)


def version_freshness(root: Path, run: dict, candidate: str,
                      changes: dict[str, set[str]]) -> tuple[str, str]:
    old = run["verified_sha"]
    if old == candidate:
        return "FRESH", ""
    if old not in changes:
        changes[old] = {path for path in diff_paths(root, old, candidate) if not signoff_path(path)}
    paths = changes[old]
    stem = PurePosixPath(runner_key(run)[0]).stem
    if stem == "harness_lint" or stem.startswith("ops_smoke"):
        # A pass must come from A. Adverse evidence on identical inputs still applies.
        if paths or run["result"] != "FAIL":
            return "STALE", "Requires execution on the candidate commit"
    if not paths:
        return "REUSED", "Only signoff outputs changed"
    if frontend_only(paths) and any(key in stem.lower() for key in ("backend", "concurrency", "agy-coder:audit")):
        return "REUSED", "Only frontend UI/assets changed"
    return "STALE", "Verification inputs changed: " + ", ".join(sorted(paths)[:5])


def counters(value: object) -> dict:
    keys = ("total", "executed", "passed_clean", "failed", "flaky", "expected_fail", "skipped")
    if not isinstance(value, dict) or any(
        key in value and (type(value[key]) is not int or value[key] < 0) for key in keys
    ):
        raise EvidenceError("Invalid execution counts")
    return {key: value[key] for key in keys if key in value}


def attributed_outcomes(value: object, pattern: re.Pattern) -> dict:
    if not isinstance(value, dict):
        raise EvidenceError("Invalid per-ID execution counts")
    result = {}
    for identifier, entry in value.items():
        if not pattern.fullmatch(identifier):
            raise EvidenceError(f"Invalid evidence target: {identifier}")
        counts = counters(entry)
        ran = sum(counts.get(key, 0) for key in ("passed_clean", "failed", "flaky", "expected_fail"))
        executed = counts.get("executed", 0)
        total = executed + counts.get("skipped", 0)
        if ran > executed or counts.get("total", total) < total:
            raise EvidenceError(f"Inconsistent evidence counts: {identifier}")
        result[identifier] = counts
    return result


def path_in_repo(root: Path, value: object) -> str | None:
    if not isinstance(value, str) or not value:
        return None
    path = (root / value).resolve()
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return None


def runner_key(run: dict) -> tuple[str, tuple[str, ...]]:
    if run["script"] == "script/verify_frontend_e2e.sh":
        return run["script"], tuple(run.get("args") or ["smoke"])
    if "args" in run:
        return run["script"], tuple(run["args"])
    # The v3 sample stores the Playwright tier as part of the display command.
    script, sep, tier = run["script"].partition(" ")
    if sep and script == "script/verify_frontend_e2e.sh" and tier in {"smoke", "core", "deep"}:
        return script, (tier,)
    return run["script"], ()


def run_order(run: dict) -> tuple[float, bool, int, str]:
    end = run.get("ended_at") or ""
    try:
        date = dt.datetime.fromisoformat(end.replace("Z", "+00:00"))
        if not date.tzinfo:
            date = date.replace(tzinfo=dt.timezone.utc)
    except ValueError:
        stamp = re.search(r"\d{8}-\d{6}", str(run.get("log_ref", "")))
        date = (dt.datetime.strptime(stamp[0], "%Y%m%d-%H%M%S").replace(tzinfo=dt.timezone.utc)
                if stamp else dt.datetime.min.replace(tzinfo=dt.timezone.utc))
    detail = int(run.get("log_ref", "").endswith(".summary.json"))
    return date.timestamp(), run["result"] == "FAIL", detail, run["id"]


def log_run(root: Path, path: Path, warnings: list[str]) -> dict | None:
    rel = path.relative_to(root).as_posix()
    if path.resolve() != path:
        raise EvidenceError("Log metadata must be inside the workspace")
    data = json_object(path.read_bytes(), rel)
    old = recorded_commit(root, data.get("git_sha") or data.get("verified_sha"))
    if not old:
        warnings.append(f"UNBOUND_RUN: {rel}")
        return None
    script = data.get("script") or ("script/verify_frontend_e2e.sh" if path.name.endswith(".summary.json") else "")
    if not isinstance(script, str) or not script:
        raise EvidenceError("Missing runner")
    args = data.get("args", [data["tier"]] if "tier" in data else [])
    if not isinstance(args, list) or any(not isinstance(arg, str) for arg in args):
        raise EvidenceError("Invalid runner arguments")
    script = path_in_repo(root, script) if "/" in script else script
    if not script:
        raise EvidenceError("Runner is outside the workspace")
    counts = counters(data.get("counts", {}))
    assertions = data.get("assertions", [])
    if not isinstance(assertions, list) or any(not isinstance(entry, dict) for entry in assertions):
        raise EvidenceError("Invalid assertions")
    exit_code = data.get("exit_code")
    ok = data.get("ok")
    has_success = (type(exit_code) is int and exit_code == 0) or ok is True
    failed = ((exit_code is not None and (type(exit_code) is not int or exit_code != 0))
              or ok is False or counts.get("failed", 0) > 0
              or any(entry.get("pass") is False for entry in assertions))
    run = {
        "id": str(data.get("run_id") or path.name.rsplit(".", 2)[0]),
        "script": script, "verified_sha": old, "env": data.get("env", {}),
        "result": "FAIL" if failed else "PASS" if has_success else "UNVERIFIED",
        "log_ref": rel,
    }
    if args:
        run["args"] = args
    for key in ("ended_at", "worktree_clean"):
        if key in data:
            run[key] = data[key]
    if not isinstance(run.get("ended_at", ""), str):
        raise EvidenceError("Invalid end timestamp")
    if counts:
        run["counts"] = counts
    if assertions:
        run["assertions"] = assertions
    for target_key in ("acc_ids", "covers"):
        if target_key in data:
            run[target_key] = data[target_key]
    for field, pattern in (("acc_outcomes", ACC), ("demand_outcomes", CONTRACT)):
        if field in data:
            run[field] = attributed_outcomes(data[field], pattern)
    if counts.get("executed") == 0:
        run.update(result="FAIL", issue="EMPTY_RUN")
    log = path_in_repo(root, data.get("log_file"))
    if log and log.startswith(LOG_DIR):
        run["log_file"] = log
        digest = data.get("log_sha256")
        if digest:
            run["log_sha256"] = digest
            if (root / log).is_file() and sha256((root / log).read_bytes()) != digest:
                run.update(result="FAIL", issue="LOG_HASH_MISMATCH")
    run["_assets"] = [
        *[asset for asset in data.get("acceptance_assets", [])
          if isinstance(asset, dict) and asset.get("outcome", asset.get("status")) == "passed_clean"],
        *[{**asset, "kind": "exported_file"} for asset in data.get("exports", []) if isinstance(asset, dict)],
    ]
    return run


def audit_run(root: Path, report: Path) -> dict:
    text = report.read_text(encoding="utf-8")
    # Accept a frontmatter field, a labeled line, or a verdict on the following line.
    verdicts = re.findall(r"(?im)^\s*(?:[-*#]+\s*)?\**(?:final\s+)?(?:verdict|裁决|审计裁决|最终裁决)"
                          r"[\s*:：]*[\x60\"']*([A-Z][A-Z_]+)\b", text)
    heading = re.match(r"\s*[\x60*]*(NO_ACTION_NEEDED|BOUNDARY_DOCUMENTED|ENV_BLOCKED|"
                       r"INSUFFICIENT_EVIDENCE|ACTION_NEEDED)\b", text)
    if heading:
        verdicts.append(heading[1])
    shas = re.findall(r"(?im)^\s*(?:[-*#]+\s*)?\**(?:candidate[ _-]sha|verified[ _-]sha|git_sha|sha|commit)"
                      r"\**\s*[:：]\s*[\x60*\"']*([0-9a-f]{7,40})\b", text)
    resolved = {recorded_commit(root, value) for value in shas}
    verdicts = {value.upper() for value in verdicts}
    if len(verdicts) != 1 or len(resolved) != 1:
        raise EvidenceError("Audit report must declare one verdict and the audited Git SHA")
    old = resolved.pop()
    if not old:
        raise EvidenceError("Audit report SHA must resolve in this repository")
    verdict = verdicts.pop()
    ended = dt.datetime.fromtimestamp(report.stat().st_mtime, dt.timezone.utc).isoformat()
    return {
        "id": "audit-" + sha256(text.encode("utf-8"))[:12],
        "script": "agy-coder:audit", "verified_sha": old, "ended_at": ended,
        "env": "detached_worktree", "verdict": verdict,
        "result": "PASS" if verdict in {"NO_ACTION_NEEDED", "BOUNDARY_DOCUMENTED"} else "FAIL",
        "log_ref": "<audit_dir>/report.md",
    }


def latest_runs(root: Path, candidate: str, prior: dict, audit: Path | None,
                warnings: list[str]) -> list[dict]:
    choices: dict[tuple, dict[tuple[str, str], dict]] = {}
    changes: dict[str, set[str]] = {}

    def relevant(run: dict) -> bool:
        return (version_freshness(root, run, candidate, changes)[0] != "STALE"
                or ancestor(root, run["verified_sha"], candidate))

    for run in prior.get("consumed_runs", []):
        old = recorded_commit(root, run["verified_sha"])
        if old:
            normalized = {**run, "verified_sha": old}
            if relevant(normalized):
                choices.setdefault(runner_key(run), {})[run["id"], old] = normalized
    paths = sorted({*(root / LOG_DIR).glob("*.meta.json"),
                    *(root / LOG_DIR).glob("*_pw_*.summary.json")})
    local = []
    for path in paths:
        try:
            run = log_run(root, path, warnings)
            if run and relevant(run):
                local.append(run)
        except (OSError, ValueError, TypeError) as error:
            warnings.append(f"INVALID_RUN: {path.name}: {error}")
    if audit is not None:
        run = audit_run(root, audit)
        if not relevant(run):
            raise EvidenceError("Audit report SHA must be an ancestor or verification-equivalent to the candidate")
        local.append(run)
    for run in local:
        by_id = choices.setdefault(runner_key(run), {})
        identity = run["id"], run["verified_sha"]
        previous = by_id.get(identity)
        if previous:
            # A summary and its companion log share an ID. The summary has the
            # Playwright counts; either record may establish a nonzero exit.
            if previous["result"] == "FAIL" and run["result"] != "FAIL":
                chosen = previous
            elif run["result"] == "FAIL" and previous["result"] != "FAIL":
                chosen = run
            elif run_order(run)[2] != run_order(previous)[2]:
                chosen = run if run_order(run)[2] else previous
            else:
                chosen = run if run_order(run) >= run_order(previous) else previous
            other = previous if chosen is run else run
            merged = {**other, **chosen}
            if run_order(other)[0] > run_order(chosen)[0] and other.get("ended_at"):
                merged["ended_at"] = other["ended_at"]
            if other.get("worktree_clean") is False:
                merged["worktree_clean"] = False
            run = merged
        by_id[identity] = run

    selected = []
    for by_id in choices.values():
        ordered = sorted(by_id.values(), key=run_order, reverse=True)
        applicable = [run for run in ordered if version_freshness(root, run, candidate, changes)[0] != "STALE"]
        run = (applicable or ordered)[0]
        if run["result"] != "PASS":
            # Preflight can fail before the runner can report its targets.
            for field, pattern in (("acc_ids", ACC), ("covers", CONTRACT)):
                known = set().union(*(targets(entry, pattern) for entry in applicable or ordered))
                if known:
                    run[field] = sorted(known)
        selected.append(run)
    return sorted(selected, key=runner_key)


def considered_passing(run: dict) -> bool:
    return run["result"] == "PASS" and run["freshness"] in {"FRESH", "REUSED"}


def registered_path(path: object) -> bool:
    return (isinstance(path, str) and path.startswith(ASSET_DIR)
            and SAFE_NAME.fullmatch(path[len(ASSET_DIR):]) is not None
            and PurePosixPath(path).suffix.lower() in EXTENSIONS)


def valid_asset_bytes(path: str, data: bytes, kind: str = "") -> bool:
    ext = PurePosixPath(path).suffix.lower()
    return valid_image(ext, data) if ext in IMAGE_EXTENSIONS else kind != "screenshot"


def asset_source(root: Path, value: object) -> str | None:
    if not isinstance(value, str) or not value:
        return None
    path = Path(value)
    if path.is_absolute():
        # An absolute path can use an OS alias for the workspace prefix (for
        # example, macOS /var). Only components below that prefix must be direct.
        prefix = next((parent for parent in path.parents if parent.resolve() == root), None)
        if prefix is None:
            return None
        path = path.relative_to(prefix)
    if ".." in path.parts:
        return None
    return path.as_posix()


def gather_assets(root: Path, runs: list[dict], prior: dict, warnings: list[str]) -> tuple:
    assets = {}
    oversized = []
    blocked = []
    content = {}
    snapshot = Snapshot(root)
    valid_runs = {run["id"] for run in runs if considered_passing(run)}
    for run in sorted(runs, key=run_order, reverse=True):
        incoming = run.pop("_assets", [])
        if not considered_passing(run):
            continue
        for asset in incoming:
            source = asset_source(root, asset.get("path"))
            name = asset.get("filename") or (Path(source).name if source else "")
            dest = f"{ASSET_DIR}{name}"
            if asset.get("budget_exceeded") or (
                type(asset.get("size_bytes")) is int and asset["size_bytes"] > ASSET_LIMIT
            ):
                oversized.append(f"{run['id']}: {name}")
                continue
            if (not registered_path(dest) or not source or PurePosixPath(source).suffix.lower() not in EXTENSIONS
                    or not snapshot.safe_asset(source)):
                blocked.append(f"{run['id']}: missing or unsafe asset {name}")
                continue
            source_path = root / source
            if source_path.stat().st_size > ASSET_LIMIT:
                oversized.append(f"{run['id']}: {name}")
                continue
            data = source_path.read_bytes()
            if not valid_asset_bytes(dest, data, asset["kind"]) or not valid_asset_bytes(source, data):
                blocked.append(f"{run['id']}: invalid image header for {name}")
                continue
            digest = sha256(data)
            if asset.get("sha256", digest) != digest:
                blocked.append(f"{run['id']}: checksum changed for {name}")
                continue
            if dest in assets:
                # Several tiers may cover the same checkpoint. The newest eligible
                # capture wins; the Playwright gate rejects duplicates within one report.
                continue
            item = {
                "kind": asset["kind"], "path": dest, "size_bytes": len(data), "sha256": digest,
                "run_id": run["id"],
            }
            if ACC.fullmatch(str(asset.get("acc_id") or "")):
                item["acc_id"] = asset["acc_id"]
            if isinstance(asset.get("visual_observation"), str) and asset["visual_observation"]:
                item["visual_observation"] = asset["visual_observation"]
            links = asset.get("linked_assertions", [])
            if isinstance(links, list) and links:
                item["linked_assertions"] = [link for link in links if isinstance(link, str)]
            assets[dest] = item
            content[dest] = data
    for asset in prior.get("assets", []):
        dest = asset["path"]
        if dest in assets or asset.get("run_id") not in valid_runs:
            continue
        if snapshot.safe_asset(dest):
            data = snapshot.read(dest)
            if (data is not None and len(data) == asset["size_bytes"] and sha256(data) == asset["sha256"]
                    and valid_asset_bytes(dest, data, asset["kind"])):
                assets[dest] = asset
                content[dest] = data
                continue
        blocked.append(f"Missing or changed archived asset: {dest}")
    for detail in prior.get("oversized_assets", []):
        if isinstance(detail, str) and detail.split(": ", 1)[0] in valid_runs:
            oversized.append(detail)
    oversized = sorted(set(oversized))
    blocked = sorted(set(blocked))
    warnings.extend(f"ACCEPTANCE_ASSET_BUDGET_EXCEEDED: {item}" for item in oversized)
    return [assets[path] for path in sorted(assets)], oversized, blocked, content


def ids_in(value: object, pattern: re.Pattern) -> set[str]:
    if isinstance(value, str):
        return set(pattern.findall(value))
    if isinstance(value, list):
        return {item for entry in value for item in ids_in(entry, pattern)}
    return set()


def targets(run: dict, pattern: re.Pattern) -> set[str]:
    ids = ids_in(run.get("acc_ids"), pattern) | ids_in(run.get("covers"), pattern)
    ids.update(run.get("acc_outcomes" if pattern is ACC else "demand_outcomes", {}))
    return ids | assertion_targets(run, pattern)


def assertion_targets(run: dict, pattern: re.Pattern, passing: bool | None = None) -> set[str]:
    ids = set()
    for assertion in run.get("assertions", []):
        if passing is not None and assertion.get("pass") is not passing:
            continue
        for key in ("target", "acc_id", "acc_ids", "refs"):
            ids |= ids_in(assertion.get(key), pattern)
    return ids


def attributed_passes(run: dict, pattern: re.Pattern) -> set[str]:
    ids = assertion_targets(run, pattern, passing=True)
    for identifier, counts in run.get("acc_outcomes" if pattern is ACC else "demand_outcomes", {}).items():
        if (counts.get("executed", 0) > 0 and counts.get("passed_clean", 0) > 0
                and not any(counts.get(key, 0) for key in ("failed", "flaky", "expected_fail", "skipped"))):
            ids.add(identifier)
    return ids


def attributed_executed(run: dict, pattern: re.Pattern) -> set[str]:
    ids = assertion_targets(run, pattern, passing=True) | assertion_targets(run, pattern, passing=False)
    for identifier, counts in run.get("acc_outcomes" if pattern is ACC else "demand_outcomes", {}).items():
        if counts.get("executed", 0) > 0:
            ids.add(identifier)
    return ids


def automation_for(acc: str, refs: list[str], runs: list[dict]) -> tuple[str, str, list[str]]:
    direct = {run["id"] for run in runs if acc in targets(run, ACC)}
    covered = [run for run in runs if run["id"] in direct or bool(set(refs) & targets(run, CONTRACT))]
    if not covered:
        return "MISSING", "UNVERIFIED", []
    relevant = [run["id"] for run in covered]
    freshness = next(state for state in ("STALE", "REUSED", "FRESH", "MISSING")
                     if any(run["freshness"] == state for run in covered))
    if any(run["result"] == "FAIL" for run in covered):
        return freshness, "FAIL", relevant
    if freshness == "STALE":
        return freshness, "STALE", relevant
    contracts = set(refs)
    declared = set()
    for run in covered:
        if not considered_passing(run):
            return freshness, "UNVERIFIED", relevant
        passed = attributed_passes(run, CONTRACT)
        if run["id"] in direct:
            if acc not in attributed_passes(run, ACC):
                return freshness, "UNVERIFIED", relevant
        elif (contracts & targets(run, CONTRACT)) - passed:
            return freshness, "UNVERIFIED", relevant
        declared.update(passed)
    if direct or contracts <= declared:
        return freshness, "PASS", relevant
    return freshness, "UNVERIFIED", relevant


def initial_item_rows(text: str, prior: dict) -> tuple[dict[str, Row], dict[str, Row]]:
    human = human_rows(text)
    rows = dict(human)
    mentioned = set(ACC.findall(section(text, 3))) | set(ACC.findall(section(text, 4)))
    for item in prior.get("acc_items", []):
        if item["acc_id"] in mentioned and item.get("tier") == "AUTO_BACKED" and item.get("row"):
            row = Row.parse(item["row"])
            if row and row.acc == item["acc_id"]:
                rows.setdefault(row.acc, row)
    # New items may be introduced as a heading in §3 before the human table is filled.
    for line in section(text, 3).splitlines():
        heading = re.match(r"^\s*#{3,6}\s+`?(ACC-\d{3})\b", line)
        if heading and heading[1] not in rows:
            acc = heading[1]
            refs = ", ".join(CONTRACT.findall(line)) or "—"
            rows[acc] = Row.parse(f"| `{acc}` | {refs} | （填写预期结果） | （验收人填写） | [ ] PASS / [ ] FAIL |")
    return human, rows


def edit_human_rows(text: str, existing: dict[str, Row], updated: dict[str, Row]) -> str:
    lines = text.splitlines(keepends=True)
    section_start = next((i for i, line in enumerate(lines) if re.match(r"^##\s+4(?:\.\s*|\s)", line)), None)
    if section_start is None:
        raise EvidenceError("Missing acceptance section §4")
    stop = next((i for i in range(section_start + 1, len(lines)) if
                 re.match(r"^##\s+|^###\s+4\.2\b", lines[i]) or "HARNESS:SLOT:AUTO_BACKED:START" in lines[i]), len(lines))
    old_lines = {row.line: acc for acc, row in existing.items()}
    added = [row.line + "\n" for acc, row in updated.items() if acc not in existing]
    block = []
    for line in lines[section_start:stop]:
        acc = old_lines.get(line.rstrip("\r\n"))
        if not acc:
            block.append(line)
        elif acc in updated:
            block.append(updated[acc].line + "\n")
    if added:
        last_table = max((i for i, line in enumerate(block) if line.lstrip().startswith("|")), default=-1)
        if last_table == -1:
            block += ["\n| 验收项 | 对应流程 | 预期核心结果 | 人工实测结果 | 结论 |\n",
                      "| --- | --- | --- | --- | --- |\n", *added, "\n"]
        else:
            block[last_table + 1:last_table + 1] = added
    return "".join(lines[:section_start] + block + lines[stop:])


def reconcile_items(root: Path, text: str, candidate: str, prior: dict, runs: list[dict],
                    baseline: str | None) -> tuple[str, list[dict], bool]:
    existing, rows = initial_item_rows(text, prior)
    previous_items = {item["acc_id"]: item for item in prior.get("acc_items", [])}
    baseline_items = {}
    if baseline:
        tagged = commit(root, f"refs/tags/{baseline}")
        if not tagged or not ancestor(root, tagged, candidate):
            raise EvidenceError(f"Baseline tag {baseline} must resolve to a candidate ancestor")
        snapshot = Snapshot(root, tagged)
        baseline_doc = snapshot.text(DOC)
        baseline_fm = frontmatter(baseline_doc)
        baseline_candidate = recorded_commit(root, baseline_fm.get("candidate_sha"))
        history = read_manifest(snapshot)
        if (history and baseline_fm.get("acceptance_status") == "signed_off" and baseline_candidate
                and ancestor(root, baseline_candidate, tagged)
                and recorded_commit(root, history["candidate_sha"]) == baseline_candidate):
            baseline_items = {item["acc_id"]: item for item in history["acc_items"]
                              if item["acc_id"] not in retests(baseline_doc)}

    overrides = retests(text)
    updated = {}
    items = []
    fm = frontmatter(text)
    old_candidate = recorded_commit(root, fm.get("candidate_sha"))
    reset_any = False
    for acc, row in rows.items():
        refs, watch, always = item_context(text, row)
        digest = criteria_digest(text, row)
        freshness, automation, covering = automation_for(acc, refs, runs)
        signoff = inherited_signoff(root, baseline, acc, baseline_items) if baseline else None
        override = acc in overrides or RETEST_MARKER in row.line
        promote = (not always and not override and automation == "PASS"
                   and valid_signoff(root, signoff, candidate, row, digest, refs, watch))
        binding = BIND.search(row.line)
        previous = previous_items.get(acc, {})
        reset = False
        if row.signed:
            old = recorded_commit(root, binding[1]) if binding else old_candidate
            criteria = binding[2] if binding else previous.get("criteria_sha256")
            if not criteria and old:
                old_text = Snapshot(root, old).text(DOC)
                old_row = human_rows(old_text).get(acc)
                criteria = criteria_digest(old_text, old_row) if old_row else None
            reset = (acc in overrides or not old or not ancestor(root, old, candidate) or criteria != digest
                     or item_changed(root, old, candidate, refs, watch, human=True)
                     or (bool(previous) and (previous.get("refs", refs) != refs or previous.get("watch", watch) != watch)))
        row = row.bound(candidate, digest, reset, override)
        reset_any |= reset
        if not promote:
            updated[acc] = row
        item = {
            "acc_id": acc, "tier": "AUTO_BACKED" if promote else "HUMAN_REQUIRED", "freshness": freshness,
            "automation_result": automation, "human_status": "AUTO_BACKED" if promote else "PASS" if row.signed else "PENDING",
            "last_human_signoff": signoff, "criteria_sha256": digest, "refs": refs,
        }
        if watch:
            item["watch"] = watch
        if covering:
            item["run_ids"] = covering
        if promote:
            item["row"] = row.line
        items.append(item)
    changed = edit_human_rows(text, existing, updated)
    status = fm.get("acceptance_status") or "pending_signoff"
    if reset_any or old_candidate != candidate or any(not row.signed for row in updated.values()):
        status = "pending_signoff"
    return set_frontmatter(changed, candidate_sha=candidate, acceptance_status=status), items, reset_any


def log_matches(run: dict, path: str) -> bool:
    log_ref = run["log_ref"]
    if path in (log_ref, run.get("log_file")):
        return True
    if log_ref.endswith(".meta.json"):
        return path == log_ref.removesuffix(".meta.json") + ".log"
    return False


def coverage_for(root: Path, runs: list[dict], items: list[dict]) -> dict:
    snap = Snapshot(root)
    requirements = set()
    for filename in ("REQUIREMENT.md", "FLOW.md"):
        requirements |= ids_in(snap.text(f"docs/{filename}"), CONTRACT)
    for subdir in ("docs/requirement/", "docs/flow/"):
        for rel in sorted(snap.files(subdir)):
            if rel.endswith(".md") and Path(rel).name not in IGNORED_SUBDOC_NAMES:
                requirements |= ids_in(snap.text(rel), CONTRACT)
    requirements = {item for item in requirements if item.split("-")[0] in {"REQ", "UC", "BR", "CON", "NFR", "FLOW"}}
    planned = set()
    for line in section(snap.text("docs/TEST.md"), 1).splitlines():
        if line.startswith("|"):
            planned |= ids_in(line.split("|", 2)[1], CONTRACT)
    planned &= requirements
    executed = set()
    clean = set()
    for run in runs:
        if run["freshness"] not in {"FRESH", "REUSED"}:
            continue
        if run.get("counts", {}).get("executed") == 0:
            continue
        executed |= attributed_executed(run, CONTRACT)
        if considered_passing(run):
            clean |= attributed_passes(run, CONTRACT)
    human = [item for item in items if item["tier"] == "HUMAN_REQUIRED"]
    return {
        "rtm_mapped": f"{len(planned)}/{len(requirements)}",
        "executed": f"{len(executed & planned)}/{len(planned)}",
        "automated_passed": f"{len(clean & planned)}/{len(planned)}",
        "human_signed": f"{sum(item['human_status'] == 'PASS' for item in human)}/{len(human)}",
        "auto_backed": len(items) - len(human),
    }


def _summarize_run_analysis(text: str) -> str:
    body = FRONTMATTER.sub("", text, count=1)
    sec3 = re.sub(r"<!--.*?-->", "", section(body, 3), flags=re.S)
    sec4 = re.sub(r"<!--.*?-->", "", section(body, 4), flags=re.S)
    parts: list[str] = []
    for block in (sec3, sec4):
        for raw in block.splitlines():
            ln = raw.strip()
            if not ln or ln.startswith("#"):
                continue
            m = re.match(r"^[-*+]\s+(?:\*\*[^*]+\*\*\s*[:：]\s*)?(.*)$", ln)
            val = (m.group(1) if m else ln).strip()
            if val:
                parts.append(val)
            if len(parts) >= 2:
                break
        if len(parts) >= 2:
            break
    joined = "；".join(parts)
    joined = re.sub(r"\s+", " ", joined).strip()
    if len(joined) > 140:
        joined = joined[:137].rstrip() + "..."
    return joined or "—"


def collect_test_runs(root: Path, snapshot: Snapshot, candidate: str, warnings: list[str]) -> list[dict]:
    records: list[dict] = []
    for rel in sorted(snapshot.files(RUNS_DIR)):
        if not is_test_run_path(rel) or not snapshot.safe_asset(rel):
            continue
        text = snapshot.text(rel)
        if not text:
            continue
        fm = frontmatter(text)
        if fm.get("doc_id") != "TEST_RUN":
            continue
        resolved = recorded_commit(root, fm.get("candidate_sha"))
        if not resolved:
            continue
        equivalent = resolved == candidate
        if not equivalent:
            if ancestor(root, resolved, candidate):
                equivalent = all(signoff_path(p) for p in diff_paths(root, resolved, candidate))
            elif ancestor(root, candidate, resolved):
                equivalent = all(signoff_path(p) for p in diff_paths(root, candidate, resolved))
        if not equivalent:
            continue
        exec_result = (fm.get("exec_result") or "partial").strip().lower()
        if exec_result not in RUN_EXEC_RESULTS:
            exec_result = "partial"
        verdict = (fm.get("analysis_verdict") or "pending_analysis").strip().lower()
        if verdict not in RUN_VERDICTS:
            verdict = "pending_analysis"
        entry = {
            "path": rel,
            "run_id": fm.get("run_id") or Path(rel).stem,
            "candidate_sha": resolved,
            "batch": fm.get("batch") or "—",
            "scope": fm.get("scope") or Path(rel).stem,
            "exec_result": exec_result,
            "analysis_verdict": verdict,
            "log_meta": fm.get("log_meta") or "",
            "summary": _summarize_run_analysis(text),
        }
        records.append(entry)
        if verdict != "verified":
            warnings.append(f"TEST_RUN_{verdict.upper()}: {rel} ({entry['scope']}, exec={exec_result})")
    return records


def init_run_record(
    root: Path,
    meta_arg: str,
    scope: str,
    batch: str = "",
    tasks_raw: str = "",
    output: str = "",
    force: bool = False,
) -> dict:
    meta_rel = path_in_repo(root, meta_arg)
    if not meta_rel:
        raise EvidenceError(f"Meta file must be inside workspace: {meta_arg}")
    meta_path = root / meta_rel
    if not meta_path.is_file() or meta_path.is_symlink():
        raise EvidenceError(f"Meta file not found or unsafe: {meta_rel}")
    meta = json_object(meta_path.read_bytes(), meta_rel)

    run_id = str(meta.get("run_id") or meta_path.name.rsplit(".", 2)[0]).strip()
    git_sha = str(meta.get("git_sha") or meta.get("verified_sha") or "nosha").strip()
    candidate_sha_val = git_sha if SHA.fullmatch(git_sha) else str(meta.get("short_sha") or "nosha").strip()
    raw_short = str(meta.get("short_sha") or "").strip()
    if not raw_short or len(raw_short) < 7:
        raw_short = git_sha[:7] if git_sha and git_sha != "nosha" else (raw_short or "nosha")
    safe_sha = re.sub(r"[^0-9A-Za-z._-]", "", raw_short)[:12] or "nosha"

    ended_at = str(meta.get("ended_at") or "").strip()
    try:
        parsed_dt = dt.datetime.fromisoformat(ended_at.replace("Z", "+00:00"))
    except ValueError:
        parsed_dt = dt.datetime.now(dt.timezone.utc)
    date_compact = parsed_dt.strftime("%Y%m%d")
    date_iso = parsed_dt.strftime("%Y-%m-%d")

    safe_scope = re.sub(r"[^A-Za-z0-9._-]+", "-", scope.strip()).strip("-._").lower() or "run"
    if output:
        out_rel = path_in_repo(root, output)
        if not out_rel or not is_test_run_path(out_rel):
            raise EvidenceError(f"Output path must be a safe markdown file under {RUNS_DIR}: {output}")
    else:
        base_rel = f"{RUNS_DIR}{date_compact}_{safe_scope}_{safe_sha}.md"
        out_rel = base_rel
        if (root / out_rel).exists() and not force:
            suffix = re.sub(r"[^A-Za-z0-9]", "", run_id)[-6:] or "2"
            out_rel = f"{RUNS_DIR}{date_compact}_{safe_scope}_{safe_sha}_{suffix}.md"
            idx = 2
            while (root / out_rel).exists():
                out_rel = f"{RUNS_DIR}{date_compact}_{safe_scope}_{safe_sha}_{suffix}_{idx}.md"
                idx += 1

    if not batch:
        ts_fm = frontmatter(Snapshot(root).text("docs/TASK_SEQUENCE.md"))
        batch = ts_fm.get("active_batch") or "BATCH-01"
    if batch.lower() in ("none", "n/a", ""):
        batch = "BATCH-01"

    task_files = [t.strip() for t in tasks_raw.split(",") if t.strip()] if tasks_raw else []
    if not task_files:
        task_files = ["docs/test/tasks/_template.md"]

    counts = meta.get("counts") if isinstance(meta.get("counts"), dict) else {}
    assertions = meta.get("assertions") if isinstance(meta.get("assertions"), list) else []
    exit_code = meta.get("exit_code")
    ok_flag = meta.get("ok")
    failed_n = counts.get("failed", 0) if type(counts.get("failed")) is int else 0
    passed_n = counts.get("passed_clean", counts.get("passed", 0))
    skipped_n = counts.get("skipped", 0)
    flaky_n = counts.get("flaky", 0)
    has_success = (type(exit_code) is int and exit_code == 0) or ok_flag is True
    has_failure = (
        (exit_code is not None and (type(exit_code) is not int or exit_code != 0))
        or ok_flag is False
        or failed_n > 0
        or counts.get("executed") == 0
        or any(isinstance(a, dict) and a.get("pass") is False for a in assertions)
    )
    exec_result = "pass" if has_success and not has_failure else "fail"

    script_name = str(meta.get("script") or "script/verify_smoke.sh").strip()
    script_args = meta.get("args") if isinstance(meta.get("args"), list) else []
    cmd_str = " ".join(["./script/_run_with_log.sh", f"./{script_name}" if not script_name.startswith(("./", "/")) else script_name, *[str(a) for a in script_args]])
    worktree_clean = str(bool(meta.get("worktree_clean", True))).lower()
    duration_ms = meta.get("duration_ms", 0)
    log_sha256 = str(meta.get("log_sha256") or "—")

    task_links = []
    for tf in task_files:
        tf_posix = PurePosixPath(tf).as_posix()
        rel_link = PurePosixPath(os.path.relpath(tf_posix, "docs/test/runs")).as_posix()
        label = tf_posix.removeprefix("docs/test/tasks/") if tf_posix.startswith("docs/test/tasks/") else PurePosixPath(tf_posix).name
        task_links.append(f"[{label}]({rel_link})")
    tasks_yaml = ", ".join(f'"{tf}"' for tf in task_files)

    content = (
        "---\n"
        "doc_id: TEST_RUN\n"
        f'run_id: "{run_id}"\n'
        f'candidate_sha: "{candidate_sha_val}"\n'
        f'batch: "{batch}"\n'
        f'scope: "{safe_scope}"\n'
        f"task_files: [{tasks_yaml}]\n"
        f'log_meta: "{meta_rel}"\n'
        f'exec_result: "{exec_result}" # pass | fail | partial\n'
        'analysis_verdict: "pending_analysis" # pending_analysis | verified | goodhart_risk | needs_audit | blocked\n'
        f'updated_at: "{date_iso}"\n'
        "---\n\n"
        f"> 地图：[TEST.md](../../TEST.md) · [总索引](../../INDEX.md) ｜ 任务：{' · '.join(task_links)}\n\n"
        "## 1. 执行摘要（机器回填）\n"
        f"- **命令**：`{cmd_str}`\n"
        f"- **提交与工作区**：`{git_sha}`（`worktree_clean: {worktree_clean}`）\n"
        f"- **耗时与统计**：`duration_ms={duration_ms}` ｜ `passed={passed_n} failed={failed_n} skipped={skipped_n} flaky={flaky_n}`\n"
        f"- **原始证据**：`{meta_rel}`（`log_sha256: {log_sha256}`）\n\n"
        "## 2. 任务与标准核对\n"
        "- **已执行任务**：（填写对应 `TST-###` 与结果）\n"
        "- **未执行 / 偏离说明**：无（或说明未覆盖范围与影响）\n\n"
        "## 3. 测后反 Goodhart 分析（必填，标记 verified 前不得留空）\n"
        "- **断言真实性检查**：核心写操作是否核验了真实落盘状态与副表不变量？是否存在用 Mock 替代真库或仅验 HTTP 200 的伪通过？\n"
        "- **假设与盲区排查**：本次验证依赖了哪些前提（如单用户串行、固定时区、理想网络）？哪些边界/负向路径尚未证伪？\n"
        "- **退化与反例检查**：是否有新增 `skip`/`xfail`/重试掩盖 flaky 或削弱既有断言？若为缺陷复测，修复是否具备泛化性而非单样本特判？\n\n"
        "## 4. 结论与后续动作\n"
        "- **结论分级**：脚本通过（✅/❌） / 上游标准达标（待核验） / 风险充分收敛（待核验）\n"
        "- **流转动作**：完成 §3 反 Goodhart 分析后更新 `analysis_verdict`，再执行 `script/harness_acceptance.py build --apply`\n"
    )
    atomic_write(root, out_rel, content.encode("utf-8"))
    return {
        "ok": True,
        "run_record": out_rel,
        "run_id": run_id,
        "candidate_sha": candidate_sha_val,
        "exec_result": exec_result,
        "analysis_verdict": "pending_analysis",
        "log_meta": meta_rel,
    }


def cell(value: object) -> str:
    return str(value).replace("|", "&#124;").replace("\r", "").replace("\n", " ").replace("<", "&lt;").replace(">", "&gt;")


def render_runs(runs: list[dict]) -> list[str]:
    if not runs:
        return ["暂无已登记运行。"]
    lines = [
        "| 运行 ID | 验证脚本 / 环节 | 状态与绑定 SHA | 环境标识 | 执行结果与沿用说明 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for run in runs:
        env = run.get("env", {})
        if isinstance(env, dict):
            env = " / ".join(str(v) for v in env.values() if v)
        counts = run.get("counts", {})
        summary = " · ".join(f"{key}={value}" for key, value in counts.items())
        detail = " · ".join(filter(None, (run.get("issue"), run.get("verdict"), summary, run.get("reuse_note"))))
        command = " ".join([run["script"], *run.get("args", [])])
        lines.append(f"| `{cell(run['id'])}` | `{cell(command)}` | `{run['freshness']}` @ `{run['verified_sha'][:10]}` | "
                     f"{cell(env or '—')} | **`{run['result']}`** {cell(detail)} · `{cell(run['log_ref'])}` |")
    return lines


def render_slots(manifest: dict) -> dict[str, list[str]]:
    coverage = manifest["coverage"]
    statuses = {"PENDING_SIGNOFF": "待人工签认", "BLOCKED": "阻断", "SIGNED_OFF": "人工已签认"}
    readiness = [
        f"- **当前签认状态**：{statuses[manifest['gate_state']]}（`{manifest['gate_state']}`）",
        f"- **候选提交**：`{manifest['candidate_sha']}`",
        f"- **覆盖与完成度**：计划映射 {coverage['rtm_mapped']} ｜ 真实执行 {coverage['executed']}"
        f" ｜ 自动化洁净通过 {coverage['automated_passed']} ｜ 人工签认 {coverage['human_signed']}",
    ]
    if manifest.get("baseline_tag"):
        readiness.append(f"- **演进基线**：`{cell(manifest['baseline_tag'])}` ｜ 自动背书 {coverage.get('auto_backed', 0)} 项")
    runs = manifest["consumed_runs"]
    if runs:
        fresh = sum(run["freshness"] == "FRESH" for run in runs)
        reused = sum(run["freshness"] == "REUSED" for run in runs)
        readiness.append(f"- **运行来源**：候选实跑 {fresh} 项 ｜ 沿用 {reused} 项")
    test_runs = manifest.get("test_runs", [])
    if test_runs:
        verified_n = sum(r.get("analysis_verdict") == "verified" for r in test_runs)
        pending_n = len(test_runs) - verified_n
        readiness.append(
            f"- **正式测试记录（`docs/test/runs/`）**：共 {len(test_runs)} 份（已核验 {verified_n} ｜ 待分析/风险/待审计 {pending_n}）"
        )
        for r in test_runs:
            if r.get("analysis_verdict") != "verified":
                readiness.append(
                    f"- **测后分析提醒**：`{cell(r['path'])}`（范围 `{cell(r.get('scope', '—'))}` · "
                    f"执行 `{cell(r.get('exec_result', '?'))}` · 结论 `{cell(r.get('analysis_verdict', '?'))}`）"
                )
    for key, label in (
        ("stale_or_missing_runs", "待补跑"), ("oversized_assets", "超预算资产"),
        ("asset_blockers", "资产阻断"), ("unverified_risks", "未验证风险"),
    ):
        readiness.extend(f"- **{label}**：{cell(line)}" for line in manifest.get(key, []))
    items = [item for item in manifest["acc_items"] if item["tier"] == "AUTO_BACKED"]
    auto = ["当前无历史基线自动背书项。"]
    if items:
        auto = [
            "| 验收项 | 关联契约 | 上次人工签认基线 | 本轮自动化验证 | 异常打回 |",
            "| --- | --- | --- | --- | --- |",
        ]
        for item in items:
            auto.append(f"| `{item['acc_id']}` | {cell(', '.join(item.get('refs', [])) or '—')} | "
                        f"`{cell(item['last_human_signoff'])}` | `{item['freshness']}` · "
                        f"**`{item['automation_result']}`** | [ ] 打回人工重测 |")
    business = []
    asset_accs = set()
    for asset in manifest["assets"]:
        acc = asset.get("acc_id") or ""
        path = asset["path"].removeprefix("docs/")
        heading = cell(acc or Path(path).name)
        if acc and acc not in asset_accs:
            heading = f'<a id="{acc.lower()}-evidence"></a>' + heading
            asset_accs.add(acc)
        business.extend([f"### {heading}", ""])
        if asset["kind"] == "screenshot":
            business.extend([f"![{cell(acc or Path(path).name)}]({path})",
                             f"- **画面可见事实**：{cell(asset.get('visual_observation') or '未记录观察说明')}"])
        else:
            business.append(f"- **导出样本**：[{cell(Path(path).name)}]({path})")
        if asset.get("linked_assertions"):
            business.append(f"- **关联业务断言**：{cell(', '.join(asset['linked_assertions']))}")
        business.append("")
    assertions = [(run, assertion) for run in manifest["consumed_runs"] if considered_passing(run)
                  for assertion in run.get("assertions", [])]
    if assertions:
        business.extend(["### 核心业务断言", "", "| 断言 | 关联契约 | 实测结果 | 来源运行 |", "| --- | --- | --- | --- |"])
        for run, assertion in assertions:
            state = {True: "PASS", False: "FAIL"}.get(assertion.get("pass"), "UNVERIFIED")
            business.append(f"| {cell(assertion.get('id', '—'))} | {cell(assertion.get('target', '—'))} | "
                            f"{cell(assertion.get('summary', '—'))} · `{state}` | `{cell(run['id'])}` |")
    ops = [run for run in runs if Path(run["script"]).name.startswith("ops_")]
    tech = render_runs([run for run in runs if run not in ops])
    if test_runs:
        tech.extend([
            "",
            "### 正式执行记录与测后反 Goodhart 分析",
            "",
            "| 执行记录 | 范围 / 批次 | 执行结果 | 测后分析结论 | 摘要与盲区提示 |",
            "| --- | --- | --- | --- | --- |",
        ])
        for rec in test_runs:
            rel_link = rec["path"].removeprefix("docs/")
            fname = Path(rel_link).name
            tech.append(
                f"| [{cell(fname)}]({rel_link}) | `{cell(rec.get('scope', '—'))}` / `{cell(rec.get('batch', '—'))}` | "
                f"**`{cell(rec.get('exec_result', '?'))}`** | `{cell(rec.get('analysis_verdict', '?'))}` | "
                f"{cell(rec.get('summary', '—'))} |"
            )
    return {
        "READINESS": readiness, "AUTO_BACKED": auto,
        "BUSINESS_EVIDENCE": business or ["暂无已登记业务证据。"],
        "TECH_EVIDENCE": tech,
        "DEPLOY_EVIDENCE": render_runs(ops),
    }


def sync_text(text: str, manifest: dict) -> str:
    ranges = slots(text, required=True)
    rendered = render_slots(manifest)
    lines = text.splitlines(keepends=True)
    for name, (start, end) in sorted(ranges.items(), key=lambda entry: entry[1], reverse=True):
        newline = "\r\n" if lines[start].endswith("\r\n") else "\n"
        lines[start + 1:end] = [line + newline for line in rendered[name]]
    return "".join(lines)


def validate_manifest(manifest: dict) -> None:
    def require(condition, message):
        if not condition:
            raise EvidenceError(f"{MANIFEST}: {message}")

    def strings(value):
        return isinstance(value, list) and all(isinstance(item, str) for item in value)

    require(manifest.get("schema_version") == "1.0", "unsupported schema_version")
    require(SHA.fullmatch(str(manifest.get("candidate_sha"))) is not None, "invalid candidate_sha")
    require(manifest.get("gate_state") in ("PENDING_SIGNOFF", "BLOCKED", "SIGNED_OFF"), "invalid gate_state")
    target_env = manifest.get("target_env", {})
    require(isinstance(target_env, dict) and all(key in env_hint() and isinstance(value, str)
            for key, value in target_env.items()), "invalid target_env")
    coverage = manifest.get("coverage")
    require(isinstance(coverage, dict) and all(re.fullmatch(r"\d+/\d+", str(coverage.get(key)))
            for key in ("rtm_mapped", "executed", "automated_passed", "human_signed")), "invalid coverage")
    for key in ("stale_or_missing_runs", "oversized_assets", "asset_blockers", "unverified_risks", "warnings"):
        require(strings(manifest.get(key, [])), f"invalid {key}")
    for key in ("consumed_runs", "acc_items", "assets"):
        rows = manifest.get(key)
        require(isinstance(rows, list) and all(isinstance(row, dict) for row in rows), f"invalid {key}")
    run_ids = set()
    for run in manifest["consumed_runs"]:
        run_id = run.get("id")
        require(isinstance(run_id, str) and run_id and run_id not in run_ids, "invalid or duplicate run ID")
        run_ids.add(run_id)
        require(SHA.fullmatch(str(run.get("verified_sha"))) is not None, f"{run_id} has invalid verified_sha")
        require(isinstance(run.get("script"), str) and bool(run["script"]), f"{run_id} has invalid script")
        require(strings(run.get("args", [])), f"{run_id} has invalid args")
        require(run.get("result") in ("PASS", "FAIL", "UNVERIFIED"), f"{run_id} has invalid result")
        require(run.get("freshness") in ("FRESH", "REUSED", "STALE", "MISSING"), f"{run_id} has invalid freshness")
        require(isinstance(run.get("env", {}), (dict, str)), f"{run_id} has invalid env")
        require(isinstance(run.get("ended_at", ""), str), f"{run_id} has invalid ended_at")
        require(isinstance(run.get("log_ref"), str) and run["log_ref"].startswith((LOG_DIR, "<audit_dir>/")),
                f"{run_id} has invalid log_ref")
        counts = counters(run.get("counts", {}))
        attributed_outcomes(run.get("acc_outcomes", {}), ACC)
        attributed_outcomes(run.get("demand_outcomes", {}), CONTRACT)
        require(not (run["result"] == "PASS" and counts.get("executed") == 0), f"{run_id}: EMPTY_RUN marked PASS")
        assertions = run.get("assertions", [])
        require(isinstance(assertions, list) and all(isinstance(a, dict) for a in assertions), f"{run_id} has invalid assertions")
        require(not (run["result"] == "PASS" and (counts.get("failed", 0) > 0 or
                    any(a.get("pass") is False for a in assertions))), f"{run_id}: failing evidence marked PASS")
    paths = set()
    for asset in manifest["assets"]:
        path = asset.get("path")
        require(registered_path(path) and path not in paths, f"invalid or duplicate asset path {path}")
        paths.add(path)
        require(asset.get("kind") in ("screenshot", "exported_file"), f"invalid asset kind for {path}")
        require(type(asset.get("size_bytes")) is int and 0 <= asset["size_bytes"] <= ASSET_LIMIT,
                f"asset exceeds budget or has invalid size: {path}")
        require(DIGEST.fullmatch(str(asset.get("sha256"))) is not None, f"invalid sha256 for {path}")
        require(strings(asset.get("linked_assertions", [])), f"invalid linked assertions for {path}")
        require("acc_id" not in asset or ACC.fullmatch(str(asset["acc_id"])) is not None, f"invalid ACC for {path}")
        require("run_id" not in asset or asset["run_id"] in run_ids, f"invalid run binding for {path}")
    accs = set()
    for item in manifest["acc_items"]:
        acc = item.get("acc_id")
        require(ACC.fullmatch(str(acc)) is not None and acc not in accs, f"invalid or duplicate ACC item {acc}")
        accs.add(acc)
        require(item.get("tier") in ("HUMAN_REQUIRED", "AUTO_BACKED"), f"invalid tier for {acc}")
        require(item.get("freshness") in ("FRESH", "REUSED", "STALE", "MISSING"), f"invalid freshness for {acc}")
        require(item.get("automation_result") in ("PASS", "FAIL", "STALE", "UNVERIFIED"), f"invalid automation result for {acc}")
        require(item.get("last_human_signoff") is None or isinstance(item["last_human_signoff"], str),
                f"invalid last_human_signoff for {acc}")
        require(strings(item.get("refs", [])) and strings(item.get("watch", [])) and strings(item.get("run_ids", [])),
                f"invalid item mapping for {acc}")
        require(isinstance(item.get("row", ""), str), f"invalid archived row for {acc}")
    if "test_runs" in manifest:
        tr_list = manifest["test_runs"]
        require(isinstance(tr_list, list) and all(isinstance(r, dict) for r in tr_list), "invalid test_runs")
        for rec in tr_list:
            require(isinstance(rec.get("path"), str) and is_test_run_path(rec["path"]),
                    f"invalid test_run path {rec.get('path')}")
            require(isinstance(rec.get("run_id"), str) and bool(rec["run_id"]), "invalid test_run run_id")
            require(SHA.fullmatch(str(rec.get("candidate_sha"))) is not None, "invalid test_run candidate_sha")
            require(rec.get("exec_result") in RUN_EXEC_RESULTS, "invalid test_run exec_result")
            require(rec.get("analysis_verdict") in RUN_VERDICTS, "invalid test_run analysis_verdict")


def read_manifest(snapshot: Snapshot) -> dict | None:
    data = snapshot.read(MANIFEST)
    if data is None:
        return None
    manifest = json_object(data, MANIFEST)
    validate_manifest(manifest)
    return manifest


def asset_placeholder(snapshot: Snapshot, path: str) -> bool:
    return path == ASSET_PLACEHOLDER and snapshot.safe_asset(path) and snapshot.asset_size(path) == 0


def validate_assets(snapshot: Snapshot, manifest: dict | None) -> None:
    assets = {asset["path"]: asset for asset in (manifest or {}).get("assets", [])}
    files = {path for path in snapshot.files(ASSET_DIR) if not asset_placeholder(snapshot, path)}
    for path in sorted(files | assets.keys()):
        if not registered_path(path) or not snapshot.safe_asset(path):
            raise EvidenceError(f"Missing, executable, or unsafe asset: {path}")
        if not 0 <= snapshot.asset_size(path) <= ASSET_LIMIT:
            raise EvidenceError(f"Missing or oversized acceptance asset: {path}")
        data = snapshot.read(path)
        if data is None or len(data) > ASSET_LIMIT:
            raise EvidenceError(f"Missing or oversized acceptance asset: {path}")
        asset = assets.get(path)
        if not valid_asset_bytes(path, data, asset["kind"] if asset else ""):
            raise EvidenceError(f"Invalid acceptance image header: {path}")
        if not asset:
            raise EvidenceError(f"Unregistered acceptance asset: {path}")
        if len(data) != asset["size_bytes"] or sha256(data) != asset["sha256"]:
            raise EvidenceError(f"Asset integrity mismatch: {path}")


def frozen_acceptance(text: str, manifest: dict | None) -> tuple:
    _, rows = initial_item_rows(text, manifest or {})
    return (
        tuple(normalized_prose(re.sub(r"<!--.*?-->", "", section(text, number), flags=re.S))
              for number in (2, 3, 8)),
        {acc: criteria_digest(text, row) for acc, row in rows.items()},
    )


def frozen_legacy_acceptance(text: str) -> tuple[str, str]:
    """Remove the fields a human may fill after freezing a legacy candidate."""
    front = FRONTMATTER.match(text)
    header = front[2] if front else ""
    editable = r"(?m)^(?:candidate_sha|acceptance_status|status|updated_at|signed_at|signed_off_at):.*(?:\n|$)"
    body = text[front.end():] if front else text
    content = []
    owner = None
    for line, hidden in markdown_lines(body):
        if not hidden and re.match(r"^ {0,3}##[ \t]", line):
            heading = SECTION_HEADING.match(line)
            owner = int(heading[1]) if heading else None
            content.append(line)
            continue
        if owner == 9:
            continue
        if (owner == 8 and re.search(r"\bdefer(?:red|ral|ring)?\b|延后|延期|推迟", line, flags=re.I)
                and (CONTRACT.search(line) or re.search(r"\bBATCH-\d{2}\b", line))):
            continue
        row = Row.parse(line) if owner == 4 and not hidden else None
        content.append("|".join(cell.strip() for cell in ["", *row.cells[:3], *row.cells[5:]]) + "\n" if row else line)
    return normalized_prose(re.sub(editable, "", header)), normalized_prose("".join(content))


def check_human_binding(root: Path, text: str, row: Row, candidate: str, required: bool) -> None:
    bindings = list(BIND.finditer(row.line))
    if not bindings and not required:
        return
    if (len(bindings) != 1 or recorded_commit(root, bindings[0][1]) != candidate
            or bindings[0][2] != criteria_digest(text, row)):
        raise EvidenceError(f"{row.acc}: human PASS is missing, stale, or bound to different criteria")


def managed_release(snapshot: Snapshot, text: str, candidate_text: str) -> bool:
    def has_markers(document: str) -> bool:
        return "HARNESS:SLOT:" in document or bool(re.search(r"<!--\s*human_bind\s*:", document))

    if has_markers(text) or has_markers(candidate_text) or snapshot.read(MANIFEST) is not None:
        return True
    # Inspect the release's ancestry, including merge-only changes and history before A.
    history = ("log", "--root", "--full-history", "-m", "-1", "--format=%H")
    for args in (("--diff-filter=A", snapshot.ref, "--", MANIFEST),
                 ("--text", "--no-textconv", "--no-renames", "-GHARNESS:SLOT:|human_bind[[:space:]]*:",
                  snapshot.ref, "--", DOC)):
        result = git(snapshot.root, *history, *args)
        if result is None:
            raise EvidenceError("Cannot determine whether this release used managed acceptance")
        if result:
            return True
    if (git(snapshot.root, "rev-parse", "--is-shallow-repository") or b"").strip() == b"true":
        raise EvidenceError("Full Git ancestry is required to verify a slotless release")
    return False


def verify_release(snapshot: Snapshot, candidate: str, text: str, manifest: dict | None) -> None:
    root = snapshot.root
    rows = human_rows(text)
    bound = sum(len(BIND.findall(row.line)) for row in rows.values())
    if bound != len(re.findall(r"<!--\s*human_bind\s*:", text)):
        raise EvidenceError("Malformed or misplaced human_bind marker")
    candidate_snapshot = Snapshot(root, candidate)
    candidate_text = candidate_snapshot.text(DOC)
    managed = managed_release(snapshot, text, candidate_text)
    if managed and manifest is None:
        raise EvidenceError(f"{MANIFEST} is required for a managed release")
    if managed:
        candidate_manifest = read_manifest(candidate_snapshot)
        if frozen_acceptance(text, manifest) != frozen_acceptance(candidate_text, candidate_manifest):
            raise EvidenceError("Frozen acceptance scope, procedure, criteria, or risks changed after candidate A")
    elif frozen_legacy_acceptance(text) != frozen_legacy_acceptance(candidate_text):
        raise EvidenceError("Frozen legacy acceptance content changed after candidate A")
    for row in rows.values():
        check_human_binding(root, text, row, candidate, managed)
    validate_assets(snapshot, manifest)

    package_env = (manifest or {}).get("target_env", {})
    caller_env = env_hint()
    changes: dict[str, set[str]] = {}

    def freshness_in_release(run: dict) -> str:
        for target in (package_env, caller_env):
            state, _ = run_freshness(root, run, candidate, True, target, changes)
            if state == "STALE":
                return state
        return state

    runs = (manifest or {}).get("consumed_runs", [])
    packaged_runners = {runner_key(run): run for run in runs}
    live = latest_runs(root, candidate, manifest or {}, None, [])
    for run in live:
        if version_freshness(root, run, candidate, changes)[0] == "STALE":
            continue
        run["freshness"] = freshness_in_release(run)
        packaged = packaged_runners.get(runner_key(run))
        if run["result"] == "FAIL" or (packaged and not considered_passing(run)):
            raise EvidenceError(f"Latest applicable release run is failing, stale, or unverified: {run['id']}")
        if packaged and any(attributed_passes(packaged, pattern) - attributed_passes(run, pattern)
                            for pattern in (ACC, CONTRACT)):
            raise EvidenceError(f"Latest applicable release run lost packaged coverage: {run['id']}")

    automatic = {match[0] for line in section(text, 4).splitlines()
                 if "打回人工重测" in line and (match := ACC.search(line))}
    if manifest is None:
        if automatic or re.search(r"(?m)^\|.*ACC-\d{3}.*\bAUTO_BACKED\b", section(text, 4)):
            raise EvidenceError(f"{MANIFEST} is required for acceptance assets or AUTO_BACKED items")
        return
    if recorded_commit(root, manifest["candidate_sha"]) != candidate:
        raise EvidenceError("Manifest candidate_sha must resolve to the signed candidate")
    if (manifest["gate_state"] == "BLOCKED" or any(manifest.get(key) for key in
            ("stale_or_missing_runs", "oversized_assets", "asset_blockers"))):
        raise EvidenceError("Manifest contains release blockers")
    if not manifest["consumed_runs"]:
        raise EvidenceError("Manifest contains no executed evidence")
    if sync_text(text, manifest) != text:
        raise EvidenceError("Slot-Sync drift in release acceptance document")
    live_test_runs = collect_test_runs(root, snapshot, candidate, [])
    if manifest.get("test_runs", []) != live_test_runs:
        raise EvidenceError("Manifest test_runs differs from release snapshot docs/test/runs/*.md; re-run harness_acceptance.py build --apply")
    for rec in live_test_runs:
        if rec["exec_result"] == "fail" or rec["analysis_verdict"] != "verified":
            raise EvidenceError(
                f"Release blocked by failing or unverified test run record: {rec['path']} "
                f"(exec={rec['exec_result']}, verdict={rec['analysis_verdict']})"
            )
    for run in runs:
        old = recorded_commit(root, run["verified_sha"])
        if not old or not considered_passing(run):
            raise EvidenceError(f"Invalid, failing, or stale release run: {run['id']}")
        freshness = freshness_in_release({**run, "verified_sha": old})
        if run["freshness"] != freshness:
            raise EvidenceError(f"Incorrect release freshness for {run['id']}: expected {freshness}")
    items = {item["acc_id"]: item for item in manifest["acc_items"]}
    if set(items) != set(rows) | automatic or not set(ACC.findall(section(text, 3))) <= items.keys():
        raise EvidenceError("Acceptance items differ between §3/§4 and the manifest")
    blocked = retests(text)
    for acc, item in items.items():
        human = item["tier"] == "HUMAN_REQUIRED"
        row = rows.get(acc) if human else Row.parse(item.get("row", ""))
        if not row or row.acc != acc or criteria_digest(text, row) != item.get("criteria_sha256"):
            raise EvidenceError(f"{acc}: missing or changed acceptance criteria")
        refs, watch, always = item_context(text, row)
        if refs != item.get("refs", []) or watch != item.get("watch", []):
            raise EvidenceError(f"{acc}: acceptance reference or watch changed")
        if human:
            if not row.signed:
                raise EvidenceError(f"{acc}: human PASS is missing")
        else:
            actual_freshness, actual, supporting = automation_for(acc, refs, runs)
            if (acc not in automatic or acc in rows or acc in blocked or always or actual != "PASS"
                    or item["automation_result"] != actual or item["freshness"] != actual_freshness
                    or set(item.get("run_ids", [])) != set(supporting)
                    or automation_for(acc, refs, live)[1] != "PASS"
                    or not valid_signoff(root, item["last_human_signoff"], candidate, row,
                                         criteria_digest(text, row), refs, watch)):
                raise EvidenceError(f"{acc}: AUTO_BACKED lacks current PASS or valid last_human_signoff")


def build(root: Path, text: str, candidate: str, previous: dict, baseline: str | None,
          audit: Path | None) -> tuple[dict, str, dict[str, bytes]]:
    clean = candidate_clean(root, candidate)
    warnings = []
    runs = latest_runs(root, candidate, previous, audit, warnings)
    changes = {}
    env = env_hint()
    stale_or_missing = []
    for run in runs:
        freshness, note = run_freshness(root, run, candidate, clean, env, changes)
        run["freshness"] = freshness
        run.pop("reuse_note", None)
        if note:
            run["reuse_note"] = note
        if not considered_passing(run):
            script, args = runner_key(run)
            stale_or_missing.append(f"{' '.join((script, *args))} — {run.get('issue') or (run['result'] if run['result'] != 'PASS' else freshness)}")
    if not runs:
        stale_or_missing.append("无绑定候选版本的验证运行")
    for line in Snapshot(root).text("docs/TASK_SEQUENCE.md").splitlines():
        if re.match(r"^\|\s*`?BATCH-\d{2}`?\s*\|\s*`?done\b", line):
            for path in re.findall(r"script/logs/[\w.-]+\.(?:log|meta\.json|summary\.json)", line):
                if not any(considered_passing(run) and log_matches(run, path) for run in runs):
                    stale_or_missing.append(f"{path} — 缺少通过的批次证据")
    assets, oversized, asset_blockers, contents = gather_assets(root, runs, previous, warnings)
    test_runs = collect_test_runs(root, Snapshot(root), candidate, warnings)
    for rec in test_runs:
        if rec["exec_result"] == "fail" or rec["analysis_verdict"] != "verified":
            stale_or_missing.append(
                f"{rec['path']} — 测后分析未完成或执行失败 (exec={rec['exec_result']}, verdict={rec['analysis_verdict']})"
            )
    text, items, _reset = reconcile_items(root, text, candidate, previous, runs, baseline)
    fm = frontmatter(text)
    manifest = {
        "schema_version": "1.0",
        "project": fm.get("title") or root.name,
        "version": fm.get("version", ""),
        "candidate_sha": candidate,
        "target_env": {key: value for key, value in env.items() if value},
        "generated_at": "",
        "gate_state": "BLOCKED" if stale_or_missing or oversized or asset_blockers or not clean else
                      "SIGNED_OFF" if fm.get("acceptance_status") == "signed_off" else "PENDING_SIGNOFF",
        "coverage": coverage_for(root, runs, items),
    }
    if baseline:
        manifest["baseline_tag"] = baseline
    risks = [re.sub(r"^\s*(?:[-*]|\d+\.)\s*", "", line).strip()
             for line in re.sub(r"<!--.*?-->", "", section(text, 8), flags=re.S).splitlines()]
    for key, values in (
        ("stale_or_missing_runs", stale_or_missing), ("oversized_assets", oversized),
        ("asset_blockers", asset_blockers), ("warnings", warnings),
        ("unverified_risks", [risk for risk in risks if risk and risk != "---"]),
    ):
        if values:
            manifest[key] = list(dict.fromkeys(values))
    manifest.update(consumed_runs=runs, assets=assets, acc_items=items)
    if test_runs:
        manifest["test_runs"] = test_runs
    if {**previous, "generated_at": ""} == manifest and previous.get("generated_at"):
        manifest["generated_at"] = previous["generated_at"]
    else:
        manifest["generated_at"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    validate_manifest(manifest)
    return manifest, sync_text(text, manifest), contents


def encode_manifest(manifest: dict) -> bytes:
    lines = ["{"]
    for key, value in manifest.items():
        prefix = f"  {json.dumps(key)}: "
        if key in {"consumed_runs", "assets", "acc_items", "test_runs"} and value:
            lines.append(prefix + "[")
            for row in value:
                if key == "consumed_runs":
                    lines.append("    {")
                    for entry, data in row.items():
                        lines.append(f"      {json.dumps(entry)}: {json.dumps(data, ensure_ascii=False)},")
                    lines[-1] = lines[-1].removesuffix(",")
                    lines.append("    },")
                else:
                    lines.append("    " + json.dumps(row, ensure_ascii=False) + ",")
            lines[-1] = lines[-1].removesuffix(",")
            lines.append("  ],")
        else:
            lines.append(prefix + json.dumps(value, ensure_ascii=False) + ",")
    lines[-1] = lines[-1].removesuffix(",")
    return ("\n".join([*lines, "}"]) + "\n").encode("utf-8")


def atomic_write(root: Path, rel: str, data: bytes) -> None:
    path = root / rel
    if path.resolve() != path:
        raise EvidenceError(f"Refusing to write through a symlink: {rel}")
    if path.is_file() and path.read_bytes() == data and not (
        rel.startswith(ASSET_DIR) and path.stat().st_mode & 0o111
    ):
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            stream.write(data)
            stream.close()
            tmp.chmod(0o644)
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    if Path(__file__).with_name("harness_common.py").is_file():
        from harness_common import forward_v3
        forwarded = forward_v3(argv, "acceptance")
        if forwarded is not None:
            return forwarded
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    build_parser = sub.add_parser("build")
    build_parser.add_argument("--candidate-ref", default="HEAD")
    build_parser.add_argument("--baseline-tag")
    build_parser.add_argument("--audit-report", type=Path)
    sync_parser = sub.add_parser("sync-doc")
    for command in (build_parser, sync_parser):
        command.add_argument("--workspace", default=".", type=Path)
        command.add_argument("--json", action="store_true")
        mode = command.add_mutually_exclusive_group(required=command is sync_parser)
        mode.add_argument("--apply", action="store_true")
        mode.add_argument("--check", action="store_true")
    init_run_parser = sub.add_parser("init-run", help="Create a docs/test/runs/*.md draft from a .meta.json log.")
    init_run_parser.add_argument("--workspace", default=".", type=Path)
    init_run_parser.add_argument("--meta", required=True, help="Path to script/logs/*.meta.json.")
    init_run_parser.add_argument("--scope", required=True, help="Domain or test scope name (e.g. auth, smoke).")
    init_run_parser.add_argument("--batch", default="", help="Batch ID (defaults to TASK_SEQUENCE active_batch).")
    init_run_parser.add_argument("--tasks", default="", help="Comma-separated docs/test/tasks/*.md paths.")
    init_run_parser.add_argument("--output", default="", help="Optional explicit output path under docs/test/runs/.")
    init_run_parser.add_argument("--force", action="store_true", help="Overwrite target run file if it exists.")
    init_run_parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    root = args.workspace.resolve()
    try:
        if args.command == "init-run":
            info = init_run_record(
                root=root,
                meta_arg=args.meta,
                scope=args.scope,
                batch=args.batch,
                tasks_raw=args.tasks,
                output=args.output,
                force=args.force,
            )
            if args.json:
                print(json.dumps(info, ensure_ascii=False))
            else:
                print(f"[harness_acceptance] Created run record: {info['run_record']} (exec={info['exec_result']}, verdict={info['analysis_verdict']})")
            return 0
        snapshot = Snapshot(root)
        text = snapshot.text(DOC)
        slots(text, required=True)
        previous = read_manifest(snapshot)
        drift = []
        if args.command == "sync-doc":
            if previous is None:
                raise EvidenceError(f"Missing {MANIFEST}")
            manifest = previous
            validate_assets(snapshot, manifest)
            rendered = sync_text(text, manifest)
        else:
            candidate = commit(root, args.candidate_ref)
            if not candidate:
                raise EvidenceError(f"Candidate ref does not resolve: {args.candidate_ref}")
            manifest, rendered, assets = build(root, text, candidate, previous or {}, args.baseline_tag, args.audit_report)
            encoded = encode_manifest(manifest)
            orphaned = {path for path in snapshot.files(ASSET_DIR) - assets.keys()
                        if not asset_placeholder(snapshot, path)}
            if snapshot.read(MANIFEST) != encoded:
                drift.append(MANIFEST)
            drift.extend(sorted(path for path, data in assets.items()
                                if not snapshot.safe_asset(path) or snapshot.read(path) != data))
            drift.extend(sorted(orphaned))
            if args.apply:
                if (root / ASSET_DIR).resolve() != (root / ASSET_DIR):
                    raise EvidenceError("Acceptance asset directory is a symlink")
                for path, data in assets.items():
                    atomic_write(root, path, data)
                for path in sorted(orphaned):
                    (root / path).unlink()
                atomic_write(root, MANIFEST, encoded)
        if rendered != text:
            drift.append(DOC)
            if args.apply:
                atomic_write(root, DOC, rendered.encode("utf-8"))
        if args.json:
            print(json.dumps({**manifest, **({"drift": drift} if args.check else {})}, ensure_ascii=False))
        else:
            print(f"[harness_acceptance] {manifest['gate_state']} candidate={manifest['candidate_sha'][:12]}")
            for line in manifest.get("stale_or_missing_runs", []) + manifest.get("asset_blockers", []):
                print(f"  BLOCKED: {line}")
            for warning in manifest.get("warnings", []):
                print(f"  WARN: {warning}")
        if args.check and drift:
            print(f"[harness_acceptance] Slot-Sync or build drift: {', '.join(drift)}", file=sys.stderr)
            return 1
        return 0
    except (OSError, ValueError, TypeError, KeyError) as error:
        print(f"[harness_acceptance] {error}", file=sys.stderr)
        return 1



V3_DOC = "harness/ACCEPTANCE.md"
V3_MANIFEST = "harness/evidence/manifest.json"
V3_ASSETS = "harness/assets/acceptance/"
V3_RUNS = "harness/test/runs/"


def v3_run_path(path):
    return bool(re.fullmatch(r"harness/test/runs/[A-Za-z0-9][A-Za-z0-9._-]*\.md", path))


def validate_v3_run(path, text):
    import harness_common as common
    import harness_lint as lint

    record = common.run_evidence(text)
    fm = frontmatter(text)
    report = lint.LintResult()
    lint.validate_test_run_doc(path, text, report)
    if report.errors:
        raise EvidenceError("; ".join(report.errors))
    for key in ("run_id", "build_id", "spec_rev", "scope"):
        if record.get(key) != fm.get(key):
            raise EvidenceError(f"{path}: {key} does not match packaged evidence")
    if (not re.fullmatch(r"run-[a-f0-9]{32}", fm["run_id"])
            or not re.fullmatch(r"build-[a-f0-9]{64}", fm["build_id"])
            or not DIGEST.fullmatch(fm["spec_rev"])
            or not DIGEST.fullmatch(record.get("summary_sha256", ""))
            or not DIGEST.fullmatch(record.get("meta_sha256", ""))):
        raise EvidenceError(f"{path}: invalid run binding or evidence digest")
    if type(record.get("exit")) is not int or record["exit"] not in (0, 1, 2, 3):
        raise EvidenceError(f"{path}: invalid four-code result")
    expected_exec = {0: "pass", 1: "fail", 2: "fail", 3: "partial"}[record["exit"]]
    if expected_exec != fm.get("exec_result"):
        raise EvidenceError(f"{path}: execution result differs from evidence")
    assertions = record.get("assertions")
    if not isinstance(assertions, list):
        raise EvidenceError(f"{path}: missing assertions")
    for item in assertions:
        if (not isinstance(item, dict) or item.get("scope") != fm["scope"]
                or not common.standard.REF.fullmatch(item.get("standard", ""))
                or not common.standard.KEY.fullmatch(item.get("case", ""))
                or not isinstance(item.get("assertion"), str) or not item["assertion"].strip()
                or item.get("outcome") not in {"pass", "fail", "skip", "flaky"}):
            raise EvidenceError(f"{path}: malformed case attribution")
    if fm["analysis_verdict"] == "verified":
        analysis = section(text, 3)
        points = re.findall(r"(?m)^\s*([1-4])[.)]\s+.+$", analysis)
        if points != ["1", "2", "3", "4"] or record["exit"] != 0 or not assertions:
            raise EvidenceError(f"{path}: verified requires all four analysis answers and passing evidence")
    return fm, record


def init_v3_run(root, args):
    import harness_common as common
    from harness_check import LOGS, read_local_run
    from harness_scaffold import capability_files, plan_files, publish_files
    from harness_slice import batch_for

    snapshot = common.Snapshot(root)
    config = common.load_config(snapshot)
    meta = (root / args.meta).resolve()
    if meta.parent != root / LOGS or not meta.name.endswith(".meta.json"):
        raise EvidenceError(f"--meta must be a check .meta.json in {LOGS}")
    run_id = meta.name.removesuffix(".meta.json")
    metadata, summary = read_local_run(snapshot, run_id)
    if args.scope != summary["scope"]:
        raise EvidenceError("--scope must equal the check's versioned scope")
    if not summary["build_id"] or not summary["spec_rev"]:
        raise EvidenceError("Cannot package a run without a build and frozen scope")
    batch = args.batch
    if batch or config["mode"] == "full":
        actual = batch_for(snapshot.text(common.SEQUENCE), metadata["slice"])["批次"]
        if batch and batch != actual:
            raise EvidenceError("Explicit batch does not match the executed slice")
        batch = actual
    tasks = [item.strip() for item in args.tasks.split(",") if item.strip()]
    for task in tasks:
        if not task.startswith("harness/test/tasks/") or not snapshot.read(task):
            raise EvidenceError(f"Invalid task card {task}")
    if Path(args.output).is_absolute():
        try:
            args.output = Path(args.output).relative_to(root).as_posix()
        except ValueError:
            raise EvidenceError("Run output must stay under harness/test/runs/") from None
    target = args.output or V3_RUNS + run_id + ".md"
    if not v3_run_path(target) or Path(target).name in IGNORED_SUBDOC_NAMES:
        raise EvidenceError("Run output must stay under harness/test/runs/")
    for path in snapshot.files():
        if v3_run_path(path) and Path(path).name not in IGNORED_SUBDOC_NAMES:
            current = frontmatter(snapshot.text(path))
            if current.get("run_id") == run_id:
                return {"run_id": run_id, "run_record": path, "analysis_verdict": current["analysis_verdict"],
                        "exec_result": current["exec_result"], "created": False}
    if snapshot.mode(target):
        raise EvidenceError(f"Run output conflict: {target}")
    files, dirs = {}, set()
    template = snapshot.optional(V3_RUNS + "_template.md")
    enable_test = "test" not in config["enabled_capabilities"]
    if enable_test:
        files, dirs = capability_files(config, ["test"])
        template = files[V3_RUNS + "_template.md"][0]
        config["enabled_capabilities"] = sorted([*config["enabled_capabilities"], "test"])
    if template is None:
        raise EvidenceError("Missing run card template")
    head = commit(root, "HEAD") or "uncommitted"
    exec_result = {0: "pass", 1: "fail", 2: "fail", 3: "partial"}[summary["exit"]]
    text = template.decode()
    for key, value in {"RUN_ID": run_id, "SHORT_SHA": head, "BUILD_ID": summary["build_id"],
                       "SPEC_REV": summary["spec_rev"], "META_BASENAME": meta.name,
                       "DATE": dt.date.today().isoformat()}.items():
        text = text.replace("{{" + key + "}}", value)
    text = set_frontmatter(text, scope=args.scope, batch=batch, exec_result=exec_result)
    text = re.sub(r"(?m)^task_files:.*$", lambda _: "task_files: " + json.dumps(tasks), text)
    record = {key: summary[key] for key in ("run_id", "build_id", "spec_rev", "scope", "slice", "exit",
                                             "assertions", "meta_sha256")}
    record["summary_sha256"] = sha256(snapshot.read(f"{LOGS}/{run_id}.summary.json"))
    evidence = common.json_cell(record).replace("-->", "--\\u003e")
    text = text.rstrip() + "\n\n<!-- HARNESS:RUN " + evidence + " -->\n"
    validate_v3_run(target, text)
    files[target] = (text.encode(), False)
    replacements = {}
    if enable_test:
        files[common.CONFIG] = (common.standard.canonical_json(config) + b"\n", False)
        replacements[common.CONFIG] = snapshot.read(common.CONFIG)
    plan, conflicts = plan_files(root, files, dirs, replacements)
    if conflicts:
        raise EvidenceError(str(conflicts))
    publish_files(root, files, dirs, plan, last=(common.CONFIG,), replacements=replacements)
    return {"run_id": run_id, "run_record": target, "analysis_verdict": "pending_analysis",
            "exec_result": exec_result, "created": True}


def v3_assets(snapshot):
    import harness_common as common

    assets = []
    for path in snapshot.files():
        if not path.startswith(V3_ASSETS):
            continue
        if path == V3_ASSETS + ".gitkeep" and snapshot.read(path) == b"":
            continue
        if not all(SAFE_NAME.fullmatch(part) for part in path[len(V3_ASSETS):].split("/")):
            raise EvidenceError(f"Invalid acceptance asset path {path}")
        data = snapshot.read(path)
        if (Path(path).suffix.lower() not in EXTENSIONS or snapshot.mode(path) != "100644"
                or len(data) > ASSET_LIMIT or not valid_asset_bytes(path, data)):
            raise EvidenceError(f"Invalid acceptance asset {path}")
        assets.append({"path": path, "size_bytes": len(data), "sha256": common.standard.sha256(data)})
    return assets


def v3_package(candidate, evidence, *, candidate_sha, audit=None, baseline=None):
    import harness_common as common
    from harness_lint import task_rows
    from harness_slice import state

    config = common.load_config(candidate)
    text = evidence.text(V3_DOC)
    document_rows = human_rows(text)
    items = {acc: criteria_digest(text, row) for acc, row in sorted(document_rows.items())}
    scopes, slice_map, denominator = {}, {}, {}
    sequence = candidate.text(common.SEQUENCE)
    slices, _ = state(sequence)
    for _, row in slices:
        if row["状态"] not in {"RUNNING", "DONE"}:
            continue
        scope = row["范围"]
        revision, cases = common.frozen_scope(candidate, scope)
        if revision != row["spec_rev"]:
            raise EvidenceError(f"{row['切片']}: candidate binding drift")
        slice_map[row["切片"]] = scope
        scopes[scope] = revision
        for case in cases:
            denominator[(scope, case["ref"], case["case"])] = case
    build_id = common.compute_build_id(candidate, config.get("build_inputs", ["**"]))
    tasks = task_rows(candidate)
    mapped = {(row["范围"], row["条款"], row["case"]) for row in tasks.values()} & denominator.keys()
    task_ids = {(row["切片"], row["范围"], row["条款"], row["case"]): set() for row in tasks.values()}
    for task, row in tasks.items():
        task_ids[(row["切片"], row["范围"], row["条款"], row["case"])].add(task)
    runs, executed, failed, passed = {}, set(), set(), set()
    acc_by_case = {}
    blockers = []
    for path in evidence.files():
        if not v3_run_path(path) or Path(path).name in IGNORED_SUBDOC_NAMES:
            continue
        raw = evidence.read(path)
        if b"HARNESS:RUN " not in raw:
            continue
        fm, data = validate_v3_run(path, raw.decode())
        if (data["build_id"] != build_id or scopes.get(data["scope"]) != data["spec_rev"]
                or slice_map.get(data["slice"]) != data["scope"]):
            continue
        if data["run_id"] in runs:
            raise EvidenceError(f"Duplicate run_id {data['run_id']}")
        runs[data["run_id"]] = {"run_id": data["run_id"], "path": path, "sha256": sha256(raw),
                                "build_id": data["build_id"], "spec_rev": data["spec_rev"],
                                "analysis": fm["analysis_verdict"], "scope": data["scope"]}
        if data["exit"] != 0 or fm["analysis_verdict"] != "verified":
            blockers.append(f"{data['run_id']} lacks passing verified analysis")
        for assertion in data["assertions"]:
            key = tuple(assertion[field] for field in ("scope", "standard", "case"))
            if key not in denominator:
                raise EvidenceError(f"{path}: assertion outside the frozen denominator")
            allowed_tasks = task_ids.get((data["slice"], *key), set())
            task = assertion.get("task")
            if task is not None and task not in allowed_tasks:
                raise EvidenceError(f"{path}: assertion references nonexistent or unrelated TST {task}")
            if assertion["outcome"] != "skip":
                executed.add(key)
            if assertion["outcome"] != "pass":
                failed.add(key)
            elif data["exit"] == 0 and fm["analysis_verdict"] == "verified":
                passed.add(key)
            acc = assertion.get("acceptance")
            if acc:
                if acc not in document_rows:
                    raise EvidenceError(f"{path}: unknown acceptance item {acc}")
                acc_by_case.setdefault(key, set()).add(acc)
    passed -= failed
    case_rows = []
    for key, case in sorted(denominator.items()):
        scope, ref, name = key
        acc_ids = sorted(acc_by_case.get(key, ()))
        case_rows.append({"scope": scope, "ref": ref, "case": name, "criterion": case["criterion"],
                          "observation": case["observation"], "mapped": key in mapped, "executed": key in executed,
                          "clean_passed": key in passed, "acceptance": acc_ids})
    batch_rows = common.table(sequence, "批次", common.BATCH_COLS, optional=config["mode"] == "lite")
    batch_ids = [row["批次"] for _, row in batch_rows if row["切片"] not in ("", "-")]
    covered = set(batch_ids)
    if config["mode"] == "full":
        if not candidate_sha or not case_rows:
            blockers.append("Missing candidate SHA or frozen denominator")
        if not slices or any(row["状态"] != "DONE" for _, row in slices if row["范围"] in scopes):
            blockers.append("Candidate has unfinished slices")
        test = candidate.text("harness/TEST.md")
        if any(batch in covered for batch in re.findall(r"DEFERRED\(\s*(BATCH-\d{2})(?=\s*[:：)])",
                                                        re.sub(r"`[^\n`]+`", "", test))):
            blockers.append("Covered batch has a pending deferral")
        for _, row in batch_rows:
            batch = row["批次"]
            if batch not in covered:
                continue
            if row["风险"] not in {"LOW", "MEDIUM", "HIGH"} or row["状态"] != "DONE":
                blockers.append(f"{batch} requires a risk grade and completed batch state")
            if row["风险"] == "HIGH" and (not audit or batch not in audit["batches"]):
                blockers.append(f"{batch} requires independent G4 evidence")
        if not document_rows or any(not entry["acceptance"] for entry in case_rows):
            blockers.append("Each fixed case requires an acceptance mapping")
        if not case_rows or len(passed) != len(case_rows) or mapped != denominator.keys():
            blockers.append("Fixed denominator lacks mapped, clean passing evidence")
    return {"schema_version": 3, "candidate_sha": candidate_sha, "build_id": build_id, "spec_revs": scopes,
            "criteria_digest": common.standard.sha256(common.standard.canonical_json(
                [[key, denominator[key]] for key in sorted(denominator)])),
            "human_criteria": items, "cases": case_rows, "batches": batch_ids, "audit": audit, "baseline_sha": baseline,
            "runs": sorted(runs.values(), key=lambda run: run["run_id"]), "assets": v3_assets(evidence),
            "coverage": {"denominator": len(denominator), "mapped": len(mapped), "executed": len(executed),
                         "clean_passed": len(passed)},
            "blockers": blockers, "gate_state": "BLOCKED" if blockers else "READY_FOR_HUMAN_SIGNOFF"}


def render_v3_acceptance(text, package, *, prepare=True):
    counts = package["coverage"]
    total = counts["denominator"]
    candidate = package["candidate_sha"]
    rows = human_rows(text)
    if candidate and prepare:
        updated = {}
        for name, row in rows.items():
            old_bind = BIND.search(row.line)
            digest = package["human_criteria"][name]
            reset = bool(row.signed and (not old_bind or old_bind.groups() != (candidate, digest)))
            updated[name] = row.bound(candidate, digest, reset, False)
        text = edit_human_rows(text, rows, updated)
        text = set_frontmatter(text, candidate_sha=candidate,
                               human_bind=f"sha={candidate} criteria={package['criteria_digest']}")
    signed = sum(bool(item["acceptance"]) and all(rows[name].signed for name in item["acceptance"])
                 for item in package["cases"]) if not prepare else 0
    content = {
        "READINESS": [f"- 候选：{candidate or 'pending'}", f"- 构建：{package['build_id']}",
                      f"- 已映射 {counts['mapped']}/{total} · 已执行 {counts['executed']}/{total} · "
                      f"洁净通过 {counts['clean_passed']}/{total} · 人签 {signed}/{total}",
                      *[f"- 待解决：{blocker}" for blocker in package["blockers"]]],
        "AUTO_BACKED": [],
        "BUSINESS_EVIDENCE": [f"- [{run['run_id']}]({run['path'].removeprefix('harness/')})"
                              for run in package["runs"]],
        "TECH_EVIDENCE": [f"- [{asset['path']}]({asset['path'].removeprefix('harness/')})"
                          for asset in package["assets"]],
        "DEPLOY_EVIDENCE": [],
    }
    lines = text.splitlines(keepends=True)
    for name, (start, end) in sorted(slots(text, required=True).items(), key=lambda entry: entry[1], reverse=True):
        lines[start+1:end] = [line + "\n" for line in content[name]]
    return "".join(lines)


def audit_v3(snapshot, path, candidate_sha, build_id):
    if path is None:
        return None
    path = Path(path)
    if path.is_absolute():
        path = path.relative_to(snapshot.root)
    rel = path.as_posix()
    if not rel.startswith(V3_ASSETS) or path.suffix != ".json":
        raise EvidenceError(f"G4 audit must be a registered JSON asset in {V3_ASSETS}")
    data = json_object(snapshot.read(rel), rel)
    if (data.get("candidate_sha") != candidate_sha or data.get("build_id") != build_id
            or data.get("verdict") != "pass" or not str(data.get("blind_spots", "")).strip()
            or not isinstance(data.get("batches"), list)):
        raise EvidenceError("G4 audit lacks candidate binding, verdict, batches or blind spots")
    return {"path": rel, "batches": sorted(set(data["batches"]))}


def verify_v3_release(snapshot):
    import harness_common as common
    from harness_index import V3_INDEX, render_v3_index

    if common.detect_layout(snapshot) != "full" or snapshot.ref is None:
        raise EvidenceError("Formal A→B release requires a Full Git snapshot")
    manifest = json_object(snapshot.read(V3_MANIFEST), V3_MANIFEST)
    target = commit(snapshot.root, snapshot.ref)
    candidate = recorded_commit(snapshot.root, manifest.get("candidate_sha"))
    parents = common.git_bytes(snapshot.root, "rev-list", "--parents", "-n", "1", target).decode().split()
    if not candidate or parents != [target, candidate]:
        raise EvidenceError("Release B must have exactly one direct parent, candidate A")
    before = common.Snapshot(snapshot.root, candidate)
    if common.detect_layout(before) != "full":
        raise EvidenceError("Candidate A must be Full")
    changed = diff_paths(snapshot.root, candidate, target)
    allowed = {V3_DOC, V3_MANIFEST, V3_INDEX}
    invalid = {path for path in changed if path not in allowed and not path.startswith(V3_ASSETS)
               and not (v3_run_path(path) and Path(path).name not in IGNORED_SUBDOC_NAMES)}
    if invalid:
        raise EvidenceError("Release B changed paths outside the A→B whitelist: " + ", ".join(sorted(invalid)))
    text = snapshot.text(V3_DOC)
    before_doc = before.text(V3_DOC)
    if frozen_acceptance(text, None) != frozen_acceptance(before_doc, None):
        raise EvidenceError("Acceptance procedure, criteria or risks changed after A")
    audit = manifest.get("audit")
    if audit:
        audit = audit_v3(snapshot, audit["path"], candidate, manifest["build_id"])
    baseline = manifest.get("baseline_sha")
    if baseline is not None and (recorded_commit(snapshot.root, baseline) != baseline
                                 or not ancestor(snapshot.root, baseline, candidate)):
        raise EvidenceError("Release baseline is not a candidate ancestor")
    expected = v3_package(before, snapshot, candidate_sha=candidate, audit=audit, baseline=baseline)
    if manifest != expected or expected["blockers"]:
        raise EvidenceError("Release evidence is invalid or incomplete: " + ", ".join(expected["blockers"]))
    if common.compute_build_id(snapshot, common.load_config(snapshot)["build_inputs"]) != expected["build_id"]:
        raise EvidenceError("Release build differs from candidate A")
    fm = frontmatter(text)
    if (fm.get("acceptance_status") != "signed_off" or fm.get("candidate_sha") != candidate
            or fm.get("human_bind") != f"sha={candidate} criteria={expected['criteria_digest']}"
            or not re.search(r"(?m)^\s*-\s*\[[xX]\]\s*\*\*验收通过", section(text, 9))
            or re.search(r"(?m)^\s*-\s*\[[xX]\]\s*\*\*(?:带条件通过|验收不通过)", section(text, 9))):
        raise EvidenceError("Missing candidate-bound final human sign-off")
    signer = re.search(r"(?m)^- \*\*验收人签认\*\*：([^｜\n]+)", section(text, 9))
    if not signer or not signer[1].strip().strip("_"):
        raise EvidenceError("Missing human signer in §9")
    for row in human_rows(text).values():
        check_human_binding(snapshot.root, text, row, candidate, True)
        if not row.signed or "（验收人填写）" in row.cells[3] or not row.cells[3].strip():
            raise EvidenceError(f"{row.acc}: human PASS and actual observation are required")
    expected_index = render_v3_index(snapshot, snapshot.text(V3_INDEX))
    if expected_index != snapshot.read(V3_INDEX):
        raise EvidenceError("Release index is out of sync")
    # Signing can update the human count, but cannot alter any other managed evidence.
    for rendered in (render_v3_acceptance(text, expected, prepare=False),
                     render_v3_acceptance(text, expected, prepare=True)):
        if rendered == text:
            break
    else:
        raise EvidenceError("Release acceptance evidence slots are out of sync")


def acceptance_command(root, args):
    import harness_common as common

    if not common.Snapshot(root).mode(common.CONFIG):
        options = [args.action, "--workspace", str(root)]
        for key in ("as_json", "meta", "scope", "batch", "tasks", "output", "force",
                    "candidate_ref", "baseline_tag", "audit_report", "apply", "check"):
            value = getattr(args, key, None)
            if value:
                flag = "--json" if key == "as_json" else "--" + key.replace("_", "-")
                options += [flag] if value is True else [flag, str(value)]
        return main(options)
    with common.workspace_lock(root, exclusive=args.action == "init-run" or args.apply):
        snapshot = common.Snapshot(root)
        if args.action == "init-run":
            common.emit(init_v3_run(root, args), args.as_json)
            return 0
        config = common.load_config(snapshot)
        if "acceptance" not in config["enabled_capabilities"]:
            raise EvidenceError("Enable acceptance before generating an acceptance report")
        text = snapshot.text(V3_DOC)
        if args.action == "sync-doc":
            manifest = json_object(snapshot.read(V3_MANIFEST), V3_MANIFEST)
            sha = manifest["candidate_sha"]
        else:
            sha = commit(root, args.candidate_ref)
        if config["mode"] == "full" and not sha:
            raise EvidenceError("Full acceptance requires a candidate Git commit")
        candidate = common.Snapshot(root, sha) if sha and config["mode"] == "full" else snapshot
        if config["mode"] == "full" and common.detect_layout(candidate) != "full":
            raise EvidenceError("Candidate A must contain the Full layout")
        if config["mode"] == "full" and frozen_acceptance(text, None) != frozen_acceptance(candidate.text(V3_DOC), None):
            raise EvidenceError("Acceptance criteria or procedure changed after A")
        audit_path = args.audit_report
        if args.action == "sync-doc" and manifest.get("audit"):
            audit_path = manifest["audit"]["path"]
        build_id = common.compute_build_id(candidate, common.load_config(candidate)["build_inputs"])
        audit = audit_v3(snapshot, audit_path, sha, build_id)
        baseline = manifest.get("baseline_sha") if args.action == "sync-doc" else None
        if args.baseline_tag:
            baseline = commit(root, "refs/tags/" + args.baseline_tag.removeprefix("refs/tags/"))
            if not baseline or not sha or not ancestor(root, baseline, sha):
                raise EvidenceError("Baseline tag must resolve to a candidate ancestor")
        package = v3_package(candidate, snapshot, candidate_sha=sha, audit=audit, baseline=baseline)
        if args.action == "sync-doc" and package != manifest:
            raise EvidenceError("Manifest drift; rerun acceptance build")
        rendered = render_v3_acceptance(text, package, prepare=frontmatter(text).get("acceptance_status") != "signed_off")
        encoded = common.standard.canonical_json(package) + b"\n"
        drift = [V3_DOC] if rendered != text else []
        if config["mode"] == "full" and snapshot.optional(V3_MANIFEST) != encoded:
            drift.append(V3_MANIFEST)
        if args.apply:
            common.atomic_bytes(root / V3_DOC, rendered.encode())
            if config["mode"] == "full":
                common.atomic_bytes(root / V3_MANIFEST, encoded)
        common.emit(dict(package, drift=drift), args.as_json)
        return int(bool(args.check and drift))

if __name__ == "__main__":
    raise SystemExit(main())
