"""Planner result - ADE Stage 5.4 (Epic 5.4 / ADR-0029)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from .models import RecoveryGoal

NO_FEASIBLE_PLAN = "NO_FEASIBLE_PLAN"
PLANS_FOUND = "PLANS_FOUND"


def _canonical_json(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


@dataclass(frozen=True, eq=False)
class PlannerResult:
    """Deterministic planner output: ranked plans + outcome + plan_hash."""

    base_snapshot_hash: str
    goal: RecoveryGoal
    plans: tuple = ()
    outcome: str = PLANS_FOUND
    plan_hash: str = ""

    def __post_init__(self):
        plans = tuple(self.plans)
        object.__setattr__(self, "plans", plans)
        if not self.plan_hash:
            seed = {
                "base_snapshot_hash": self.base_snapshot_hash,
                "goal": self.goal.to_dict(),
                "outcome": self.outcome,
                "plans": [p.to_dict() for p in plans],
            }
            plan_hash = hashlib.sha256(
                _canonical_json(seed).encode("utf-8")
            ).hexdigest()
            object.__setattr__(self, "plan_hash", plan_hash)

    @classmethod
    def from_plans(cls, base_snapshot_hash: str, goal: RecoveryGoal, plans) -> PlannerResult:
        plans = tuple(plans)
        return cls(
            base_snapshot_hash=base_snapshot_hash,
            goal=goal,
            plans=plans,
            outcome=PLANS_FOUND if plans else NO_FEASIBLE_PLAN,
        )

    def to_dict(self) -> dict:
        return {
            "base_snapshot_hash": self.base_snapshot_hash,
            "goal": self.goal.to_dict(),
            "outcome": self.outcome,
            "plans": [p.to_dict() for p in self.plans],
            "plan_hash": self.plan_hash,
        }

    def digest(self) -> str:
        return self.plan_hash

    def __eq__(self, other):
        return isinstance(other, PlannerResult) and self.plan_hash == other.plan_hash

    def __hash__(self):
        return int(self.plan_hash, 16)
