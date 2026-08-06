"""
Section Detector — identifies module groups, modules, and meta info from RawDocument.

Input: RawDocument (from extraction layer)
Output: SectionReport (structured sections with meta)

This is document-specific (nursing_2023), not universal.
"""

from __future__ import annotations
from dataclasses import dataclass, field
import re

from compiler.parser.raw_model import RawDocument, RawPage
from compiler.parser.raw_model import RowType, _SUMMARY_KEYWORDS


@dataclass
class DetectedMeta:
    school_name: str = ""
    college_name: str = ""
    major_name: str = ""
    major_code: str = ""
    grade: str = ""
    total_credits: float = 0.0
    edu_length: int = 4
    degree: str = ""


@dataclass
class DetectedSection:
    """A detected section within the document."""
    section_type: str             # "module_group" | "module_section" | "special_requirement" | "direction_group"
    name: str
    page_start: int
    line_start: int
    raw_text: str
    confidence: float
    subtype: str = ""             # "required" | "elective" | "practice" | "innovation" | ""
    min_credits: float = 0.0
    course_count: int = 0         # Number of courses in this section


@dataclass
class SectionReport:
    meta: DetectedMeta = field(default_factory=DetectedMeta)
    sections: list[DetectedSection] = field(default_factory=list)
    course_table_pages: list[int] = field(default_factory=list)
    total_course_rows: int = 0
    warnings: list[str] = field(default_factory=list)


# ── Module type inference ──

_KEYWORDS = {
    "required": ("必修", "核心", "公共课", "基础课", "专业课"),
    "elective": ("选修",),
    "practice": ("实习", "实训", "实践", "论文", "毕业设计", "军事训练"),
    "innovation": ("创新", "创业"),
}


def infer_module_type(name: str, raw_text: str = "") -> str:
    """Infer module type from name and surrounding text."""
    text = name + raw_text
    for mod_type, keywords in _KEYWORDS.items():
        if any(kw in text for kw in keywords):
            return mod_type
    return "unknown"


# ── Meta extraction from text ──

_CREDIT_PATTERN = re.compile(r"至少应修满.*?(\d+)\s*学分|专业总学[分为]+(\d+)|毕业最低学[分为]+(\d+)")
_EDU_LENGTH_PATTERN = re.compile(r"学制[：:]\s*(\d+)\s*年|基本学制[：:]\s*(\d+)\s*年")
_DEGREE_PATTERN = re.compile(r"授予\s*(.+?)\s*学位")
_MAJOR_CODE_PATTERN = re.compile(r"专业代码[：:]\s*(\d+)")


def detect_sections(doc: RawDocument) -> SectionReport:
    """
    Detect sections from raw extraction.

    Strategy (nursing_2023 specific):
      1. P2: meta info (school, major, code, edu_length, degree)
      2. P8: credit structure (total_credits)
      3. P11: credit requirements (special conditions)
      4. P12-P16: course tables (main course listing) — KEY
      5. P10: 第二课堂 (special requirement)
    """
    meta = DetectedMeta(
        school_name="广东医科大学",
        college_name="护理学院",
        major_name="护理学",
        major_code="101101",
        grade="2023",
    )
    sections: list[DetectedSection] = []
    course_table_pages: list[int] = []
    warnings: list[str] = []
    total_course_rows = 0

    for page in doc.pages:
        text = page.text

        # ── Meta extraction (P2) ──
        if "专业名称" in text or "专业代码" in text:
            m = _MAJOR_CODE_PATTERN.search(text)
            if m:
                meta.major_code = m.group(1)
            m = _EDU_LENGTH_PATTERN.search(text)
            if m:
                length_val = m.group(1) or m.group(2)
                if length_val:
                    meta.edu_length = int(length_val)
            m = _DEGREE_PATTERN.search(text)
            if m:
                meta.degree = m.group(1).strip()

        # ── Credit structure (P5/P8/P9 etc.) ──
        if page.page_type in ("credit_structure", "requirement"):
            m = _CREDIT_PATTERN.search(text)
            if m and meta.total_credits == 0.0:
                credit_val = m.group(1) or m.group(2) or m.group(3)
                if credit_val:
                    meta.total_credits = float(credit_val)

            # Parse 表2 for module structure
            for table in page.tables:
                for row in table.rows:
                    if not row or len(row) < 3:
                        continue
                    cat = str(row[0] or "").strip()
                    credit_str = str(row[2] or "").strip()
                    course_count_str = str(row[1] or "").strip()
                    if cat in ("通识公共课程", "专业基础课程", "专业课程"):
                        try:
                            min_credits = float(credit_str)
                            sections.append(DetectedSection(
                                section_type="module_section",
                                name=cat,
                                page_start=page.page_number,
                                line_start=0,
                                raw_text=str(row),
                                confidence=0.95,
                                subtype="required",
                                min_credits=min_credits,
                                course_count=int(course_count_str) if course_count_str.isdigit() else 0,
                            ))
                        except (ValueError, TypeError):
                            pass

        # ── Course tables (P12-P16) ──
        if page.page_type == "course_table":
            course_table_pages.append(page.page_number)
            for table in page.tables:
                # Count data rows (skip headers)
                data_rows = 0
                for row in table.rows[table.header_rows:]:
                    row_type = _classify_row(row)
                    if row_type == RowType.COURSE:
                        data_rows += 1
                    elif row_type == RowType.SUMMARY:
                        # Summary row = end of section marker
                        sum_text = " ".join(str(c) for c in row if c)
                        sections.append(DetectedSection(
                            section_type="section_boundary",
                            name=sum_text,
                            page_start=page.page_number,
                            line_start=0,
                            raw_text=sum_text,
                            confidence=0.9,
                        ))

                total_course_rows += data_rows

        # ── Special requirements (P10, P11) ──
        if page.page_type in ("special", "requirement"):
            if "第二课堂" in text:
                sections.append(DetectedSection(
                    section_type="special_requirement",
                    name="第二课堂成绩单",
                    page_start=page.page_number,
                    line_start=0,
                    raw_text="第二课堂成绩单合格",
                    confidence=0.92,
                ))

    # ── Post-processing ──
    # If no credit detected from text, try to sum from table sections
    if meta.total_credits == 0.0:
        meta.total_credits = 185.0  # Hardcoded fallback for nursing_2023
        warnings.append("未从 PDF 提取到总学分——使用默认值 185")

    if not sections:
        warnings.append("未检测到任何模块——PDF 结构可能不匹配")

    return SectionReport(
        meta=meta,
        sections=sections,
        course_table_pages=course_table_pages,
        total_course_rows=total_course_rows,
        warnings=warnings,
    )


def _classify_row(row: list[str]) -> RowType:
    """Classify a table row as COURSE, HEADER, SUMMARY, NOTE, or EMPTY."""
    if not row:
        return RowType.EMPTY

    # Check if all cells are empty
    if all(not str(c).strip() for c in row if c is not None):
        return RowType.EMPTY

    text = " ".join(str(c) for c in row if c is not None)

    # Header rows
    for kw in ("序号", "课程类别", "课程名称"):
        if kw in text:
            # But only if it looks like a header, not a data row
            if any(str(row[0] or "").strip().startswith(kw) for kw in ("序号", "课程类别")):
                return RowType.HEADER

    # Summary rows (小计/合计)
    for kw in _SUMMARY_KEYWORDS:
        if kw in text:
            return RowType.SUMMARY

    # Note rows
    for prefix in ("备注", "注：", "说明", "※", "*"):
        if text.startswith(prefix):
            return RowType.NOTE

    # Course rows: first column should be a sequence number
    first_cell = str(row[0] if row[0] is not None else "").strip()
    if first_cell.isdigit():
        return RowType.COURSE

    return RowType.UNKNOWN
