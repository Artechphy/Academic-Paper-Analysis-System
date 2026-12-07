#!/usr/bin/env python3
"""Zero-dependency index generator and drift checker for Project Harness docs/INDEX.md.

Runs cleanly under `/usr/bin/python3 -I` (isolated mode). Maintains 3 managed
`HARNESS:SLOT` blocks inside `docs/INDEX.md`:
  - READING_PATHS
  - DOC_TREE
  - ID_GLOSSARY
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path, PurePosixPath
from typing import Any, Optional

INDEX_REL = "docs/INDEX.md"

TOP_LEVEL_MAPS: tuple[tuple[str, Optional[str]], ...] = (
    ("ARCHITECTURE.md", None),
    ("REQUIREMENT.md", "requirement"),
    ("FLOW.md", "flow"),
    ("DESIGN.md", "design"),
    ("TASK_SEQUENCE.md", None),
    ("TEST.md", "test"),
    ("DEPLOYMENT.md", "deployment"),
    ("ACCEPTANCE.md", None),
)

DOMAIN_SUBDIR_MAP: dict[str, str] = {
    doc: subdir for doc, subdir in TOP_LEVEL_MAPS if subdir is not None
}

ID_SPECS: tuple[tuple[str, str, Optional[str], str], ...] = (
    ("REQ", "REQUIREMENT.md", "requirement", r"\bREQ-\d{3}\b"),
    ("UC", "REQUIREMENT.md", "requirement", r"\bUC-\d{3}\b"),
    ("BR", "REQUIREMENT.md", "requirement", r"\bBR-\d{3}\b"),
    ("CON", "REQUIREMENT.md", "requirement", r"\bCON-\d{3}\b"),
    ("NFR", "REQUIREMENT.md", "requirement", r"\bNFR-\d{3}\b"),
    ("FLOW", "FLOW.md", "flow", r"\bFLOW-\d{3}\b"),
    ("MOD", "DESIGN.md", "design", r"\bMOD-[A-Z0-9]{2,8}\b"),
    ("DB", "DESIGN.md", "design", r"\bDB-\d{3}\b"),
    ("API", "DESIGN.md", "design", r"\bAPI-\d{3}\b"),
    ("ADR", "DESIGN.md", "design", r"\bADR-\d{3}\b"),
    ("BATCH", "TASK_SEQUENCE.md", None, r"\bBATCH-\d{2}\b"),
    ("GH", "TEST.md", "test", r"\bGH-\d{3}\b"),
    ("TST", "TEST.md", "test", r"\bTST-\d{3}\b"),
    ("ACC", "ACCEPTANCE.md", None, r"\bACC-\d{3}\b"),
)

SLOT_NAMES: tuple[str, ...] = ("READING_PATHS", "DOC_TREE", "ID_GLOSSARY")
SLOT_MARK_RE = re.compile(r"^\s*<!--\s*HARNESS:SLOT:([A-Z_]+):(START|END)\s*-->\s*$")
IGNORED_SUBDOC_NAMES = {"_template.md", "README.md"}


class IndexErrorValue(ValueError):
    """Raised when docs/INDEX.md slot structure is invalid."""


def _run_git(repo_root: Path, args: list[str]) -> Optional[bytes]:
    cp = subprocess.run(["git", "-C", str(repo_root), *args], capture_output=True)
    return cp.stdout if cp.returncode == 0 else None


class DocSnapshot:
    """Read docs/ uniformly from worktree (ref=None), Git index (ref=''), or a Git commit."""

    def __init__(self, repo_root: Path, ref: Optional[str] = None) -> None:
        self.repo_root = repo_root.resolve()
        self.ref = ref

    def read_text(self, rel_posix: str) -> Optional[str]:
        if self.ref is not None:
            raw = _run_git(self.repo_root, ["show", f"{self.ref}:{rel_posix}"])
            return raw.decode("utf-8", errors="replace") if raw is not None else None
        path = self.repo_root / rel_posix
        if path.is_symlink() or not path.is_file() or path.resolve() != path:
            return None
        try:
            return path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None

    @staticmethod
    def _is_eligible_doc_rel(rel: str) -> bool:
        if not rel.startswith("docs/") or not rel.endswith(".md"):
            return False
        parts = PurePosixPath(rel).parts
        if any(part.startswith(".") for part in parts):
            return False
        if any(part in ("evidence", "assets") for part in parts[1:-1]):
            return False
        return True

    def list_docs_files(self) -> list[str]:
        """Return sorted relative POSIX paths under `docs/` ending with `.md`."""
        if self.ref is not None:
            found: list[str] = []
            if self.ref == "":
                raw = _run_git(self.repo_root, ["ls-files", "--stage", "-z", "--", "docs"])
                if raw is None:
                    return []
                for entry in raw.split(b"\0"):
                    if not entry or b"\t" not in entry:
                        continue
                    meta, path_b = entry.split(b"\t", 1)
                    mode = meta.split(b" ", 1)[0]
                    if mode not in (b"100644", b"100755"):
                        continue
                    rel = os.fsdecode(path_b)
                    if self._is_eligible_doc_rel(rel):
                        found.append(rel)
            else:
                raw = _run_git(self.repo_root, ["ls-tree", "-r", "-z", self.ref, "--", "docs"])
                if raw is None:
                    return []
                for entry in raw.split(b"\0"):
                    if not entry or b"\t" not in entry:
                        continue
                    meta, path_b = entry.split(b"\t", 1)
                    mode = meta.split(b" ", 1)[0]
                    if mode not in (b"100644", b"100755"):
                        continue
                    rel = os.fsdecode(path_b)
                    if self._is_eligible_doc_rel(rel):
                        found.append(rel)
            return sorted(set(found))

        docs_dir = self.repo_root / "docs"
        if not docs_dir.is_dir() or docs_dir.is_symlink() or docs_dir.resolve() != docs_dir:
            return []
        found = []
        for root_dir, dirnames, filenames in os.walk(docs_dir):
            cur_dir = Path(root_dir)
            if cur_dir.resolve() != cur_dir:
                dirnames[:] = []
                continue
            dirnames[:] = sorted(
                d
                for d in dirnames
                if not d.startswith(".")
                and d not in ("evidence", "assets")
                and not (cur_dir / d).is_symlink()
            )
            for fname in sorted(filenames):
                if not fname.endswith(".md"):
                    continue
                fp = cur_dir / fname
                if fp.is_symlink() or not fp.is_file() or fp.resolve() != fp:
                    continue
                try:
                    rel = fp.relative_to(self.repo_root).as_posix()
                except ValueError:
                    continue
                if self._is_eligible_doc_rel(rel):
                    found.append(rel)
        return sorted(found)


def parse_frontmatter(text: str) -> tuple[dict[str, Any], str, int]:
    """Return (frontmatter_dict, body_text, body_start_line_1based)."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text, 1
    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        return {}, text, 1

    data: dict[str, Any] = {}
    for raw in lines[1:end_idx]:
        stripped = raw.strip()
        if not stripped or stripped.startswith("#") or ":" not in stripped:
            continue
        key, raw_val = stripped.split(":", 1)
        key = key.strip()
        val = raw_val.strip()
        # Strip inline trailing comments outside quotes/brackets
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
            data[key] = [item.strip().strip("\"'") for item in inner.split(",") if item.strip()] if inner else []
        elif (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
            data[key] = val[1:-1]
        elif val.lower() in ("true", "false"):
            data[key] = val.lower() == "true"
        elif re.fullmatch(r"-?\d+", val):
            data[key] = int(val)
        else:
            data[key] = val
    body = "\n".join(lines[end_idx + 1 :])
    return data, body, end_idx + 2


def iter_visible_lines(text: str, start_line: int = 1):
    """Yield (line_no_1based, visible_line_text) skipping code fences and HTML comments."""
    fence: Optional[str] = None
    in_comment = False
    for offset, raw in enumerate(text.splitlines()):
        line_no = start_line + offset
        stripped = raw.strip()
        fence_m = re.match(r"^(`{3,}|~{3,})(.*)$", stripped)
        if fence_m and not in_comment:
            token, suffix = fence_m.groups()
            if fence is None:
                fence = token
                continue
            if token[0] == fence[0] and len(token) >= len(fence) and not suffix.strip():
                fence = None
                continue
        if fence is not None:
            continue

        line = raw
        if in_comment:
            if "-->" in line:
                line = line.split("-->", 1)[1]
                in_comment = False
            else:
                continue

        # Remove complete inline HTML comments first
        line = re.sub(r"<!--.*?-->", "", line)
        if "<!--" in line:
            line = line.split("<!--", 1)[0]
            in_comment = True

        yield line_no, line


def _escape_cell(value: str) -> str:
    cleaned = re.sub(r"\s+", " ", value).strip()
    cleaned = cleaned.replace("|", "&#124;")
    return cleaned or "—"


def _first_heading(body: str) -> str:
    for _, line in iter_visible_lines(body):
        m = re.match(r"^#\s+(.+)$", line.strip())
        if m:
            return m.group(1).strip()
    return ""


def _clean_summary_text(raw: str) -> str:
    txt = re.sub(r"<!--.*?-->", "", raw)
    txt = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", txt)
    txt = txt.replace("`", "").replace("**", "").replace("__", "")
    txt = re.sub(r"\s+", " ", txt).strip(" :-—–|•·")
    if len(txt) > 84:
        txt = txt[:81].rstrip() + "..."
    return txt


def _extract_id_summary(line: str, item_id: str) -> tuple[int, str]:
    """Return (priority_score, summary_text) for an ID occurrence on a visible line.

    Higher priority_score means a stronger definition site:
      3 = markdown heading starting with ID
      2 = markdown table row with ID in first cell
      1 = bullet/list item starting with ID
      0 = incidental mention
    """
    stripped = line.strip()
    heading_m = re.match(r"^#{2,6}\s+(.*)$", stripped)
    if heading_m:
        rest = heading_m.group(1)
        if re.match(rf"^[`*]*(?:\[)?{re.escape(item_id)}\b", rest):
            cleaned = _clean_summary_text(re.sub(rf"^[`*]*(?:\[)?{re.escape(item_id)}[`*\]]*", "", rest))
            return 3, cleaned

    if stripped.startswith("|") and stripped.endswith("|"):
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        if cells and item_id in cells[0]:
            for cell_txt in cells[1:]:
                cand = _clean_summary_text(cell_txt)
                if cand and cand.lower() not in ("—", "-", "tbd", "todo", "n/a", "无"):
                    return 2, cand
            return 2, ""

    bullet_m = re.match(rf"^[-*+]\s+[`*]*(?:\[)?{re.escape(item_id)}[`*\]]*(.*)$", stripped)
    if bullet_m:
        return 1, _clean_summary_text(bullet_m.group(1))

    # Incidental mention
    without_id = stripped.replace(item_id, "")
    return 0, _clean_summary_text(without_id)


def _doc_status_label(fm: dict[str, Any], rel_posix: str) -> str:
    if rel_posix.startswith("docs/test/runs/") or str(fm.get("doc_id") or "") == "TEST_RUN":
        er = str(fm.get("exec_result") or "?").strip()
        av = str(fm.get("analysis_verdict") or "?").strip()
        return f"`{er}` / `{av}`"
    st = str(fm.get("status") or "").strip()
    if st:
        return f"`{st}`"
    if fm.get("acceptance_status"):
        return f"`{fm['acceptance_status']}`"
    return "—"


def _doc_summary_label(fm: dict[str, Any], body: str) -> str:
    for key in ("summary", "title"):
        val = str(fm.get(key) or "").strip()
        if val:
            return _escape_cell(val)
    h1 = _first_heading(body)
    return _escape_cell(h1) if h1 else "—"


def collect_index_data(snapshot: DocSnapshot) -> dict[str, Any]:
    all_files = snapshot.list_docs_files()
    all_set = set(all_files)

    doc_entries: list[dict[str, Any]] = []
    # Map doc_rel -> (fm, body, body_start_line, line_count)
    parsed: dict[str, tuple[dict[str, Any], str, int, int]] = {}
    for rel in all_files:
        if rel == INDEX_REL:
            continue
        raw = snapshot.read_text(rel)
        if raw is None:
            continue
        fm, body, body_start = parse_frontmatter(raw)
        parsed[rel] = (fm, body, body_start, len(raw.splitlines()))

    for top_name, subdir in TOP_LEVEL_MAPS:
        top_rel = f"docs/{top_name}"
        children: list[dict[str, Any]] = []
        if subdir:
            prefix = f"docs/{subdir}/"
            for rel in all_files:
                if not rel.startswith(prefix):
                    continue
                if Path(rel).name in IGNORED_SUBDOC_NAMES:
                    continue
                if rel not in parsed:
                    continue
                fm, body, _, line_count = parsed[rel]
                children.append(
                    {
                        "rel": rel,
                        "docs_rel": rel.removeprefix("docs/"),
                        "summary": _doc_summary_label(fm, body),
                        "lines": line_count,
                        "status": _doc_status_label(fm, rel),
                    }
                )
        if top_rel in parsed:
            fm, body, _, line_count = parsed[top_rel]
            doc_entries.append(
                {
                    "rel": top_rel,
                    "docs_rel": top_name,
                    "summary": _doc_summary_label(fm, body),
                    "lines": line_count,
                    "status": _doc_status_label(fm, top_rel),
                    "children": children,
                }
            )

    # Collect IDs across each owning domain
    glossary: list[dict[str, Any]] = []
    for prefix, owner_doc, subdir, pattern in ID_SPECS:
        pat = re.compile(pattern)
        # Candidate files in owner domain: subdocs first (higher specificity when equal priority)
        domain_files: list[tuple[str, bool]] = []
        if subdir:
            sub_prefix = f"docs/{subdir}/"
            for rel in all_files:
                if not rel.startswith(sub_prefix):
                    continue
                if Path(rel).name in IGNORED_SUBDOC_NAMES:
                    continue
                # Dynamic run records do not own TST/GH definitions
                if subdir == "test" and rel.startswith("docs/test/runs/"):
                    continue
                if rel in parsed:
                    domain_files.append((rel, True))
        top_rel = f"docs/{owner_doc}"
        if top_rel in parsed:
            domain_files.append((top_rel, False))

        best_by_id: dict[str, tuple[tuple[int, int, int], str, str, int]] = {}
        for rel, is_subdoc in domain_files:
            _, body, body_start, _ = parsed[rel]
            for line_no, line in iter_visible_lines(body, start_line=body_start):
                if "_template.md" in line:
                    continue
                found_ids = pat.findall(line)
                if not found_ids:
                    continue
                for item_id in found_ids:
                    prio, summary = _extract_id_summary(line, item_id)
                    rank = (prio, 1 if is_subdoc else 0, 1 if summary else 0)
                    prev = best_by_id.get(item_id)
                    if prev is None or rank > prev[0]:
                        best_by_id[item_id] = (rank, summary, rel.removeprefix("docs/"), line_no)

        for item_id in sorted(best_by_id):
            _, summary, docs_rel, line_no = best_by_id[item_id]
            glossary.append(
                {
                    "id": item_id,
                    "summary": _escape_cell(summary) if summary else "—",
                    "docs_rel": docs_rel,
                    "line": line_no,
                }
            )

    return {
        "doc_entries": doc_entries,
        "glossary": glossary,
        "has_index": INDEX_REL in all_set,
    }


def render_slots(data: dict[str, Any]) -> dict[str, list[str]]:
    reading_paths = [
        "- **看全局（项目全貌与治理规则）**：[README.md](../README.md) → [INDEX.md](INDEX.md) → [ARCHITECTURE.md](ARCHITECTURE.md)",
        "- **做开发（按业务域两跳读取）**：[TASK_SEQUENCE.md](TASK_SEQUENCE.md) → [REQUIREMENT.md](REQUIREMENT.md) / [FLOW.md](FLOW.md) → [DESIGN.md](DESIGN.md)（仅按地图打开目标域小写子文档）",
        "- **做测试（四阶段闭环）**：[TEST.md](TEST.md)（锁标准） → `docs/test/tasks/<domain>.md`（拆任务） → `./script/_run_with_log.sh`（紧凑执行） → `docs/test/runs/<run>.md`（测后反 Goodhart 分析）",
        "- **做验收（汇总与签认）**：`docs/test/runs/*.md` → `./script/harness_acceptance.py build --apply` → [ACCEPTANCE.md](ACCEPTANCE.md)",
    ]

    doc_tree = [
        "| 文档（全大写地图 → 小写实现） | 摘要 | 行数 | 状态 |",
        "| --- | --- | ---: | --- |",
    ]
    doc_entries = data["doc_entries"]
    if not doc_entries:
        doc_tree.append("| 暂无已索引文档 | — | 0 | — |")
    else:
        for entry in doc_entries:
            doc_tree.append(
                f"| **[{entry['docs_rel']}]({entry['docs_rel']})** | {entry['summary']} | {entry['lines']} | {entry['status']} |"
            )
            for child in entry["children"]:
                doc_tree.append(
                    f"| ↳ [{child['docs_rel']}]({child['docs_rel']}) | {child['summary']} | {child['lines']} | {child['status']} |"
                )

    glossary_rows = data["glossary"]
    if not glossary_rows:
        id_glossary = ["暂无已定义 ID。"]
    else:
        id_glossary = [
            "| ID | 一句话摘要 | 来源链接 |",
            "| --- | --- | --- |",
        ]
        for row in glossary_rows:
            link = f"[{row['docs_rel']}#L{row['line']}]({row['docs_rel']}#L{row['line']})"
            id_glossary.append(f"| `{row['id']}` | {row['summary']} | {link} |")

    return {
        "READING_PATHS": reading_paths,
        "DOC_TREE": doc_tree,
        "ID_GLOSSARY": id_glossary,
    }


def find_slots(text: str, names=SLOT_NAMES, path=INDEX_REL) -> dict[str, tuple[int, int]]:
    ranges: dict[str, tuple[int, int]] = {}
    opened: Optional[tuple[str, int]] = None
    fence: Optional[str] = None
    for idx, raw in enumerate(text.splitlines()):
        stripped = raw.strip()
        fence_m = re.match(r"^(`{3,}|~{3,})(.*)$", stripped)
        if fence_m:
            token, suffix = fence_m.groups()
            if fence is None:
                fence = token
                continue
            if token[0] == fence[0] and len(token) >= len(fence) and not suffix.strip():
                fence = None
                continue
        if fence is not None:
            continue
        if "HARNESS:SLOT:" not in raw:
            continue
        m = SLOT_MARK_RE.fullmatch(raw)
        if not m or m.group(1) not in names:
            raise IndexErrorValue(f"Invalid or unknown HARNESS:SLOT marker on line {idx + 1}")
        name, action = m.groups()
        if action == "START":
            if opened is not None or name in ranges:
                raise IndexErrorValue(f"Nested or duplicate HARNESS:SLOT:{name} on line {idx + 1}")
            opened = (name, idx)
        else:
            if opened is None or opened[0] != name:
                raise IndexErrorValue(f"Unexpected or mismatched HARNESS:SLOT:{name}:END on line {idx + 1}")
            ranges[name] = (opened[1], idx)
            opened = None
    if opened is not None:
        raise IndexErrorValue(f"Unclosed HARNESS:SLOT:{opened[0]}")
    missing = [name for name in names if name not in ranges]
    if missing:
        raise IndexErrorValue(f"Missing HARNESS:SLOT blocks in {path}: {', '.join(missing)}")
    return ranges


def default_index_skeleton(project_name: str, today: Optional[str] = None) -> str:
    date_str = today or datetime.date.today().isoformat()
    return (
        "---\n"
        "doc_id: INDEX\n"
        f"title: {project_name} 文档总索引与全局 ID 速查\n"
        "summary: 自动生成的文档导航、阅读动线、两层文档树与全局 ID 速查表\n"
        "version: 2.0.0\n"
        "status: active\n"
        "owner: orchestrator\n"
        f'updated_at: "{date_str}"\n'
        "---\n\n"
        f"# INDEX — {project_name} 文档总索引\n\n"
        "> **防断心流导航**：本文件由 `script/harness_index.py --apply` 自动维护以下三个托管槽位，**无需手工维护文档树与 ID 列表**。\n\n"
        "## 1. 按场景阅读动线\n\n"
        "<!-- HARNESS:SLOT:READING_PATHS:START -->\n"
        "<!-- HARNESS:SLOT:READING_PATHS:END -->\n\n"
        "## 2. 两层文档树（全大写地图 → 小写实现）\n\n"
        "<!-- HARNESS:SLOT:DOC_TREE:START -->\n"
        "<!-- HARNESS:SLOT:DOC_TREE:END -->\n\n"
        "## 3. 全局 ID 速查表\n\n"
        "<!-- HARNESS:SLOT:ID_GLOSSARY:START -->\n"
        "<!-- HARNESS:SLOT:ID_GLOSSARY:END -->\n"
    )


def sync_index_text(existing_text: str, data: dict[str, Any]) -> str:
    ranges = find_slots(existing_text)
    rendered = render_slots(data)
    lines = existing_text.splitlines(keepends=True)
    for name, (start, end) in sorted(ranges.items(), key=lambda item: item[1], reverse=True):
        newline = "\r\n" if lines[start].endswith("\r\n") else "\n"
        lines[start + 1 : end] = [line + newline for line in rendered[name]]
    return "".join(lines)


def check_index_drift(repo_root: Path, ref: Optional[str] = None) -> tuple[bool, str, Optional[str]]:
    """Check whether docs/INDEX.md exists and matches generated slots.

    Returns (exists, status, message) where status is one of:
      'missing', 'ok', 'drifted', 'invalid'
    """
    snapshot = DocSnapshot(repo_root, ref=ref)
    existing = snapshot.read_text(INDEX_REL)
    if existing is None:
        return False, "missing", None
    data = collect_index_data(snapshot)
    try:
        rendered = sync_index_text(existing, data)
    except IndexErrorValue as exc:
        return True, "invalid", str(exc)
    if rendered != existing:
        return True, "drifted", "docs/INDEX.md is out of sync with docs/ tree or IDs; run `script/harness_index.py --apply`."
    return True, "ok", None


def _atomic_write(path: Path, text: str) -> None:
    if path.is_symlink() or path.resolve() != path:
        raise IndexErrorValue(f"Refusing to write through symlink: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.parent.resolve() != path.parent:
        raise IndexErrorValue(f"Refusing to write inside symlinked directory: {path.parent}")
    data = text.encode("utf-8")
    if path.is_file() and path.read_bytes() == data:
        return
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            stream.write(data)
            stream.close()
            tmp.chmod(0o644)
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)


def refresh_index(repo_root: Path, apply: bool = False) -> dict[str, Any]:
    root = repo_root.resolve()
    if Path(__file__).with_name("harness_common.py").is_file():
        import harness_common as common

        current = common.Snapshot(root)
        layout = common.detect_layout(current)
        if layout == "standard-only":
            raise IndexErrorValue("Standard-only workspace: no Harness index")
        if layout in ("lite", "full"):
            with common.workspace_lock(root, exclusive=apply):
                original = current.read(V3_INDEX)
                rendered = render_v3_index(current, original.decode())
                changed = original != rendered
                if changed and apply:
                    common.atomic_bytes(root / V3_INDEX, rendered)
            return {"ok": apply or not changed, "index_path": V3_INDEX,
                    "existed": True, "drifted": changed, "written": changed and apply}

    snapshot = DocSnapshot(root, ref=None)
    data = collect_index_data(snapshot)
    index_path = root / INDEX_REL
    existing = snapshot.read_text(INDEX_REL)
    base_text = existing if existing is not None else default_index_skeleton(root.name)
    rendered = sync_index_text(base_text, data)
    drifted = existing != rendered
    written = False
    if apply and drifted:
        _atomic_write(index_path, rendered)
        written = True
    doc_count = sum(1 + len(entry["children"]) for entry in data["doc_entries"])
    return {
        "ok": True if apply else (not drifted),
        "index_path": INDEX_REL,
        "existed": existing is not None,
        "drifted": drifted,
        "written": written,
        "doc_count": doc_count,
        "id_count": len(data["glossary"]),
    }


def main(argv: Optional[list[str]] = None) -> int:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    if Path(__file__).with_name("harness_common.py").is_file():
        from harness_common import forward_v3
        forwarded = forward_v3(argv, "index")
        if forwarded is not None:
            return forwarded
    parser = argparse.ArgumentParser(description="Generate or check Project Harness docs/INDEX.md.")
    parser.add_argument("--workspace", default=".", help="Path to target repository root.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true", help="Write updated docs/INDEX.md.")
    mode.add_argument("--check", action="store_true", help="Check whether docs/INDEX.md is up to date.")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output.")
    args = parser.parse_args(argv)

    apply_mode = bool(args.apply)
    if not args.apply and not args.check:
        args.check = True

    root = Path(args.workspace).resolve()
    try:
        info = refresh_index(root, apply=apply_mode)
    except (OSError, IndexErrorValue, ValueError) as exc:
        if args.as_json:
            sys.stdout.write(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False) + "\n")
        else:
            print(f"[harness_index] ERROR: {exc}", file=sys.stderr)
        return 1

    if args.as_json:
        sys.stdout.write(json.dumps(info, ensure_ascii=False, indent=2) + "\n")
    else:
        state = "UPDATED" if info["written"] else ("OK" if not info["drifted"] else "DRIFTED")
        print(
            f"[harness_index] {state} ({info['doc_count']} docs, {info['id_count']} IDs) -> {info['index_path']}"
        )
    if args.check and info["drifted"]:
        return 1
    return 0



V3_INDEX = "harness/INDEX.md"
V3_SLOTS = (*SLOT_NAMES, "TRACE")


def trace_v3(snapshot, bundle):
    import harness_common as common

    if not snapshot.mode(common.SEQUENCE):
        return [], {}
    sequence = snapshot.text(common.SEQUENCE)
    slices = {row["切片"]: row for _, row in common.table(sequence, "切片", common.SLICE_COLS)}
    batches = common.table(sequence, "批次", common.BATCH_COLS, optional=True)
    membership = {}
    for _, row in batches:
        for member in row["切片"].replace(",", " ").split():
            if member != "-":
                if member in membership:
                    raise ValueError(f"{common.SEQUENCE}: {member} belongs to multiple batches")
                membership[member] = row["批次"]
    items = {} if bundle is None else {entry["ref"]: entry for entry in bundle[1]["items"]}
    by_case = {}
    edges = []
    for slice_id, row in slices.items():
        scope = row["范围"]
        if scope in items and row["spec_rev"] not in {"", "-"}:
            edges.append({"scope": scope, "standard": scope, "slice": slice_id,
                          "batch": membership.get(slice_id)})
    test = snapshot.optional("harness/TEST.md")
    if test is not None:
        for _, row in common.table(test.decode(), "任务", common.TASK_COLS, "harness/TEST.md"):
            slice_id, scope, ref, case = (row[key] for key in ("切片", "范围", "条款", "case"))
            edge = {"scope": scope, "standard": ref, "case": case, "slice": slice_id,
                    "batch": membership.get(slice_id), "task": row["TST"],
                    "rule": row["PR"], "gh": row["GH"], "path": row["任务路径"]}
            if ref in items and len(items[ref]["contracts"]) == 1:
                edge["contract"] = "docs/" + items[ref]["contracts"][0]["path"]
            by_case[row["TST"]] = edge
            edges.append(edge)
    acceptance = snapshot.optional("harness/ACCEPTANCE.md")
    signoffs = set()
    if acceptance is not None:
        from harness_acceptance import BIND, criteria_digest, frontmatter, human_rows
        document = acceptance.decode()
        fm = frontmatter(document)
        if fm.get("acceptance_status") == "signed_off":
            for name, row in human_rows(document).items():
                bindings = BIND.findall(row.line)
                if row.signed and bindings == [(fm.get("candidate_sha"), criteria_digest(document, row))]:
                    signoffs.add(name)
    for path in snapshot.files():
        if (not path.startswith("harness/test/runs/") or not path.endswith(".md")
                or path.endswith(("/_template.md", "/README.md"))):
            continue
        text = snapshot.text(path)
        fm, _, _ = parse_frontmatter(text)
        if "HARNESS:RUN " not in text:
            continue
        data = common.run_evidence(text)
        for finding in data.get("assertions", []):
            entry = by_case.get(finding.get("task"))
            if entry and all(entry[key] == finding.get(key) for key in ("scope", "standard", "case")):
                edges.append(dict(entry, run=data["run_id"], assertion=finding["assertion"],
                                  acceptance=finding.get("acceptance"),
                                  analysis=fm.get("analysis_verdict"),
                                  signoff="signed" if finding.get("acceptance") in signoffs else "pending"))
    # No edge is inferred merely because a run and a task share a batch.
    unique = {common.standard.canonical_json(edge): edge for edge in edges}
    return [unique[key] for key in sorted(unique)], items


def render_v3_index(snapshot, text):
    import harness_common as common

    bundle = common.read_standard(snapshot)
    edges, items = trace_v3(snapshot, bundle)
    used = {edge["standard"] for edge in edges} | {edge["scope"] for edge in edges}
    used.update(edge["rule"] for edge in edges if edge.get("rule"))
    definitions = ["| REF | 声明 |", "| --- | --- |"]
    for ref in sorted(used & items.keys()):
        item = items[ref]
        link = f"../docs/{item['source']}#{item['anchor']}"
        definitions.append(f"| {ref} | [{item['source']}]({link}) |")
    keys = ("scope", "standard", "case", "slice", "batch", "rule", "task", "run", "assertion",
            "acceptance", "analysis", "signoff", "contract", "gh", "path")
    trace = ["| # | " + " | ".join(keys) + " |", "| " + " | ".join(["---"] * (len(keys) + 1)) + " |"]
    reverse = {}
    for i, edge in enumerate(edges, 1):
        values = [_escape_cell(str(edge[key])) if edge.get(key) else "-" for key in keys]
        trace.append(f"| {i} | " + " | ".join(values) + " |")
        for key in keys:
            if edge.get(key) and edge[key] != "-":
                reverse.setdefault((key, edge[key]), []).append(str(i))
    trace.extend(["", "| 反查字段 | 值 | 行 |", "| --- | --- | --- |"])
    trace.extend(f"| {key} | {_escape_cell(str(value))} | {', '.join(rows)} |"
                 for (key, value), rows in sorted(reverse.items()))
    files = [path.split("/", 1)[1] for path in snapshot.files() if path.startswith("harness/")
             and path.count("/") == 1 and path.endswith(".md") and path != V3_INDEX]
    reading = ["- [切片与缺口](TASK_SEQUENCE.md) → [实建进度](progress-log.md)"]
    reading.append("- [标准包](../docs/INDEX.md)" if bundle else "- 标准范围：unbound")
    slots = dict(zip(V3_SLOTS, (reading, [f"- [{path}]({path})" for path in files], definitions, trace)))
    bounds = find_slots(text, V3_SLOTS, V3_INDEX)
    lines = text.splitlines(keepends=True)
    for name, (start, end) in sorted(bounds.items(), key=lambda entry: entry[1], reverse=True):
        expected = f"<!-- HARNESS:SLOT:{name}:"
        if lines[start].rstrip("\r\n") != expected + "START -->" or lines[end].rstrip("\r\n") != expected + "END -->":
            raise IndexErrorValue(f"{V3_INDEX}:{start + 1}: marker must occupy its own line")
        newline = "\r\n" if lines[start].endswith("\r\n") else "\n"
        lines[start + 1:end] = [line + newline for line in slots[name]]
    return "".join(lines).encode("utf-8")


def index_command(root, args):
    import harness_common as common

    if args.apply and (args.staged or args.ref is not None):
        raise ValueError("--apply requires the worktree")
    with common.workspace_lock(root, exclusive=args.apply):
        snapshot = common.Snapshot(root, args.ref, args.staged)
        layout = common.detect_layout(snapshot)
        if layout in ("lite", "full"):
            current = snapshot.read(V3_INDEX)
            rendered = render_v3_index(snapshot, current.decode("utf-8"))
            changed = rendered != current
            if args.apply and changed:
                common.atomic_bytes(root / V3_INDEX, rendered)
            common.emit({"path": V3_INDEX, "drift": changed and not args.apply, "changed": changed and args.apply,
                         "standard": "bound" if snapshot.mode(common.STANDARD_LOCK) else "unbound"}, args.as_json)
        elif layout == "legacy" and "v2" in common.legacy_layouts(snapshot):
            view = DocSnapshot(root, "" if args.staged else args.ref)
            current = view.read_text(INDEX_REL)
            if current is None:
                raise ValueError(f"Missing {INDEX_REL}")
            rendered = sync_index_text(current, collect_index_data(view))
            changed = rendered != current
            if changed and args.apply:
                common.atomic_bytes(root / INDEX_REL, rendered.encode())
            common.emit({"path": INDEX_REL, "drift": changed and not args.apply,
                         "changed": changed and args.apply}, args.as_json)
        else:
            raise ValueError("No Harness index for this layout")
    return int(changed and not args.apply)

if __name__ == "__main__":
    raise SystemExit(main())
