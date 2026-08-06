"""
Academic Ontology - ADE M4.4 (ADR-0024)

Course ontology models + the single-entry OntologyRepository.
External modules (Matcher, Benchmark) must use the repository and never
access ontology JSON directly.
"""

from .models import (
    AlternativeCourse,
    CanonicalName,
    CourseAlias,
    CourseNode,
    Dependency,
    EquivalentCourse,
)
from .normalizer import normalize_course_name
from .repository import OntologyRepository

__all__ = [
    "AlternativeCourse",
    "CanonicalName",
    "CourseAlias",
    "CourseNode",
    "Dependency",
    "EquivalentCourse",
    "normalize_course_name",
    "OntologyRepository",
]
