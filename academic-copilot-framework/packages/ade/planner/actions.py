"""Recovery actions - ADE Stage 5.4 (Epic 5.4 / ADR-0029).

Three deterministic action types, each mapping to one SimulationOperation:
    ADD_COURSE          补修一门课程
    RETAKE_COURSE       重修一门已修但未通过的课程
    SCHEDULE_INTERNSHIP 安排毕业实习
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from simulation.models import SimulationOperation
from simulation.scenario import add_course, update_course_status


def _canonical_json(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


@dataclass(frozen=True, eq=False)
class AddCourseAction:
    """Add a new passed course to the virtual transcript."""

    course: str
    credits: float
    grade: float = 85.0
    description: str = ""

    @property
    def kind(self) -> str:
        return "ADD_COURSE"

    def to_operation(self) -> SimulationOperation:
        return add_course(self.course, self.credits, grade=self.grade)

    def to_dict(self) -> dict:
        return {
            "kind": self.kind,
            "course": self.course,
            "credits": self.credits,
            "grade": self.grade,
            "description": self.description,
        }

    def digest(self) -> str:
        content = _canonical_json(self.to_dict())
        return hashlib.sha256(content.encode("utf-8")).hexdigest()

    def __eq__(self, other):
        return isinstance(other, AddCourseAction) and self.to_dict() == other.to_dict()

    def __hash__(self):
        return int(self.digest(), 16)


@dataclass(frozen=True, eq=False)
class RetakeCourseAction:
    """Retake an existing failed course (marks it passed in the virtual state)."""

    course: str
    credits: float = 0.0
    grade: float = 85.0
    description: str = ""

    @property
    def kind(self) -> str:
        return "RETAKE_COURSE"

    def to_operation(self) -> SimulationOperation:
        return update_course_status(self.course, is_passed=True, grade=self.grade)

    def to_dict(self) -> dict:
        return {
            "kind": self.kind,
            "course": self.course,
            "credits": self.credits,
            "grade": self.grade,
            "description": self.description,
        }

    def digest(self) -> str:
        content = _canonical_json(self.to_dict())
        return hashlib.sha256(content.encode("utf-8")).hexdigest()

    def __eq__(self, other):
        return isinstance(other, RetakeCourseAction) and self.to_dict() == other.to_dict()

    def __hash__(self):
        return int(self.digest(), 16)


@dataclass(frozen=True, eq=False)
class ScheduleAction:
    """Schedule the internship requirement (adds it to the virtual state)."""

    course: str = "毕业实习"
    credits: float = 40.0
    description: str = ""

    @property
    def kind(self) -> str:
        return "SCHEDULE_INTERNSHIP"

    def to_operation(self) -> SimulationOperation:
        return add_course(self.course, self.credits)

    def to_dict(self) -> dict:
        return {
            "kind": self.kind,
            "course": self.course,
            "credits": self.credits,
            "description": self.description,
        }

    def digest(self) -> str:
        content = _canonical_json(self.to_dict())
        return hashlib.sha256(content.encode("utf-8")).hexdigest()

    def __eq__(self, other):
        return isinstance(other, ScheduleAction) and self.to_dict() == other.to_dict()

    def __hash__(self):
        return int(self.digest(), 16)


def add_course_action(
    course: str,
    credits: float,
    grade: float = 85.0,
    description: str = "",
) -> AddCourseAction:
    return AddCourseAction(course=course, credits=credits, grade=grade, description=description)


def retake_course_action(
    course: str,
    credits: float = 0.0,
    grade: float = 85.0,
    description: str = "",
) -> RetakeCourseAction:
    return RetakeCourseAction(course=course, credits=credits, grade=grade, description=description)


def schedule_internship_action(
    course: str = "毕业实习",
    credits: float = 40.0,
    description: str = "",
) -> ScheduleAction:
    return ScheduleAction(course=course, credits=credits, description=description)
