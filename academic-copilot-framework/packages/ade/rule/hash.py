"""
Rule Hash — ADE Stage 3 (mirrors knowledge/hash.py)

L1: Rule Hash — CEL canonical SHA256
L2: Compiled Hash — CompiledRule canonical SHA256
L3: Bundle Hash — all CompiledRules canonical SHA256
"""

from __future__ import annotations
import hashlib
import json
from .models import CompiledRule, RuleBundle


def rule_hash(expression: str) -> str:
    """L1: Canonical SHA256 of a CEL expression text."""
    normalized = expression.strip()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def compiled_rule_hash(rule: CompiledRule) -> str:
    """L2: Canonical SHA256 of a CompiledRule.

    Includes: identity fields + expression + severity.
    Excludes: compiled_at (volatile timestamp).
    """
    content = json.dumps({
        "rule_id": rule.identity.rule_id,
        "program_id": rule.identity.program_id,
        "name": rule.identity.name,
        "category": rule.identity.category,
        "expression": rule.expression,
        "severity": rule.severity,
        "rule_schema": rule.identity.rule_schema,
    }, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def bundle_hash(bundle: RuleBundle) -> str:
    """L3: Canonical SHA256 of all CompiledRules in a bundle.

    Sorted by rule_id for determinism.
    """
    h = hashlib.sha256()
    for rule in sorted(bundle.rules, key=lambda r: r.identity.rule_id):
        h.update(compiled_rule_hash(rule).encode("utf-8"))
    return h.hexdigest()
