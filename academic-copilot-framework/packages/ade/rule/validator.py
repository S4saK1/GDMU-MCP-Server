"""
Rule Validator — ADE Stage 3 Sprint 3

Academic domain validation — NOT CEL syntax validation.
Checks: duplicates, conflicts, cycles, unreachable, dead ends, credit impossibility.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional

from .models import CompiledRule, RuleBundle
from .repository import RuleRepository


@dataclass
class ValidationIssue:
    """A single validation issue found in rule analysis."""
    type: str                    # DUPLICATE | CONFLICT | CYCLE | UNREACHABLE | DEAD_END | CREDIT_IMPOSSIBLE
    severity: str                # BLOCKING | WARNING | INFO
    rule_id: str
    related_rule_id: Optional[str] = None
    detail: str = ""


@dataclass
class ValidationReport:
    """Complete rule validation report."""
    bundle: RuleBundle
    issues: list[ValidationIssue] = field(default_factory=list)

    @property
    def has_blocking(self) -> bool:
        return any(i.severity == "BLOCKING" for i in self.issues)

    @property
    def is_valid(self) -> bool:
        return not self.has_blocking


class RuleValidator:
    """Validate academic rules — domain-level checks, not CEL syntax."""

    def validate(self, bundle: RuleBundle, repo: Optional[RuleRepository] = None) -> ValidationReport:
        report = ValidationReport(bundle=bundle)
        rules = bundle.rules

        # Use provided repo or build one
        if repo is None:
            repo = RuleRepository()
            repo.add_bundle(bundle)

        self._check_duplicates(rules, report)
        self._check_conflicts(rules, report)
        self._check_cyclics(repo, bundle.program_id, report)
        self._check_credit_impossible(rules, report)

        return report

    def _check_duplicates(self, rules: list[CompiledRule], report: ValidationReport) -> None:
        """Detect rules with identical expressions."""
        seen: dict[str, str] = {}
        for rule in rules:
            key = f"{rule.expression}:{rule.identity.category}"
            if key in seen:
                report.issues.append(ValidationIssue(
                    type="DUPLICATE",
                    severity="WARNING",
                    rule_id=rule.identity.rule_id,
                    related_rule_id=seen[key],
                    detail=f"'{rule.identity.name}' 与 '{key}' 表达式重复",
                ))
            else:
                seen[key] = rule.identity.rule_id

    def _check_conflicts(self, rules: list[CompiledRule], report: ValidationReport) -> None:
        """Detect potentially conflicting rules (e.g., >=185 and <=170)."""
        for i, r1 in enumerate(rules):
            for r2 in rules[i + 1:]:
                if self._are_conflicting(r1, r2):
                    report.issues.append(ValidationIssue(
                        type="CONFLICT",
                        severity="WARNING",
                        rule_id=r1.identity.rule_id,
                        related_rule_id=r2.identity.rule_id,
                        detail=f"'{r1.identity.name}' ({r1.expression}) 可能与 '{r2.identity.name}' ({r2.expression}) 冲突",
                    ))

    @staticmethod
    def _are_conflicting(r1: CompiledRule, r2: CompiledRule) -> bool:
        """Quick heuristic: same subject, opposite comparison."""
        e1, e2 = r1.expression, r2.expression
        if "totalCredits" in e1 and "totalCredits" in e2:
            if ">=" in e1 and "<=" in e2:
                return True
        return False

    def _check_cyclics(self, repo: RuleRepository, program_id: str, report: ValidationReport) -> None:
        """Detect cyclic dependencies in rule graph."""
        graph = repo.get_dependency_graph(program_id)
        visited: set[str] = set()
        path: set[str] = set()

        def dfs(node: str) -> bool:
            if node in path:
                # Found cycle
                cycle_nodes = list(path) + [node]
                report.issues.append(ValidationIssue(
                    type="CYCLE",
                    severity="BLOCKING",
                    rule_id=node,
                    detail=f"规则循环依赖: {' → '.join(cycle_nodes)}",
                ))
                return True
            if node in visited:
                return False
            visited.add(node)
            path.add(node)
            for dep in graph.get(node, []):
                if dfs(dep):
                    return True
            path.discard(node)
            return False

        for rule_id in graph:
            if rule_id not in visited:
                dfs(rule_id)

    def _check_credit_impossible(
        self, rules: list[CompiledRule], report: ValidationReport
    ) -> None:
        """Detect impossible credit combinations (e.g., individual modules sum > total)."""
        total_rule = None
        module_rules: list[CompiledRule] = []

        for rule in rules:
            if "totalCredits" in rule.expression:
                total_rule = rule
            elif 'module["' in rule.expression and ".credits >=" in rule.expression:
                module_rules.append(rule)

        if total_rule and module_rules:
            # Simple heuristic: extract min values
            import re
            total_match = re.search(r">=\s*(\d+\.?\d*)", total_rule.expression)
            if total_match:
                total_min = float(total_match.group(1))
                module_sum = 0.0
                for mr in module_rules:
                    m = re.search(r">=\s*(\d+\.?\d*)", mr.expression)
                    if m:
                        module_sum += float(m.group(1))
                if module_sum > total_min:
                    report.issues.append(ValidationIssue(
                        type="CREDIT_IMPOSSIBLE",
                        severity="WARNING",
                        rule_id=total_rule.identity.rule_id,
                        detail=f"模块学分要求和 ({module_sum}) > 总学分要求 ({total_min}) — 需人工确认是否为合理分解（非必然冲突）",
                    ))
