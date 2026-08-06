"""
Parsing Strategy — how to parse a matched table.

Defined in Layout Profiles. Applied after profile matching.
Separates recognition (Layout Matcher) from parsing (Strategy).
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class ContinuationConfig:
    """How to handle continuation pages (tables spanning multiple pages)."""
    inherit_schema: bool = True             # Use previous page's schema
    force_course_after_header: bool = True   # Classify all rows as COURSE after header
    stop_on_summary: bool = True            # Stop at 小计/合计
    stop_on_note: bool = True               # Stop at 备注/说明
    stop_on_empty_count: int = 5            # Stop after N consecutive empty rows


@dataclass
class ParsingStrategy:
    """Parsing strategy for a table layout."""
    name: str
    version: str = "1.0.0"
    parser_type: str = "single_continuous_table"   # "single_continuous" | "multi_section" | "simple_list"
    header_rows: int = 1
    column_to_skip: list[int] = field(default_factory=list)    # Column indices to ignore
    continuation: Optional[ContinuationConfig] = None
    sub_table_matches: list[dict] = field(default_factory=list)
    column_map_override: dict[str, int] = field(default_factory=dict)
    fallback_profile_ids: list[str] = field(default_factory=list)


# ============================================================
# Pre-defined strategies
# ============================================================

SINGLE_CONTINUOUS = ParsingStrategy(
    name="single_continuous",
    version="1.0.0",
    parser_type="single_continuous_table",
    header_rows=3,
    continuation=ContinuationConfig(
        inherit_schema=True,
        force_course_after_header=True,
        stop_on_summary=True,
        stop_on_note=True,
        stop_on_empty_count=5,
    ),
)

MULTI_SECTION = ParsingStrategy(
    name="multi_section",
    version="1.0.0",
    parser_type="multi_section_course_table",
    header_rows=3,
    continuation=ContinuationConfig(
        inherit_schema=True,
        force_course_after_header=True,
        stop_on_summary=True,
        stop_on_note=True,
        stop_on_empty_count=5,
    ),
)

SIMPLE_LIST = ParsingStrategy(
    name="simple_list",
    version="1.0.0",
    parser_type="simple_list",
    header_rows=1,
)
