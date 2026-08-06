"""AcademicProgress - ADE Stage 5.0 (Epic 5.1 / ADR-0027).

Computes the current academic state from a StudentProfile + ProgramContext,
enriched by the existing MatcherService result (ProgramMatchResult) and the
existing Decision Pipeline output (AuditSnapshot):

    training program requirements + completed courses -> remaining state
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

_MISSING_STATUSES = ("MISSING", "PARTIAL")


@dataclass(frozen=True, eq=False)
class AcademicProgress:
    """Frozen academic progress snapshot for one student + program."""

    student_id_hash: str
    program_id: str
    total_required: float
    completed: float
    remaining: float
    progress: float
    missing_courses: tuple = ()
    missing_requirements: tuple = ()
    matched_courses: tuple = ()
    audit_snapshot_id: str = ""

    @property
    def completion_percentage(self) -> float:
        return round(self.progress * 100.0, 2)

    def to_dict(self) -> dict:
        return {
            "student_id_hash": self.student_id_hash,
            "program_id": self.program_id,
            "total_required": self.total_required,
            "completed": self.completed,
            "remaining": self.remaining,
            "progress": self.progress,
            "completion_percentage": self.completion_percentage,
            "missing_courses": list(self.missing_courses),
            "missing_requirements": list(self.missing_requirements),
            "matched_courses": list(self.matched_courses),
            "audit_snapshot_id": self.audit_snapshot_id,
        }

    def digest(self) -> str:
        content = json.dumps(self.to_dict(), sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(content.encode("utf-8")).hexdigest()

    def __eq__(self, other):
        return isinstance(other, AcademicProgress) and self.digest() == other.digest()

    def __hash__(self):
        return int(self.digest(), 16)


class ProgressBuilder:
    """Deterministic builder: StudentProfile + ProgramContext -> AcademicProgress."""

    def build(self, profile, program, match_result=None, audit_snapshot=None) -> AcademicProgress:
        total = round(float(program.total_credits or 0.0), 4)
        completed = round(float(profile.credits_earned or 0.0), 4)
        remaining = round(max(0.0, total - completed), 4)
        progress = round(min(1.0, completed / total), 4) if total > 0 else 1.0

        missing = []
        matched = []
        if match_result is not None:
            for req in match_result.required_courses:
                if req.matched:
                    matched.append(req.canonical_course)
                else:
                    missing.append(req.canonical_course)

        snapshot_id = ""
        missing_requirements = []
        if audit_snapshot is not None:
            snapshot_id = audit_snapshot.snapshot_id or ""
            for item in audit_snapshot.coverage.items:
                if item.status in _MISSING_STATUSES:
                    missing_requirements.append(item.name)

        return AcademicProgress(
            student_id_hash=profile.student_id_hash,
            program_id=program.program_id,
            total_required=total,
            completed=completed,
            remaining=remaining,
            progress=progress,
            missing_courses=tuple(sorted(missing)),
            missing_requirements=tuple(sorted(missing_requirements)),
            matched_courses=tuple(sorted(matched)),
            audit_snapshot_id=snapshot_id,
        )
