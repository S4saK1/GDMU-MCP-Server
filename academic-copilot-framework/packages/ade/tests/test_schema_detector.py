"""
Tests: Schema Detector

Tests column mapping detection from table headers.
"""

from compiler.parser.raw_model import RawTable
from compiler.parser.schema_detector import detect_schema


# Real nursing_2023 header (3-row merged header, simplified)
_NURSING_HEADER = RawTable(
    rows=[
        ["序号", "课程类别", "课程模块", "课程\n性质", "课程名称", "课程英文名称", "学分", "学 时 数", "", "", "各 学 期 学 时 分 配", "", "", "", "", "", "实习"],
        ["", "", "", "", "", "", "", "总计", "理论", "实验", "一", "二", "三", "四", "五", "六", "七", "八"],
        ["", "", "", "", "", "", "", "", "", "", "16", "19", "19", "19", "19", "19", "48周", ""],
    ],
    header_rows=3,
)


def test_detect_nursing_schema():
    """Schema detection should find core columns in nursing header."""
    schema = detect_schema(_NURSING_HEADER)

    assert schema.matched_by in ("header_keyword", "position_heuristic")
    assert schema.confidence >= 0.3
    assert "seq" in schema.column_map, f"Missing seq. Map: {schema.column_map}"
    assert "name" in schema.column_map, f"Missing name. Map: {schema.column_map}"
    assert "credit" in schema.column_map, f"Missing credit. Map: {schema.column_map}"
    assert schema.total_columns == 18


def test_detect_simple_table():
    """Simple 5-column table should also work."""
    simple = RawTable(
        rows=[
            ["序号", "课程代码", "课程名称", "学分", "考核方式"],
            ["1", "MATH1001", "高等数学A", "4", "考试"],
        ],
        header_rows=1,
    )
    schema = detect_schema(simple)
    assert schema.column_map.get("seq") == 0
    assert schema.column_map.get("name") == 2
    assert schema.column_map.get("credit") == 3


def test_empty_table():
    """Empty table should return empty schema with warning."""
    schema = detect_schema(RawTable(rows=[], header_rows=1))
    assert schema.warnings
    assert "empty" in schema.warnings[0]
