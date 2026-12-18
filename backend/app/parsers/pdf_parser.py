"""Backward-compatible facade for the 4-stage PDF parser package."""
from app.parsers.pdf.parser import PdfParser, parse_pdf

__all__ = ["PdfParser", "parse_pdf"]
