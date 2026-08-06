"""
RuleEngine — ADE Stage 4 (ADR-0018)

Dispatcher only. Delegates to domain Evaluators.
NEVER contains credit math, course matching, or module logic.
"""

from __future__ import annotations
import hashlib
from datetime import datetime

from decision.models import DecisionContext
from decision.result import DecisionResult, RuleResult, Evidence
from decision.evaluator import CreditEvaluator, CourseEvaluator, ModuleEvaluator


class RuleEngine:
    """Evaluates all CompiledRules in a DecisionContext.

    ADR-0018: SCHEDULING ONLY. Dispatches to Evaluators by rule category.
    """

    def __init__(self):
        self.evaluators = [
            CreditEvaluator(),
            CourseEvaluator(),
            ModuleEvaluator(),
        ]

    def evaluate(self, context: DecisionContext) -> DecisionResult:
        """Evaluate all rules against the context.

        Args:
            context: Frozen DecisionContext with transcript + program + rules

        Returns:
            DecisionResult with per-rule results and aggregated evidence
        """
        rule_results: list[RuleResult] = []

        for rule in context.rules.rules:
            result = self._evaluate_rule(rule, context)
            if result:
                rule_results.append(result)
            else:
                # Rule not handled by any evaluator — mark as SKIPPED
                rule_results.append(RuleResult(
                    rule_id=rule.identity.rule_id,
                    status="SKIPPED",
                    rule_name=rule.identity.name,
                    expected=None,
                    actual=None,
                    evidence=[],
                ))

        # Aggregate status: FAIL if any BLOCKING rule failed
        blocking_results = [
            r for r in rule_results
            if r.status == "FAIL"
            and any(cr.identity.rule_id == r.rule_id and cr.severity == "BLOCKING"
                    for cr in context.rules.rules)
        ]

        overall = "FAIL" if blocking_results else "PASS"

        # Generate summary
        passed = sum(1 for r in rule_results if r.is_pass)
        failed = sum(1 for r in rule_results if r.status == "FAIL")
        skipped = sum(1 for r in rule_results if r.status == "SKIPPED")

        summary = (
            f"评估完成: {passed} 通过, {failed} 未通过, {skipped} 跳过"
        )

        # Aggregate evidence
        all_evidence = [
            Evidence("DECISION", "评估摘要", {
                "total_rules": len(rule_results),
                "passed": passed,
                "failed": failed,
                "skipped": skipped,
                "overall": overall,
            })
        ]
        for r in rule_results:
            all_evidence.extend(r.evidence)

        # Deterministic decision_id
        import json
        seed = json.dumps({
            "context": context.context_hash,
            "results": sorted([(r.rule_id, r.status) for r in rule_results]),
        }, sort_keys=True)
        decision_id = hashlib.sha256(seed.encode()).hexdigest()[:12]

        return DecisionResult(
            decision_id=decision_id,
            context_hash=context.context_hash,
            status=overall,
            rule_results=rule_results,
            evidence=all_evidence,
            summary=summary,
        )

    def _evaluate_rule(
        self, rule, context: DecisionContext
    ) -> RuleResult | None:
        for evaluator in self.evaluators:
            result = evaluator.evaluate(rule, context)
            if result is not None:
                return result
        return None
