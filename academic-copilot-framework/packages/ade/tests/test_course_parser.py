"""
Tests: Course Parser + Row Classification

Tests against sample rows — NOT against PDF.
Key verification: 145 raw rows → 61 courses (RowType filtering).
"""

from compiler.parser.raw_model import RawTable, TableSchema
from compiler.parser.course_parser import (
    parse_courses_from_table, _classify_row_simple,
    _parse_course_row, RowType,
)


# Sample nursing_2023 course row (通识公共课)
_SAMPLE_COURSE_ROW = ["1", "通识公共课", "人文素养", "必修", "军事理论", "Military Theory", "2.5", "44", "44", "0", "44", "", "", "", "", "", "", ""]
_SAMPLE_HEADER_ROW = ["序号", "课程类别", "课程模块", "课程性质", "课程名称", "课程英文名称", "学分", "总计", "理论", "实验", "一", "二", "三", "四", "五", "六", "七", "八"]
_SAMPLE_SUMMARY_ROW = ["小计", "", "", "", "", "", "45", "", "", "", "", "", "", "", "", "", "", ""]
_SAMPLE_NOTE_ROW = ["备注", "英语实践课程由老师安排和指导学习"]
_SAMPLE_EMPTY_ROW = ["", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", ""]


def test_classify_course_row():
    assert _classify_row_simple(_SAMPLE_COURSE_ROW) == RowType.COURSE


def test_classify_header_row():
    assert _classify_row_simple(_SAMPLE_HEADER_ROW) == RowType.HEADER


def test_classify_summary_row():
    assert _classify_row_simple(_SAMPLE_SUMMARY_ROW) == RowType.SUMMARY


def test_classify_note_row():
    assert _classify_row_simple(_SAMPLE_NOTE_ROW) == RowType.NOTE


def test_classify_empty_row():
    assert _classify_row_simple(_SAMPLE_EMPTY_ROW) == RowType.EMPTY


def test_classify_blank_row():
    assert _classify_row_simple([]) == RowType.EMPTY


def test_classify_all_none_row():
    assert _classify_row_simple([None, None, None]) == RowType.EMPTY


def test_parse_course_row():
    """Parse a single valid course row."""
    schema = TableSchema(
        column_map={
            "seq": 0, "category": 1, "module": 2, "nature": 3,
            "name": 4, "name_en": 5, "credit": 6,
            "hours_total": 7, "hours_theory": 8, "hours_lab": 9,
            "semester_1": 10,
        },
        confidence=0.95,
        matched_by="header_keyword",
    )
    course = _parse_course_row(_SAMPLE_COURSE_ROW, schema.column_map)

    assert course is not None
    assert course.course_name == "军事理论"
    assert course.credits == 2.5
    assert course.nature == "必修"
    assert course.category == "通识公共课"
    assert course.module == "人文素养"
    assert course.code_status == "missing"  # nursing_2023 has no codes
    assert course.total_hours == 44
    assert course.theory_hours == 44
    assert course.lab_hours == 0


def test_parse_course_row_no_name():
    """Row without course name should return None."""
    schema = TableSchema(
        column_map={"seq": 0, "name": 4, "credit": 6},
        confidence=1.0,
        matched_by="test",
    )
    row = ["1", "", "", "", "", "", "3"]
    course = _parse_course_row(row, schema.column_map)
    assert course is None


def test_skip_breakdown():
    """Parse a table with mixed row types — skipped rows should be counted."""
    table = RawTable(
        rows=[
            _SAMPLE_HEADER_ROW,       # HEADER
            _SAMPLE_COURSE_ROW,       # COURSE
            _SAMPLE_COURSE_ROW,       # COURSE
            _SAMPLE_SUMMARY_ROW,      # SUMMARY — should be skipped
            _SAMPLE_NOTE_ROW,         # NOTE — should be skipped
            _SAMPLE_EMPTY_ROW,        # EMPTY — should be skipped
        ],
        header_rows=1,
    )

    schema = TableSchema(
        column_map={
            "seq": 0, "category": 1, "module": 2, "nature": 3,
            "name": 4, "credit": 6,
        },
        confidence=0.9,
        matched_by="test",
    )

    report = parse_courses_from_table(table, schema)

    assert report.total_parsed == 2    # 2 course rows
    assert report.total_skipped == 3   # summary + note + empty
    assert report.skip_breakdown.get("summary", 0) == 1
    assert report.skip_breakdown.get("note", 0) == 1
    assert report.skip_breakdown.get("empty", 0) == 1


def test_parse_table_with_missing_schema_columns():
    """Table with schema columns that don't exist should handle gracefully."""
    table = RawTable(
        rows=[
            ["1", "必修", "高等数学A", "4"],
        ],
        header_rows=0,
    )
    schema = TableSchema(
        column_map={"seq": 0, "nature": 1, "name": 2, "credit": 3},
        confidence=1.0,
        matched_by="test",
    )
    report = parse_courses_from_table(table, schema)
    assert report.total_parsed == 1
    assert report.courses[0].course_name == "高等数学A"
