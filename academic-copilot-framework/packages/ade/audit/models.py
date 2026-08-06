"""
Audit Models — ADE Stage 4.5 (ADR-0019, ADR-0020)

AuditSnapshot: frozen result of one complete audit run.
CoverageReport: per-requirement completion analysis.
EvidenceLink: 5-level provenance chain (Decision→Rule→Requirement→Course→Source).
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional
import hashlib
import json


@dataclass(frozen=True)
class CoverageItem:
    """A single requirement's coverage status."""
    name: str
    required: float
    actual: float
    status: str                     # MET | MISSING | PARTIAL | EXCEEDED
    missing_items: list[str] = field(default_factory=list)
    matched_items: list[str] = field(default_factory=list)
    gap: float = 0.0


@dataclass(frozen=True)
class CoverageReport:
    """Per-requirement completion analysis for a DecisionResult."""
    total_required: float = 0.0
    total_actual: float = 0.0
    completion_rate: float = 0.0
    status: str = "INCOMPLETE"       # COMPLETE | INCOMPLETE | AT_RISK
    items: list[CoverageItem] = field(default_factory=list)
    missing_count: int = 0

    def to_dict(self) -> dict:
        return {
            "total_required": self.total_required,
            "total_actual": self.total_actual,
            "completion_rate": self.completion_rate,
            "status": self.status,
            "missing_count": self.missing_count,
            "items": [
                {
                    "name": i.name,
                    "required": i.required,
                    "actual": i.actual,
                    "status": i.status,
                    "missing": i.missing_items,
                    "matched": i.matched_items,
                    "gap": i.gap,
                }
                for i in self.items
            ],
        }


@dataclass(frozen=True)
class EvidenceLink:
    """A single node in the provenance chain (ADR-0020).

    Links Decision → Rule → Requirement → Course → Source.
    """
    link_id: str
    level: str                      # RULE | REQUIREMENT | COURSE | SOURCE
    description: str
    rule_id: Optional[str] = None
    requirement: Optional[str] = None
    course: Optional[str] = None
    source_type: str = ""
    source_hash: str = ""
    value: dict = field(default_factory=dict)
    children: list["EvidenceLink"] = field(default_factory=list)

    @classmethod
    def rule_level(cls, rule_name: str, rule_id: str, **kwargs) -> "EvidenceLink":
        return cls(
            link_id=hashlib.sha256(f"rule:{rule_id}".encode()).hexdigest()[:12],
            level="RULE",
            description=rule_name,
            rule_id=rule_id,
            source_type="compiled_rule",
            value=kwargs,
        )

    @classmethod
    def requirement_level(cls, requirement: str, rule_id: str, **kwargs) -> "EvidenceLink":
        return cls(
            link_id=hashlib.sha256(f"req:{requirement}:{rule_id}".encode()).hexdigest()[:12],
            level="REQUIREMENT",
            description=requirement,
            rule_id=rule_id,
            requirement=requirement,
            source_type="training_program",
            value=kwargs,
        )

    @classmethod
    def course_level(cls, course: str, source_hash: str, **kwargs) -> "EvidenceLink":
        return cls(
            link_id=hashlib.sha256(f"course:{course}:{source_hash}".encode()).hexdigest()[:12],
            level="COURSE",
            description=course,
            course=course,
            source_type="transcript",
            source_hash=source_hash,
            value=kwargs,
        )

    def to_dict(self) -> dict:
        return {
            "link_id": self.link_id,
            "level": self.level,
            "description": self.description,
            "rule_id": self.rule_id,
            "requirement": self.requirement,
            "course": self.course,
            "source_type": self.source_type,
            "source_hash": self.source_hash,
            "value": self.value,
            "children": [c.to_dict() for c in self.children],
        }


@dataclass(frozen=True)
class AuditSnapshot:
    """Frozen result of one complete audit run (ADR-0019).

    Immutable — never modified. New audit = new Snapshot.
    """
    snapshot_id: str
    context_hash: str
    program_id: str
    student_id: str

    coverage: CoverageReport
    evidence_chain: list[EvidenceLink] = field(default_factory=list)
    risk_level: str = "LOW"         # LOW | MEDIUM | HIGH | CRITICAL
    risk_factors: list[str] = field(default_factory=list)

    status: str = "INCOMPLETE"      # PASS | FAIL | INCOMPLETE
    summary: str = ""

    audit_version: str = "1.0"
    created_at: str = ""            # deterministic: no runtime timestamp

    def to_dict(self) -> dict:
        return {
            "snapshot_id": self.snapshot_id,
            "context_hash": self.context_hash,
            "program_id": self.program_id,
            "student_id": self.student_id,
            "status": self.status,
            "risk_level": self.risk_level,
            "risk_factors": self.risk_factors,
            "summary": self.summary,
            "coverage": self.coverage.to_dict(),
            "evidence_chain": [e.to_dict() for e in self.evidence_chain],
            "audit_version": self.audit_version,
            "created_at": self.created_at,
        }
