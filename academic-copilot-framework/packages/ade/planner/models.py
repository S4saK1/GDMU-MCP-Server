"""Planner domain models - ADE Stage 5.4 (Epic 5.4 / ADR-0029)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field


def _canonical_json(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


@dataclass(frozen=True, eq=False)
class RecoveryGoal:
    """Deterministic recovery target: PASS status by a deadline."""

    target_status: str = "PASS"
    deadline: str = ""
    constraints: tuple = ()
    goal_hash: str = ""

    def __post_init__(self):
        if self.target_status not in ("PASS", "GRADUATE"):
            raise ValueError(f"unsupported target_status: {self.target_status}")
        constraints = tuple(self.constraints)
        object.__setattr__(self, "constraints", constraints)
        if not self.goal_hash:
            seed = {
                "target_status": self.target_status,
                "deadline": self.deadline,
                "constraints": list(constraints),
            }
            goal_hash = hashlib.sha256(
                _canonical_json(seed).encode("utf-8")
            ).hexdigest()
            object.__setattr__(self, "goal_hash", goal_hash)

    def max_actions(self, default: int = 4) -> int:
        """Deterministic action budget from constraints, e.g. 'max_actions:3'."""
        for constraint in self.constraints:
            if constraint.startswith("max_actions:"):
                return int(constraint.split(":", 1)[1])
        return default

    def to_dict(self) -> dict:
        return {
            "target_status": self.target_status,
            "deadline": self.deadline,
            "constraints": list(self.constraints),
            "goal_hash": self.goal_hash,
        }

    def digest(self) -> str:
        return self.goal_hash

    def __eq__(self, other):
        return isinstance(other, RecoveryGoal) and self.goal_hash == other.goal_hash

    def __hash__(self):
        return int(self.goal_hash, 16)


@dataclass(frozen=True, eq=False)
class RecoveryPlan:
    """Frozen recovery plan: actions + projected simulation evidence."""

    plan_id: str = ""
    base_snapshot_hash: str = ""
    actions: tuple = ()
    final_simulation_hash: str = ""
    expected_result: dict = field(default_factory=dict)
    evidence: tuple = ()
    plan_hash: str = ""

    def __post_init__(self):
        actions = tuple(self.actions)
        evidence = tuple(self.evidence)
        object.__setattr__(self, "actions", actions)
        object.__setattr__(self, "evidence", evidence)
        if not self.plan_hash:
            seed = {
                "base_snapshot_hash": self.base_snapshot_hash,
                "actions": [a.to_dict() for a in actions],
                "final_simulation_hash": self.final_simulation_hash,
                "expected_result": self.expected_result,
                "evidence": list(evidence),
            }
            plan_hash = hashlib.sha256(
                _canonical_json(seed).encode("utf-8")
            ).hexdigest()
            object.__setattr__(self, "plan_hash", plan_hash)
        if not self.plan_id:
            object.__setattr__(self, "plan_id", self.plan_hash[:16])

    def to_dict(self) -> dict:
        return {
            "plan_id": self.plan_id,
            "base_snapshot_hash": self.base_snapshot_hash,
            "actions": [a.to_dict() for a in self.actions],
            "final_simulation_hash": self.final_simulation_hash,
            "expected_result": self.expected_result,
            "evidence": list(self.evidence),
            "plan_hash": self.plan_hash,
        }

    def digest(self) -> str:
        return self.plan_hash

    def __eq__(self, other):
        return isinstance(other, RecoveryPlan) and self.plan_hash == other.plan_hash

    def __hash__(self):
        return int(self.plan_hash, 16)
