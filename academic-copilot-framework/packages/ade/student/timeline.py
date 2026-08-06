"""AcademicTimeline - ADE Stage 5.0 (Epic 5.1 / ADR-0027).

Deterministic projection of the remaining academic state. The state_hash is
the stable key later Epics (5.3 What-if, 5.4 Remediation) will diff against,
mirroring the ReplayEngine AuditDiff pattern.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass


@dataclass(frozen=True, eq=False)
class AcademicTimeline:
    """Frozen remaining-state projection."""

    version: str = "1.0"
    state_hash: str = ""
    remaining_credits: float = 0.0
    remaining_courses: tuple = ()
    remaining_requirements: tuple = ()

    @classmethod
    def from_progress(cls, progress) -> AcademicTimeline:
        remaining_courses = tuple(sorted(progress.missing_courses))
        remaining_requirements = tuple(sorted(progress.missing_requirements))
        state = {
            "remaining_credits": progress.remaining,
            "remaining_courses": list(remaining_courses),
            "remaining_requirements": list(remaining_requirements),
        }
        state_hash = hashlib.sha256(
            json.dumps(state, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()
        return cls(
            version="1.0",
            state_hash=state_hash,
            remaining_credits=progress.remaining,
            remaining_courses=remaining_courses,
            remaining_requirements=remaining_requirements,
        )

    def to_dict(self) -> dict:
        return {
            "version": self.version,
            "state_hash": self.state_hash,
            "remaining_credits": self.remaining_credits,
            "remaining_courses": list(self.remaining_courses),
            "remaining_requirements": list(self.remaining_requirements),
        }

    def digest(self) -> str:
        return self.state_hash

    def __eq__(self, other):
        return (
            isinstance(other, AcademicTimeline)
            and self.state_hash == other.state_hash
        )

    def __hash__(self):
        return int(self.state_hash, 16)
