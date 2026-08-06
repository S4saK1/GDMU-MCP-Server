"""
Course Ontology Models - ADE M4.4 (ADR-0024)

Frozen domain models for the Academic Ontology:
  - CanonicalName      : canonical course identity
  - CourseAlias        : one alias -> canonical course
  - EquivalentCourse   : two courses are credit-equivalent
  - Dependency         : course requires a prerequisite
  - AlternativeCourse  : course can be substituted by another
  - CourseNode         : aggregate view of one canonical course

All models are frozen and hashable. Deterministic: same data -> same model.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional


@dataclass(frozen=True)
class CanonicalName:
    """Canonical course identity inside the ontology."""

    name: str
    course_code: str = ""
    module: str = ""
    group: str = ""
    credits: float = 0.0
    source: str = "training_program"   # where this canonical came from

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "course_code": self.course_code,
            "module": self.module,
            "group": self.group,
            "credits": self.credits,
            "source": self.source,
        }


@dataclass(frozen=True)
class CourseAlias:
    """A known variant name that maps to a canonical course."""

    alias: str
    canonical_course: str
    confidence: float = 0.9
    source: str = "manual"
    reason: str = ""

    def to_dict(self) -> dict:
        return {
            "alias": self.alias,
            "canonical_course": self.canonical_course,
            "confidence": self.confidence,
            "source": self.source,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class EquivalentCourse:
    """Two course names are treated as credit-equivalent."""

    course_a: str
    course_b: str
    confidence: float = 0.9
    source: str = "manual"
    reason: str = ""

    def to_dict(self) -> dict:
        return {
            "course_a": self.course_a,
            "course_b": self.course_b,
            "confidence": self.confidence,
            "source": self.source,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class Dependency:
    """A course requires a prerequisite course."""

    course: str
    prerequisite: str
    requirement: str = "must_pass"
    confidence: float = 1.0
    source: str = "manual"
    reason: str = ""

    def to_dict(self) -> dict:
        return {
            "course": self.course,
            "prerequisite": self.prerequisite,
            "requirement": self.requirement,
            "confidence": self.confidence,
            "source": self.source,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class AlternativeCourse:
    """A course can be satisfied by an alternative course."""

    course: str
    alternative: str
    credits_treatment: str = "use_original"
    confidence: float = 0.9
    source: str = "manual"
    reason: str = ""

    def to_dict(self) -> dict:
        return {
            "course": self.course,
            "alternative": self.alternative,
            "credits_treatment": self.credits_treatment,
            "confidence": self.confidence,
            "source": self.source,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class CourseNode:
    """Aggregate view of one canonical course in the ontology."""

    canonical: CanonicalName
    aliases: tuple[CourseAlias, ...] = ()
    equivalents: tuple[EquivalentCourse, ...] = ()
    dependencies: tuple[Dependency, ...] = ()
    alternatives: tuple[AlternativeCourse, ...] = ()

    def to_dict(self) -> dict:
        return {
            "canonical": self.canonical.to_dict(),
            "aliases": [a.to_dict() for a in self.aliases],
            "equivalents": [e.to_dict() for e in self.equivalents],
            "dependencies": [d.to_dict() for d in self.dependencies],
            "alternatives": [a.to_dict() for a in self.alternatives],
        }
