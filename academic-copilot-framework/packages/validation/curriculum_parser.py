"""
Curriculum Parser — M3

Normalizes course names/codes from multiple sources into NormalizedCourse.
Uses alias table + fuzzy matching.
"""

from __future__ import annotations
from domain.entities import NormalizedCourse, CourseRecord


# ============================================================
# Alias Knowledge Base (expandable)
# ============================================================

_ALIASES: dict[str, NormalizedCourse] = {
    "MATH1001": NormalizedCourse("MATH1001", "高等数学A", ["高数A", "Advanced Mathematics A"], 4.0, "公共必修", "数学类", "course_code", 1.0),
    "ENG1001": NormalizedCourse("ENG1001", "大学英语I", ["大英1", "英语一", "College English I"], 3.0, "公共必修", "外语类", "course_code", 1.0),
    "ENG1002": NormalizedCourse("ENG1002", "大学英语II", ["大英2", "英语二"], 3.0, "公共必修", "外语类", "course_code", 1.0),
    "ENG1003": NormalizedCourse("ENG1003", "大学英语（三）", ["大学英语Ⅲ", "大英3", "英语三", "College English III"], 3.0, "公共必修", "外语类", "course_code", 1.0),
    "POL1001": NormalizedCourse("POL1001", "马克思主义基本原理", ["马原", "Marxism"], 3.0, "公共必修", "思政类", "course_code", 1.0),
    "PHYS1001": NormalizedCourse("PHYS1001", "大学物理B", ["大物B", "物理B"], 3.0, "公共必修", "物理类", "course_code", 1.0),
    "BIO1001": NormalizedCourse("BIO1001", "医学细胞生物学", ["细胞生物学", "Cell Biology"], 4.0, "专业必修", "基础医学", "course_code", 1.0),
    "CHEM1001": NormalizedCourse("CHEM1001", "无机化学", ["Inorganic Chemistry"], 3.0, "专业必修", "化学类", "course_code", 1.0),
    "PE1001": NormalizedCourse("PE1001", "体育I", ["体育一", "体育1"], 1.0, "公共必修", "体育类", "course_code", 1.0),
    "MATH2001": NormalizedCourse("MATH2001", "概率论与数理统计", ["概率论", "Probability"], 3.0, "公共必修", "数学类", "course_code", 1.0),
}

# Alias → code reverse index
_ALIAS_MAP: dict[str, str] = {}
for nc in _ALIASES.values():
    for alias in nc.aliases:
        _ALIAS_MAP[alias] = nc.course_code


def add_alias(course_code: str, canonical_name: str, aliases: list[str], credits: float, module: str, sub_module: str = "") -> None:
    """Register a new course in the alias KB."""
    nc = NormalizedCourse(course_code, canonical_name, aliases, credits, module, sub_module, "course_code", 1.0)
    _ALIASES[course_code] = nc
    for a in aliases:
        _ALIAS_MAP[a] = course_code


def normalize(query: str) -> NormalizedCourse:
    """
    Normalize a course name or code.
    Priority: course_code → exact name → alias → unmatched
    """
    # Priority 1: course code
    if query in _ALIASES:
        return _ALIASES[query]

    # Priority 2: exact name match
    for nc in _ALIASES.values():
        if nc.canonical_name == query:
            return nc

    # Priority 3: alias match
    if query in _ALIAS_MAP:
        code = _ALIAS_MAP[query]
        nc = _ALIASES[code]
        return NormalizedCourse(
            nc.course_code, nc.canonical_name, nc.aliases,
            nc.credits, nc.module, nc.sub_module,
            "alias", 0.95,
        )

    # No match
    return NormalizedCourse(query, query, [], 0.0, "", "", "unmatched", 0.0)


def normalize_course_record(cr: CourseRecord) -> NormalizedCourse:
    """Normalize a CourseRecord from transcript."""
    result = normalize(cr.course_code)
    if result.matched_by == "unmatched":
        result = normalize(cr.course_name)
    return result


def batch_normalize(courses: list[CourseRecord]) -> list[NormalizedCourse]:
    """Normalize all courses and track unmatched."""
    return [normalize_course_record(c) for c in courses]


def get_match_rate(normalized: list[NormalizedCourse]) -> float:
    """Calculate the match rate (proportion of matched courses)."""
    if not normalized:
        return 0.0
    matched = sum(1 for nc in normalized if nc.matched_by != "unmatched")
    return matched / len(normalized)


def get_unmatched(normalized: list[NormalizedCourse]) -> list[NormalizedCourse]:
    """Get list of unmatched courses."""
    return [nc for nc in normalized if nc.matched_by == "unmatched"]
