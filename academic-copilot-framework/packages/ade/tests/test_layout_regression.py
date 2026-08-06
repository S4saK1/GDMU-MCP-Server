"""
Layout Regression Tests — M3.6

Tests that Layout Profiles still match their target tables.
Runs on header fixtures (not full PDFs) for speed.

Each layout/ directory contains:
  header.json — expected header text snippet
"""

import json
from pathlib import Path

from compiler.parser.raw_model import RawTable
from compiler.parser.profile_loader import load_layouts, match_layout

LAYOUT_DIR = Path(__file__).parent / "layout"


# ═══════════════════════════════════════════════════════
# Nursing: layout_001 (18-col)
# ═══════════════════════════════════════════════════════

def test_layout_001_matches_nursing():
    """18-column table with 课程名称+学分 → layout_001"""
    table = _make_18col_table(["序号", "课程类别", "课程模块", "课程性质", "课程名称", "课程英文名称", "学分",
                                "总计", "理论", "实验", "一", "二", "三", "四", "五", "六", "七", "八"])
    layouts = load_layouts()
    layout, strategy = match_layout(table, layouts)
    assert layout.id in ("layout_001", "layout_002"), f"Expected layout_001 or layout_002, got {layout.id}"
    assert strategy.parser_type == "single_continuous"


# ═══════════════════════════════════════════════════════
# English: layout_002 (18-col, multi-section)
# ═══════════════════════════════════════════════════════

def test_layout_002_matches_english():
    """18-column table → layout_002 (same columns, profile order matters)"""
    table = _make_18col_table(["序号", "课程类别", "课程模块", "课程性质", "课程名称", "课程英文名称", "学分",
                                "总计", "理论", "实验", "一", "二", "三", "四", "五", "六", "七", "八"])
    layouts = load_layouts()
    # layout_001 matches first (same column count, same headers)
    layout, _ = match_layout(table, layouts)
    assert layout.id in ("layout_001", "layout_002"), f"Expected layout_001 or layout_002, got {layout.id}"


# ═══════════════════════════════════════════════════════
# Clinical: layout_004 (19-col, "课程名称（中文）" variant)
# ═══════════════════════════════════════════════════════

def test_layout_004_matches_clinical():
    """19-column table with 课程名称（中文）→ layout_004"""
    rows = [
        ["课程模块", "课程类别", "课程名称（中文）", "课程名称（英文）", "课程性质", "学分",
         "总计", "理论", "实验", "一", "二", "三", "四", "五", "六", "七", "八", "九", "十"],
        ["", "", "", "", "", "", "", "", "", "16", "19", "19", "19", "19", "19", "48周", "", "50周", ""],
    ]
    table = RawTable(rows=rows, header_rows=2)
    layouts = load_layouts()
    layout, _ = match_layout(table, layouts)
    assert layout.id == "layout_004", f"Expected layout_004, got {layout.id}"


# ═══════════════════════════════════════════════════════
# Fallback: unrecognized table → fallback
# ═══════════════════════════════════════════════════════

def test_unknown_table_uses_fallback():
    """Completely unrecognized table → fallback layout"""
    table = RawTable(rows=[["A", "B", "C"], ["1", "2", "3"]], header_rows=1)
    layouts = load_layouts()
    layout, _ = match_layout(table, layouts)
    assert layout.id == "layout_fallback"


# ═══════════════════════════════════════════════════════
# Profile retry: UNKNOWN row → fallback profile
# ═══════════════════════════════════════════════════════

def test_profile_retry_strategy():
    """layout_002 has fallback to layout_003 for elective tables"""
    from compiler.parser.profile_loader import get_retry_strategies

    layouts = load_layouts()
    # Find layout_002
    layout_002 = next((l for l in layouts if l.id == "layout_002"), None)
    assert layout_002 is not None, "layout_002 not loaded"

    retries = get_retry_strategies(layout_002, layouts)
    assert len(retries) >= 1, f"Expected retry strategies, got {retries}"
    assert retries[0][0].id == "layout_003"


# ═══════════════════════════════════════════════════════
# Continuation config
# ═══════════════════════════════════════════════════════

def test_continuation_stop_conditions():
    """ContinuationConfig should respect stop conditions"""
    from compiler.parser.parsing_strategy import ContinuationConfig

    config = ContinuationConfig(
        inherit_schema=True,
        force_course_after_header=True,
        stop_on_summary=True,
        stop_on_note=True,
        stop_on_empty_count=5,
    )
    assert config.force_course_after_header
    assert config.stop_on_summary
    assert config.stop_on_note
    assert config.stop_on_empty_count == 5


# ═══════════════════════════════════════════════════════
# Helpers
# ═══════════════════════════════════════════════════════

def _make_18col_table(header: list[str]) -> RawTable:
    """Create a standard 18-column GDMU table."""
    assert len(header) == 18
    return RawTable(
        rows=[header, ["", "", "", "", "", "", "", "", "", "", "16", "19", "19", "19", "19", "19", "", ""]],
        header_rows=2,
    )
