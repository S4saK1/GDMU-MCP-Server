"""
RuleTrace - Rule Explainability (Epic 2)

Not a log: a real explanation object. One RuleTrace per rule evaluation:

    Rule
      -> Requirement
      -> Matched Course
      -> Evidence
      -> Decision

Derived from a DecisionResult (pure function). Deterministic.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional


@dataclass(frozen=True)
class RuleTrace:
    """Five-layer explanation of one rule evaluation."""

    rule_name: str
    rule_id: str = ""
    status: str = ""                 # PASS | FAIL | SKIPPED
    requirement: str = ""            # Requirement layer (module label)
    matched_courses: tuple = ()      # Matched Course layer
    evidence: tuple = ()             # Evidence layer (dicts, incl. V2 chain)
    decision_id: str = ""            # Decision layer
    decision_status: str = ""
    case_id: str = ""
    program_id: str = ""
    expected: Optional[float] = None
    actual: Optional[float] = None

    def to_dict(self) -> dict:
        return {
            "rule": self.rule_name,
            "rule_id": self.rule_id,
            "status": self.status,
            "requirement": self.requirement,
            "matched_courses": list(self.matched_courses),
            "evidence": list(self.evidence),
            "decision_id": self.decision_id,
            "decision_status": self.decision_status,
            "case_id": self.case_id,
            "program_id": self.program_id,
            "expected": self.expected,
            "actual": self.actual,
        }

    def render(self) -> str:
        """Human-readable five-layer explanation."""
        lines = [
            f"Rule: {self.rule_name} [{self.status}]",
        ]
        if self.requirement:
            lines.append(f"  Requirement: {self.requirement}")
        if self.matched_courses:
            lines.append(
                "  Matched Course: " + "、".join(self.matched_courses)
            )
        else:
            lines.append("  Matched Course: (none)")
        if self.evidence:
            lines.append(f"  Evidence: {len(self.evidence)} item(s)")
            for ev in self.evidence:
                lines.append(f"    - {ev.get('description', '')}")
        lines.append(
            f"  Decision: {self.decision_status} "
            f"(decision_id={self.decision_id})"
        )
        return "\n".join(lines)


class RuleTracer:
    """Build RuleTrace objects from DecisionResults. Pure + deterministic."""

    VERSION = "1.0.0"

    def trace_decision(
        self,
        decision,
        case_id: str = "",
        program_id: str = "",
    ) -> tuple:
        """One RuleTrace per rule result in the decision."""
        traces = []
        for rr in getattr(decision, "rule_results", ()):
            requirement = ""
            matched: list[str] = []
            evidence_dicts = []
            for ev in getattr(rr, "evidence", ()):
                ev_dict = ev.to_dict()
                evidence_dicts.append(ev_dict)
                if ev.requirement and not requirement:
                    requirement = ev.requirement
                for course in ev.value.get("matched_courses", []) or []:
                    if course not in matched:
                        matched.append(course)
                if ev.student_course and ev.student_course not in matched:
                    matched.append(ev.student_course)

            traces.append(
                RuleTrace(
                    rule_name=rr.rule_name,
                    rule_id=rr.rule_id,
                    status=rr.status,
                    requirement=requirement,
                    matched_courses=tuple(sorted(matched)),
                    evidence=tuple(evidence_dicts),
                    decision_id=decision.decision_id,
                    decision_status=decision.status,
                    case_id=case_id,
                    program_id=program_id,
                    expected=rr.expected,
                    actual=rr.actual,
                )
            )
        return tuple(traces)

    def trace_all(self, decisions) -> tuple:
        """Flatten traces for a list of (case_id, decision) pairs."""
        traces = []
        for case_id, decision in decisions:
            traces.extend(
                self.trace_decision(decision, case_id=case_id)
            )
        return tuple(traces)
