"""
CEL Rule Engine — M3

Evaluates CEL-like graduation rule expressions against AgentContext.
In production, this would use cel-python or a custom CEL evaluator.
Phase 1: Simple expression parser for the graduation rule subset.
"""

from __future__ import annotations
from dataclasses import dataclass, field
import re
from domain.entities import GraduationRule, RuleResult


@dataclass
class RuleContext:
    """Variables available in CEL expressions."""
    modules: dict = field(default_factory=dict)  # module_name → {"credits": float, "allPassed": bool, "failed": list}
    certificates: dict = field(default_factory=dict)  # cert_name → {"score": float}
    totalCredits: float = 0.0
    gpa: float = 0.0


class CELEvaluator:
    """
    Simplified CEL expression evaluator for graduation rules.

    Supported expressions:
      module["name"].credits >= 40
      module["name"].courses.allPassed
      certificate["name"].score >= 425
      totalCredits >= 160
      expr1 && expr2
    """

    def evaluate(self, expression: str, context: RuleContext) -> bool:
        """Evaluate a CEL expression against the given context."""
        expr = expression.strip()

        # Handle && (AND)
        if "&&" in expr:
            parts = expr.split("&&")
            return all(self.evaluate(p.strip(), context) for p in parts)

        # Handle || (OR)
        if "||" in expr:
            parts = expr.split("||")
            return any(self.evaluate(p.strip(), context) for p in parts)

        # Handle >=
        if ">=" in expr:
            left, right = expr.split(">=", 1)
            return self._resolve_value(left.strip(), context) >= float(right.strip())

        # Handle <=
        if "<=" in expr:
            left, right = expr.split("<=", 1)
            return self._resolve_value(left.strip(), context) <= float(right.strip())

        # Handle >
        if ">" in expr:
            left, right = expr.split(">", 1)
            return self._resolve_value(left.strip(), context) > float(right.strip())

        # Handle <
        if "<" in expr:
            left, right = expr.split("<", 1)
            return self._resolve_value(left.strip(), context) < float(right.strip())

        # Handle ==
        if "==" in expr:
            left, right = expr.split("==", 1)
            return self._resolve_value(left.strip(), context) == self._resolve_value(right.strip(), context)

        # Handle !=
        if "!=" in expr:
            left, right = expr.split("!=", 1)
            return self._resolve_value(left.strip(), context) != self._resolve_value(right.strip(), context)

        # Boolean literal
        if expr == "true":
            return True
        if expr == "false":
            return False

        # Single value — truthy check
        return bool(self._resolve_value(expr, context))

    def _resolve_value(self, expr: str, context: RuleContext) -> float | bool | str:
        """Resolve a CEL value expression to a concrete value."""
        expr = expr.strip()

        # totalCredits
        if expr == "totalCredits":
            return context.totalCredits

        # gpa
        if expr == "gpa":
            return context.gpa

        # module["name"].credits
        m = re.match(r'module\["(.+)"\]\.credits', expr)
        if m:
            name = m.group(1)
            return context.modules.get(name, {}).get("credits", 0.0)

        # module["name"].courses.allPassed
        m = re.match(r'module\["(.+)"\]\.courses\.allPassed', expr)
        if m:
            name = m.group(1)
            return context.modules.get(name, {}).get("allPassed", False)

        # module["name"].courses.failed
        m = re.match(r'module\["(.+)"\]\.courses\.failed', expr)
        if m:
            name = m.group(1)
            return context.modules.get(name, {}).get("failed", [])

        # certificate["name"].score
        m = re.match(r'certificate\["(.+)"\]\.score', expr)
        if m:
            name = m.group(1)
            return context.certificates.get(name, {}).get("score", 0.0)

        # Numeric literal
        try:
            return float(expr)
        except ValueError:
            pass

        # Boolean literal
        try:
            return float(expr)  # already tried
        except ValueError:
            return expr


def evaluate_rules(rules: list[GraduationRule], context: RuleContext) -> list[RuleResult]:
    """Evaluate all rules against context, return results."""
    evaluator = CELEvaluator()
    results = []
    for rule in rules:
        try:
            passed = evaluator.evaluate(rule.expression, context)
            actual_value = "true" if passed else "false"
            results.append(RuleResult(
                rule_id=rule.rule_id,
                passed=passed,
                actual=str(actual_value) if not passed else "满足",
                expected=rule.expression,
                message="" if passed else f"规则 {rule.rule_id} ({rule.name}) 不满足",
            ))
        except Exception as e:
            results.append(RuleResult(
                rule_id=rule.rule_id,
                passed=False,
                actual="error",
                expected=rule.expression,
                message=f"规则评估失败: {e}",
            ))
    return results
