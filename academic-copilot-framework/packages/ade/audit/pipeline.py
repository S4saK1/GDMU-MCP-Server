"""
Audit Pipeline — ADE Stage 4.5

Full audit pipeline:
  DecisionResult → CoverageAnalyzer → EvidenceGraph → AuditSnapshot
"""

from __future__ import annotations
from dataclasses import dataclass

from decision.result import DecisionResult
from audit.models import AuditSnapshot
from audit.snapshot import SnapshotBuilder


@dataclass(frozen=True)
class AuditResult:
    """Complete audit output."""
    snapshot: AuditSnapshot
    decision: DecisionResult

    @property
    def is_pass(self) -> bool:
        return self.snapshot.status == "PASS"

    @property
    def completion_rate(self) -> float:
        return self.snapshot.coverage.completion_rate

    @property
    def risk_level(self) -> str:
        return self.snapshot.risk_level

    def to_dict(self) -> dict:
        return {
            "snapshot": self.snapshot.to_dict(),
            "decision": self.decision.to_dict(),
        }


def run_audit(
    decision: DecisionResult,
    program_id: str,
    student_id: str,
) -> AuditResult:
    """Run complete audit: DecisionResult → AuditSnapshot.

    Pure function — no DB access, no external state.
    All input data is already in DecisionResult.
    """
    builder = SnapshotBuilder()
    snapshot = builder.build(decision, program_id, student_id)
    return AuditResult(snapshot=snapshot, decision=decision)
