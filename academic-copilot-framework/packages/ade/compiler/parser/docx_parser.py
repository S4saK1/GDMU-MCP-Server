"""
Word Parser — ADE Compiler

Extracts text and tables from .docx files using python-docx.
"""

from pathlib import Path


def extract_text(input_path: str | Path) -> tuple[str, list[list[list[str]]]]:
    """
    Extract text and tables from a .docx file.

    Args:
        input_path: Path to .docx file.

    Returns:
        (plain_text, tables) matching pdf_parser.extract_text format.

    Raises:
        UnsupportedFormatError: if file is not .docx.
    """
    # TODO: Implement on Day 3
    # from docx import Document
    # doc = Document(input_path)
    # text = "\n".join(p.text for p in doc.paragraphs)
    # tables = [[[cell.text for cell in row.cells] for row in table.rows] for table in doc.tables]
    # return text, tables
    raise NotImplementedError("Word parser — Day 3")
