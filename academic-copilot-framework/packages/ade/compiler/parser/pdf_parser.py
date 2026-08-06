"""
PDF Parser — ADE Compiler

Extracts text and tables from PDF files, then parses into AST.
Uses pdfplumber for extraction. Falls back to PyMuPDF for text-only PDFs.

See docs/parser-analysis.md for per-document parse strategy.
"""

from __future__ import annotations
from pathlib import Path


def extract_text(input_path: str | Path) -> tuple[str, list[list[list[str]]]]:
    """
    Extract text and tables from a PDF file.

    Args:
        input_path: Path to PDF file.

    Returns:
        (plain_text, tables) where:
          - plain_text: concatenated text from all pages
          - tables: list of tables, each table is a 2D array of strings

    Raises:
        ParseError: if PDF cannot be parsed.
        UnsupportedFormatError: if file is not PDF.
    """
    # TODO: Implement on Day 3
    # import pdfplumber
    # with pdfplumber.open(input_path) as pdf:
    #     text = "\n".join(page.extract_text() or "" for page in pdf.pages)
    #     tables = [page.extract_tables() for page in pdf.pages]
    # return text, tables
    raise NotImplementedError("PDF parser — Day 3")


def parse_to_ast(text: str, tables: list[list[list[str]]]) -> "DocumentNode":
    """
    Parse extracted text + tables into an AST DocumentNode.

    See ADR-0009 §1 for interface contract.
    See docs/parser-analysis.md for per-document strategy.

    Raises:
        ParseError: if text format cannot be recognized.
    """
    # TODO: Implement on Day 3-4
    from compiler.ast.nodes import DocumentNode
    raise NotImplementedError("AST parser — Day 3-4")
