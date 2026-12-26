"""Public entry of the parsing subsystem. It takes the original file and returns what was read, nothing else."""

from contextlib import nullcontext
from io import BytesIO
from pathlib import Path, PurePath
import subprocess
import sys
from threading import BoundedSemaphore
from time import perf_counter
from typing import Literal

from docx import Document
from pydantic import BaseModel

from app.parsers.base import ParseError, parse_document, pdf_lock
from app.schemas.ir import DocumentIR

PDF_CHECK = Path(__file__).with_name("pdf_check.py")
PDF_CHECK_TIMEOUT = 30
_pdf_checks = BoundedSemaphore(2)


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
    """Whether a reader could open the original. Independent of whether it can be parsed into paragraphs.

    Never waits for parsing. Raises subprocess.TimeoutExpired when a PDF could not be checked in time.
    """
    if file_ext == "pdf":
        with _pdf_checks:
            return subprocess.run([sys.executable, "-I", PDF_CHECK], input=file_bytes, timeout=PDF_CHECK_TIMEOUT,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
    try:
        return Document(BytesIO(file_bytes)).element.body is not None
    except Exception:  # Damaged files raise many unrelated errors from the zip and XML libraries.
        return False
