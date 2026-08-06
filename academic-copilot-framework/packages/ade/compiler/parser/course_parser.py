"""
Course Parser — parses individual course rows from RawDocument tables.

Phase 3 of the parser pipeline: RawTable rows → ParsedCourse

Row Classification filters out HEADER/SUMMARY/NOTE/EMPTY rows.
Only RowType.COURSE rows enter the actual parsing logic.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional

from compiler.parser.raw_model import RawTable, RawDocument, TableSchema, RowType


@dataclass
class ParsedCourse:
    """Intermediate parsed course — before AST node creation."""
    seq: int
    course_name: str
    course_code: Optional[str] = None
    code_status: str = "missing"     # See CodeStatus enum
    credits: Optional[float] = None
    exam_type: str = "unknown"
    category: str = ""
    module: str = ""
    nature: str = ""                 # "必修" | "选修" | "" (practice items)
    recommended_semester: Optional[int] = None
    total_hours: Optional[int] = None
    theory_hours: Optional[int] = None
    lab_hours: Optional[int] = None
    raw_row: list[str] = field(default_factory=list)
    confidence: float = 1.0
    warnings: list[str] = field(default_factory=list)


@dataclass
class CourseParseReport:
    courses: list[ParsedCourse] = field(default_factory=list)
    total_rows_processed: int = 0
    total_parsed: int = 0
    total_skipped: int = 0
    skip_breakdown: dict[str, int] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


def parse_courses_from_table(
    table: RawTable,
    schema: TableSchema,
    page_number: int = 0,
) -> CourseParseReport:
    """
    Parse all course rows from a single RawTable.

    Each row is classified first — only COURSE rows are parsed.
    HEADER/SUMMARY/NOTE/EMPTY rows are counted but skipped.

    Args:
        table: RawTable from extraction layer.
        schema: Detected column mapping.
        page_number: Page number for context.

    Returns:
        CourseParseReport with parsed courses and skip statistics.
    """
    report = CourseParseReport()
    col = schema.column_map

    for row in table.rows[table.header_rows:]:
        report.total_rows_processed += 1
        row_type = _classify_row_simple(row)

        if row_type != RowType.COURSE:
            report.total_skipped += 1
            key = row_type.value
            report.skip_breakdown[key] = report.skip_breakdown.get(key, 0) + 1
            continue

        # Column-safe extraction using detected schema
        course = _parse_course_row(row, col, page_number)
        if course:
            course.raw_row = [str(c) for c in row]
            report.courses.append(course)
            report.total_parsed += 1

    return report


def _parse_course_row(
    row: list[str],
    col: dict[str, int],
    page: int = 0,
) -> Optional[ParsedCourse]:
    """
    Parse a single COURSE row using the detected column mapping.

    Column mapping usage:
        col["seq"] → sequence number
        col["category"] → course category
        col["module"] → module name
        col["nature"] → 必修/选修
        col["name"] → course name (REQUIRED)
        col["credit"] → credits
        col["exam_type"] → 考试/考查
    """
    def _get(key: str) -> str:
        idx = col.get(key)
        if idx is not None and idx < len(row):
            return str(row[idx] or "").replace("\n", "").strip()
        return ""

    # Required fields
    seq_str = _get("seq")
    name = _get("name")

    if not name:
        return None  # No course name — skip

    seq = int(seq_str) if seq_str.isdigit() else 0

    # Parse credits
    credit_str = _get("credit")
    credits = None
    try:
        credits = float(credit_str)
    except (ValueError, TypeError):
        pass

    # Parse hours
    total_hours = None
    try:
        total_hours = int(_get("hours_total")) if _get("hours_total") else None
    except (ValueError, TypeError):
        pass

    theory_hours = None
    try:
        theory_hours = int(_get("hours_theory")) if _get("hours_theory") else None
    except (ValueError, TypeError):
        pass

    lab_hours = None
    try:
        lab_hours = int(_get("hours_lab")) if _get("hours_lab") else None
    except (ValueError, TypeError):
        pass

    # Determine recommended semester from hours distribution columns
    recommended_semester = None
    for sem_key in ("semester_1", "semester_2", "semester_3", "semester_4",
                     "semester_5", "semester_6", "semester_7", "semester_8"):
        idx = col.get(sem_key)
        if idx is not None and idx < len(row):
            val = str(row[idx] or "").strip()
            if val and val not in ("", "0"):
                # Use the first non-zero semester as recommended
                sem_num = int(sem_key.split("_")[1])
                if recommended_semester is None:
                    recommended_semester = sem_num
                break

    # Infer exam type
    exam_type = _get("exam_type") or "unknown"

    # Build warnings
    warnings: list[str] = []
    if credits is None:
        warnings.append(f"无法解析学分: '{credit_str}'")
    if _get("nature") == "":
        warnings.append("课程性质为空")

    return ParsedCourse(
        seq=seq,
        course_name=name,
        course_code=None,           # nursing_2023 has no course codes
        code_status="missing",
        credits=credits,
        exam_type=exam_type,
        category=_get("category"),
        module=_get("module"),
        nature=_get("nature"),
        recommended_semester=recommended_semester,
        total_hours=total_hours,
        theory_hours=theory_hours,
        lab_hours=lab_hours,
        confidence=0.95 if not warnings else 0.85,
        warnings=warnings,
    )


def _classify_row_simple(row: list[str]) -> RowType:
    """Classify a single table row. (Simplified: first-column heuristic.)"""
    if not row:
        return RowType.EMPTY
    if all(not str(c).strip() for c in row if c is not None):
        return RowType.EMPTY

    first = str(row[0] if row[0] is not None else "").strip()
    text = " ".join(str(c) for c in row if c)

    # Header: first column is a header keyword
    for kw in ("序号", "课程类别", "课程名称", "课程模块", "课程\n模块"):
        if first.startswith(kw) or kw.replace("\n", "") in first:
            return RowType.HEADER

    # Summary: 小计/合计/总计
    for kw in ("小计", "合计", "总计"):
        if kw in first or kw in text:
            return RowType.SUMMARY

    # Note: starts with note markers
    for prefix in ("备注", "注：", "说明", "※", "*"):
        if first.startswith(prefix) or text.startswith(prefix):
            return RowType.NOTE

    # Course: first column is a digit
    if first.isdigit():
        return RowType.COURSE

    # Course fallback: any column contains 必修/选修 (universal signal)
    for cell in row:
        cell_str = str(cell).replace("\n", "") if cell else ""
        if cell_str in ("必修", "选修", "必修\n选修"):
            return RowType.COURSE

    return RowType.UNKNOWN
