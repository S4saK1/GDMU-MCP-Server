"""Risk Engine models - ADE Stage 5.0 (Epic 5.2 / ADR-0027).

Deterministic, explainable, evidence-based risk assessment.
Every risk verdict is backed by RiskEvidence entries; the assessment carries
an AuditSnapshot link when the Decision Pipeline has run.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from enum import Enum


class RiskLevel(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


def _canonical_json(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


@dataclass(frozen=True, eq=False)
class RiskEvidence:
    """One explainable piece of risk evidence."""

    evidence_type: str
    description: str
    value: dict = field(default_factory=dict)
    weight: float = 1.0
    rule: str = ""
    snapshot_id: str = ""
    evidence_id: str = ""

    def __post_init__(self):
        if not self.evidence_id:
            seed = _canonical_json(
                {
                    "type": self.evidence_type,
                    "description": self.description,
                    "value": self.value,
                }
            )
            object.__setattr__(
                self,
                "evidence_id",
                hashlib.sha256(seed.encode("utf-8")).hexdigest()[:12],
            )

    def to_dict(self) -> dict:
        return {
            "evidence_id": self.evidence_id,
            "evidence_type": self.evidence_type,
            "description": self.description,
            "value": dict(self.value),
            "weight": self.weight,
            "rule": self.rule,
            "snapshot_id": self.snapshot_id,
        }

    def digest(self) -> str:
        return self.evidence_id

    def __eq__(self, other):
        return (
            isinstance(other, RiskEvidence)
            and self.evidence_type == other.evidence_type
            and self.description == other.description
            and self.value == other.value
            and self.snapshot_id == other.snapshot_id
        )

    def __hash__(self):
        return int(self.evidence_id, 16)


@dataclass(frozen=True, eq=False)
class RiskAssessment:
    """Frozen risk assessment output."""

    student_id_hash: str
    program_id: str
    risk_level: RiskLevel = RiskLevel.LOW
    risk_score: float = 0.0
    reasons: tuple = ()
    snapshot_id: str = ""
    context_hash: str = ""
    risk_version: str = "1.0.0"
    assessment_id: str = ""

    @property
    def evidence(self):
        return self.reasons

    def to_dict(self) -> dict:
        return {
            "assessment_id": self.assessment_id,
            "student_id_hash": self.student_id_hash,
            "program_id": self.program_id,
            "risk_level": self.risk_level.value,
            "risk_score": self.risk_score,
            "snapshot_id": self.snapshot_id,
            "context_hash": self.context_hash,
            "risk_version": self.risk_version,
            "reasons": [e.to_dict() for e in self.reasons],
        }

    def digest(self) -> str:
        payload = self.to_dict()
        payload.pop("assessment_id", None)
        content = _canonical_json(payload)
        return hashlib.sha256(content.encode("utf-8")).hexdigest()

    def __post_init__(self):
        if not self.assessment_id:
            content = _canonical_json(
                {
                    "student": self.student_id_hash,
                    "program": self.program_id,
                    "risk_level": self.risk_level.value,
                    "risk_score": self.risk_score,
                    "reasons": [e.to_dict() for e in self.reasons],
                    "snapshot_id": self.snapshot_id,
                    "context_hash": self.context_hash,
                    "risk_version": self.risk_version,
                }
            )
            object.__setattr__(
                self,
                "assessment_id",
                hashlib.sha256(content.encode("utf-8")).hexdigest()[:16],
            )

    def __eq__(self, other):
        return isinstance(other, RiskAssessment) and self.digest() == other.digest()

    def __hash__(self):
        return int(self.digest(), 16)
