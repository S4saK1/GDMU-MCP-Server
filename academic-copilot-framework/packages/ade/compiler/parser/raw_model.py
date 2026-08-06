"""
Raw Document Model — Extraction Layer

Intermediate representation between PDF engine and Parser.
All PDF engine differences are locked here.

See ADR-0010 for full design rationale.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional
from enum import Enum


# ============================================================
# Row Type Classification
# ============================================================

class RowType(str, Enum):
    COURSE   = "course"     # 课程数据行 — 进入 course_parser
    HEADER   = "header"     # 表头行 — 跳过
    SUMMARY  = "summary"    # 小计/合计行 — 跳过（用作 section boundary）
    NOTE     = "note"       # 备注/说明行 — 跳过
    EMPTY    = "empty"      # 空白行 — 跳过
    UNKNOWN  = "unknown"    # 无法分类 — 标记 WARNING


# Key phrases for row classification
_HEADER_KEYWORDS = ("序号", "课程类别", "课程名称", "学分", "课程模块")
_SUMMARY_KEYWORDS = ("小计", "合计", "总计", "总 计")
_NOTE_PREFIXES = ("备注", "注：", "说明", "※", "* ")


@dataclass
class RawTable:
    """A single table extracted from a page."""
    rows: list[list[str]]                   # 2D string array
    header_rows: int = 1                    # Number of header rows
    page: int = 0
    bbox: Optional[list[float]] = None      # [x0, y0, x1, y1] for highlight


@dataclass
class RawPage:
    """A single page in the raw document."""
    page_number: int
    text: str = ""                          # Plain text of the page
    raw_lines: list[str] = field(default_factory=list)
    tables: list[RawTable] = field(default_factory=list)
    page_type: str = "unknown"              # "meta" | "credit_structure" | "course_table" | "requirement" | "special" | "skip"


@dataclass
class RawDocument:
    """Complete raw extraction — engine-agnostic."""
    source_file: str
    pages: list[RawPage] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)        # {total_pages, format, text_selectable, ...}
    extraction_engine: str = "pdfplumber"
    warnings: list[str] = field(default_factory=list)


# ============================================================
# Table Schema Detector
# ============================================================

@dataclass
class TableSchema:
    """Maps column names → column indices for a table."""
    column_map: dict[str, int]
    confidence: float
    matched_by: str              # "header_keyword" | "position_heuristic" | "manual_config"


# Known header keywords for column detection
_COLUMN_KEYWORDS: dict[str, list[str]] = {
    "seq":       ["序号", "编号", "No", "No."],
    "category":  ["课程类别", "类别"],
    "module":    ["课程模块", "模块"],
    "nature":    ["课程性质", "性质", "必修/选修"],
    "name":      ["课程名称", "课程", "名称"],
    "name_en":   ["课程英文名称", "英文名称", "英文"],
    "credit":    ["学分", "学分数"],
    "hours_total": ["总计", "总学时", "学时", "学时数"],
    "hours_theory": ["理论", "理论课"],
    "hours_lab":   ["实验", "实践", "实验/实践"],
    "semester_1": ["一", "第1学期"],
    "semester_2": ["二", "第2学期"],
    "semester_3": ["三", "第3学期"],
    "semester_4": ["四", "第4学期"],
    "semester_5": ["五", "第5学期"],
    "semester_6": ["六", "第6学期"],
    "semester_7": ["七", "第7学期"],
    "semester_8": ["八", "第8学期"],
    "internship": ["实习", "见习"],
    "exam_type":  ["考核方式", "考核", "考试/考查"],
}


def detect_schema(table: RawTable) -> TableSchema:
    """
    Detect column mapping from table headers.

    Strategy:
      1. Keyword match against _COLUMN_KEYWORDS (primary)
      2. Position heuristic (fallback for ambiguous columns)
      3. Manual config (external fallback, not implemented here)

    Returns:
        TableSchema with column_map and confidence.
    """
    if not table.rows:
        return TableSchema(column_map={}, confidence=0.0, matched_by="empty_table")

    # Collect all header text (first header_rows)
    header_texts: dict[int, str] = {}
    for r in range(min(table.header_rows, len(table.rows))):
        for c, cell in enumerate(table.rows[r]):
            if cell:
                header_texts[c] = (header_texts.get(c, "") + " " + str(cell))

    # Keyword match
    column_map: dict[str, int] = {}
    matched_count = 0

    for col_key, keywords in _COLUMN_KEYWORDS.items():
        for col_idx, text in header_texts.items():
            if any(kw in text for kw in keywords):
                if col_key not in column_map:  # First match wins
                    column_map[col_key] = col_idx
                    matched_count += 1
                    break

    confidence = min(matched_count / max(len(_COLUMN_KEYWORDS), 1), 1.0)

    if matched_count >= 5:
        matched_by = "header_keyword"
    elif matched_count >= 2:
        matched_by = "position_heuristic"
    else:
        matched_by = "manual_config_required"

    return TableSchema(
        column_map=column_map,
        confidence=round(confidence, 2),
        matched_by=matched_by,
    )
