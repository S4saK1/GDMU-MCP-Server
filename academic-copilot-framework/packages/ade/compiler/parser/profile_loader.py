"""
Layout Matcher + Profile Loader — M3.6 two-layer architecture.

Layer 1: Layout Matcher — recognizes table layout from headers/columns
Layer 2: Parsing Strategy — defines how to parse a matched layout

Separation: layout_002 profile can use multi_section strategy.
Different majors can share the same layout without duplicating code.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
import yaml

from compiler.parser.raw_model import RawTable
from compiler.parser.parsing_strategy import (
    ParsingStrategy, ContinuationConfig,
    SINGLE_CONTINUOUS, MULTI_SECTION, SIMPLE_LIST,
)


@dataclass
class LayoutProfile:
    """A recognized table layout — not tied to any specific program."""
    id: str                          # "layout_001", "layout_002"
    version: str = "1.0.0"
    name: str = ""
    column_count: Optional[int] = None
    required_headers: list[str] = field(default_factory=list)
    any_headers: list[str] = field(default_factory=list)
    strategy_name: str = "single_continuous"
    strategy: Optional[ParsingStrategy] = None
    raw_config: dict = field(default_factory=dict)


# Built-in layouts (for tables that don't match any YAML profile)
_DEFAULT_LAYOUT = LayoutProfile(
    id="layout_default",
    version="1.0.0",
    name="Default 18-column GDMU",
    column_count=18,
    required_headers=["课程名称", "学分"],
    strategy_name="single_continuous",
    strategy=SINGLE_CONTINUOUS,
)

_FALLBACK_LAYOUT = LayoutProfile(
    id="layout_fallback",
    version="1.0.0",
    name="Fallback — schema-based detection",
    column_count=None,
    required_headers=[],
    strategy_name="schema_fallback",
    strategy=SINGLE_CONTINUOUS,
)


# ============================================================
# Layout Matcher (Layer 1: Recognition)
# ============================================================

STRATEGY_REGISTRY: dict[str, ParsingStrategy] = {
    "single_continuous": SINGLE_CONTINUOUS,
    "single_continuous_table": SINGLE_CONTINUOUS,
    "multi_section": MULTI_SECTION,
    "multi_section_course_table": MULTI_SECTION,
    "simple_list": SIMPLE_LIST,
    "schema_fallback": SINGLE_CONTINUOUS,
}


def load_layouts(profile_dir: Optional[str] = None) -> list[LayoutProfile]:
    """
    Load all Layout Profiles from YAML files.

    Returns: list of LayoutProfile (includes built-in layouts at the end).
    """
    if profile_dir is None:
        profile_dir = str(Path(__file__).parent / "profiles")

    layouts: list[LayoutProfile] = []
    profile_path = Path(profile_dir)

    if profile_path.exists():
        for yaml_file in sorted(profile_path.glob("*.yaml")):
            try:
                with open(yaml_file, encoding="utf-8") as f:
                    config = yaml.safe_load(f)

                match_config = config.get("match", {})
                strategy_config = config.get("strategy", {})
                profile_meta = config.get("profile", {})

                strategy_name = strategy_config.get("parser", "single_continuous")
                # Build ParsingStrategy from config
                cont_config = strategy_config.get("continuation", {})
                continuation = None
                if cont_config:
                    continuation = ContinuationConfig(
                        inherit_schema=cont_config.get("inherit_schema", True),
                        force_course_after_header=cont_config.get("force_course_after_header", True),
                        stop_on_summary=cont_config.get("stop_on_summary", True),
                        stop_on_note=cont_config.get("stop_on_note", True),
                        stop_on_empty_count=cont_config.get("stop_on_empty_count", 5),
                    )
                elif strategy_config.get("continuation_pages"):
                    continuation = ContinuationConfig()

                strategy = ParsingStrategy(
                    name=strategy_name,
                    version=profile_meta.get("version", "1.0.0"),
                    parser_type=strategy_name,
                    header_rows=strategy_config.get("header_rows", 1),
                    continuation=continuation,
                    fallback_profile_ids=strategy_config.get("fallback_profiles", []),
                )

                layout = LayoutProfile(
                    id=profile_meta.get("id", yaml_file.stem),
                    version=profile_meta.get("version", "1.0.0"),
                    name=config.get("name", yaml_file.stem),
                    column_count=match_config.get("columns"),
                    required_headers=match_config.get("headers", []),
                    any_headers=match_config.get("any_headers", []),
                    strategy_name=strategy_name,
                    strategy=strategy,
                    raw_config=config,
                )
                layouts.append(layout)

            except Exception as e:
                print(f"  ⚠ Layout load error: {yaml_file.name} — {e}")

    # Built-in layouts at end (only used as fallback)
    return layouts


def match_layout(
    table: RawTable,
    layouts: list[LayoutProfile],
    allow_fallback: bool = True,
) -> tuple[LayoutProfile, ParsingStrategy]:
    """
    Match a RawTable to the best Layout Profile and return its strategy.

    Returns (layout, strategy). If no match, returns (FALLBACK_LAYOUT, SINGLE_CONTINUOUS).

    Layer 1: column count + header keywords → LayoutProfile
    Layer 2: LayoutProfile.strategy → ParsingStrategy
    """
    if not table.rows:
        return _FALLBACK_LAYOUT, SINGLE_CONTINUOUS

    table_cols = max(len(row) for row in table.rows) if table.rows else 0
    header_text = " ".join(
        str(cell) for row in table.rows[:3] for cell in row if cell
    )

    best_layout: Optional[LayoutProfile] = None
    best_score = 0

    for layout in layouts:
        score = 0

        # Column count
        if layout.column_count and table_cols == layout.column_count:
            score += 10
        elif layout.column_count is None:
            score += 3  # Wildcard — no column restriction

        # Required headers (must ALL match)
        if layout.required_headers:
            if not all(h in header_text for h in layout.required_headers):
                continue  # Required header not found
            score += 10

        # Any headers (bonus points)
        if layout.any_headers:
            score += sum(1 for h in layout.any_headers if h in header_text)

        if score > best_score:
            best_score = score
            best_layout = layout

    if best_layout:
        strategy = best_layout.strategy or STRATEGY_REGISTRY.get(
            best_layout.strategy_name, SINGLE_CONTINUOUS
        )
        return best_layout, strategy

    if allow_fallback:
        return _FALLBACK_LAYOUT, SINGLE_CONTINUOUS

    return _DEFAULT_LAYOUT, SINGLE_CONTINUOUS


def get_retry_strategies(
    layout: LayoutProfile,
    layouts: list[LayoutProfile] = None,
) -> list[tuple[LayoutProfile, ParsingStrategy]]:
    """
    Get fallback strategies for rows classified as UNKNOWN.
    Returns list of (layout, strategy) to try in order.
    """
    retries: list[tuple[LayoutProfile, ParsingStrategy]] = []
    if layout.strategy and layout.strategy.fallback_profile_ids:
        for fallback_id in layout.strategy.fallback_profile_ids:
            if layouts:
                for l in layouts:
                    if l.id == fallback_id:
                        s = l.strategy or STRATEGY_REGISTRY.get(l.strategy_name, SINGLE_CONTINUOUS)
                        retries.append((l, s))
                        break
    return retries
