"""
Decision Result + Evidence — ADE Stage 4 (ADR-0018)

Frozen output of RuleEngine evaluation.
Evidence is co-generated with the decision — Audit never re-computes.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional
import hashlib


@dataclass(frozen=True)
class Evidence:
    """A single piece of decision evidence — supports Audit tracing (M4.5 V2).

    ADR-0018: Evidence is generated during evaluation, not post-hoc.
    M4.5: records the five-layer chain
        Student Course -> Alias -> Canonical -> Requirement -> Rule
    """
    evidence_type: str              # COURSE | CREDIT | MODULE
    description: str                # human-readable
    value: dict                     # structured data {course, credits, grade, ...}
    student_course: str = ""        # V2: transcript course name
    alias: str = ""                 # V2: alias used ("" if direct)
    canonical_course: str = ""      # V2: resolved canonical course
    requirement: str = ""           # V2: requirement / module label
    rule: str = ""                  # V2: rule name

    def to_dict(self) -> dict:
        return {
            "type": self.evidence_type,
            "description": self.description,
            "value": self.value,
            "chain": {
                "student_course": self.student_course,
                "alias": self.alias,
                "canonical_course": self.canonical_course,
                "requirement": self.requirement,
                "rule": self.rule,
            },
        }


@dataclass(frozen=True)
class RuleResult:
    """Output of a single CompiledRule evaluation.

    status: PASS | FAIL — was the rule satisfied?
    expected / actual: for quantitative rules (e.g., credits ≥ 60)
    evidence: list of supporting Evidence items
    """
    rule_id: str
    status: str                     # PASS | FAIL
    rule_name: str = ""
    expected: Optional[float] = None
    actual: Optional[float] = None
    evidence: list[Evidence] = field(default_factory=list)

    @property
    def is_pass(self) -> bool:
        return self.status == "PASS"

    def to_dict(self) -> dict:
        return {
            "rule_id": self.rule_id,
            "rule_name": self.rule_name,
            "status": self.status,
            "expected": self.expected,
            "actual": self.actual,
            "evidence": [e.to_dict() for e in self.evidence],
        }


@dataclass(frozen=True)
class DecisionResult:
    """Complete RuleEngine evaluation output.

    ADR-0018: aggregated from all Evaluators.
    """
    decision_id: str
    context_hash: str
    status: str                     # PASS | FAIL
    rule_results: list[RuleResult] = field(default_factory=list)
    evidence: list[Evidence] = field(default_factory=list)
    summary: str = ""

    @property
    def is_pass(self) -> bool:
        return self.status == "PASS"

    @property
    def failed_rules(self) -> list[RuleResult]:
        return [r for r in self.rule_results if not r.is_pass]

    @property
    def passed_rules(self) -> list[RuleResult]:
        return [r for r in self.rule_results if r.is_pass]

    def to_dict(self) -> dict:
        return {
            "decision_id": self.decision_id,
            "context_hash": self.context_hash,
            "status": self.status,
            "summary": self.summary,
            "rule_results": [r.to_dict() for r in self.rule_results],
            "evidence": [e.to_dict() for e in self.evidence],
        }
