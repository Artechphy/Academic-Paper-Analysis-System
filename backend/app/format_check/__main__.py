"""Check one Word file given on stdin and print the 13 results. Run on its own so that a slow file can be stopped."""
from dataclasses import asdict
import json
import sys

from app.format_check.checks import check_docx
from app.parsers.base import ParseError

try:
    items = [asdict(result) for result in check_docx(sys.stdin.buffer.read())]
    for item in items:
        for issue in item["issues"]:
            del issue["check"]  # Every issue sits under its check.
    answer = {"items": items}
except ParseError as exc:
    answer = {"error": str(exc)}
sys.stdout.buffer.write(json.dumps(answer, ensure_ascii=False).encode())
