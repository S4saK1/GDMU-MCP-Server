"""
Transcript Adapter — ADE Validation Workspace

Converts raw student transcript data (JSON) into ADE TranscriptSnapshot.
Supports:
  - Raw course list from教务系统 exports
  - Golden dataset JSON format
  - Direct CourseRecord list construction

Design:
  - Deterministic: same input → same TranscriptSnapshot
  - Validates input before construction
  - Never modifies core ADE models
"""

from __future__ import annotations
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
import sys

# Path resolution: packages/ade/ is sibling to validation/
_ADE_ROOT = Path(__file__).resolve().parent.parent.parent / "packages" / "ade"
if str(_ADE_ROOT) not in sys.path:
    sys.path.insert(0, str(_ADE_ROOT))

from student.models import CourseRecord, TranscriptSnapshot


# ═══════════════════════════════════════════════
# Raw input schemas
# ═══════════════════════════════════════════════

@dataclass
class RawCourseEntry:
    """A single course row in raw input format."""
    course_name: str
    course_code: str = ""
    credits: float = 0.0
    grade: Optional[float] = None
    grade_level: Optional[str] = None
    semester: str = ""
    course_type: str = ""
    is_passed: bool = True

    def validate(self) -> list[str]:
        """Validate this entry. Returns list of issues (empty = valid)."""
        issues = []
        if not self.course_name or not self.course_name.strip():
            issues.append("course_name is required")
        if self.credits < 0:
            issues.append(f"credits cannot be negative: {self.credits}")
        if self.grade is not None and not (0 <= self.grade <= 100):
            issues.append(f"grade out of range [0,100]: {self.grade}")
        valid_types = {"必修", "选修", "实践", "required", "elective", "practice", ""}
        if self.course_type not in valid_types:
            issues.append(f"unknown course_type: {self.course_type}")
        return issues


@dataclass
class RawTranscript:
    """Raw transcript input — what the adapter consumes."""
    student_id: str
    courses: list[RawCourseEntry] = field(default_factory=list)
    gpa: Optional[float] = None
    source: str = "manual_entry"

    def validate(self) -> list[str]:
        """Validate the entire raw transcript."""
        issues = []
        if not self.student_id:
            issues.append("student_id is required")
        if not self.courses:
            issues.append("at least one course is required")
        for i, course in enumerate(self.courses):
            course_issues = course.validate()
            for ci in course_issues:
                issues.append(f"course[{i}] ({course.course_name}): {ci}")
        return issues


# ═══════════════════════════════════════════════
# Course type normalization
# ═══════════════════════════════════════════════

_COURSE_TYPE_MAP = {
    "required": "必修",
    "elective": "选修",
    "practice": "实践",
}


def _normalize_course_type(raw_type: str) -> str:
    """Normalize course type to Chinese standard labels."""
    t = raw_type.strip()
    return _COURSE_TYPE_MAP.get(t, t)


def _normalize_passed(grade_level: Optional[str], grade: Optional[float]) -> bool:
    """Determine pass status from grade data."""
    if grade_level is not None:
        return grade_level not in ("不及格", "fail", "F")
    if grade is not None:
        return grade >= 60.0
    return True  # Default: passed if no grade info


# ═══════════════════════════════════════════════
# TranscriptAdapter
# ═══════════════════════════════════════════════

class TranscriptAdapter:
    """Convert raw transcript data into ADE TranscriptSnapshot.

    Usage:
        adapter = TranscriptAdapter()
        snapshot = adapter.from_json("path/to/transcript.json")
        snapshot = adapter.from_raw(raw_transcript)
        snapshot = adapter.from_dict({"student_id": "...", "courses": [...]})
    """

    # Adapter version for provenance tracking
    VERSION = "1.0.0"

    def from_raw(self, raw: RawTranscript) -> TranscriptSnapshot:
        """Convert a RawTranscript to TranscriptSnapshot.

        Raises:
            ValueError: if validation fails
        """
        issues = raw.validate()
        if issues:
            raise ValueError(
                f"RawTranscript validation failed ({len(issues)} issues):\n"
                + "\n".join(f"  - {i}" for i in issues)
            )

        courses = []
        for entry in raw.courses:
            course = CourseRecord(
                course_name=entry.course_name.strip(),
                course_code=entry.course_code.strip(),
                credits=entry.credits,
                grade=entry.grade,
                grade_level=entry.grade_level,
                semester=entry.semester.strip(),
                course_type=_normalize_course_type(entry.course_type),
                is_passed=_normalize_passed(entry.grade_level, entry.grade),
                source=raw.source,
            )
            courses.append(course)

        return TranscriptSnapshot(
            student_id=raw.student_id.strip(),
            courses=courses,
            gpa=raw.gpa,
            source=raw.source,
            snapshot_version=self.VERSION,
        )

    def from_dict(self, data: dict) -> TranscriptSnapshot:
        """Convert a dict (JSON-loaded) to TranscriptSnapshot."""
        raw = RawTranscript(
            student_id=data["student_id"],
            gpa=data.get("gpa"),
            source=data.get("source", "json_import"),
            courses=[
                RawCourseEntry(
                    course_name=c["course_name"],
                    course_code=c.get("course_code", ""),
                    credits=c.get("credits", 0.0),
                    grade=c.get("grade"),
                    grade_level=c.get("grade_level"),
                    semester=c.get("semester", ""),
                    course_type=c.get("course_type", ""),
                    is_passed=c.get("is_passed", True),
                )
                for c in data.get("courses", [])
            ],
        )
        return self.from_raw(raw)

    def from_json(self, path: str | Path) -> TranscriptSnapshot:
        """Load a transcript from a JSON file and convert."""
        path = Path(path)
        if not path.exists():
            raise FileNotFoundError(f"Transcript file not found: {path}")
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return self.from_dict(data)

    def to_json(
        self, snapshot: TranscriptSnapshot, path: str | Path
    ) -> Path:
        """Serialize a TranscriptSnapshot back to JSON for reproducibility."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "student_id": snapshot.student_id,
            "gpa": snapshot.gpa,
            "total_credits_earned": snapshot.total_credits_earned,
            "source": snapshot.source,
            "snapshot_version": snapshot.snapshot_version,
            "snapshot_hash": snapshot.snapshot_hash(),
            "course_count": snapshot.course_count,
            "courses": [
                {
                    "course_name": c.course_name,
                    "course_code": c.course_code,
                    "credits": c.credits,
                    "grade": c.grade,
                    "grade_level": c.grade_level,
                    "semester": c.semester,
                    "course_type": c.course_type,
                    "is_passed": c.is_passed,
                    "source": c.source,
                }
                for c in sorted(snapshot.courses, key=lambda x: x.course_name)
            ],
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return path
