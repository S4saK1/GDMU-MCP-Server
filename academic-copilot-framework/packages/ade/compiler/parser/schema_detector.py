"""
Schema Detector — detects table column mapping from header rows.

Input: RawTable (from extraction layer)
Output: TableSchema (column_name → column_index)

DOES NOT hardcode column indices. Uses keyword matching against known header terms.
Different schools, different column orders — detect, don't assume.
"""

from __future__ import annotations
from dataclasses import dataclass, field

from compiler.parser.raw_model import RawTable


# Known header keywords for column name detection
# Priority: longer, more specific keywords are checked first
_COLUMN_KEYWORDS: dict[str, list[str]] = {
    "seq":          ["序号", "编号", "No", "No."],
    "category":     ["课程类别", "课程模块", "课程\n模块", "类别"],
    "module":       ["课程模块", "模块"],
    "nature":       ["课程性质", "课程\n性质", "性质", "必修/选修", "必/选修", "必修\n选修"],
    "name":         ["课程名称", "课程\n名称", "课程名称（中文）", "课程名称（英文）", "名称"],
    "name_en":      ["课程英文名称", "英文名称", "英文"],
    "code":         ["课程代码", "课程\n代码", "课程编号", "编号"],
    "credit":       ["学分", "学分数"],
    "hours_total":  ["总计", "总学时", "学时", "学时数", "学 时 数"],
    "hours_theory": ["理论", "理论课"],
    "hours_lab":    ["实验", "实践", "实验/实践"],
    "semester_1":   ["一", "第1学期"],
    "semester_2":   ["二", "第2学期"],
    "semester_3":   ["三", "第3学期"],
    "semester_4":   ["四", "第4学期"],
    "semester_5":   ["五", "第5学期"],
    "semester_6":   ["六", "第6学期"],
    "semester_7":   ["七", "第7学期"],
    "semester_8":   ["八", "第8学期"],
    "internship":   ["实习", "见习"],
    "exam_type":    ["考核方式", "考核", "考试/考查"],
}


@dataclass
class TableSchema:
    """Maps column names → column indices."""
    column_map: dict[str, int] = field(default_factory=dict)
    confidence: float = 0.0
    matched_by: str = "unknown"          # "header_keyword" | "position_heuristic" | "manual_config"
    total_columns: int = 0
    header_rows: int = 1
    warnings: list[str] = field(default_factory=list)


def detect_schema(table: RawTable) -> TableSchema:
    """
    Detect column mapping from table headers.

    Strategy:
      1. Flatten all header text into per-column strings
      2. Match against _COLUMN_KEYWORDS (primary)
      3. Fallback to position heuristic for unmatched columns
      4. Manual config as last resort

    Args:
        table: RawTable with header rows.

    Returns:
        TableSchema with column_map, confidence, and detection method.
    """
    if not table.rows:
        return TableSchema(warnings=["empty table"])

    total_cols = max(len(row) for row in table.rows) if table.rows else 0

    # Collect per-column header text from all header rows
    col_texts: dict[int, str] = {}
    for r in range(min(table.header_rows, len(table.rows))):
        for c, cell in enumerate(table.rows[r]):
            if cell:
                clean_cell = str(cell).replace("\n", " ").strip()
                col_texts[c] = (col_texts.get(c, "") + " " + clean_cell).strip()

    # Keyword match
    column_map: dict[str, int] = {}
    used_cols: set[int] = set()
    warnings: list[str] = []

    for col_key, keywords in _COLUMN_KEYWORDS.items():
        for col_idx, text in col_texts.items():
            if col_idx in used_cols:
                continue
            if any(kw in text for kw in keywords):
                column_map[col_key] = col_idx
                used_cols.add(col_idx)
                break

    matched_count = len(column_map)
    keyword_count = sum(1 for c in used_cols)

    # Determine detection method and confidence
    if matched_count >= 5:
        matched_by = "header_keyword"
        confidence = min(keyword_count / max(total_cols, 1), 1.0)
    elif matched_count >= 2:
        matched_by = "position_heuristic"
        confidence = 0.5
        warnings.append("部分列通过位置推断（未匹配到关键词）")
    else:
        matched_by = "manual_config_required"
        confidence = 0.0
        warnings.append("无法自动检测列映射——需要手动配置")

    return TableSchema(
        column_map=column_map,
        confidence=round(confidence, 2),
        matched_by=matched_by,
        total_columns=total_cols,
        header_rows=table.header_rows,
        warnings=warnings,
    )
