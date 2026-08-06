"""StudentProfile - ADE Stage 5.0 (Epic 5.1 / ADR-0027).

Frozen, PII-free student academic identity.
Only the deterministic student_id_hash is stored - never the raw id.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from enum import Enum

from .models import CourseRecord

_HEX_HASH = re.compile(r"^[0-9a-fA-F]{16,64}$")


class StudentStatus(str, Enum):
    ACTIVE = "ACTIVE"
    GRADUATED = "GRADUATED"
    AT_RISK = "AT_RISK"
    BLOCKED = "BLOCKED"


def hash_student_id(student_id: str) -> str:
    """Deterministic one-way hash of a raw student id (no PII retained)."""
    return hashlib.sha256(student_id.encode("utf-8")).hexdigest()


def _course_to_dict(course: CourseRecord) -> dict:
    return {
        "course_name": course.course_name,
        "course_code": course.course_code,
        "credits": course.credits,
        "grade": course.grade,
        "grade_level": course.grade_level,
        "semester": course.semester,
        "course_type": course.course_type,
        "is_passed": course.is_passed,
        "source": course.source,
    }


def _course_sort_key(course: CourseRecord) -> tuple:
    return (course.course_name, course.course_code, course.semester)


@dataclass(frozen=True)
class StudentProfile:
    """Frozen student academic identity.

    Fields:
        student_id_hash: deterministic SHA-256 of the raw student id.
            This is the ONLY identity field - raw ids are rejected.
        major / grade: program context, not identity.
        completed_courses: tuple[CourseRecord, ...] - immutable facts.
        credits_earned: passed credits only.
        current_status: ACTIVE | GRADUATED | AT_RISK | BLOCKED
    """

    student_id_hash: str
    major: str
    grade: str
    completed_courses: tuple = ()
    credits_earned: float = 0.0
    current_status: StudentStatus = StudentStatus.ACTIVE

    def __post_init__(self):
        if not _HEX_HASH.match(self.student_id_hash):
            raise ValueError(
                "student_id_hash must be a deterministic hex hash, "
                "never a raw student id"
            )
        courses = tuple(self.completed_courses)
        object.__setattr__(self, "completed_courses", courses)
        credits = float(self.credits_earned or 0.0)
        if credits <= 0.0 and courses:
            credits = sum(float(c.credits) for c in courses if c.is_passed)
        object.__setattr__(self, "credits_earned", round(credits, 4))

    @classmethod
    def from_transcript(
        cls,
        student_id: str,
        transcript,
        major: str,
        grade: str,
        current_status: StudentStatus = StudentStatus.ACTIVE,
    ) -> StudentProfile:
        """Upgrade an ADE TranscriptSnapshot into a PII-free StudentProfile."""
        return cls(
            student_id_hash=hash_student_id(student_id),
            major=major,
            grade=grade,
            completed_courses=tuple(transcript.courses),
            credits_earned=float(transcript.total_credits_earned or 0.0),
            current_status=current_status,
        )

    def to_dict(self) -> dict:
        return {
            "student_id_hash": self.student_id_hash,
            "major": self.major,
            "grade": self.grade,
            "credits_earned": self.credits_earned,
            "current_status": self.current_status.value,
            "completed_courses": [
                _course_to_dict(c)
                for c in sorted(self.completed_courses, key=_course_sort_key)
            ],
        }

    def digest(self) -> str:
        """Deterministic content hash (stable across processes)."""
        content = json.dumps(self.to_dict(), sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(content.encode("utf-8")).hexdigest()

    def __hash__(self):
        return int(self.digest(), 16)
