"""Simulation result - ADE Stage 5.3 (Epic 5.3 / ADR-0028).

SimulationResult carries the projected academic state (AuditSnapshot),
the projected DecisionResult, both RiskAssessments, the ReplayEngine diff,
and a deterministic simulation_hash.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass


def _canonical_json(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def build_explanation(scenario, snapshot_a, snapshot_b, diff, risk_a, risk_b) -> str:
    """Deterministic, human-readable replay explanation for a simulation."""
    lines = [
        f"Simulation: {scenario.scenario_id}",
        f"Status: {snapshot_a.status} -> {snapshot_b.status}",
        f"Risk: {risk_a.risk_level.value} -> {risk_b.risk_level.value}",
    ]
    if diff.credits_change:
        lines.append(f"Credits: {diff.credits_change:+.2f}")
    if diff.added_passed_courses:
        lines.append("Added courses: " + ", ".join(diff.added_passed_courses))
    if diff.removed_passed_courses:
        lines.append("Removed courses: " + ", ".join(diff.removed_passed_courses))
    for change in diff.evidence_changes:
        if change.status_a == "FAIL" and change.status_b == "PASS":
            lines.append(f"Requirement satisfied: {change.rule}")
        elif change.status_a == "PASS" and change.status_b == "FAIL":
            lines.append(f"Requirement broken: {change.rule}")
    if snapshot_a.status == "FAIL" and snapshot_b.status == "PASS":
        lines.append(
            "Why it passes now: all blocking requirements are met "
            "in the projected state."
        )
    return "\n".join(lines)


@dataclass(frozen=True, eq=False)
class SimulationResult:
    """Frozen output of one what-if simulation."""

    scenario: object
    base_snapshot: object
    projected_snapshot: object
    base_risk: object
    projected_risk: object
    decision: object
    diff: object
    explanation: str = ""
    simulation_hash: str = ""

    def to_dict(self) -> dict:
        return {
            "scenario": self.scenario.to_dict(),
            "base_snapshot": self.base_snapshot.to_dict(),
            "projected_snapshot": self.projected_snapshot.to_dict(),
            "base_risk": self.base_risk.to_dict(),
            "projected_risk": self.projected_risk.to_dict(),
            "decision": self.decision.to_dict(),
            "diff": self.diff.to_dict(),
            "explanation": self.explanation,
            "simulation_hash": self.simulation_hash,
        }

    def digest(self) -> str:
        payload = self.to_dict()
        payload.pop("simulation_hash", None)
        content = _canonical_json(payload)
        return hashlib.sha256(content.encode("utf-8")).hexdigest()

    def __eq__(self, other):
        return isinstance(other, SimulationResult) and self.digest() == other.digest()

    def __hash__(self):
        return int(self.digest(), 16)
