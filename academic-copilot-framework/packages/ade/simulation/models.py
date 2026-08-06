"""Simulation domain models - ADE Stage 5.3 (Epic 5.3 / ADR-0028).

A SimulationScenario is a hashed, replayable plan of deterministic operations
over one base AuditSnapshot. Scenario hashes never depend on runtime state.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from enum import Enum


class SimulationOperationType(str, Enum):
    ADD_COURSE = "ADD_COURSE"
    REMOVE_COURSE = "REMOVE_COURSE"
    UPDATE_COURSE_STATUS = "UPDATE_COURSE_STATUS"


def _canonical_json(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


@dataclass(frozen=True, eq=False)
class SimulationOperation:
    """One deterministic mutation applied to a virtual transcript."""

    type: SimulationOperationType
    course: str
    credits: float = 0.0
    grade: float | None = None
    is_passed: bool | None = None
    semester: str = ""
    course_code: str = ""

    def to_dict(self) -> dict:
        return {
            "type": self.type.value,
            "course": self.course,
            "credits": self.credits,
            "grade": self.grade,
            "is_passed": self.is_passed,
            "semester": self.semester,
            "course_code": self.course_code,
        }

    def digest(self) -> str:
        content = _canonical_json(self.to_dict())
        return hashlib.sha256(content.encode("utf-8")).hexdigest()

    def __eq__(self, other):
        return isinstance(other, SimulationOperation) and self.to_dict() == other.to_dict()

    def __hash__(self):
        return int(self.digest(), 16)


@dataclass(frozen=True, eq=False)
class SimulationScenario:
    """A replayable, hashed simulation plan bound to one base snapshot."""

    scenario_id: str = ""
    base_snapshot_hash: str = ""
    operations: tuple = ()
    description: str = ""
    scenario_hash: str = ""

    def __post_init__(self):
        operations = tuple(self.operations)
        object.__setattr__(self, "operations", operations)
        if not self.scenario_hash:
            seed = {
                "base_snapshot_hash": self.base_snapshot_hash,
                "operations": [op.to_dict() for op in operations],
            }
            scenario_hash = hashlib.sha256(
                _canonical_json(seed).encode("utf-8")
            ).hexdigest()
            object.__setattr__(self, "scenario_hash", scenario_hash)
        if not self.scenario_id:
            object.__setattr__(self, "scenario_id", self.scenario_hash[:12])

    def to_dict(self) -> dict:
        return {
            "scenario_id": self.scenario_id,
            "base_snapshot_hash": self.base_snapshot_hash,
            "description": self.description,
            "scenario_hash": self.scenario_hash,
            "operations": [op.to_dict() for op in self.operations],
        }

    def digest(self) -> str:
        return self.scenario_hash

    def __eq__(self, other):
        return (
            isinstance(other, SimulationScenario)
            and self.scenario_hash == other.scenario_hash
            and self.base_snapshot_hash == other.base_snapshot_hash
        )

    def __hash__(self):
        return int(self.scenario_hash, 16)
