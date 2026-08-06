"""
MatcherService - ADE M4.5 Rule Integration

The Decision Engine depends on this abstraction, never on the ontology
or on course-name parsing. All alias / equivalent / alternative /
dependency resolution happens inside the service.

    Transcript + Program
            │
            ▼
    MatcherService.resolve()
            │
            ▼
    ProgramMatchResult
            │
            ▼
    Rule Engine
"""

from __future__ import annotations
from typing import Protocol, runtime_checkable

from matcher.matcher import build_program_match


@runtime_checkable
class MatcherService(Protocol):
    """Protocol: resolves a transcript against a program's ontology."""

    def resolve(
        self,
        transcript,
        program,
    ):
        """Return a ProgramMatchResult for the Decision Engine."""
        ...


class OntologyMatcherService:
    """MatcherService implementation backed by the OntologyRepository.

    The repository is the only data entry point; this service performs no
    course-name parsing of its own.
    """

    VERSION = "1.0.0"

    def __init__(self, repository):
        self._repository = repository

    @property
    def repository(self):
        return self._repository

    def resolve(self, transcript, program):
        return build_program_match(
            transcript,
            self._repository,
            program_id=program.program_id if program is not None else "",
        )
