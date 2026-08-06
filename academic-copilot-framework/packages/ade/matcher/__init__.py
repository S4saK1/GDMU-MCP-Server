"""
Academic Matcher - ADE M4.4 (ADR-0025)

Deterministic course matching pipeline:

    Normalize -> Alias -> Equivalent -> Dependency -> Alternative
        -> Match -> MatchEvidence

The matcher consumes only the OntologyRepository (single entry point).
"""

from .matcher import AcademicMatcher
from .models import (
    CourseOccurrence,
    MatchEvidence,
    MatchResult,
)

__all__ = [
    "AcademicMatcher",
    "CourseOccurrence",
    "MatchEvidence",
    "MatchResult",
]
