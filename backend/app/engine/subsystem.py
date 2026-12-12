"""Pure analysis entry point for a document and its frozen rule snapshot."""

from collections.abc import Mapping, Sequence
from contextlib import nullcontext
from pathlib import PurePath
from threading import Lock
from time import perf_counter
from typing import Literal

from app.engine.evaluator import EvaluationResult, evaluate
from app.parsers.base import ParseError, parse_document
from app.revisions.consolidator import consolidate
from app.schemas.ir import DocumentIR
from app.schemas.revisions import RulebookEntry
from app.schemas.rules import validate_rule_params

_pdf_parse_lock = Lock()


class SnapshotAnalysis(EvaluationResult):
    parse_status: Literal["success", "failed"]
    parse_error: str | None = None
    parsed_ir: DocumentIR | None = None
    rulebook_entries: list[RulebookEntry]


def analyze_snapshot(
    *,
    file_name: str,
    file_ext: str,
    spec_snapshot_rules: Sequence[Mapping],
    file_bytes: bytes | None = None,
    parsed_ir: DocumentIR | Mapping | None = None,
) -> SnapshotAnalysis:
    start = perf_counter()
    ext = file_ext.lower().removeprefix(".")
    if ext not in {"docx", "pdf"} or PurePath(file_name).suffix.lower() != f".{ext}":
        raise ValueError("仅支持扩展名匹配的 .docx 或 .pdf 文件")
    if not spec_snapshot_rules:
        raise ValueError("规范快照规则不能为空")
    for rule in spec_snapshot_rules:
        validate_rule_params(rule.get("rule_code"), rule.get("params", {}), applies_to=rule.get("applies_to", "both"))
    if (file_bytes is None) == (parsed_ir is None):
        raise ValueError("须指定文件字节或解析快照")
    if parsed_ir is None:
        try:
            # PyMuPDF parsing must be serialized across the S0 worker threads.
            with (_pdf_parse_lock if ext == "pdf" else nullcontext()):
                document = parse_document(file_bytes, file_name)
        except ParseError as exc:
            return SnapshotAnalysis(parse_status="failed", parse_error=str(exc), verdict="error", score=0,
                                    duration_ms=round((perf_counter() - start) * 1000), rulebook_entries=[])
    else:
        document = DocumentIR.model_validate(parsed_ir)
        if document.file_ext != ext:
            raise ValueError("解析快照与文件扩展名不符")
        document = document.model_copy(update={"file_name": file_name})
    result = evaluate(document, spec_snapshot_rules)
    book = consolidate(result.violations, result.violations, spec_snapshot_rules, editable=ext == "docx")
    return SnapshotAnalysis(
        **result.model_dump(exclude={"duration_ms"}), parse_status="success", parsed_ir=document,
        evaluated_codes=result.evaluated_codes,
        duration_ms=round((perf_counter() - start) * 1000), rulebook_entries=book,
    )
