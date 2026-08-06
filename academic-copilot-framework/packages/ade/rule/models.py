"""
Rule Models — ADE Stage 3 (ADR-0016)

CompiledRule is the executable unit for Rule Engine.
Rule Engine NEVER parses CEL text — only consumes CompiledRule.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime
import hashlib


@dataclass(frozen=True)
class RuleIdentity:
    """Identity for a single rule — mirrors ProgramIdentity."""
    rule_id: str                     # SHA256[:12] of canonical content
    program_id: str                  # which TrainingProgram this applies to
    name: str                        # human-readable name
    category: str                    # CREDIT | MODULE | PRACTICE | SPECIAL | SUBSTITUTION
    rule_schema: str = "2026.1"

    def hash(self) -> str:
        return hashlib.sha256(
            f"{self.name}:{self.program_id}:{self.category}:{self.rule_schema}".encode()
        ).hexdigest()[:12]


@dataclass(frozen=True)
class CompiledRule:
    """Compiled CEL rule — the executable unit for Rule Engine.

    ADR-0016: Rule Engine never parses text rules, only consumes CompiledRule.
    """
    identity: RuleIdentity
    expression: str                  # original CEL text (for provenance)
    severity: str                    # BLOCKING | WARNING | INFO
    description: str = ""
    compiled_at: str = field(default_factory=lambda: datetime.now().isoformat())
    compiled_by: str = "0.1.0"

    def to_dict(self) -> dict:
        return {
            "rule_id": self.identity.rule_id,
            "program_id": self.identity.program_id,
            "name": self.identity.name,
            "category": self.identity.category,
            "expression": self.expression,
            "severity": self.severity,
            "description": self.description,
            "rule_schema": self.identity.rule_schema,
            "compiled_at": self.compiled_at,
            "compiled_by": self.compiled_by,
        }


@dataclass(frozen=True)
class RuleBundle:
    """All compiled rules for a TrainingProgram."""
    program_id: str
    rules: list[CompiledRule] = field(default_factory=list)
    compiled_at: str = field(default_factory=lambda: datetime.now().isoformat())
    rule_schema: str = "2026.1"

    def __len__(self) -> int:
        return len(self.rules)

    def by_category(self, category: str) -> list[CompiledRule]:
        return [r for r in self.rules if r.identity.category == category]

    def blocking_rules(self) -> list[CompiledRule]:
        return [r for r in self.rules if r.severity == "BLOCKING"]
