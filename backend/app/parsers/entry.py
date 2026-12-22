"""Public entry of the parsing subsystem. It takes the original file and returns what was read, nothing else."""

from contextlib import nullcontext
from io import BytesIO
from pathlib import PurePath
from time import perf_counter
from typing import Literal

from docx import Document
from pydantic import BaseModel
import pymupdf

from app.parsers.base import ParseError, parse_document, pdf_lock
from app.schemas.ir import DocumentIR


class ParseResult(BaseModel):
    parse_status: Literal["success", "failed"]
    parse_error: str | None = None
    parsed_ir: DocumentIR | None = None
    duration_ms: int = 0


def parse_paper(*, file_name: str, file_ext: str, file_bytes: bytes) -> ParseResult:
    start = perf_counter()
    ext = file_ext.lower().removeprefix(".")
    if ext not in {"docx", "pdf"} or PurePath(file_name).suffix.lower() != f".{ext}":
        raise ValueError("仅支持扩展名匹配的 .docx 或 .pdf 文件")
    try:
        # PyMuPDF parsing must be serialized across the worker threads.
        with (pdf_lock if ext == "pdf" else nullcontext()):
            document = parse_document(file_bytes, file_name)
    except ParseError as exc:
        return ParseResult(parse_status="failed", parse_error=str(exc),
                           duration_ms=round((perf_counter() - start) * 1000))
    return ParseResult(parse_status="success", parsed_ir=document,
                       duration_ms=round((perf_counter() - start) * 1000))


def can_open(file_bytes: bytes, file_ext: str) -> bool:
    """Whether a reader could open the original. Independent of whether it can be parsed into paragraphs."""
    try:
        if file_ext == "pdf":
            with pdf_lock, pymupdf.open(stream=file_bytes, filetype="pdf") as pdf:
                return not pdf.needs_pass and pdf.page_count > 0
        return Document(BytesIO(file_bytes)).element.body is not None
    except Exception:  # Damaged files raise many unrelated errors from the zip, XML and PDF libraries.
        return False
