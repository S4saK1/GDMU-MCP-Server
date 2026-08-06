"""
Matcher Models - ADE M4.4 (ADR-0025)

MatchEvidence: mandatory per-match evidence output:
  - matched_by       (which pipeline stage produced the match)
  - confidence
  - canonical_course
  - reason

MatchResult: one query -> one deterministic result.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional


# Stable stage names
STAGE_NORMALIZE = "NORMALIZE"
STAGE_CANONICAL = "CANONICAL"
STAGE_ALIAS = "ALIAS"
STAGE_EQUIVALENT = "EQUIVALENT"
STAGE_DEPENDENCY = "DEPENDENCY"
STAGE_ALTERNATIVE = "ALTERNATIVE"
STAGE_MATCH = "MATCH"
STAGE_EVIDENCE = "MATCH_EVIDENCE"
STAGE_NONE = "NONE"


@dataclass(frozen=True)
class MatchEvidence:
    """Per-match evidence (ADR-0025 requirement)."""

    matched_by: str            # CANONICAL | ALIAS | EQUIVALENT | ALTERNATIVE | NONE
    confidence: float          # 0.0 .. 1.0
    canonical_course: str      # resolved canonical course name ("" if NONE)
    reason: str                # human-readable reason
    source: str = ""           # rule source (manual / training_program / ...)
    stage_trace: tuple = ()    # ("NORMALIZE", ...), ("ALIAS", ...), ...

    def to_dict(self) -> dict:
        return {
            "matched_by": self.matched_by,
            "confidence": self.confidence,
            "canonical_course": self.canonical_course,
            "reason": self.reason,
            "source": self.source,
            "stage_trace": list(self.stage_trace),
        }


@dataclass(frozen=True)
class MatchResult:
    """Deterministic output of one course-name match."""

    query: str
    normalized: str
    matched: bool
    evidence: MatchEvidence
    dependencies: tuple = ()   # Dependency objects of the matched course

    @property
    def matched_by(self) -> str:
        return self.evidence.matched_by

    @property
    def canonical_course(self) -> str:
        return self.evidence.canonical_course

    def to_dict(self) -> dict:
        return {
            "query": self.query,
            "normalized": self.normalized,
            "matched": self.matched,
            "evidence": self.evidence.to_dict(),
            "dependencies": [d.to_dict() for d in self.dependencies],
        }


@dataclass(frozen=True)
class CourseOccurrence:
    """One course appearance in a transcript (benchmark input)."""

    case_id: str
    course_name: str
    credits: float = 0.0


# ---------------------------------------------------------------------------
# Program-level match result (M4.5 Rule Integration)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class StudentCourseMatch:
    """One transcript course resolved to a canonical course."""

    course: object              # CourseRecord (frozen)
    evidence: MatchEvidence     # how it matched (alias/equiv/... chain)

    def to_dict(self) -> dict:
        return {
            "student_course": self.course.course_name,
            "credits": self.course.credits,
            "passed": self.course.is_passed,
            "evidence": self.evidence.to_dict(),
        }


@dataclass(frozen=True)
class RequiredCourseMatch:
    """A canonical course and the transcript courses that satisfy it."""

    canonical_course: str
    module: str = ""
    group: str = ""
    matched_courses: tuple = ()      # tuple[StudentCourseMatch, ...]
    total_credits: float = 0.0

    @property
    def matched(self) -> bool:
        return len(self.matched_courses) > 0

    def to_dict(self) -> dict:
        return {
            "canonical_course": self.canonical_course,
            "module": self.module,
            "group": self.group,
            "matched": self.matched,
            "total_credits": self.total_credits,
            "matched_courses": [m.to_dict() for m in self.matched_courses],
        }


@dataclass(frozen=True)
class ProgramMatchResult:
    """Complete match result for one transcript against the ontology.

    M4.5: the Decision Engine consumes only this object; it never resolves
    course names itself.
    """

    program_id: str = ""
    transcript_hash: str = ""
    total_credits: float = 0.0
    required_courses: tuple = ()     # tuple[RequiredCourseMatch, ...]
    module_credits: dict = field(default_factory=dict)   # module -> credits
    group_credits: dict = field(default_factory=dict)    # group -> credits
    course_credits: dict = field(default_factory=dict)   # canonical -> credits
    type_credits: dict = field(default_factory=dict)     # course_type -> credits
    certificate_passed: frozenset = frozenset()
    by_canonical: dict = field(default_factory=dict)     # canonical -> RequiredCourseMatch

    def credits_for(self, key: str) -> float:
        """Credits for a module / group / canonical course key."""
        if key in self.module_credits:
            return self.module_credits[key]
        if key in self.group_credits:
            return self.group_credits[key]
        if key in self.course_credits:
            return self.course_credits[key]
        return self.type_credits.get(key, 0.0)

    def passed_courses_in_module(self, module: str) -> tuple:
        """Transcript courses matched to canonicals of a module."""
        result = []
        for req in self.required_courses:
            if req.module == module:
                for m in req.matched_courses:
                    result.append(m)
        return tuple(result)

    def matched_courses_for(self, key: str) -> tuple:
        """Courses matched for a module / group / canonical-course key."""
        by_module = tuple(
            m for r in self.required_courses
            if r.module == key
            for m in r.matched_courses
        )
        if by_module:
            return by_module
        by_group = tuple(
            m for r in self.required_courses
            if r.group == key
            for m in r.matched_courses
        )
        if by_group:
            return by_group
        req = self.by_canonical.get(key)
        return tuple(req.matched_courses) if req else ()

    def matched_canonical_names(self) -> frozenset:
        return frozenset(self.by_canonical.keys())

    def to_dict(self) -> dict:
        return {
            "program_id": self.program_id,
            "transcript_hash": self.transcript_hash,
            "total_credits": self.total_credits,
            "module_credits": dict(self.module_credits),
            "group_credits": dict(self.group_credits),
            "course_credits": dict(self.course_credits),
            "type_credits": dict(self.type_credits),
            "required_courses": [r.to_dict() for r in self.required_courses],
        }
