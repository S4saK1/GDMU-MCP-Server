"""
Rule Repository — ADE Stage 3 (mirrors knowledge/repository.py)

Rule Engine ONLY accesses rules through this repository.
Never parse CEL text directly in Rule Engine.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional
from .models import CompiledRule, RuleBundle


@dataclass
class RuleRepository:
    """In-memory rule storage — mirrors KnowledgeRepository pattern.

    Rule Engine does NOT:
    - Parse CEL text
    - Access rule files directly
    - Know about rule file paths

    It only calls RuleRepository methods.
    """

    _bundles: dict[str, RuleBundle] = field(default_factory=dict)
    _rules: dict[str, CompiledRule] = field(default_factory=dict)

    def add_bundle(self, bundle: RuleBundle) -> None:
        """Register a compiled rule bundle for a program."""
        self._bundles[bundle.program_id] = bundle
        for rule in bundle.rules:
            self._rules[rule.identity.rule_id] = rule

    def get_rule(self, rule_id: str) -> Optional[CompiledRule]:
        """Get a single compiled rule by ID."""
        return self._rules.get(rule_id)

    def list_rules(self, program_id: str) -> list[CompiledRule]:
        """List all rules for a program."""
        bundle = self._bundles.get(program_id)
        return list(bundle.rules) if bundle else []

    def find_by_program(self, program_id: str) -> Optional[RuleBundle]:
        """Get the full rule bundle for a program."""
        return self._bundles.get(program_id)

    def find_by_version(self, rule_schema: str) -> list[CompiledRule]:
        """Find all rules for a given schema version."""
        return [r for r in self._rules.values()
                if r.identity.rule_schema == rule_schema]

    def blocking_rules(self, program_id: str) -> list[CompiledRule]:
        """Get all BLOCKING-severity rules for a program."""
        return [r for r in self.list_rules(program_id) if r.severity == "BLOCKING"]

    def get_dependency_graph(self, program_id: str) -> dict[str, list[str]]:
        """Build a dependency graph from rule expressions.

        Returns: {rule_id: [referenced_rule_ids]}
        """
        rules = self.list_rules(program_id)
        graph: dict[str, list[str]] = {}
        for rule in rules:
            deps = []
            expr = rule.expression
            for other in rules:
                if other.identity.rule_id != rule.identity.rule_id:
                    if other.identity.name in expr or other.identity.category in expr:
                        deps.append(other.identity.rule_id)
            graph[rule.identity.rule_id] = deps
        return graph

    def rules_by_category(self, program_id: str) -> dict[str, list[CompiledRule]]:
        """Group rules by category."""
        result: dict[str, list[CompiledRule]] = {}
        for rule in self.list_rules(program_id):
            cat = rule.identity.category
            if cat not in result:
                result[cat] = []
            result[cat].append(rule)
        return result

    def __len__(self) -> int:
        return len(self._rules)
