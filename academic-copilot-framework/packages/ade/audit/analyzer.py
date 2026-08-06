"""
Coverage Analyzer — ADE Stage 4.5

Analyzes DecisionResult against TrainingProgram requirements.
Produces CoverageReport: what's met, what's missing, what's at risk.
"""

from __future__ import annotations

from decision.result import DecisionResult, RuleResult
from audit.models import CoverageReport, CoverageItem


class CoverageAnalyzer:
    """Analyze requirement completion from DecisionResult.

    Pure function — no DB access.
    """

    def analyze(self, decision: DecisionResult) -> CoverageReport:
        items: list[CoverageItem] = []

        for rr in decision.rule_results:
            item = self._analyze_rule_result(rr)
            if item:
                items.append(item)

        if not items:
            return CoverageReport(status="INCOMPLETE")

        total_required = sum(i.required for i in items)
        total_actual = sum(i.actual for i in items)
        missing = [i for i in items if i.status in ("MISSING", "PARTIAL")]

        rate = total_actual / total_required if total_required > 0 else 0.0

        if rate >= 1.0 and not missing:
            status = "COMPLETE"
        elif rate >= 0.8:
            status = "AT_RISK"
        else:
            status = "INCOMPLETE"

        return CoverageReport(
            total_required=total_required,
            total_actual=total_actual,
            completion_rate=round(rate, 4),
            status=status,
            items=items,
            missing_count=len(missing),
        )

    def _analyze_rule_result(self, rr: RuleResult) -> CoverageItem | None:
        if rr.status == "SKIPPED":
            return None

        expected = rr.expected or 0
        actual = rr.actual or 0
        gap = expected - actual if expected > actual else 0

        if rr.is_pass:
            status = "MET" if actual >= expected else "EXCEEDED"
        else:
            status = "MISSING" if gap > 0 else "PARTIAL"

        # Extract matched/missing courses from evidence
        matched = []
        for ev in rr.evidence:
            matched.extend(ev.value.get("matched_courses", []))

        return CoverageItem(
            name=rr.rule_name,
            required=expected,
            actual=actual,
            status=status,
            missing_items=[] if status == "MET" else [f"gap: {gap}"],
            matched_items=matched,
            gap=gap,
        )
