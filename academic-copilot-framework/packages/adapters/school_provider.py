"""
SchoolProvider — M1

Abstracts school-specific differences: field mappings, GPA formulas,
semester formats, and API endpoints. GDMU is the first implementation.
"""

from __future__ import annotations
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any
import json


@dataclass
class SchoolConfig:
    """School-specific configuration."""
    school_code: str                      # "gdmru"
    school_name: str                      # "广东医科大学"
    field_mappings: dict[str, str] = field(default_factory=dict)
    gpa_formula: str = "weighted_average"  # weighted_average | simple_average
    score_scale: str = "percentage"        # percentage | five_point | letter
    semester_format: str = "{year}-{year+1}-{term}"
    api_endpoints: dict[str, str] = field(default_factory=dict)
    auth_method: str = "cas_mfa"           # cas_mfa | oauth2 | manual_cookie


class SchoolProvider(ABC):
    """Abstract interface for school-specific adaptations."""

    @abstractmethod
    def get_config(self) -> SchoolConfig:
        ...

    @abstractmethod
    def map_fields(self, raw_data: dict) -> dict:
        """Map raw API field names to ACF standard field names."""
        ...

    @abstractmethod
    def parse_semester(self, raw_semester: str) -> dict:
        """Parse raw semester string to structured format."""
        ...

    @abstractmethod
    def compute_gpa(self, courses: list[dict]) -> float:
        """Compute GPA according to school formula."""
        ...


class GDMUProvider(SchoolProvider):
    """广东医科大学 (GDMU) School Provider."""

    FIELD_MAPPINGS = {
        # Student identity
        "student_id":      "xh",
        "student_name":    "xm",
        "major":           "zymc",
        "major_code":      "zydm",
        "college":         "jgmc",
        "grade":           "nj",
        "class_name":      "bjmc",
        "edu_level":       "cc",
        "edu_length":      "xz",
        "status":          "xszt",

        # Course / transcript
        "course_code":     "kcdm",
        "course_name":     "kcmc",
        "credits":         "xf",
        "score":           "cj",
        "grade_point":     "jd",
        "exam_type":       "kslx",      # "正常" / "补考" / "重修"
        "is_retake":       "sfcj",      # 是否重修
        "semester":        "xq",

        # Semester
        "academic_year":   "xn",
        "term":            "xq",

        # GPA
        "gpa_total":       "zjd",

        # Academic progress
        "required_done":   "bxxf",
        "elective_done":   "xxxf",
        "practice_done":   "sjxf",
    }

    API_ENDPOINTS = {
        "grades":            "/cxkz/cxxkz/",
        "student_info":      "/xsxxxggl/",
        "schedule":          "/kbcx/xskbcx_cxXsgrkb.html",
        "exams":             "/kwgl/",
        "academic_progress": "/xsxy/",
        "course_select":     "/xsxk/",
        "classrooms":        "/cdjy/",
        "retake":            "/cxbm/",
        "certificates":      "/kjgl/",
        "rewards":           "/xsjcgl/",
    }

    def get_config(self) -> SchoolConfig:
        return SchoolConfig(
            school_code="gdmru",
            school_name="广东医科大学",
            field_mappings=self.FIELD_MAPPINGS,
            gpa_formula="weighted_average",
            score_scale="percentage",
            semester_format="{year}-{year+1}-{term}",
            api_endpoints=self.API_ENDPOINTS,
            auth_method="cas_mfa",
        )

    def map_fields(self, raw_data: dict) -> dict:
        """
        Map raw ZhengFang API field names to ACF standard names.

        Example:
          raw:  {"xh": "2023010001", "xm": "张三", "zymc": "临床医学"}
          out:  {"student_id": "2023010001", "student_name": "张三", "major": "临床医学"}
        """
        result = {}
        for std_name, raw_name in self.FIELD_MAPPINGS.items():
            if raw_name in raw_data:
                value = raw_data[raw_name]
                # Type coercion
                if std_name in ("credits", "grade_point", "gpa_total"):
                    value = float(value) if value else 0.0
                elif std_name in ("score",):
                    value = float(value) if value and value != "" else None
                elif std_name in ("edu_length",):
                    value = int(value) if value else 5
                elif std_name == "is_retake":
                    value = bool(int(value)) if value else False
                result[std_name] = value
        return result

    def parse_semester(self, raw_semester: str) -> dict:
        """
        Parse GDMU semester format.

        GDMU uses format like "2023-2024-1" or "20231".
        Returns: {"semester_id": "2023-2024-1", "year": "2023-2024", "term": 1}
        """
        if "-" in raw_semester and len(raw_semester) >= 9:
            # "2023-2024-1"
            parts = raw_semester.rsplit("-", 1)
            year = parts[0]
            term = int(parts[1])
            return {"semester_id": raw_semester, "year": year, "term": term}
        elif len(raw_semester) == 5:
            # "20231" → 2023-2024 学年 第 1 学期
            year_start = int(raw_semester[:4])
            term = int(raw_semester[4])
            year = f"{year_start}-{year_start+1}"
            semester_id = f"{year}-{term}"
            return {"semester_id": semester_id, "year": year, "term": term}
        else:
            return {"semester_id": raw_semester, "year": "", "term": 0}

    def compute_gpa(self, courses: list[dict]) -> float:
        """
        Compute GPA using weighted average formula:
          GPA = Σ(grade_point × credits) / Σ(credits)

        Only includes courses with valid grade_point and credits > 0.
        """
        total_weighted = 0.0
        total_credits = 0.0

        for course in courses:
            gp = course.get("grade_point")
            cr = course.get("credits", 0)
            if gp is not None and cr > 0:
                total_weighted += float(gp) * float(cr)
                total_credits += float(cr)

        if total_credits == 0:
            return 0.0

        return round(total_weighted / total_credits, 2)
