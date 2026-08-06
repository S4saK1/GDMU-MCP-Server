"""
Extractor — PDF/Word → RawDocument.

This is the ONLY place where PDF engine differences exist.
All downstream modules (Parser, Normalizer, Compiler) depend on RawDocument, not on pdfplumber/PyMuPDF.

See ADR-0010 for full design rationale.
"""

from __future__ import annotations
from pathlib import Path

from compiler.parser.raw_model import RawDocument, RawPage, RawTable
from compiler.errors import ErrorCode, UnsupportedFormatError, ParseError


def extract(input_path: str | Path) -> RawDocument:
    """
    Extract text and tables from a PDF or Word file into a RawDocument.

    Engine routing:
        .pdf  → pdfplumber
        .docx → python-docx

    Args:
        input_path: Path to PDF (.pdf) or Word (.docx) file.

    Returns:
        RawDocument — engine-agnostic structured extraction.

    Raises:
        UnsupportedFormatError: file is not PDF or Word.
        ParseError: extraction fails.
    """
    path = Path(input_path)
    suffix = path.suffix.lower()

    if suffix == ".pdf":
        return _extract_pdf(path)
    elif suffix == ".docx":
        return _extract_docx(path)
    else:
        raise UnsupportedFormatError(
            ErrorCode.E0102_UNSUPPORTED_FORMAT,
            f"不支持的文件格式: {suffix}。仅支持 .pdf 和 .docx。",
            detail=str(path),
        )


def _extract_pdf(path: Path) -> RawDocument:
    """PDF extraction via pdfplumber."""
    import pdfplumber

    pages: list[RawPage] = []
    warnings: list[str] = []

    try:
        with pdfplumber.open(path) as pdf:
            metadata = {
                "total_pages": len(pdf.pages),
                "format": "pdf",
                "text_selectable": True,
            }

            for page_num, page in enumerate(pdf.pages, 1):
                text = page.extract_text() or ""
                lines = text.split("\n") if text else []

                tables: list[RawTable] = []
                extracted = page.extract_tables()
                if extracted:
                    for t in extracted:
                        if t and len(t) > 0:
                            # Convert None → "" for consistency
                            cleaned = [[cell or "" for cell in row] for row in t]
                            tables.append(RawTable(
                                rows=cleaned,
                                header_rows=_detect_header_rows(cleaned),
                                page=page_num,
                            ))

                page_type = _classify_page_with_tables(text, len(tables) > 0)
                pages.append(RawPage(
                    page_number=page_num,
                    text=text,
                    raw_lines=lines,
                    tables=tables,
                    page_type=page_type,
                ))

    except Exception as e:
        raise ParseError(
            ErrorCode.E0101_PARSE_FAILED,
            f"PDF 解析失败: {e}",
            detail=str(path),
        )

    return RawDocument(
        source_file=path.name,
        pages=pages,
        metadata=metadata,
        extraction_engine="pdfplumber",
        warnings=warnings,
    )


def _extract_docx(path: Path) -> RawDocument:
    """Word extraction — placeholder."""
    raise NotImplementedError("Word extraction — not yet implemented")


# ============================================================
# Page Classification
# ============================================================

_PAGE_KEYWORDS: dict[str, list[str]] = {
    "course_table":       ["教学进程表", "表5", "表 5"],
    "credit_structure":   ["学时学分", "表2", "表 2", "必修课程学时学分"],
    "requirement":        ["学分要求", "毕业最低", "学位授予"],
    "meta":               ["专业名称", "专业代码", "培养方案"],
    "special":            ["第二课堂"],
}


def _classify_page(text: str) -> str:
    """Classify page type from text content. Course table requires keywords OR (digit lines + tables)."""
    if not text.strip():
        return "empty"

    # Check explicit markers first
    for page_type, keywords in _PAGE_KEYWORDS.items():
        if any(kw in text for kw in keywords):
            return page_type

    # Heuristic for course_table: must have tables AND multiple numbered rows
    lines = text.split("\n")
    digit_lines = [l for l in lines if l.strip() and l.strip()[0].isdigit()]
    # Don't classify as course_table here — the digit-line heuristic is too broad
    # (P3-P5 have numbered graduation requirements, not course tables)

    return "text"


def _classify_page_with_tables(text: str, has_tables: bool) -> str:
    """Re-classify after tables are extracted — tables are the strongest signal."""
    page_type = _classify_page(text)
    if has_tables and page_type == "text":
        # Pages with tables that aren't otherwise classified → likely course table
        lines = text.split("\n")
        digit_lines = [l for l in lines if l.strip() and l.strip()[0].isdigit()]
        if len(digit_lines) > 5:
            return "course_table"
    return page_type


def _detect_header_rows(rows: list[list[str]]) -> int:
    """Detect number of header rows in a table."""
    if not rows:
        return 1

    header_keywords = {"序号", "课程名称", "学分", "课程类别", "考核方式"}
    header_count = 0

    for row in rows[:5]:
        row_text = " ".join(str(c) for c in row if c)
        if any(kw in row_text for kw in header_keywords):
            header_count += 1
        elif header_count > 0:
            break

    return max(header_count, 1)
