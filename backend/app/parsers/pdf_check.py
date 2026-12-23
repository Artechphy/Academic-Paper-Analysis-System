"""Decide whether the PDF on standard input can be opened with its content intact. Exit status 0 means yes.

Run as a separate process by `app.parsers.entry.can_open`. PyMuPDF is not thread-safe, and sharing the parser's lock
would make every submission wait for whichever paper is being parsed at the moment.
"""
import re
import sys

import pymupdf

REFERENCE = re.compile(r"\b(\d+) \d+ R\b")
OBJECT_START = re.compile(rb"\b\d+ \d+ obj\b")


def lost_content(pdf: pymupdf.Document, raw: bytes) -> bool:
    """For a repaired file. The library fills gaps silently, so a truncated paper still reports all its pages."""
    # The file ends in the middle of an object.
    if OBJECT_START.search(raw, raw.rfind(b"endobj") + 1):
        return True
    # Something refers to an object that is no longer there.
    objects = {xref: pdf.xref_object(xref, compressed=True) for xref in range(1, pdf.xref_length())}
    present = {xref for xref, body in objects.items() if body != "null"}
    if any(int(target) not in present for xref in present for target in REFERENCE.findall(objects[xref])):
        return True
    # Page text is there but cannot be decoded, for example because the encryption key was cut off.
    return any(len(pdf.xref_stream_raw(xref) or b"") > 32 and not pdf.xref_stream(xref)
               for page in pdf for xref in page.get_contents())


def intact(raw: bytes) -> bool:
    with pymupdf.open(stream=raw, filetype="pdf") as pdf:
        if pdf.needs_pass or pdf.page_count == 0:
            return False
        return not (pdf.is_repaired and lost_content(pdf, raw))


if __name__ == "__main__":
    sys.exit(0 if intact(sys.stdin.buffer.read()) else 1)
