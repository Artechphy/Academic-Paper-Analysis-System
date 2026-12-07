#!/usr/bin/env python3
"""Standalone deterministic validator (G1) for Project Harness repositories.

Zero third-party dependencies (runs under `/usr/bin/python3 -I` in hooks,
local `.githooks/pre-commit`, and GitHub Actions CI).

Hardened against Round-1 audit findings (`AUD-001`, `AUD-002`, `AUD-005`,
`AUD-006`, `AUD-007`, `AUD-008`, `AUD-010`).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

REQUIRED_DOCS: dict[str, str] = {
    "ARCHITECTURE.md": "ARCH",
    "REQUIREMENT.md": "REQ",
    "FLOW.md": "FLOW",
    "DESIGN.md": "DESIGN",
    "TASK_SEQUENCE.md": "TASKSEQ",
    "TEST.md": "TEST",
    "DEPLOYMENT.md": "DEPLOY",
    "ACCEPTANCE.md": "ACCEPT",
}

REQUIRED_FRONTMATTER_KEYS: tuple[str, ...] = (
    "doc_id",
    "version",
    "status",
    "owner",
    "depends_on",
    "last_verified_sha",
)

ID_OWNER_MAP: dict[str, tuple[str, str]] = {
    "REQ": ("REQUIREMENT.md", r"\bREQ-\d{3}\b"),
    "UC": ("REQUIREMENT.md", r"\bUC-\d{3}\b"),
    "BR": ("REQUIREMENT.md", r"\bBR-\d{3}\b"),
    "CON": ("REQUIREMENT.md", r"\bCON-\d{3}\b"),
    "NFR": ("REQUIREMENT.md", r"\bNFR-\d{3}\b"),
    "FLOW": ("FLOW.md", r"\bFLOW-\d{3}\b"),
    "MOD": ("DESIGN.md", r"\bMOD-[A-Z0-9]{2,8}\b"),
    "DB": ("DESIGN.md", r"\bDB-\d{3}\b"),
    "API": ("DESIGN.md", r"\bAPI-\d{3}\b"),
    "ADR": ("DESIGN.md", r"\bADR-\d{3}\b"),
    "BATCH": ("TASK_SEQUENCE.md", r"\bBATCH-\d{2}\b"),
    "GH": ("TEST.md", r"\bGH-\d{3}\b"),
    "TST": ("TEST.md", r"\bTST-\d{3}\b"),
    "ACC": ("ACCEPTANCE.md", r"\bACC-\d{3}\b"),
}

DOMAIN_SUBDIR_MAP: dict[str, str] = {
    "REQUIREMENT.md": "requirement",
    "FLOW.md": "flow",
    "DESIGN.md": "design",
    "TEST.md": "test",
    "DEPLOYMENT.md": "deployment",
}
SUBDIR_TO_OWNER_DOC: dict[str, str] = {sub: doc for doc, sub in DOMAIN_SUBDIR_MAP.items()}
IGNORED_SUBDOC_NAMES = {"_template.md", "README.md"}

TEST_RUN_SAFE_RE = re.compile(r"^docs/test/runs/[A-Za-z0-9][A-Za-z0-9._-]*\.md$")
TEST_RUN_META_RE = re.compile(r"^(?:harness/)?script/logs/[A-Za-z0-9._\-]+\.(?:meta|summary)\.json$")
VALID_RUN_EXEC_RESULTS = {"pass", "fail", "partial"}
VALID_RUN_ANALYSIS_VERDICTS = {"pending_analysis", "verified", "goodhart_risk", "needs_audit", "blocked"}
RUN_TEMPLATE_PROMPTS: tuple[str, ...] = (
    "核心写操作是否核验了真实落盘状态与副表不变量？",
    "本次验证依赖了哪些前提（如单用户串行、固定时区、理想网络）？",
    "是否有新增 `skip`/`xfail`/重试掩盖 flaky 或削弱既有断言？",
    "是否有新增 skip/xfail/重试掩盖 flaky 或削弱既有断言？",
)

DEMAND_ID_RE = re.compile(r"\b(?:REQ|UC|BR|CON|NFR|FLOW)-\d{3}\b")
ALWAYS_REQUIRED_PREFIXES = ("UC-", "CON-", "FLOW-")
HIGH_CRITICALITY_RE = re.compile(
    r"(?:\bP0\b|\bCritical\b|\bSecurity\b|\bRBAC\b|\bAuth(?:entication|orization|z|n)?\b|"
    r"\bConsistency\b|\bIntegrity\b|安全|权限|鉴权|越权|数据一致性|强一致|不可抵赖)",
    re.IGNORECASE,
)

FORBIDDEN_NA_REASON_RE = re.compile(
    r"(?:未实现|暂未实现|尚未实现|待实现|还没做|还没写|测试失败|执行失败|跑不通|报错|太慢|暂时跳过|先跳过|暂不测|略过|"
    r"\bnot\s+implemented\b|\bunimplemented\b|\bfailing\b|\bfailed\b|\bbroken\b|\bflaky\b|"
    r"\bskipped\b|\bskip\b|\bignored\b|\bdisabled\b|\btodo\b|\bwip\b|\btbd\b)",
    re.IGNORECASE,
)

PLACEHOLDER_TEXTS = {"", "-", "—", "--", "tbd", "todo", "none", "n/a", "无", "待补充", "待填写"}
HEX_SHA_RE = re.compile(r"^[0-9a-fA-F]{7,40}$")
ALLOWED_SIGNOFF_DIFF_FILES = {
    "docs/ACCEPTANCE.md", "docs/TASK_SEQUENCE.md", "docs/INDEX.md", "README.md", "docs/evidence/manifest.json",
}


def is_allowed_signoff_run_path(path: str) -> bool:
    return bool(TEST_RUN_SAFE_RE.fullmatch(path)) and Path(path).name not in IGNORED_SUBDOC_NAMES

CLOSING_AUDIT_VERDICT_RE = re.compile(r"\b(?:NO_ACTION_NEEDED|BOUNDARY_DOCUMENTED)\b")
REJECTED_AUDIT_MARKERS_RE = re.compile(
    r"(?:\baudit_pending\b|\bpending\b|\bENV_BLOCKED\b|\bINSUFFICIENT_EVIDENCE\b|待审计|待提交)",
    re.IGNORECASE,
)
SCRIPT_LOG_PATH_RE = re.compile(r"(script/logs/[A-Za-z0-9._\-]+\.(?:log|summary\.json|meta\.json))")

SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("github_token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b")),
    ("github_pat", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b")),
    ("openai_like_key", re.compile(r"\bsk-[A-Za-z0-9]{20,}\b")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
)

HOLDOUT_LEAK_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("plugin_data_audit_path", re.compile(r"plugin_data/agy-coder/(?:audits|worktrees)/", re.IGNORECASE)),
    ("abs_audit_vault_path", re.compile(r"(?:/Users/|/home/)[^\s`'\"]+/(?:audits|worktrees|holdout)/", re.IGNORECASE)),
)

COST_TIER_TAG_RE = re.compile(r"@(smoke|core|deep)(?![A-Za-z0-9_-])")


@dataclass
class LintResult:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    checked_docs: list[str] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return len(self.errors) == 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "errors": self.errors,
            "warnings": self.warnings,
            "checked_docs": self.checked_docs,
            "meta": self.meta,
        }


def run_git(workspace: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(workspace), *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def is_git_repo(workspace: Path) -> bool:
    cp = run_git(workspace, ["rev-parse", "--is-inside-work-tree"])
    return cp.returncode == 0 and cp.stdout.strip() == "true"


def resolve_git_commit(workspace: Path, ref: str) -> Optional[str]:
    if not ref or not ref.strip():
        return None
    cp = run_git(workspace, ["rev-parse", "--verify", "--quiet", f"{ref.strip()}^{{commit}}"])
    if cp.returncode == 0:
        out = cp.stdout.strip()
        if HEX_SHA_RE.fullmatch(out):
            return out
    return None


def resolve_git_head(workspace: Path) -> str:
    return resolve_git_commit(workspace, "HEAD") or ""


def is_shallow_clone(workspace: Path) -> bool:
    cp = run_git(workspace, ["rev-parse", "--is-shallow-repository"])
    return cp.returncode == 0 and cp.stdout.strip() == "true"


def parse_frontmatter(text: str) -> tuple[Optional[dict[str, Any]], str]:
    """Parse minimal flat YAML frontmatter without third-party packages."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None, text
    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        return None, text

    data: dict[str, Any] = {}
    for raw in lines[1:end_idx]:
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if ":" not in stripped:
            continue
        key, raw_val = stripped.split(":", 1)
        key = key.strip()
        val = raw_val.strip()
        if val.startswith('"'):
            m_q = re.match(r'^"([^"]*)"(?:\s+#.*)?$', val)
            if m_q:
                data[key] = m_q.group(1)
                continue
        elif val.startswith("'"):
            m_q = re.match(r"^'([^']*)'(?:\s+#.*)?$", val)
            if m_q:
                data[key] = m_q.group(1)
                continue
        elif not val.startswith("[") and " #" in val:
            val = val.split(" #", 1)[0].strip()
        if val.startswith("[") and val.endswith("]"):
            inner = val[1:-1].strip()
            if not inner:
                data[key] = []
            else:
                data[key] = [item.strip().strip("\"'") for item in inner.split(",") if item.strip()]
        elif (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
            data[key] = val[1:-1]
        elif val.lower() in ("true", "false"):
            data[key] = val.lower() == "true"
        elif re.fullmatch(r"-?\d+", val):
            data[key] = int(val)
        else:
            data[key] = val
    body = "\n".join(lines[end_idx + 1 :])
    return data, body


def strip_code_fences(text: str) -> str:
    out: list[str] = []
    fence: Optional[str] = None
    for raw in text.splitlines():
        m = re.match(r"^\s*(`{3,}|~{3,})(.*)$", raw)
        if m:
            token, suffix = m.groups()
            if fence is None:
                fence = token
                continue
            if token[0] == fence[0] and len(token) >= len(fence) and not suffix.strip():
                fence = None
                continue
        if fence is None:
            out.append(raw)
    return "\n".join(out)


def strip_html_comments(text: str) -> str:
    return re.sub(r"<!--.*?-->", "", text, flags=re.S)


def extract_ids(text: str, pattern: str, skip_template_lines: bool = False) -> set[str]:
    clean = strip_html_comments(strip_code_fences(text))
    if skip_template_lines:
        clean = "\n".join(ln for ln in clean.splitlines() if "_template.md" not in ln)
    return set(re.findall(pattern, clean))


def _run_git_bytes(workspace: Path, args: list[str]) -> Optional[bytes]:
    cp = subprocess.run(
        ["git", "-C", str(workspace), *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    return cp.stdout if cp.returncode == 0 else None


def list_docs_markdown_files(
    workspace: Path,
    staged: bool,
    in_git: bool,
    release: Optional[str],
) -> list[str]:
    """List sorted `docs/**/*.md` files in the selected snapshot (excluding evidence/assets)."""
    if release:
        raw = _run_git_bytes(workspace, ["ls-tree", "-r", "-z", "--name-only", release, "--", "docs"])
        if raw is None:
            return []
        paths = [os.fsdecode(p) for p in raw.split(b"\0") if p]
    elif staged and in_git:
        raw = _run_git_bytes(workspace, ["ls-files", "--cached", "-z", "--", "docs"])
        if raw is None:
            return []
        paths = [os.fsdecode(p) for p in raw.split(b"\0") if p]
    else:
        docs_dir = workspace / "docs"
        if not docs_dir.is_dir():
            return []
        paths = []
        for root_dir, dirnames, filenames in os.walk(docs_dir):
            dirnames[:] = sorted(
                d for d in dirnames if not d.startswith(".") and d not in ("evidence", "assets")
            )
            for fname in sorted(filenames):
                if not fname.endswith(".md"):
                    continue
                fp = Path(root_dir) / fname
                if fp.is_symlink() or not fp.is_file():
                    continue
                try:
                    paths.append(fp.relative_to(workspace).as_posix())
                except ValueError:
                    continue
    return sorted(
        p
        for p in set(paths)
        if p.startswith("docs/")
        and p.endswith(".md")
        and not p.startswith(("docs/evidence/", "docs/assets/"))
    )


def is_subdoc_linked_in_map(map_body: str, rel_path: str) -> bool:
    """Return True if `rel_path` (e.g. `docs/test/tasks/auth.md`) is explicitly referenced in map body."""
    visible = strip_html_comments(map_body)
    docs_rel = rel_path.removeprefix("docs/")
    pat = re.compile(rf"(?<![A-Za-z0-9_./-])(?:\./|docs/)?{re.escape(docs_rel)}(?![A-Za-z0-9_./-])")
    return bool(pat.search(visible))


def validate_test_run_doc(rel_path: str, raw: str, result: LintResult) -> None:
    """Validate frontmatter and anti-Goodhart §3 post-test analysis for `docs/test/runs/*.md`."""
    fm, body = parse_frontmatter(raw)
    if fm is None:
        result.errors.append(f"[{rel_path}] Missing valid YAML frontmatter (`--- ... ---`).")
        return

    doc_id = str(fm.get("doc_id") or "").strip()
    if doc_id != "TEST_RUN":
        result.errors.append(f"[{rel_path}] Frontmatter `doc_id` is `{doc_id}`, expected `TEST_RUN`.")

    exec_result = str(fm.get("exec_result") or "").strip().lower()
    if exec_result not in VALID_RUN_EXEC_RESULTS:
        result.errors.append(
            f"[{rel_path}] Invalid `exec_result` (`{exec_result or 'empty'}`); expected one of pass|fail|partial."
        )

    verdict = str(fm.get("analysis_verdict") or "").strip().lower()
    if verdict not in VALID_RUN_ANALYSIS_VERDICTS:
        result.errors.append(
            f"[{rel_path}] Invalid `analysis_verdict` (`{verdict or 'empty'}`); "
            "expected pending_analysis|verified|goodhart_risk|needs_audit|blocked."
        )

    log_meta = str(fm.get("log_meta") or "").strip()
    if log_meta and log_meta not in ("—", "-"):
        if ".." in log_meta or not TEST_RUN_META_RE.fullmatch(log_meta):
            result.errors.append(
                f"[{rel_path}] Invalid `log_meta` path `{log_meta}`; expected `script/logs/<name>.(meta|summary).json`."
            )

    if verdict == "verified":
        if exec_result == "fail":
            result.errors.append(
                f"[{rel_path}] `analysis_verdict: verified` is forbidden when `exec_result` is `fail`."
            )
        # Strip code fences and HTML comments BEFORE extracting §3 to prevent hidden-heading hijacking
        clean_body = strip_html_comments(strip_code_fences(body))
        sec3 = extract_section(clean_body, 3).strip()
        if not sec3:
            result.errors.append(
                f"[{rel_path}] `analysis_verdict: verified` requires a non-empty §3 post-test anti-Goodhart analysis."
            )
            return
        for prompt_frag in RUN_TEMPLATE_PROMPTS:
            if prompt_frag in sec3:
                result.errors.append(
                    f"[{rel_path}] `analysis_verdict: verified` cannot retain unfilled template prompt text in §3."
                )
                return

        def extract_item_value(line: str) -> str:
            # Strip bullet (`-`, `*`, `+`) or ordered list prefix (`1.`, `1)`)
            item = re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+", "", line).strip()
            # Remove leading bold label (colon inside or outside `**...**`)
            m_bold = re.match(r"^\*\*[^*]+\*\*\s*[:：]?\s*(.*)$", item)
            if m_bold:
                item = m_bold.group(1)
            else:
                m_plain_lbl = re.match(r"^[^:：]{2,20}[:：]\s*(.*)$", item)
                if m_plain_lbl:
                    item = m_plain_lbl.group(1)
            return item.strip().strip("`*_:-—–").strip()

        content_lines = [ln.strip() for ln in sec3.splitlines() if ln.strip() and not ln.strip().startswith("#")]
        if not content_lines:
            result.errors.append(
                f"[{rel_path}] `analysis_verdict: verified` requires substantive §3 post-test anti-Goodhart analysis."
            )
            return

        list_lines = [ln for ln in content_lines if re.match(r"^(?:[-*+]|\d+[.)])\s+", ln)]
        substantive_chunks: list[str] = []
        if list_lines:
            for ln in list_lines:
                val = extract_item_value(ln)
                if not val or val.lower() in PLACEHOLDER_TEXTS or len(val) < 4:
                    result.errors.append(
                        f"[{rel_path}] `analysis_verdict: verified` has an empty or placeholder item in §3 (`{ln[:48]}`)."
                    )
                    return
                substantive_chunks.append(val)
        else:
            for ln in content_lines:
                val = extract_item_value(ln)
                if not val or val.lower() in PLACEHOLDER_TEXTS or len(val) < 4:
                    result.errors.append(
                        f"[{rel_path}] `analysis_verdict: verified` has an empty or placeholder line in §3 (`{ln[:48]}`)."
                    )
                    return
                substantive_chunks.append(val)
        joined = " ".join(substantive_chunks).strip()
        if not joined or joined.lower() in PLACEHOLDER_TEXTS or len(joined) < 15:
            result.errors.append(
                f"[{rel_path}] `analysis_verdict: verified` requires substantive §3 post-test anti-Goodhart analysis."
            )


def load_index():
    script_dir = str(Path(__file__).resolve().parent)
    if script_dir not in sys.path:
        sys.path.insert(0, script_dir)
    import harness_index
    return harness_index


def exact_dir_entries(directory: Path) -> set[str]:
    if not directory.is_dir():
        return set()
    try:
        return set(os.listdir(directory))
    except OSError:
        return set()


def read_doc_source(workspace: Path, rel_path: str, staged: bool, in_git: bool) -> Optional[str]:
    """Read file content from Git index when `--staged` is active and file is tracked/staged."""
    if staged and in_git:
        cp = run_git(workspace, ["show", f":{rel_path}"])
        if cp.returncode == 0:
            return cp.stdout
    fp = workspace / rel_path
    if fp.is_file():
        return fp.read_text(encoding="utf-8")
    return None


def staged_docs_entries(workspace: Path, in_git: bool) -> set[str]:
    entries = exact_dir_entries(workspace / "docs")
    if in_git:
        raw = _run_git_bytes(workspace, ["ls-files", "--cached", "-z", "--", "docs/"])
        if raw is not None:
            cached = set()
            for item in raw.split(b"\0"):
                if not item:
                    continue
                p = os.fsdecode(item)
                if p.startswith("docs/") and "/" not in p[5:]:
                    cached.add(p[5:])
            if cached:
                return cached
    return entries


def check_secrets(rel_path: str, text: str, result: LintResult) -> None:
    for label, pat in SECRET_PATTERNS:
        if pat.search(text):
            result.errors.append(f"[{rel_path}] Detected possible plaintext secret ({label}).")


def extract_section(body: str, section_num: int) -> str:
    m = re.search(rf"^##\s+{section_num}\b.*$", body, flags=re.M)
    if not m:
        return ""
    start = m.end()
    next_h = re.search(r"^##\s+", body[start:], flags=re.M)
    return body[start : start + next_h.start()] if next_h else body[start:]


def parse_markdown_tables(section_text: str) -> list[tuple[list[str], list[list[str]]]]:
    tables: list[tuple[list[str], list[list[str]]]] = []
    lines = strip_code_fences(section_text).splitlines()
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if line.startswith("|") and i + 1 < len(lines) and re.match(r"^\|[\s:\-|]+\|$", lines[i + 1].strip()):
            headers = [c.strip() for c in line.strip("|").split("|")]
            rows: list[list[str]] = []
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                while len(cells) < len(headers):
                    cells.append("")
                rows.append(cells[: len(headers)])
                i += 1
            tables.append((headers, rows))
        else:
            i += 1
    return tables


def is_meaningful_cell(text: str) -> bool:
    cleaned = strip_html_comments(text).strip().strip("`").strip()
    return cleaned.lower() not in PLACEHOLDER_TEXTS and len(cleaned) >= 2


def collect_high_criticality_demands(req_body: str) -> dict[str, str]:
    """Identify REQ/BR/NFR IDs carrying P0/Critical/Security/Auth/Consistency markers.

    Handles both single-line definitions (table rows / bullets) AND multi-line
    heading blocks (e.g. `### REQ-002 ...` followed by `- Priority: P0`).
    """
    clean = strip_html_comments(strip_code_fences(req_body))
    lines = clean.splitlines()
    high_risk: dict[str, str] = {}

    active_heading_ids: list[str] = []
    active_heading_marker = ""
    for line in lines:
        stripped = line.strip()
        if re.match(r"^#{2,4}\s+", stripped):
            active_heading_ids = re.findall(r"\b(?:REQ|BR|NFR)-\d{3}\b", stripped)
            m_head = HIGH_CRITICALITY_RE.search(stripped)
            active_heading_marker = m_head.group(0) if m_head else ""
            if active_heading_ids and active_heading_marker:
                for did in active_heading_ids:
                    high_risk.setdefault(did, active_heading_marker)
            continue

        m_line = HIGH_CRITICALITY_RE.search(stripped)
        ids_on_line = re.findall(r"\b(?:REQ|BR|NFR)-\d{3}\b", stripped)

        if ids_on_line:
            marker = m_line.group(0) if m_line else active_heading_marker
            if marker:
                for did in ids_on_line:
                    high_risk.setdefault(did, marker)
        elif m_line and active_heading_ids:
            # Multi-line property under a dedicated `### REQ-xxx` heading block
            for did in active_heading_ids:
                high_risk.setdefault(did, m_line.group(0))

    return high_risk


def check_task_sequence_batches(
    repo_root: Path,
    in_git: bool,
    fm: dict[str, Any],
    body: str,
    strict: bool,
    result: LintResult,
    evidence: Optional[dict[str, Any]] = None,
) -> dict[str, str]:
    wip_limit = fm.get("wip_limit", 1)
    if not isinstance(wip_limit, int) or wip_limit < 1:
        result.errors.append("[docs/TASK_SEQUENCE.md] Frontmatter `wip_limit` must be a positive integer.")
        wip_limit = 1

    active_batch = str(fm.get("active_batch") or "").strip()

    risk_by_batch: dict[str, str] = {}
    for m in re.finditer(
        r"^\|\s*`?(BATCH-\d{2})`?\s*\|\s*`?(LOW|MEDIUM|HIGH)`?\s*\|",
        body,
        flags=re.M,
    ):
        risk_by_batch[m.group(1)] = m.group(2)

    in_progress_batches: list[str] = []
    status_by_batch: dict[str, str] = {}
    seen_batches: set[str] = set()
    unverified_external: list[str] = []
    in_ci = bool(os.environ.get("CI"))

    for line in body.splitlines():
        m = re.match(
            r"^\|\s*`?(BATCH-\d{2})`?\s*\|\s*`?(planned|in_progress|audit_pending|blocked|done)`?\s*\|\s*([^|]*)\|\s*([^|]*)\|\s*([^|]*)\|",
            line.strip(),
        )
        if not m:
            continue
        bid, st, sha_col, log_col, audit_col = (
            m.group(1),
            m.group(2),
            m.group(3).strip().strip("`").strip(),
            m.group(4).strip(),
            m.group(5).strip(),
        )
        if bid in seen_batches:
            result.errors.append(
                f"[docs/TASK_SEQUENCE.md] Duplicate status row for `{bid}`; each batch must have exactly one status entry."
            )
            continue
        seen_batches.add(bid)
        status_by_batch[bid] = st
        if st == "in_progress":
            in_progress_batches.append(bid)

        if st == "done" and risk_by_batch.get(bid) == "HIGH":
            # 1. Strict hex commit SHA validation (+ git resolution if repo has commits)
            if not HEX_SHA_RE.fullmatch(sha_col):
                result.errors.append(
                    f"[docs/TASK_SEQUENCE.md] HIGH-risk batch `{bid}` is marked `done` without a valid hex commit SHA (got `{sha_col}`)."
                )
            elif in_git and resolve_git_head(repo_root):
                resolved = resolve_git_commit(repo_root, sha_col)
                if resolved is None:
                    if is_shallow_clone(repo_root):
                        unverified_external.append(f"{bid}:sha:{sha_col}")
                        result.warnings.append(
                            f"[docs/TASK_SEQUENCE.md] HIGH-risk batch `{bid}` SHA `{sha_col}` unverified in shallow clone."
                        )
                    else:
                        result.errors.append(
                            f"[docs/TASK_SEQUENCE.md] HIGH-risk batch `{bid}` SHA `{sha_col}` does not resolve to a real Git commit."
                        )

            # 2. Execution log verification (must reference script/logs/*.log|summary.json|meta.json and exist locally)
            m_log = SCRIPT_LOG_PATH_RE.search(log_col)
            if not m_log:
                result.errors.append(
                    f"[docs/TASK_SEQUENCE.md] HIGH-risk batch `{bid}` is marked `done` without a valid `script/logs/...` evidence file reference."
                )
            else:
                rel_log = m_log.group(1)
                log_path = repo_root / rel_log
                if not log_path.is_file():
                    if in_ci:
                        verified = False
                        if evidence and run_git(repo_root, ["check-ignore", "--no-index", "--", rel_log]).returncode == 0:
                            acceptance = load_acceptance()
                            resolved = resolve_git_commit(repo_root, sha_col)
                            verified = bool(resolved and any(
                                acceptance.considered_passing(run) and acceptance.log_matches(run, rel_log)
                                and resolve_git_commit(repo_root, run["verified_sha"]) == resolved
                                for run in evidence["consumed_runs"]
                            ))
                        if not verified:
                            unverified_external.append(f"{bid}:log:{rel_log}")
                            result.warnings.append(
                                f"[docs/TASK_SEQUENCE.md] HIGH-risk batch `{bid}` log `{rel_log}` is gitignored and unverified in CI checkout."
                            )
                    else:
                        result.errors.append(
                            f"[docs/TASK_SEQUENCE.md] HIGH-risk batch `{bid}` evidence log `{rel_log}` does not exist on disk."
                        )
                elif rel_log.endswith(".meta.json"):
                    try:
                        meta_d = json.loads(log_path.read_text(encoding="utf-8"))
                        if meta_d.get("exit_code") != 0:
                            result.errors.append(
                                f"[docs/TASK_SEQUENCE.md] HIGH-risk batch `{bid}` log `{rel_log}` recorded non-zero exit_code={meta_d.get('exit_code')}."
                            )
                    except Exception:
                        result.errors.append(
                            f"[docs/TASK_SEQUENCE.md] HIGH-risk batch `{bid}` metadata `{rel_log}` is invalid JSON."
                        )

            # 3. Independent audit closing verdict verification (never accept bare `audit` or `audit_pending`)
            if REJECTED_AUDIT_MARKERS_RE.search(audit_col):
                result.errors.append(
                    f"[docs/TASK_SEQUENCE.md] HIGH-risk batch `{bid}` cannot close with pending/unresolved audit status (`{audit_col}`)."
                )
            elif not CLOSING_AUDIT_VERDICT_RE.search(audit_col) or ("report.md" not in audit_col and "<audit_dir>" not in audit_col):
                result.errors.append(
                    f"[docs/TASK_SEQUENCE.md] HIGH-risk batch `{bid}` requires an audit report reference (`report.md`) "
                    "and explicit closing verdict (`NO_ACTION_NEEDED` or `BOUNDARY_DOCUMENTED`)."
                )
            elif "<audit_dir>" in audit_col:
                unverified_external.append(f"{bid}:audit:{audit_col}")

    result.meta["active_batch"] = active_batch
    result.meta["in_progress_batches"] = in_progress_batches
    result.meta["batch_statuses"] = status_by_batch
    if unverified_external:
        result.meta["unverified_external_evidence"] = unverified_external

    if len(in_progress_batches) > wip_limit:
        result.errors.append(
            f"[docs/TASK_SEQUENCE.md] WIP limit exceeded: {len(in_progress_batches)} batches `in_progress` "
            f"({', '.join(in_progress_batches)}), limit is {wip_limit}."
        )

    if active_batch and active_batch.lower() not in ("none", "n/a"):
        all_batches = extract_ids(body, r"\bBATCH-\d{2}\b")
        if active_batch not in all_batches:
            result.errors.append(
                f"[docs/TASK_SEQUENCE.md] Frontmatter `active_batch` ({active_batch}) is not defined in document body."
            )
    return status_by_batch


def extract_local_anchor_paths(anchor_cell: str) -> list[str]:
    """Extract local file-path anchors from backtick spans (supporting spaces & custom dirs) and bare tokens."""
    found: list[str] = []
    seen: set[str] = set()

    def maybe_add(raw: str) -> None:
        cand = raw.strip().rstrip(".,;:")
        if not cand or cand in seen:
            return
        if cand.startswith(("@", "http://", "https://", "<", "~", "-", "/")):
            return
        if any(ch in cand for ch in ("*", "<", ">", "|")):
            return
        if "/" not in cand:
            return
        seen.add(cand)
        found.append(cand)

    # First pass: backtick-quoted spans preserve paths containing spaces (e.g. `script/real space.py`)
    for m in re.finditer(r"`([^`]+)`", anchor_cell):
        maybe_add(m.group(1))

    # Second pass: unquoted path tokens outside backticks
    without_ticks = re.sub(r"`[^`]+`", " ", anchor_cell)
    for m in re.finditer(r"(?:^|[\s(,;])([A-Za-z0-9._\-]+/[A-Za-z0-9._/\-]+)", without_ticks):
        maybe_add(m.group(1))

    return found


def check_rtm_coverage_and_exemptions(
    repo_root: Path,
    test_body: str,
    owner_defs: dict[str, set[str]],
    req_body: str,
    batch_statuses: dict[str, str],
    strict: bool,
    result: LintResult,
) -> list[dict[str, Any]]:
    sec1 = extract_section(test_body, 1)
    tables = parse_markdown_tables(sec1)
    deferred_records: list[dict[str, Any]] = []

    if not tables:
        result.errors.append("[docs/TEST.md] §1 missing RTM Markdown table mapping demands to verification.")
        return deferred_records

    mapped_ids: set[str] = set()
    rtm_table_found = False

    for headers, rows in tables:
        for h in headers:
            if re.search(r"(?:当前结果|执行结果|通过状态|测试状态|Run Status|Pass/Fail)", h, re.IGNORECASE):
                msg = (
                    f"[docs/TEST.md] §1 table column `{h}` tracks dynamic run status; "
                    "`TEST.md` manages verification plans only (record results in reports/`ACCEPTANCE.md`)."
                )
                if strict:
                    result.errors.append(msg)
                else:
                    result.warnings.append(msg)

        id_col = next((idx for idx, h in enumerate(headers) if re.search(r"(?:追溯|需求|映射|ID)", h, re.I)), None)
        obj_col = next((idx for idx, h in enumerate(headers) if re.search(r"(?:验证目标|Objective)", h, re.I)), None)
        crit_col = next((idx for idx, h in enumerate(headers) if re.search(r"(?:通过判据|Pass Criteria|判据)", h, re.I)), None)
        anchor_col = next((idx for idx, h in enumerate(headers) if re.search(r"(?:锚点|脚本|Anchor|资产)", h, re.I)), None)
        exempt_col = next((idx for idx, h in enumerate(headers) if re.search(r"(?:豁免|Exemption)", h, re.I)), None)

        if id_col is None:
            continue
        rtm_table_found = True

        if obj_col is None or crit_col is None:
            result.errors.append(
                "[docs/TEST.md] §1 RTM table must include both `Verification Objective` (验证目标) and `Pass Criteria` (通过判据) columns."
            )

        for row_idx, row in enumerate(rows, start=1):
            row_ids = sorted(set(DEMAND_ID_RE.findall(row[id_col])))
            if not row_ids:
                continue
            mapped_ids.update(row_ids)
            id_label = ", ".join(row_ids)

            exempt_raw = strip_html_comments(row[exempt_col]).strip().strip("`").strip() if exempt_col is not None else ""
            is_exempt = bool(exempt_raw) and exempt_raw.lower() not in ("-", "—", "无", "none")

            if is_exempt:
                if exempt_raw.upper().startswith("DEFERRED"):
                    m_def = re.match(r"^DEFERRED\(\s*(BATCH-\d{2})\s*[:：]\s*(.+?)\s*\)$", exempt_raw)
                    if not m_def:
                        result.errors.append(
                            f"[docs/TEST.md] RTM row {row_idx} ({id_label}): invalid DEFERRED syntax `{exempt_raw}`; "
                            "expected `DEFERRED(BATCH-xx: 理由)`."
                        )
                    else:
                        target_batch = m_def.group(1)
                        reason = m_def.group(2).strip()
                        if target_batch not in batch_statuses:
                            result.errors.append(
                                f"[docs/TEST.md] RTM row {row_idx} ({id_label}): `DEFERRED({target_batch})` references a batch not defined in `docs/TASK_SEQUENCE.md`."
                            )
                        elif batch_statuses[target_batch] == "done":
                            result.errors.append(
                                f"[docs/TEST.md] RTM row {row_idx} ({id_label}): expired deferral `DEFERRED({target_batch})` — target batch is already `done`."
                            )
                        if not reason or reason.lower() in PLACEHOLDER_TEXTS:
                            result.errors.append(
                                f"[docs/TEST.md] RTM row {row_idx} ({id_label}): `DEFERRED({target_batch})` must include a concrete reason."
                            )
                        deferred_records.append(
                            {"ids": row_ids, "batch": target_batch, "reason": reason, "row": row_idx}
                        )
                elif exempt_raw.upper().startswith("N/A"):
                    m_na = re.match(r"^N/A\(\s*([^:：()]+?)\s*[:：]\s*(.+?)\s*\)$", exempt_raw)
                    if not m_na:
                        result.errors.append(
                            f"[docs/TEST.md] RTM row {row_idx} ({id_label}): invalid N/A syntax `{exempt_raw}`; "
                            "expected `N/A(不适用范围: 理由)`."
                        )
                    else:
                        na_scope = m_na.group(1).strip()
                        na_reason = m_na.group(2).strip()
                        if (
                            len(na_scope) < 2
                            or len(na_reason) < 4
                            or na_scope.lower() in PLACEHOLDER_TEXTS
                            or na_reason.lower() in PLACEHOLDER_TEXTS
                        ):
                            result.errors.append(
                                f"[docs/TEST.md] RTM row {row_idx} ({id_label}): `N/A` exemption must specify both concrete scope and reason."
                            )
                        elif FORBIDDEN_NA_REASON_RE.search(na_reason) or FORBIDDEN_NA_REASON_RE.search(na_scope):
                            result.errors.append(
                                f"[docs/TEST.md] RTM row {row_idx} ({id_label}): forbidden `N/A` rationale `{na_scope}: {na_reason}` — "
                                "`N/A` cannot mask unimplemented, skipped, or failing tests."
                            )
                else:
                    result.errors.append(
                        f"[docs/TEST.md] RTM row {row_idx} ({id_label}): unrecognized exemption `{exempt_raw}`; "
                        "use `—` (active), `DEFERRED(BATCH-xx: 理由)`, or `N/A(不适用范围: 理由)`."
                    )
                continue

            if obj_col is not None and not is_meaningful_cell(row[obj_col]):
                result.errors.append(
                    f"[docs/TEST.md] RTM row {row_idx} ({id_label}): active mapping missing Verification Objective (验证目标)."
                )
            if crit_col is not None and not is_meaningful_cell(row[crit_col]):
                result.errors.append(
                    f"[docs/TEST.md] RTM row {row_idx} ({id_label}): active mapping missing Pass Criteria (通过判据)."
                )
            if anchor_col is not None:
                anchor_cell = strip_html_comments(row[anchor_col]).strip()
                if not is_meaningful_cell(anchor_cell):
                    result.errors.append(
                        f"[docs/TEST.md] RTM row {row_idx} ({id_label}): active mapping missing test anchor / script reference."
                    )
                else:
                    local_anchors = extract_local_anchor_paths(anchor_cell)
                    for rel_anchor in local_anchors:
                        target_p = repo_root / rel_anchor
                        if not target_p.exists():
                            msg = f"[docs/TEST.md] RTM row {row_idx} ({id_label}): broken test anchor `{rel_anchor}` does not exist on disk."
                            (result.errors if strict else result.warnings).append(msg)
                        elif target_p.is_dir():
                            msg = (
                                f"[docs/TEST.md] RTM row {row_idx} ({id_label}): invalid test anchor `{rel_anchor}` is a directory; "
                                "reference a concrete test file or runner script."
                            )
                            (result.errors if strict else result.warnings).append(msg)

    if not rtm_table_found:
        result.errors.append("[docs/TEST.md] §1 does not contain a valid RTM table with a demand ID column.")
        return deferred_records

    high_crit_map = collect_high_criticality_demands(req_body)
    all_demands = sorted(
        owner_defs.get("REQ", set())
        | owner_defs.get("UC", set())
        | owner_defs.get("BR", set())
        | owner_defs.get("CON", set())
        | owner_defs.get("NFR", set())
        | owner_defs.get("FLOW", set())
    )

    unmapped_errors: list[str] = []
    unmapped_warnings: list[str] = []
    for did in all_demands:
        if did in mapped_ids:
            continue
        if did.startswith(ALWAYS_REQUIRED_PREFIXES):
            result.errors.append(f"[docs/TEST.md] Unmapped mandatory demand `{did}` missing from §1 RTM table.")
            unmapped_errors.append(did)
        elif did in high_crit_map:
            result.errors.append(
                f"[docs/TEST.md] Unmapped high-criticality demand `{did}` (marked `{high_crit_map[did]}` in `docs/REQUIREMENT.md`) missing from §1 RTM table."
            )
            unmapped_errors.append(did)
        else:
            result.warnings.append(
                f"[docs/TEST.md] Unmapped demand `{did}` not listed in §1 RTM table (map it or add `DEFERRED`/`N/A`)."
            )
            unmapped_warnings.append(did)

    result.meta["rtm_mapped_count"] = len(mapped_ids)
    result.meta["rtm_unmapped_errors"] = unmapped_errors
    result.meta["rtm_unmapped_warnings"] = unmapped_warnings
    result.meta["rtm_deferred"] = deferred_records
    return deferred_records


def strip_js_comments(src: str) -> str:
    """Strip JS/TS // and /* */ comments while preserving string/template literals."""
    out: list[str] = []
    i, n = 0, len(src)
    state = "code"
    while i < n:
        ch = src[i]
        nxt = src[i + 1] if i + 1 < n else ""
        if state == "code":
            if ch == "/" and nxt == "/":
                state = "line_comment"
                i += 2
                continue
            if ch == "/" and nxt == "*":
                state = "block_comment"
                i += 2
                continue
            if ch in ("'", '"', "`"):
                state = ch
                out.append(ch)
            else:
                out.append(ch)
            i += 1
        elif state == "line_comment":
            if ch == "\n":
                out.append("\n")
                state = "code"
            i += 1
        elif state == "block_comment":
            if ch == "*" and nxt == "/":
                out.append(" ")
                state = "code"
                i += 2
            else:
                if ch == "\n":
                    out.append("\n")
                i += 1
        else:
            # Inside string or template literal
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(src[i + 1])
                i += 2
                continue
            if ch == state:
                state = "code"
            i += 1
    return "".join(out)


def check_playwright_static_hygiene(repo_root: Path, strict: bool, result: LintResult) -> None:
    """Silently check Playwright specs/config ONLY when present in the repository."""
    spec_dirs = [
        repo_root / "frontend" / "e2e",
        repo_root / "e2e",
        repo_root / "tests" / "e2e",
    ]
    env_e2e = os.environ.get("HARNESS_E2E_DIR", "").strip()
    if env_e2e:
        spec_dirs.insert(0, (repo_root / env_e2e).resolve())

    spec_files: list[Path] = []
    seen_files: set[Path] = set()
    for d in spec_dirs:
        if not d.is_dir():
            continue
        for p in sorted(d.rglob("*")):
            if not p.is_file():
                continue
            if re.search(r"\.(?:spec|test)\.(?:ts|tsx|js|jsx|mjs)$", p.name):
                rp = p.resolve()
                if rp not in seen_files:
                    seen_files.add(rp)
                    spec_files.append(rp)

    for sf in spec_files:
        rel = sf.relative_to(repo_root).as_posix()
        raw = sf.read_text(encoding="utf-8", errors="ignore")
        code = strip_js_comments(raw)

        if re.search(r"\bwaitForTimeout\s*\(", code):
            msg = f"[{rel}] Disallowed `waitForTimeout(` call detected; use deterministic locator/response assertions."
            (result.errors if strict else result.warnings).append(msg)

        # Collect describe-level tags if the entire file is wrapped in a tagged describe
        describe_tags: set[str] = set()
        for dm in re.finditer(r"\btest\.describe\s*\(([\s\S]{0,300}?)(?:=>|function\b)", code):
            describe_tags.update(COST_TIER_TAG_RE.findall(dm.group(1)))

        # Per-test invocation check (handles multi-line test(...) headers and `{ tag: [...] }` options)
        for idx, tm in enumerate(re.finditer(r"\btest(?:\.(?:only|fixme))?\s*\(([\s\S]{0,400}?)(?:=>|function\b)", code), start=1):
            header = tm.group(1)
            local_tags = set(COST_TIER_TAG_RE.findall(header))
            effective_tags = local_tags | (describe_tags if not local_tags and len(describe_tags) == 1 else set())
            if len(local_tags) > 1 or len(effective_tags) > 1:
                result.errors.append(
                    f"[{rel}] Test #{idx} violates mutually exclusive cost-tier tags (`@smoke` | `@core` | `@deep`), found {sorted(local_tags or effective_tags)}."
                )
            elif len(effective_tags) == 0:
                msg = f"[{rel}] Test #{idx} Missing Playwright cost-tier tag (`@smoke`, `@core`, or `@deep`)."
                (result.errors if strict else result.warnings).append(msg)

    for cfg_dir in (repo_root, repo_root / "frontend"):
        for ext in ("ts", "js", "mjs", "cjs"):
            cfg = cfg_dir / f"playwright.config.{ext}"
            if not cfg.is_file():
                continue
            rel = cfg.relative_to(repo_root).as_posix()
            code = strip_js_comments(cfg.read_text(encoding="utf-8", errors="ignore"))
            if re.search(r"reuseExistingServer\s*:\s*true\b", code):
                msg = (
                    f"[{rel}] Unconditional `reuseExistingServer: true` found; "
                    "disable reuse in CI (`!process.env.CI && process.env.PW_REUSE_SERVER === 'true'`)."
                )
                (result.errors if strict else result.warnings).append(msg)


def expand_covered_batches(acc_body: str) -> set[str]:
    clean = strip_html_comments(acc_body)
    covered: set[str] = set()
    for line in clean.splitlines():
        if "覆盖批次" not in line and "covered" not in line.lower():
            continue
        for m_rng in re.finditer(r"BATCH-(\d{2})\s*[`'\"]?\s*[~–\-—到至]\s*[`'\"]?\s*BATCH-(\d{2})", line):
            lo, hi = int(m_rng.group(1)), int(m_rng.group(2))
            for n in range(min(lo, hi), max(lo, hi) + 1):
                covered.add(f"BATCH-{n:02d}")
        for b in re.findall(r"\bBATCH-\d{2}\b", line):
            covered.add(b)
    return covered


def load_acceptance():
    # Python -I excludes sibling imports. Load the assembler only for slot/evidence checks.
    script_dir = str(Path(__file__).resolve().parent)
    if script_dir not in sys.path:
        sys.path.insert(0, script_dir)
    import harness_acceptance
    return harness_acceptance


def verify_release_acceptance(
    repo_root: Path,
    in_git: bool,
    acc_fm: dict[str, Any],
    acc_body: str,
    target_ref: str,
    deferred_records: list[dict[str, Any]],
    result: LintResult,
    raw: str,
    evidence: Optional[dict[str, Any]],
) -> None:
    acc_status = str(acc_fm.get("acceptance_status") or "").strip()
    cand_sha = str(acc_fm.get("candidate_sha") or "").strip()
    if acc_status != "signed_off":
        result.errors.append(
            f"[docs/ACCEPTANCE.md] Release gate blocked: `acceptance_status` is `{acc_status}`, expected `signed_off`."
        )

    if not HEX_SHA_RE.fullmatch(cand_sha):
        result.errors.append(
            f"[docs/ACCEPTANCE.md] Release gate blocked: `candidate_sha` ({cand_sha or 'empty'}) is not a valid 7-40 char hex Git SHA."
        )
    elif in_git:
        rel_full = resolve_git_commit(repo_root, target_ref)
        if not rel_full:
            result.errors.append(
                f"[docs/ACCEPTANCE.md] Release gate blocked: release ref `{target_ref}` could not be resolved to a Git commit."
            )
        else:
            cand_full = resolve_git_commit(repo_root, cand_sha)
            if not cand_full:
                result.errors.append(
                    f"[docs/ACCEPTANCE.md] Release gate blocked: `candidate_sha` ({cand_sha}) does not resolve to a commit in this repository."
                )
            else:
                acceptance = load_acceptance()
                target = acceptance.Snapshot(repo_root, rel_full)
                assets = target.files(acceptance.ASSET_DIR)
                registered = {asset["path"] for asset in (evidence or {}).get("assets", [])}
                if acceptance.asset_placeholder(target, acceptance.ASSET_PLACEHOLDER):
                    registered.add(acceptance.ASSET_PLACEHOLDER)
                try:
                    acceptance.verify_release(target, cand_full, raw, evidence)
                except (OSError, ValueError, TypeError, KeyError) as error:
                    result.errors.append(f"[docs/ACCEPTANCE.md] Release gate blocked: {error}.")
                # Two-commit signoff flow: candidate A -> signoff-only commit B (touching ONLY allowed signoff docs)
                if not acceptance.ancestor(repo_root, cand_full, rel_full):
                    result.errors.append(
                        f"[docs/ACCEPTANCE.md] Release gate blocked: `candidate_sha` ({cand_sha}) is not an ancestor of release commit `{rel_full[:10]}`."
                    )
                elif cand_full != rel_full:
                    changed = acceptance.diff_paths(repo_root, cand_full, rel_full)
                    removed = {path for path in changed - assets if path.startswith(acceptance.ASSET_DIR)}
                    frozen = acceptance.Snapshot(repo_root, cand_full)
                    if (acceptance.ASSET_PLACEHOLDER in removed
                            and acceptance.asset_placeholder(frozen, acceptance.ASSET_PLACEHOLDER)):
                        registered.add(acceptance.ASSET_PLACEHOLDER)
                    if removed and evidence:
                        try:
                            old = acceptance.read_manifest(frozen)
                            if old:
                                registered.update(asset["path"] for asset in old["assets"] if asset["path"] in removed)
                        except (OSError, ValueError, TypeError, KeyError):
                            pass
                    target_run_files = target.files(acceptance.RUNS_DIR)
                    allowed_runs = {
                        path
                        for path in changed
                        if is_allowed_signoff_run_path(path)
                        and (target.safe_asset(path) or path not in target_run_files)
                    }
                    safe_signoff = {
                        path
                        for path in ALLOWED_SIGNOFF_DIFF_FILES
                        if path not in changed or target.safe_asset(path) or path not in target.files(path)
                    }
                    disallowed = sorted(changed - safe_signoff - registered - allowed_runs)
                    if disallowed:
                        result.errors.append(
                            f"[docs/ACCEPTANCE.md] Release gate blocked: non-signoff files changed between candidate `{cand_sha}` "
                            f"and release `{rel_full[:10]}` ({', '.join(disallowed[:5])}); re-verify and re-sign the new candidate."
                        )
    else:
        norm_t = target_ref.strip().lower()
        norm_c = cand_sha.strip().lower()
        if not HEX_SHA_RE.fullmatch(norm_t) or not (norm_t.startswith(norm_c) or norm_c.startswith(norm_t)):
            result.errors.append(
                f"[docs/ACCEPTANCE.md] Release gate blocked: `candidate_sha` ({cand_sha}) does not match release SHA ({target_ref})."
            )

    visible_body = strip_html_comments(acc_body)
    sec4 = extract_section(visible_body, 4)
    sec8 = extract_section(visible_body, 8)
    sec9 = extract_section(visible_body, 9)

    if re.search(r"\[[xX]\]\s*FAIL\b", sec4):
        result.errors.append(
            "[docs/ACCEPTANCE.md] Release gate blocked: acceptance table §4 contains a checked `[x] FAIL` item."
        )
    unchecked_rows = re.findall(r"^\|\s*`?ACC-\d{3}`?.*\[\s\]\s*PASS", sec4, flags=re.M)
    if unchecked_rows:
        result.errors.append(
            f"[docs/ACCEPTANCE.md] Release gate blocked: {len(unchecked_rows)} acceptance row(s) still have unchecked `[ ] PASS`."
        )
    if re.search(r"\[[xX]\].*(?:验收不通过|打回返工)", sec9):
        result.errors.append(
            "[docs/ACCEPTANCE.md] Release gate blocked: §9 conclusion is marked as rejected (`验收不通过`/`打回返工`)."
        )
    if not re.search(r"\[[xX]\].*(?:验收通过|带条件通过)", sec9):
        result.errors.append(
            "[docs/ACCEPTANCE.md] Release gate blocked: no checked approval conclusion (`[x] 验收通过` or `[x] 带条件通过`) found in §9."
        )

    covered_batches = expand_covered_batches(visible_body)
    for rec in deferred_records:
        bid = rec["batch"]
        ids_str = ", ".join(rec["ids"])
        if bid in covered_batches:
            result.errors.append(
                f"[docs/ACCEPTANCE.md] Release gate blocked: `{ids_str}` is still `DEFERRED({bid})` in `docs/TEST.md`, "
                f"but `{bid}` is within this release's covered batches."
            )
        elif bid not in sec8 and not any(did in sec8 for did in rec["ids"]):
            result.errors.append(
                f"[docs/ACCEPTANCE.md] Release gate blocked: post-release deferral `DEFERRED({bid})` for `{ids_str}` "
                "must be transparently disclosed (not hidden in HTML comments) in `docs/ACCEPTANCE.md` §8."
            )


def _lint_legacy_workspace(
    workspace: Path,
    strict: bool = False,
    staged: bool = False,
    verify_release_sha: Optional[str] = None,
) -> LintResult:
    result = LintResult()
    repo_root = workspace.resolve()
    in_git = is_git_repo(repo_root)
    docs_dir = repo_root / "docs"
    release = resolve_git_commit(repo_root, verify_release_sha) if in_git and verify_release_sha is not None else None
    if verify_release_sha is not None and in_git and not release:
        result.errors.append(f"[docs/ACCEPTANCE.md] Release ref `{verify_release_sha}` could not be resolved to a Git commit.")

    def read_document(rel_path: str) -> Optional[str]:
        if release:
            cp = run_git(repo_root, ["show", f"{release}:{rel_path}"])
            return cp.stdout if cp.returncode == 0 else None
        return read_doc_source(repo_root, rel_path, staged, in_git)

    root_entries = exact_dir_entries(repo_root)
    has_readme = read_document("README.md") is not None if release else (
        "README.md" in root_entries or (staged and in_git and read_document("README.md") is not None))
    if not has_readme:
        result.errors.append("[README.md] Missing root `README.md` (exact uppercase filename required).")

    if not docs_dir.is_dir() and not (staged and in_git) and not release:
        result.errors.append("[docs/] Missing `docs/` directory.")
        return result

    if release:
        raw_tree = _run_git_bytes(repo_root, ["ls-tree", "-z", "--name-only", f"{release}:docs"])
        docs_entries = {os.fsdecode(p) for p in (raw_tree or b"").split(b"\0") if p}
    else:
        docs_entries = staged_docs_entries(repo_root, in_git) if staged else exact_dir_entries(docs_dir)
    parsed_docs: dict[str, tuple[dict[str, Any], str, str]] = {}

    for filename, expected_doc_id in REQUIRED_DOCS.items():
        if filename not in docs_entries:
            lower_map = {name.lower(): name for name in docs_entries}
            if filename.lower() in lower_map:
                result.errors.append(
                    f"[docs/{filename}] Wrong filename casing: found `docs/{lower_map[filename.lower()]}`, expected ALL-CAPS `docs/{filename}`."
                )
            elif filename == "ACCEPTANCE.md" and "accptence.md" in lower_map:
                result.errors.append(
                    f"[docs/{filename}] Typo detected: found `docs/{lower_map['accptence.md']}`, rename to `docs/ACCEPTANCE.md`."
                )
            else:
                result.errors.append(f"[docs/{filename}] Missing required Harness document.")
            continue

        raw = read_document(f"docs/{filename}")
        if raw is None:
            result.errors.append(f"[docs/{filename}] Missing required Harness document.")
            continue
        result.checked_docs.append(f"docs/{filename}")

        fm, body = parse_frontmatter(raw)
        if fm is None:
            result.errors.append(f"[docs/{filename}] Missing valid YAML frontmatter (`--- ... ---`).")
            continue

        for key in REQUIRED_FRONTMATTER_KEYS:
            if filename == "ACCEPTANCE.md" and key == "last_verified_sha":
                if "last_verified_sha" not in fm and "candidate_sha" not in fm:
                    result.errors.append(
                        f"[docs/{filename}] Frontmatter missing `candidate_sha` (or `last_verified_sha`)."
                    )
                continue
            if key not in fm:
                result.errors.append(f"[docs/{filename}] Frontmatter missing required key `{key}`.")

        actual_id = str(fm.get("doc_id") or "")
        if actual_id != expected_doc_id:
            result.errors.append(
                f"[docs/{filename}] Frontmatter `doc_id` is `{actual_id}`, expected `{expected_doc_id}`."
            )

        headings = re.findall(r"^##\s+.+$", body, flags=re.M)
        if len(headings) < 3:
            msg = f"[docs/{filename}] Expected structured sections (`## ...`), found only {len(headings)}."
            (result.errors if strict else result.warnings).append(msg)

        check_secrets(f"docs/{filename}", raw, result)

        if filename == "TEST.md":
            for label, pat in HOLDOUT_LEAK_PATTERNS:
                if pat.search(raw):
                    result.errors.append(
                        f"[docs/TEST.md] Anti-Goodhart violation ({label}): do not commit out-of-repo audit/holdout paths into `docs/TEST.md`."
                    )

        parsed_docs[filename] = (fm, body, raw)

    # Scan all docs/**/*.md in snapshot for security, Holdout, orphan checks, run checks, and domain IDs
    all_docs_md = list_docs_markdown_files(repo_root, staged=staged, in_git=in_git, release=release)
    subdoc_parsed: dict[str, tuple[Optional[dict[str, Any]], str, str]] = {}
    has_index_doc = "docs/INDEX.md" in all_docs_md or "INDEX.md" in docs_entries

    if has_index_doc:
        idx_raw = read_document("docs/INDEX.md")
        if idx_raw is not None:
            check_secrets("docs/INDEX.md", idx_raw, result)

    for rel_md in all_docs_md:
        # Top-level required docs and INDEX.md already checked above
        after_docs = rel_md.removeprefix("docs/")
        if "/" not in after_docs:
            if after_docs not in REQUIRED_DOCS and after_docs != "INDEX.md":
                raw_extra = read_document(rel_md)
                if raw_extra is not None:
                    check_secrets(rel_md, raw_extra, result)
            continue

        raw_sub = read_document(rel_md)
        if raw_sub is None:
            continue
        check_secrets(rel_md, raw_sub, result)
        if rel_md.startswith("docs/test/"):
            for label, pat in HOLDOUT_LEAK_PATTERNS:
                if pat.search(raw_sub):
                    result.errors.append(
                        f"[{rel_md}] Anti-Goodhart violation ({label}): do not commit out-of-repo audit/holdout paths into `{rel_md}`."
                    )

        fname_sub = Path(rel_md).name
        if fname_sub in IGNORED_SUBDOC_NAMES:
            continue

        fm_sub, body_sub = parse_frontmatter(raw_sub)
        subdoc_parsed[rel_md] = (fm_sub, body_sub, raw_sub)

        top_subdir = after_docs.split("/", 1)[0]
        owner_top = SUBDIR_TO_OWNER_DOC.get(top_subdir)
        if owner_top is not None:
            if top_subdir == "test" and rel_md.startswith("docs/test/runs/"):
                validate_test_run_doc(rel_md, raw_sub, result)
            elif owner_top in parsed_docs:
                if not is_subdoc_linked_in_map(parsed_docs[owner_top][1], rel_md):
                    result.errors.append(
                        f"[{rel_md}] Orphan sub-document not registered in `docs/{owner_top}`."
                    )

    evidence = None
    if "ACCEPTANCE.md" in parsed_docs:
        raw = parsed_docs["ACCEPTANCE.md"][2]
        mode = release or ("" if staged and in_git else None)
        acceptance = load_acceptance()
        try:
            snapshot = acceptance.Snapshot(repo_root, mode)
            evidence = acceptance.read_manifest(snapshot)
            acceptance.slots(raw, required=evidence is not None)
            acceptance.validate_assets(snapshot, evidence)
            if evidence is not None and (strict or staged) and acceptance.sync_text(raw, evidence) != raw:
                result.errors.append("[docs/ACCEPTANCE.md] Slot-Sync drift; run harness_acceptance.py sync-doc --apply.")
        except (OSError, ValueError, TypeError, KeyError) as error:
            result.errors.append(f"[docs/ACCEPTANCE.md] {error}.")
            evidence = None

    owner_defs: dict[str, set[str]] = {}
    for prefix, (owner_file, pattern) in ID_OWNER_MAP.items():
        ids: set[str] = set()
        if owner_file in parsed_docs:
            ids |= extract_ids(
                parsed_docs[owner_file][1],
                pattern,
                skip_template_lines=(prefix == "TST"),
            )
        owner_subdir = DOMAIN_SUBDIR_MAP.get(owner_file)
        if owner_subdir:
            sub_prefix = f"docs/{owner_subdir}/"
            for rel_md, (_fm_s, body_s, _raw_s) in subdoc_parsed.items():
                if not rel_md.startswith(sub_prefix):
                    continue
                if owner_subdir == "test" and rel_md.startswith("docs/test/runs/"):
                    continue
                ids |= extract_ids(body_s, pattern)
        owner_defs[prefix] = ids

    for filename, (_fm, body, _raw) in parsed_docs.items():
        if filename == "ARCHITECTURE.md":
            continue
        for prefix, (owner_file, pattern) in ID_OWNER_MAP.items():
            if filename == owner_file:
                continue
            valid = owner_defs.get(prefix, set())
            if not valid:
                continue
            for ref in sorted(extract_ids(body, pattern)):
                if ref not in valid:
                    result.errors.append(
                        f"[docs/{filename}] Dangling reference `{ref}` not defined in `docs/{owner_file}`."
                    )

    for rel_md, (_fm_s, body_s, _raw_s) in subdoc_parsed.items():
        top_subdir = rel_md.removeprefix("docs/").split("/", 1)[0]
        owner_of_subdoc = SUBDIR_TO_OWNER_DOC.get(top_subdir)
        is_run_doc = rel_md.startswith("docs/test/runs/")
        for prefix, (owner_file, pattern) in ID_OWNER_MAP.items():
            if owner_of_subdoc == owner_file and not (is_run_doc and prefix in ("TST", "GH")):
                continue
            valid = owner_defs.get(prefix, set())
            if not valid:
                continue
            for ref in sorted(extract_ids(body_s, pattern)):
                if ref not in valid:
                    result.errors.append(
                        f"[{rel_md}] Dangling reference `{ref}` not defined in `docs/{owner_file}`."
                    )

    batch_statuses: dict[str, str] = {}
    if "TASK_SEQUENCE.md" in parsed_docs:
        ts_fm, ts_body, _ = parsed_docs["TASK_SEQUENCE.md"]
        batch_statuses = check_task_sequence_batches(repo_root, in_git, ts_fm, ts_body, strict, result, evidence)

    deferred_records: list[dict[str, Any]] = []
    if "TEST.md" in parsed_docs:
        req_parts: list[str] = []
        if "REQUIREMENT.md" in parsed_docs:
            req_parts.append(parsed_docs["REQUIREMENT.md"][1])
        for rel_md, (_fm_s, body_s, _raw_s) in subdoc_parsed.items():
            if rel_md.startswith("docs/requirement/"):
                req_parts.append(body_s)
        req_body = "\n\n".join(req_parts)
        deferred_records = check_rtm_coverage_and_exemptions(
            repo_root=repo_root,
            test_body=parsed_docs["TEST.md"][1],
            owner_defs=owner_defs,
            req_body=req_body,
            batch_statuses=batch_statuses,
            strict=strict,
            result=result,
        )

    if has_index_doc:
        try:
            idx_mod = load_index()
            idx_ref = release or ("" if staged and in_git else None)
            _exists, idx_status, idx_msg = idx_mod.check_index_drift(repo_root, ref=idx_ref)
            if idx_status in ("drifted", "invalid") and idx_msg:
                result.warnings.append(f"[docs/INDEX.md] {idx_msg}")
        except Exception as exc:
            result.warnings.append(f"[docs/INDEX.md] Index drift check skipped due to error: {exc}")

    check_playwright_static_hygiene(repo_root=repo_root, strict=strict, result=result)

    if "ACCEPTANCE.md" in parsed_docs:
        acc_fm, acc_body, raw = parsed_docs["ACCEPTANCE.md"]
        result.meta["acceptance_status"] = acc_fm.get("acceptance_status", "")
        result.meta["candidate_sha"] = acc_fm.get("candidate_sha", "")
        if verify_release_sha is not None:
            verify_release_acceptance(repo_root, in_git, acc_fm, acc_body, verify_release_sha,
                                      deferred_records, result, raw, evidence)

    if strict:
        if not (repo_root / "script" / "_run_with_log.sh").is_file():
            result.warnings.append("[script/_run_with_log.sh] Recommended execution log wrapper not found.")
        if not (repo_root / ".agent").is_dir():
            result.warnings.append("[.agent/] Project-level `.agent/` directory not found.")

    return result


def main(argv: Optional[list[str]] = None) -> int:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    if Path(__file__).with_name("harness_common.py").is_file():
        from harness_common import forward_v3
        forwarded = forward_v3(argv, "lint")
        if forwarded is not None:
            return forwarded
    parser = argparse.ArgumentParser(description="Validate Project Harness docs, RTM, exemptions, and Playwright hygiene (G1).")
    parser.add_argument("--workspace", default=".", help="Path to target repository root.")
    parser.add_argument("--strict", action="store_true", help="Enable strict structure, anchor, and Playwright checks.")
    parser.add_argument("--staged", action="store_true", help="Validate Git staged index snapshot (for pre-commit).")
    parser.add_argument("--verify-release-sha", default=None, help="Verify ACCEPTANCE.md sign-off & deferrals against release ref/SHA.")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output.")
    args = parser.parse_args(argv)

    workspace = Path(args.workspace).resolve()
    res = lint_workspace(
        workspace=workspace,
        strict=args.strict or args.staged,
        staged=args.staged,
        verify_release_sha=args.verify_release_sha,
    )

    if args.as_json:
        sys.stdout.write(json.dumps(res.to_dict(), ensure_ascii=False, indent=2) + "\n")
    else:
        status = "PASS" if res.ok else "FAIL"
        print(f"[harness_lint] {status} ({len(res.checked_docs)}/8 docs checked, {len(res.errors)} errors, {len(res.warnings)} warnings)")
        for err in res.errors:
            print(f"  ERROR: {err}")
        for warn in res.warnings:
            print(f"  WARN:  {warn}")

    return 0 if res.ok else 1



def validate_as_built(snapshot, config, *, closing=False):
    import harness_common as common

    doc = common.standard.scan_markdown(common.PROGRESS, snapshot.read(common.PROGRESS))
    headings = ("## 总体完成进度", "## 当前实建 UML", "## 分切片完成日志")
    positions = []
    for heading in headings:
        matches = [i for i, line in enumerate(doc.lines) if doc.outside[i] and line == heading]
        if len(matches) != 1:
            raise ValueError(f"{common.PROGRESS}: missing or repeated {heading}")
        positions.append(matches[0])
    for opening, (language, _) in doc.fences.items():
        if language != "mermaid":
            continue
        if not positions[1] < opening < positions[2]:
            raise ValueError(f"{common.PROGRESS}:{opening + 1}: As-Built diagram outside its section")
        labels = ("决策问题", "绑定模块路径", "关联边界规则")
        if opening < 3:
            raise ValueError(f"{common.PROGRESS}:{opening + 1}: missing three-line UML header")
        question, modules, rules = [common.standard.field_value(doc, opening - 3 + i, label)
                                    for i, label in enumerate(labels)]
        if not question:
            raise ValueError(f"{common.PROGRESS}:{opening + 1}: empty UML decision question")
        bundle = common.read_standard(snapshot)
        refs = bundle[0].items if bundle else {}
        configured = config.get("modules", {})
        for module in modules.split(","):
            ref, separator, raw_path = module.strip().partition("=")
            if not separator or not ref.startswith("MOD-") or ref not in refs:
                raise ValueError(f"{common.PROGRESS}:{opening + 1}: invalid module binding {module!r}")
            is_planned = raw_path.startswith("planned ")
            path = raw_path.removeprefix("planned ").rstrip("/")
            if path != ".":
                common.relative_path(path)
            registered = configured.get(ref, configured.get(ref.partition("@")[0]))
            if isinstance(registered, dict):
                registered = registered.get("path")
            if registered is None or registered.rstrip("/") != path:
                raise ValueError(f"{common.PROGRESS}:{opening + 1}: module {ref} lacks matching config path")
            if is_planned and closing:
                raise ValueError(f"{common.PROGRESS}:{opening + 1}: unresolved planned module {module}")
            if not is_planned and path != "." and not (snapshot.directory(path) or snapshot.read(path)):
                raise ValueError(f"{common.PROGRESS}:{opening + 1}: missing As-Built path {path}")
        for raw in rules.split(","):
            ref = raw.strip()
            if not ref.startswith("PR-") or ref not in refs:
                raise ValueError(f"{common.PROGRESS}:{opening + 1}: unrecognized UML rule {ref}")


def task_rows(snapshot):
    import harness_common as common

    test = snapshot.optional("harness/TEST.md")
    rows = common.table(test.decode(), "任务", common.TASK_COLS, "harness/TEST.md") if test is not None else []
    return {row["TST"]: row for _, row in rows}


def check_v3_tables(snapshot, config, bundle):
    import harness_common as common
    from harness_slice import active_slice, batch_for, flows, state, GAP_ID, SLICE_ID

    sequence = snapshot.text(common.SEQUENCE)
    slices, gaps = state(sequence)
    gap_ids = {row["GAP"] for _, row in gaps}
    if any(not GAP_ID.fullmatch(gap) for gap in gap_ids):
        raise ValueError(f"{common.SEQUENCE}: invalid GAP ID")
    consumed = set()
    active_slice(snapshot)
    for _, row in slices:
        sid, gid = row["切片"], row["GAP"]
        if not SLICE_ID.fullmatch(sid) or gid not in gap_ids or gid in consumed:
            raise ValueError(f"{common.SEQUENCE}: invalid slice or shared/unregistered GAP {sid}/{gid}")
        consumed.add(gid)
        status = row["状态"]
        if status not in {"OPEN", "RUNNING", "NEEDS_SPEC", "DONE"}:
            raise ValueError(f"{common.SEQUENCE}: invalid state {status}")
        if status != "OPEN":
            flows(row)
            revision, _ = common.frozen_scope(snapshot, row["范围"])
            if revision != row["spec_rev"] or not re.fullmatch(r"build-[0-9a-f]{64}", row["start_build_id"]):
                raise ValueError(f"{common.SEQUENCE}: {sid} binding has drifted")
        if config["mode"] == "full" and status != "OPEN":
            batch_for(sequence, sid)
    batches = common.table(sequence, "批次", common.BATCH_COLS, optional=config["mode"] != "full")
    batch_ids = {row["批次"] for _, row in batches}
    done = {row["批次"] for _, row in batches if row["状态"] == "DONE"}
    if any(not re.fullmatch(r"BATCH-\d{2}", batch) for batch in batch_ids):
        raise ValueError(f"{common.SEQUENCE}: invalid BATCH ID")
    dep_graph = {}
    slice_states = {row["切片"]: row["状态"] for _, row in slices}
    for _, row in batches:
        deps = set(row["依赖批次"].replace(",", " ").split()) - {"-"}
        members = set(row["切片"].replace(",", " ").split()) - {"-"}
        batch = row["批次"]
        dep_graph[batch] = deps
        if not deps <= batch_ids or not members <= slice_states.keys():
            raise ValueError(f"{common.SEQUENCE}: dangling batch dependency or membership for {batch}")
        if batch in done and (not deps <= done or any(slice_states[m] != "DONE" for m in members)):
            raise ValueError(f"{common.SEQUENCE}: {batch} is DONE with unfinished dependencies or slices")
    for batch, deps in dep_graph.items():
        seen = set()
        pending = list(deps)
        while pending:
            dependency = pending.pop()
            if dependency == batch:
                raise ValueError(f"{common.SEQUENCE}: batch dependency cycle at {batch}")
            if dependency not in seen:
                seen.add(dependency)
                pending.extend(dep_graph[dependency])
    tasks = task_rows(snapshot)
    scopes = bundle[0].scopes if bundle else {}
    items = bundle[0].items if bundle else {}
    slice_map = {row["切片"]: row for _, row in slices}
    test_text = (snapshot.optional("harness/TEST.md") or b"").decode()
    gh = {match[1] for line in strip_html_comments(strip_code_fences(test_text)).splitlines()
          if (match := re.match(r"^(?:-\s+|\|\s*)`?(GH-\d{3})\b", line))}
    for task, row in tasks.items():
        if not re.fullmatch(r"TST-\d{3}", task) or row["切片"] not in slice_map:
            raise ValueError(f"harness/TEST.md: invalid task/slice edge {task}")
        scope, ref, case, rule = (row[key] for key in ("范围", "条款", "case", "PR"))
        if not any((item["ref"], item["case"]) == (ref, case) for item in scopes.get(scope, [])):
            raise ValueError(f"harness/TEST.md: {task} references a case outside the fixed denominator")
        bound = slice_map[row["切片"]]["范围"]
        if bound not in ("", "-", scope):
            raise ValueError(f"harness/TEST.md: {task} points outside its slice’s scope")
        if rule != "-" and (rule not in items or not rule.startswith("PR-")):
            raise ValueError(f"harness/TEST.md: {task} rule is undefined")
        if not set(re.findall(r"GH-\d{3}", row["GH"])) <= gh:
            raise ValueError(f"harness/TEST.md: {task} references an undefined GH")
        path = row["任务路径"].strip("`")
        if (not path.startswith("harness/test/tasks/") or not path.endswith(".md")
                or Path(path).name in ("_template.md", "README.md") or not snapshot.read(path)):
            raise ValueError(f"harness/TEST.md: {task} needs an existing task card")
    prose = strip_html_comments(strip_code_fences(test_text))
    for batch in re.findall(r"DEFERRED\(\s*(BATCH-\d{2})(?=\s*[:：)])", prose):
        if batch not in batch_ids and config["mode"] == "lite" and config.get("scaffold", {}).get("legacy_migration"):
            continue
        if batch not in batch_ids or batch in done:
            raise ValueError(f"harness/TEST.md: undefined or expired deferral {batch}")


def trusted_standard(snapshot, base=None):
    import harness_common as common

    root = snapshot.root
    if base:
        return [common.Snapshot(root, base)]
    if snapshot.staged or snapshot.ref is None:
        head = common.git_bytes(root, "rev-parse", "--verify", "HEAD", optional=True)
        return [common.Snapshot(root, head.decode().strip())] if head else []
    raw = common.git_bytes(root, "rev-list", "--parents", "-n", "1", snapshot.ref)
    return [common.Snapshot(root, parent) for parent in raw.decode().split()[1:]]


def lint_v3(snapshot, *, strict=False, base=None, release=False):
    import harness_common as common
    from harness_index import V3_INDEX, render_v3_index
    from harness_slice import active_slice

    result = LintResult()
    try:
        layout = common.detect_layout(snapshot)
        result.meta["layout"] = layout
        bundle = common.read_standard(snapshot)
        if snapshot.entries is not None or common.git_bytes(snapshot.root, "rev-parse", "--verify", "HEAD",
                                                            optional=True) is not None:
            for previous in trusted_standard(snapshot, base):
                old_lock = previous.optional(common.STANDARD_LOCK)
                if old_lock is not None:
                    common.protect_frozen(common.standard.strict_json(old_lock.decode()),
                                          bundle[1] if bundle else {"items": []}, "trusted Git tree")
                if snapshot.entries is not None and previous.mode(common.CONFIG) and snapshot.mode(common.CONFIG):
                    old_active = active_slice(previous)
                    if old_active and previous.mode(common.STANDARD_LOCK):
                        old_docs = {(path, previous.mode(path), common.standard.sha256(previous.read(path)))
                                    for path in previous.files() if path.startswith("docs/")}
                        new_docs = {(path, snapshot.mode(path), common.standard.sha256(snapshot.read(path)))
                                    for path in snapshot.files() if path.startswith("docs/")}
                        if old_docs != new_docs:
                            raise ValueError("docs/ changed from a RUNNING slice; commit the B/C/D return before standard changes")
        if layout not in ("lite", "full"):
            if release:
                raise ValueError("Release requires Full Harness")
            return result
        config = common.load_config(snapshot)
        capabilities = config["enabled_capabilities"]
        if layout == "full" and set(capabilities) != set(common.CAPABILITIES):
            raise ValueError("Full Harness requires all capabilities")
        required = list(common.BASE_FILES)
        if layout == "full":
            required.extend((".agent/rules/harness-routing.md", ".agent/skills/project-acceptance/SKILL.md"))
            if config.get("scaffold", {}).get("ci", True):
                required.extend((".github/workflows/harness-gate.yml", ".github/PULL_REQUEST_TEMPLATE.md"))
            if config.get("scaffold", {}).get("githooks", True):
                required.extend((".githooks/pre-commit", ".githooks/commit-msg"))
        for capability in capabilities:
            required.extend(common.CAPABILITIES[capability])
        for path in required:
            if not snapshot.mode(path):
                result.errors.append(f"[{path}] Missing required file")
            else:
                snapshot.read(path)
                if path.endswith(".md"):
                    result.checked_docs.append(path)
        if result.errors:
            return result
        review = snapshot.text("harness/REVIEW.md")
        if len(review.splitlines()) > 35:
            result.errors.append("[harness/REVIEW.md] Exceeds 35 physical lines")
        if snapshot.entries is None:
            for capability, directories in {"deployment": ["harness/deployment"],
                                            "evidence": ["harness/evidence", "harness/assets/acceptance"]}.items():
                if capability in capabilities:
                    for path in directories:
                        if not snapshot.directory(path):
                            result.errors.append(f"[{path}] Missing enabled capability directory")
        registered_tasks = task_rows(snapshot)
        seen_runs = set()
        for path in snapshot.files():
            if not path.endswith(".md") or not path.startswith(("harness/", "docs/")):
                continue
            text = snapshot.text(path)
            check_secrets(path, text, result)
            if path == "harness/TEST.md" or path.startswith("harness/test/"):
                for label, pattern in HOLDOUT_LEAK_PATTERNS:
                    if pattern.search(text):
                        result.errors.append(f"[{path}] Holdout path leaked ({label})")
            if path.startswith("harness/test/runs/") and not path.endswith(("/README.md", "/_template.md")):
                from harness_acceptance import validate_v3_run
                _, run = validate_v3_run(path, text)
                if run["run_id"] in seen_runs:
                    raise ValueError(f"{path}: duplicate run_id {run['run_id']}")
                seen_runs.add(run["run_id"])
                for assertion in run["assertions"]:
                    task = assertion.get("task")
                    if not task:
                        continue
                    row = registered_tasks.get(task)
                    if not row or (row["切片"], row["范围"], row["条款"], row["case"]) != (
                            run["slice"], assertion["scope"], assertion["standard"], assertion["case"]):
                        raise ValueError(f"{path}: assertion links an unregistered or unrelated task {task}")
        validate_as_built(snapshot, config)
        check_v3_tables(snapshot, config, bundle)
        current = snapshot.read(V3_INDEX)
        if render_v3_index(snapshot, current.decode()) != current:
            result.errors.append(f"[{V3_INDEX}] Index drift; run harness index --apply")
        if strict:
            check_v3_playwright(snapshot, result)
        if release:
            from harness_acceptance import verify_v3_release
            verify_v3_release(snapshot)
    except (OSError, ValueError, TypeError, KeyError) as error:
        result.errors.append(str(error))
    return result


def check_v3_playwright(snapshot, result):
    # Reuse the legacy static G1 scanner with the candidate snapshot materialized
    # outside the repository. Its discovery then cannot see an unstaged repair.
    import tempfile

    with tempfile.TemporaryDirectory(prefix="harness-playwright-lint-") as directory:
        target = Path(directory)
        for path in snapshot.files(build=True):
            if snapshot.mode(path) not in ("100644", "100755"):
                continue
            if "playwright.config." in path or re.search(r"\.(?:spec|test)\.(?:ts|tsx|js|jsx|mjs|cjs)$", path):
                dest = target / path
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(snapshot.read(path))
        check_playwright_static_hygiene(target, True, result)


def lint_dispatch(root, *, strict=False, staged=False, ref=None, verify_release_sha=None, base=None):
    import harness_common as common

    try:
        snapshot = common.Snapshot(root, verify_release_sha if verify_release_sha is not None else ref, staged)
        layout = common.detect_layout(snapshot)
        if layout in ("lite", "full", "standard-only") or base:
            return lint_v3(snapshot, strict=strict, base=base, release=verify_release_sha is not None)
        if ref is not None and verify_release_sha is None:
            import tempfile

            with tempfile.TemporaryDirectory(prefix="harness-legacy-ref-") as directory:
                target = Path(directory)
                for path in snapshot.files():
                    if snapshot.mode(path) in ("100644", "100755"):
                        dest = target / path
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        dest.write_bytes(snapshot.read(path))
                return _lint_legacy_workspace(target, strict=strict)
        return _lint_legacy_workspace(root, strict=strict, staged=staged, verify_release_sha=verify_release_sha)
    except (ValueError, OSError, TypeError, KeyError) as error:
        return LintResult(errors=[str(error)])


def lint_workspace(workspace, strict=False, staged=False, verify_release_sha=None, *, ref=None):
    if not Path(__file__).with_name("harness_common.py").is_file():
        return _lint_legacy_workspace(workspace, strict=strict, staged=staged,
                                      verify_release_sha=verify_release_sha)
    return lint_dispatch(workspace.resolve(), strict=strict, staged=staged, ref=ref,
                         verify_release_sha=verify_release_sha)


def lint_command(root, args):
    import harness_common as common

    if args.verify_release_sha and (args.staged or args.ref):
        raise ValueError("Select one Git snapshot or release ref")
    result = lint_dispatch(root, strict=args.strict or args.staged, staged=args.staged,
                           ref=args.ref, verify_release_sha=args.verify_release_sha, base=args.base)
    common.emit(result.to_dict(), args.as_json)
    return int(not result.ok)

if __name__ == "__main__":
    raise SystemExit(main())
