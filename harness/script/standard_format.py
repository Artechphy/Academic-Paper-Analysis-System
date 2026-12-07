"""Parse and render the standard package. All paths are relative to docs/."""

from __future__ import annotations

import hashlib
import json
import math
import re
import stat
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import unquote

SOURCE_KINDS = {
    "ARCHITECTURE.md": {"MOD"},
    "REQUIREMENT.md": {"REQ", "UC", "BR", "CON", "NFR"},
    "FLOW.md": {"FLOW"},
    "DESIGN.md": {"API", "DB", "ADR", "PR", "PR-UI"},
    "CRITERIA.md": set(),
}
SOURCE_FILES = tuple(SOURCE_KINDS)
LOCK_FILE = "standard.lock.json"
INDEX_FILE = "INDEX.md"

REF = re.compile(
    r"(?P<id>(?:REQ|UC|BR|CON|NFR|FLOW|API|DB|ADR)-[0-9]{3}"
    r"|MOD-[A-Z0-9]{2,8}|PR-(?:UI-)?[0-9]{2,})"
    r"@v[1-9][0-9]*(?:\.(?:0|[1-9][0-9]*)){0,2}", re.ASCII
)
KEY = re.compile(r"[a-z][a-z0-9-]*", re.ASCII)
CONTRACT_PATH = re.compile(r"contracts/(api|event|db|dto|ui)/[a-z][a-z0-9-]*\.json")
ANCHOR_LINE = re.compile(r'<a id="([^"]+)"></a>')
CRITERIA_HEADER = ("范围", "条款", "case", "判据", "独立读口")
REQUIRED_FIELDS = {
    "ARCHITECTURE.md": ("权威写者",),
    "REQUIREMENT.md": ("正例", "反例", "不变量", "排除范围"),
    "PR": ("承诺", "普通反例", "核心击穿", "缺证"),
}
SLOTS = ("READING_PATHS", "DOC_TREE", "ID_GLOSSARY")


class StandardError(ValueError):
    """A standard package error with a source location."""

    def __init__(self, path: str, line: int, message: str):
        self.path = path
        self.line = line
        self.message = message
        super().__init__(f"{path}:{line}: {message}")


@dataclass
class Document:
    path: str
    lines: list[str]
    outside: list[bool]
    fences: dict[int, tuple[str, int]]

    def error(self, index: int, message: str) -> StandardError:
        return StandardError(self.path, index + 1, message)


@dataclass
class Contract:
    path: str
    line: int
    rules: list[str]
    data: bytes


@dataclass
class Clause:
    ref: str
    state: str
    source: str
    start: int
    state_line: int
    anchor: str
    requires: list[str]
    text: str
    contracts: list[Contract] = field(default_factory=list)
    uml: list[dict] = field(default_factory=list)
    uml_lines: list[int] = field(default_factory=list)
    incomplete: list[StandardError] = field(default_factory=list)


@dataclass
class Model:
    documents: dict[str, Document] = field(default_factory=dict)
    items: dict[str, Clause] = field(default_factory=dict)
    scopes: dict[str, list[dict]] = field(default_factory=dict)
    case_lines: dict[tuple[str, str, str], int] = field(default_factory=dict)
    warnings: list[StandardError] = field(default_factory=list)


def canonical_json(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode("utf-8")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def strict_json(text: str):
    def object_pairs(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate JSON key {key!r}")
            result[key] = value
        return result

    def invalid_number(token):
        raise ValueError(f"non-finite JSON number {token}")

    def finite_float(token):
        value = float(token)
        if not math.isfinite(value):
            invalid_number(token)
        return value

    value = json.loads(text, object_pairs_hook=object_pairs, parse_constant=invalid_number,
                       parse_float=finite_float)
    canonical_json(value)  # Validate Unicode escapes before any output is written.
    return value


def checked_path(root: Path, relative: str) -> Path:
    """Check spelling and every component, including a symlinked package root."""
    parts = relative.split("/")
    if any(part in ("", ".", "..") for part in parts) or "\\" in relative or "\0" in relative:
        raise StandardError(relative, 1, "expected a relative POSIX path inside the package")
    current = root
    for part in ["", *parts]:
        current = current / part
        try:
            mode = current.lstat().st_mode
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(mode):
            raise StandardError(relative, 1, f"symbolic link is forbidden: {current}")
        if current.name not in {entry.name for entry in current.parent.iterdir()}:
            raise StandardError(relative, 1, f"path spelling does not match the filesystem: {current}")
        if current != root / relative and not stat.S_ISDIR(mode):
            raise StandardError(relative, 1, f"expected directory: {current}")
    return current


def scan_markdown(path: str, data: bytes) -> Document:
    try:
        text = data.decode("utf-8").replace("\r\n", "\n")
    except UnicodeDecodeError as exc:
        raise StandardError(path, data.count(b"\n", 0, exc.start) + 1, "invalid UTF-8") from exc
    lines = text.split("\n")
    outside = [True] * len(lines)
    fences = {}
    opening = None
    for i, line in enumerate(lines):
        if "\r" in line:
            raise StandardError(path, i + 1, "expected LF or CRLF")
        if opening is not None:
            outside[i] = False
            if line == "```":
                start, language = opening
                fences[start] = (language, i)
                opening = None
        elif re.fullmatch(r"```[^\x60]*", line):
            outside[i] = False
            opening = (i, line[3:])
    if opening is not None:
        raise StandardError(path, opening[0] + 1, "unclosed code fence")
    return Document(path, lines, outside, fences)


def anchor_for(ref: str) -> str:
    return ref.lower().replace("@", "-").replace(".", "-")


def ref_kind(ref: str) -> str:
    return ref.partition("@")[0].rsplit("-", 1)[0]


def ref_list(value: str, doc: Document, line: int, kinds=None) -> list[str]:
    if value == "-" and kinds is None:
        return []
    refs = [ref.strip(" ") for ref in value.split(",")]
    for ref in refs:
        if not REF.fullmatch(ref) or (kinds is not None and ref_kind(ref) not in kinds):
            raise doc.error(line, f"invalid versioned reference: {ref!r}")
    return sorted(set(refs))


def field_value(doc: Document, line: int, name: str) -> str:
    prefix = f"{name}："
    if line >= len(doc.lines) or not doc.outside[line] or not doc.lines[line].startswith(prefix):
        raise doc.error(line, f"expected {prefix}")
    return doc.lines[line][len(prefix):].strip(" ")


def resolve_pointer(value, root: dict) -> None:
    if not isinstance(value, str) or not (value == "#" or value.startswith("#/")):
        raise ValueError("$ref must be a JSON Pointer fragment within the same contract")
    if re.search(r"%(?![0-9A-Fa-f]{2})", value):
        raise ValueError(f"invalid percent escape in $ref: {value!r}")
    pointer = unquote(value[1:], errors="strict")
    target = root
    for token in pointer.split("/")[1:]:
        if re.search(r"~(?![01])", token):
            raise ValueError(f"invalid JSON Pointer escape in $ref: {value!r}")
        token = token.replace("~1", "/").replace("~0", "~")
        if isinstance(target, dict) and token in target:
            target = target[token]
        elif isinstance(target, list) and re.fullmatch(r"0|[1-9][0-9]*", token):
            index = int(token)
            if index >= len(target):
                raise ValueError(f"unresolved $ref: {value!r}")
            target = target[index]
        else:
            raise ValueError(f"unresolved $ref: {value!r}")


def validate_pointers(root: dict) -> None:
    pending = [root]
    while pending:
        value = pending.pop()
        if isinstance(value, dict):
            if "$ref" in value:
                resolve_pointer(value["$ref"], root)
            pending.extend(value.values())
        elif isinstance(value, list):
            pending.extend(value)


BODY_FIELDS = {
    "api": {
        "operation": str, "direction": str, "request": dict, "response": dict,
        "error_semantics": dict, "compatible_with": list,
    },
    "event": {
        "topic": str, "direction": str, "payload": dict, "error_semantics": dict,
        "compatible_with": list,
    },
    "db": {
        "from": str, "to": str, "phase": str, "compatible_readers": list,
        "compatible_writers": list, "retire_after": (str, dict), "rollback": (str, dict),
        "operations": list,
    },
    "dto": {
        "from_mod": str, "to_mod": str, "public_entry": str, "allowed_fields": list,
        "forbidden_imports": list, "authoritative_writer": str, "error_map": dict,
    },
    "ui": {
        "mode": str, "style": str, "token_sources": list, "scan_roots": list,
        "viewports": list, "contrast_cases": list, "task_cases": list,
        "deck": (bool, dict), "exceptions": list,
    },
}


def validate_contract_body(kind: str, body: dict) -> None:
    for name, expected_type in BODY_FIELDS[kind].items():
        value = body.get(name)
        if not isinstance(value, expected_type) or (isinstance(value, str) and not value.strip()):
            raise ValueError(f"missing or invalid contract body field: {name}")
    if kind in {"api", "event"} and body["direction"] not in {"provider", "consumer", "producer"}:
        raise ValueError("invalid contract direction")
    if kind == "db" and body["phase"] not in {"expand", "backfill", "contract"}:
        raise ValueError("invalid DB migration phase")
    if kind == "ui" and body["mode"] != "directed":
        raise ValueError("UI contract mode must be directed")


def parse_contract(doc: Document, line: int, end: int, ref: str) -> Contract:
    path = doc.lines[line].removeprefix("### 契约 ")
    match = CONTRACT_PATH.fullmatch(path)
    if not match:
        raise doc.error(line, f"invalid contract path: {path!r}")
    kind = match[1]
    fence = doc.fences.get(line + 1)
    if not fence or fence[0] != "json" or fence[1] >= end:
        raise doc.error(line + 1, "expected an adjacent json fence within the clause")
    try:
        obj = strict_json("\n".join(doc.lines[line + 2:fence[1]]))
        if not isinstance(obj, dict) or obj.keys() != {"kind", "owner_ref", "rule_refs", "body"}:
            raise ValueError("expected contract object with kind, owner_ref, rule_refs and body")
        if obj["kind"] != kind or obj["owner_ref"] != ref or not isinstance(obj["body"], dict):
            raise ValueError("contract kind, owner_ref or body does not match its declaration")
        rules = obj["rule_refs"]
        if not isinstance(rules, list) or any(
            not isinstance(rule, str) or not REF.fullmatch(rule) or ref_kind(rule) not in {"PR", "PR-UI"}
            for rule in rules
        ):
            raise ValueError("rule_refs must contain versioned PR references")
        validate_pointers(obj)
        validate_contract_body(kind, obj["body"])
    except json.JSONDecodeError as exc:
        raise doc.error(line + 1 + exc.lineno, f"invalid contract JSON: {exc.msg}") from exc
    except (ValueError, RecursionError) as exc:
        raise doc.error(line + 2, f"invalid contract JSON: {exc}") from exc
    return Contract(path, line, sorted(set(rules)), canonical_json(obj) + b"\n")


def parse_clause(doc: Document, start: int, end: int, ref: str) -> Clause:
    anchor = anchor_for(ref)
    if start + 1 >= end or doc.lines[start + 1] != f'<a id="{anchor}"></a>':
        raise doc.error(start + 1, f'expected <a id="{anchor}"></a>')
    state_line = start + 2
    if state_line >= end or doc.lines[state_line] not in ("状态：draft", "状态：frozen"):
        raise doc.error(state_line, "expected 状态：draft or 状态：frozen")
    if start + 3 >= end:
        raise doc.error(start + 3, "expected 依赖：")
    requires = ref_list(field_value(doc, start + 3, "依赖"), doc, start + 3)
    body = doc.lines[start:state_line] + doc.lines[state_line + 1:end]
    while body and not body[-1].strip(" \t"):
        body.pop()
    item = Clause(ref, doc.lines[state_line][3:], doc.path, start, state_line, anchor,
                  requires, "\n".join(body))
    key = "PR" if ref_kind(ref) in {"PR", "PR-UI"} else doc.path
    required = REQUIRED_FIELDS.get(key, ())
    fields = {}
    for i in range(start + 4, end):
        if doc.fences.get(i, (None,))[0] == "mermaid":
            if i - 3 < start + 4:
                raise doc.error(i, "Mermaid needs three adjacent header lines within the clause")
            question = field_value(doc, i - 3, "决策问题")
            if not question.strip():
                raise doc.error(i - 3, "empty 决策问题")
            modules = ref_list(field_value(doc, i - 2, "绑定模块路径"), doc, i - 2, {"MOD"})
            rules = ref_list(field_value(doc, i - 1, "关联边界规则"), doc, i - 1, {"PR", "PR-UI"})
            item.uml.append({"question": question, "module_refs": modules, "rule_refs": rules})
            item.uml_lines.append(i)
        if not doc.outside[i]:
            continue
        line = doc.lines[i]
        if line.startswith("### 契约"):
            item.contracts.append(parse_contract(doc, i, end, ref))
        name = re.split("[:：]", line, maxsplit=1)[0]
        if name in ("状态", "依赖"):
            raise doc.error(i, f"duplicate or misplaced {name} field")
        if name in required:
            value = field_value(doc, i, name)
            if name in fields:
                raise doc.error(i, f"duplicate {name} field")
            fields[name] = (value, i)
    for name in required:
        value, line = fields.get(name, ("", start))
        if not value.strip():
            item.incomplete.append(doc.error(line, f"{ref} needs a non-empty {name} field"))
    return item


def table_cells(doc: Document, line: int) -> tuple[str, ...]:
    row = doc.lines[line]
    separators = [match.start() for match in re.finditer(r"\\.|\|", row) if match[0] == "|"]
    if not separators or separators[0] != 0 or separators[-1] != len(row) - 1:
        raise doc.error(line, "fixed denominator row must start and end with |")
    cells = tuple(row[left + 1:right].strip(" ") for left, right in zip(separators, separators[1:]))
    if len(cells) != len(CRITERIA_HEADER):
        raise doc.error(line, f"expected {len(CRITERIA_HEADER)} fixed denominator columns")
    return cells


def parse_cases(model: Model, doc: Document, start: int, end: int) -> None:
    header = start + 1
    while header < end and not doc.lines[header].strip(" \t"):
        header += 1
    if header >= end or not doc.outside[header] or table_cells(doc, header) != CRITERIA_HEADER:
        raise doc.error(header, "incorrect fixed denominator header")
    separator = header + 1
    if separator >= end or not doc.outside[separator] or table_cells(doc, separator) != ("---",) * 5:
        raise doc.error(separator, "expected --- in every separator column")
    table_ended = False
    for i in range(separator + 1, end):
        if not doc.outside[i]:
            table_ended = True
            continue
        line = doc.lines[i]
        if not line.strip(" \t"):
            table_ended = True
            continue
        if table_ended and "|" not in line:
            continue
        owner, ref, case, criterion, observation = table_cells(doc, i)
        if table_ended:
            raise doc.error(i, "fixed denominator rows must be contiguous")
        if not REF.fullmatch(owner) or not REF.fullmatch(ref) or not KEY.fullmatch(case):
            raise doc.error(i, "invalid scope, clause or case key")
        if not criterion.strip() or not observation.strip():
            raise doc.error(i, "判据 and 独立读口 must both be non-empty")
        key = (owner, ref, case)
        if key in model.case_lines:
            raise doc.error(i, f"duplicate fixed denominator key: {key}")
        model.case_lines[key] = i
        model.scopes.setdefault(owner, []).append(
            {"ref": ref, "case": case, "criterion": criterion, "observation": observation}
        )
    for cases in model.scopes.values():
        cases.sort(key=lambda entry: (entry["ref"], entry["case"]))


def parse_standard(read_bytes: Callable[[str], bytes]) -> Model:
    """Read the five sources. The reader must reject symlinks and non-files."""
    model = Model()
    contracts = set()
    for source, kinds in SOURCE_KINDS.items():
        try:
            doc = scan_markdown(source, read_bytes(source))
        except (FileNotFoundError, KeyError) as exc:
            raise StandardError(source, 1, "missing source document") from exc
        model.documents[source] = doc
        headings = [i for i, line in enumerate(doc.lines) if doc.outside[i] and line.startswith("## ")]
        anchors = set()
        for i, line in enumerate(doc.lines):
            if not doc.outside[i]:
                continue
            match = ANCHOR_LINE.fullmatch(line)
            if match:
                if match[1] in anchors:
                    raise doc.error(i, f"duplicate anchor: {match[1]}")
                anchors.add(match[1])
        denominators = []
        managed = set()
        for start, end in zip(headings, headings[1:] + [len(doc.lines)]):
            heading = doc.lines[start][3:]
            if heading == "固定分母" and source == "CRITERIA.md":
                if denominators:
                    raise doc.error(start, "duplicate 固定分母 section")
                denominators.append(start)
                parse_cases(model, doc, start, end)
                continue
            ref, space, title = heading.partition(" ")
            if not re.match(r"(?:REQ|UC|BR|CON|NFR|FLOW|API|DB|ADR|MOD|PR)-|[A-Z0-9-]+@", ref):
                continue
            if not REF.fullmatch(ref) or not space or not title.strip():
                raise doc.error(start, f"invalid clause heading: {heading!r}")
            if ref_kind(ref) not in kinds:
                raise doc.error(start, f"incorrect source for {ref}")
            if ref in model.items:
                raise doc.error(start, f"duplicate clause: {ref}")
            item = parse_clause(doc, start, end, ref)
            model.items[ref] = item
            managed.update(range(start, end))
            for contract in item.contracts:
                if contract.path in contracts:
                    raise doc.error(contract.line, f"duplicate contract path: {contract.path}")
                contracts.add(contract.path)
            if item.state == "draft":
                model.warnings.extend(item.incomplete)
            elif item.incomplete:
                raise item.incomplete[0]
        if source == "CRITERIA.md" and not denominators:
            raise doc.error(0, "missing 固定分母 section")
        for i, line in enumerate(doc.lines):
            if i in managed:
                continue
            if ((doc.outside[i] and line.startswith("### 契约"))
                    or doc.fences.get(i, (None,))[0] == "mermaid"):
                raise doc.error(i, "contract or Mermaid fence must be inside a clause")

    validate_references(model)
    return model


def validate_references(model: Model) -> None:
    def need(doc, line, refs):
        for ref in refs:
            if ref not in model.items:
                raise doc.error(line, f"undefined reference: {ref}")

    for item in model.items.values():
        doc = model.documents[item.source]
        need(doc, item.start + 3, item.requires)
        for uml, line in zip(item.uml, item.uml_lines):
            need(doc, line - 2, uml["module_refs"])
            need(doc, line - 1, uml["rule_refs"])
        for contract in item.contracts:
            need(doc, contract.line, contract.rules)
    for (owner, ref, _), line in model.case_lines.items():
        need(model.documents["CRITERIA.md"], line, (owner, ref))

    # Iterative DFS avoids depending on Python's recursion limit for long chains.
    visited = set()
    for root in model.items:
        if root in visited:
            continue
        active = {root}
        stack = [(root, iter(model.items[root].requires))]
        while stack:
            ref, edges = stack[-1]
            child = next(edges, None)
            if child is None:
                stack.pop()
                active.remove(ref)
                visited.add(ref)
            elif child in active:
                item = model.items[ref]
                raise model.documents[item.source].error(item.start + 3, f"依赖 cycle through {child}")
            elif child not in visited:
                active.add(child)
                stack.append((child, iter(model.items[child].requires)))


def closure(items: dict, scopes: dict, root: str) -> tuple[str, ...]:
    pending = [root]
    seen = set()
    versions = {}
    while pending:
        ref = pending.pop()
        if ref in seen:
            continue
        item = items.get(ref)
        if item is None:
            raise StandardError(LOCK_FILE, 1, f"undefined closure reference: {ref}")
        logical_id = ref.partition("@")[0]
        prior = versions.setdefault(logical_id, ref)
        if prior != ref:
            raise StandardError(item["source"], 1, f"conflicting versions in {root}: {prior}, {ref}")
        seen.add(ref)
        pending.extend(case["ref"] for case in scopes.get(ref, ()))
        pending.extend(item["requires"])
        for uml in item["uml"]:
            pending.extend(uml["module_refs"])
            pending.extend(uml["rule_refs"])
    return tuple(sorted(seen))


def edge_items(model: Model) -> dict:
    # Contract records carry only path and digest. Keep their rule edges in
    # requires so consumers can reproduce the closure from the lock alone.
    return {
        ref: {
            "source": item.source,
            "requires": sorted(set(item.requires).union(*(contract.rules for contract in item.contracts))),
            "contracts": [{"path": contract.path, "sha256": sha256(contract.data)}
                          for contract in sorted(item.contracts, key=lambda value: value.path)],
            "uml": item.uml,
        }
        for ref, item in model.items.items()
    }


def validate_scope(model: Model, ref: str) -> tuple[str, ...]:
    """Return the sorted complete closure after checking freeze prerequisites."""
    if not model.scopes.get(ref):
        raise StandardError("CRITERIA.md", 1, f"scope {ref!r} needs at least one case")
    refs = closure(edge_items(model), model.scopes, ref)
    for member in refs:
        if model.items[member].incomplete:
            raise model.items[member].incomplete[0]
    return refs


def build_lock(model: Model) -> dict:
    items = edge_items(model)
    for ref, item in model.items.items():
        if item.state != "frozen":
            continue
        if item.incomplete:
            raise item.incomplete[0]
        for member in closure(items, model.scopes, ref):
            if model.items[member].state != "frozen":
                raise StandardError(item.source, item.state_line + 1,
                                    f"frozen {ref} depends on draft {member}")
    records = []
    for ref, item in sorted(model.items.items()):
        entry = items[ref]
        value = [ref, item.text, model.scopes.get(ref, []), entry["contracts"]]
        records.append(dict(entry, ref=ref, state=item.state, anchor=item.anchor,
                            content_hash=sha256(canonical_json(value))))
    scopes = [{"owner_ref": owner, "cases": cases} for owner, cases in sorted(model.scopes.items())]
    return {"schema_version": 1, "items": records, "scopes": scopes}


def scope_rev(lock: dict, ref: str) -> str:
    """Hash a scope and its resolved closure. Callers can inspect item states."""
    items = {item["ref"]: item for item in lock["items"]}
    scopes = {scope["owner_ref"]: scope["cases"] for scope in lock["scopes"]}
    if not scopes.get(ref):
        raise StandardError("CRITERIA.md", 1, f"scope {ref!r} needs at least one case")
    refs = closure(items, scopes, ref)
    hashes = [(member, items[member]["content_hash"]) for member in refs]
    return sha256(canonical_json([ref, scopes[ref], hashes]))


def index_slots(doc: Document) -> dict[str, tuple[int, int]]:
    positions = {}
    active = None
    for i, line in enumerate(doc.lines):
        if not doc.outside[i] or not line.startswith("<!-- HARNESS:SLOT:"):
            continue
        match = re.fullmatch(r"<!-- HARNESS:SLOT:([A-Z_]+):(START|END) -->", line)
        if not match or match[1] not in SLOTS:
            raise doc.error(i, "invalid standard index slot marker")
        name, event = match.groups()
        if event == "START":
            if active is not None or name in positions:
                raise doc.error(i, f"nested or duplicate slot: {name}")
            active = (name, i)
        else:
            if active is None or active[0] != name:
                raise doc.error(i, f"unmatched slot end: {name}")
            positions[name] = (active[1], i)
            active = None
    if active is not None:
        raise doc.error(active[1], f"unclosed slot: {active[0]}")
    if positions.keys() != set(SLOTS):
        raise doc.error(0, f"missing index slots: {', '.join(sorted(set(SLOTS) - positions.keys()))}")
    return positions


def render_outputs(model: Model, index_template) -> dict[str, bytes]:
    """Derive paths and bytes from the model and an INDEX skeleton or current INDEX."""
    lock = build_lock(model)
    if isinstance(index_template, str):
        index_template = index_template.encode("utf-8")
    doc = scan_markdown(INDEX_FILE, index_template)
    slots = index_slots(doc)
    outputs = {contract.path: contract.data for item in model.items.values() for contract in item.contracts}
    links = {path: f"[{path}]({path})" for path in SOURCE_FILES}
    reading = [
        "- 业务与验收：" + " → ".join(links[path] for path in ("REQUIREMENT.md", "FLOW.md", "CRITERIA.md")),
        "- 架构与设计：" + " → ".join(links[path] for path in ("ARCHITECTURE.md", "DESIGN.md")),
    ]
    tree = [f"- {links[path]}" for path in links]
    tree.extend(f"- [{path}]({path})" for path in [LOCK_FILE, *sorted(outputs)])
    glossary = ["| REF | 状态 | 声明 |", "| --- | --- | --- |"]

    def index_order(item):
        logical_id, version = item["ref"].split("@v")
        version_key = tuple((len(part), part) for part in version.split("."))
        return logical_id, version_key, item["source"], item["anchor"]

    for item in sorted(lock["items"], key=index_order):
        ref, source, anchor, state = (item[key] for key in ("ref", "source", "anchor", "state"))
        glossary.append(f"| {ref} | {state} | [{source}#{anchor}]({source}#{anchor}) |")
    content = dict(zip(SLOTS, (reading, tree, glossary)))
    for name, (start, end) in sorted(slots.items(), key=lambda pair: pair[1], reverse=True):
        doc.lines[start + 1:end] = content[name]
    outputs[INDEX_FILE] = "\n".join(doc.lines).encode("utf-8")
    outputs[LOCK_FILE] = canonical_json(lock) + b"\n"
    return outputs
