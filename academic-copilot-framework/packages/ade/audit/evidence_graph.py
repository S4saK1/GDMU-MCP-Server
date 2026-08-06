"""
Evidence Graph Builder — ADE Stage 4.5 (ADR-0020)

Builds 5-level provenance chain from DecisionResult:
  Decision → Rule → Requirement → Course → Source
"""

from __future__ import annotations

from decision.result import DecisionResult
from audit.models import EvidenceLink


class EvidenceGraphBuilder:
    """Build provenance chain from DecisionResult.

    Pure function — no DB access. All data comes from DecisionResult.
    """

    def build(self, decision: DecisionResult) -> list[EvidenceLink]:
        chain: list[EvidenceLink] = []

        # Top-level: Decision
        decision_link = EvidenceLink.rule_level(
            rule_name="学业审核",
            rule_id=decision.decision_id,
            status=decision.status,
            total_rules=len(decision.rule_results),
            passed=len(decision.passed_rules),
            failed=len(decision.failed_rules),
        )

        for rr in decision.rule_results:
            rule_link = self._build_rule_chain(rr)
            decision_link.children.append(rule_link)

        return [decision_link]  # type: ignore

    def _build_rule_chain(self, rr) -> EvidenceLink:
        """Build chain for one RuleResult."""
        rule_link = EvidenceLink.rule_level(
            rule_name=rr.rule_name,
            rule_id=rr.rule_id,
            status=rr.status,
            expected=rr.expected,
            actual=rr.actual,
        )

        # Add requirement-level evidence
        if rr.expected is not None and rr.actual is not None:
            req_link = EvidenceLink.requirement_level(
                requirement=f"{rr.rule_name} (要求 {rr.expected} / 实际 {rr.actual})",
                rule_id=rr.rule_id,
                required=rr.expected,
                actual=rr.actual,
                gap=max(0, rr.expected - rr.actual),
            )
            rule_link.children.append(req_link)  # type: ignore

        # Add course-level evidence
        for ev in rr.evidence:
            course_link = EvidenceLink.course_level(
                course=ev.description,
                source_hash="",
                type=ev.evidence_type,
                data=ev.value,
            )
            rule_link.children.append(course_link)  # type: ignore

        return rule_link  # type: ignore
