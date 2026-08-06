"""
Audit Snapshot Builder — ADE Stage 4.5 (ADR-0019)

Freezes one complete audit run into an immutable AuditSnapshot.
"""

from __future__ import annotations
import hashlib
import json

from decision.result import DecisionResult
from audit.models import AuditSnapshot, CoverageReport, EvidenceLink
from audit.analyzer import CoverageAnalyzer
from audit.evidence_graph import EvidenceGraphBuilder


class SnapshotBuilder:
    """Builds immutable AuditSnapshot from DecisionResult."""

    def __init__(self):
        self.coverage_analyzer = CoverageAnalyzer()
        self.evidence_builder = EvidenceGraphBuilder()

    def build(
        self,
        decision: DecisionResult,
        program_id: str,
        student_id: str,
    ) -> AuditSnapshot:
        """Build complete AuditSnapshot from a DecisionResult.

        Args:
            decision: RuleEngine evaluation output
            program_id: TrainingProgram identity
            student_id: Student identity

        Returns:
            Frozen AuditSnapshot
        """
        # Analyze coverage
        coverage = self.coverage_analyzer.analyze(decision)

        # Build evidence chain
        evidence_chain = self.evidence_builder.build(decision)

        # Risk analysis
        risk_level, risk_factors = self._analyze_risk(coverage, decision)

        # Status
        if coverage.status == "COMPLETE":
            status = "PASS"
        else:
            status = "FAIL"

        summary = (
            f"完成率: {coverage.completion_rate:.0%}, "
            f"规则: {len(decision.passed_rules)}/{len(decision.rule_results)} 通过, "
            f"风险: {risk_level}"
        )

        # Deterministic snapshot_id
        seed = json.dumps({
            "context": decision.context_hash,
            "coverage": coverage.to_dict(),
            "student": student_id,
            "program": program_id,
        }, sort_keys=True, ensure_ascii=False)
        snapshot_id = hashlib.sha256(seed.encode()).hexdigest()[:16]

        return AuditSnapshot(
            snapshot_id=snapshot_id,
            context_hash=decision.context_hash,
            program_id=program_id,
            student_id=student_id,
            coverage=coverage,
            evidence_chain=evidence_chain,
            risk_level=risk_level,
            risk_factors=risk_factors,
            status=status,
            summary=summary,
        )

    @staticmethod
    def _analyze_risk(
        coverage: CoverageReport, decision: DecisionResult
    ) -> tuple[str, list[str]]:
        factors: list[str] = []
        score = 0

        if coverage.completion_rate < 0.5:
            score += 3
            factors.append("完成率 < 50%")
        elif coverage.completion_rate < 0.8:
            score += 2
            factors.append("完成率 < 80%")

        failed_blocking = sum(
            1 for r in decision.failed_rules
            for rr in [r]  # each failed rule
        )
        if failed_blocking > 0:
            score += failed_blocking
            factors.append(f"{failed_blocking} 条阻塞性规则未通过")

        if coverage.completion_rate < 0.5:
            return "CRITICAL", factors
        elif score >= 3:
            return "HIGH", factors
        elif score >= 1:
            return "MEDIUM", factors
        else:
            return "LOW", factors
