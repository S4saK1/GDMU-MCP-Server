"""
Transcript Models — ADE Stage 4 Foundation

Immutable, field-frozen student transcript.
Mirrors TrainingProgram and CompiledRule in design.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional
import hashlib


@dataclass(frozen=True)
class CourseRecord:
    """A single course grade entry — immutable fact."""
    course_name: str
    course_code: str = ""
    credits: float = 0.0
    grade: Optional[float] = None        # numeric grade (0-100)
    grade_level: Optional[str] = None     # "优秀" | "良好" | "中等" | "及格" | "不及格"
    semester: str = ""                    # "2023-1"
    course_type: str = ""                 # "必修" | "选修" | "实践"
    is_passed: bool = True
    source: str = ""                      # "教务系统" for provenance

    @property
    def normalized_name(self) -> str:
        """Strip whitespace and common suffixes for matching."""
        import re
        name = self.course_name.strip()
        # Remove trailing roman numerals
        name = re.sub(r'[Ⅰ-ⅧIVXivx]+$', '', name).strip()
        return name


@dataclass(frozen=True)
class TranscriptSnapshot:
    """Complete student transcript — frozen for decision.

    ADR-0017: consumed by DecisionContext, never queried directly by Rule Engine.
    """
    student_id: str
    courses: list[CourseRecord] = field(default_factory=list)
    total_credits_earned: float = 0.0
    gpa: Optional[float] = None
    source: str = ""
    snapshot_version: str = "1.0"

    def __post_init__(self):
        if self.total_credits_earned == 0.0 and self.courses:
            total = sum(c.credits for c in self.courses if c.is_passed)
            object.__setattr__(self, 'total_credits_earned', total)

    @property
    def passed_courses(self) -> list[CourseRecord]:
        return [c for c in self.courses if c.is_passed]

    @property
    def course_count(self) -> int:
        return len(self.courses)

    def snapshot_hash(self) -> str:
        """Content-addressable hash of the transcript."""
        content = "|".join(
            f"{c.course_name}:{c.course_code}:{c.credits}:{c.grade}:{c.semester}"
            for c in sorted(self.courses, key=lambda x: x.course_name)
        )
        return hashlib.sha256(content.encode()).hexdigest()
