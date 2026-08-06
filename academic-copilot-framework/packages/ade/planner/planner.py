"""Recovery Planner - ADE Stage 5.4 (Epic 5.4 / ADR-0029).

Constraint-search engine:

    Current Snapshot
        |
        v
    Analyze Missing Requirements (AuditSnapshot.coverage + matcher)
        |
        v
    Generate Candidate Actions (evaluator)
        |
        v
    Simulation (WhatIfSimulator, one run per combination)
        |
        v
    Filter PASS -> Rank (frozen rules) -> RecoveryPlan list

The planner never calls the Decision / Audit / Replay engines directly:
every verdict comes from a WhatIfSimulator simulation.
"""

from __future__ import annotations

import itertools

from simulation.scenario import build_scenario

from .evaluator import generate_candidate_actions
from .models import RecoveryGoal, RecoveryPlan
from .result import PlannerResult


def rank_plans(plans) -> list[RecoveryPlan]:
    """Frozen ranking: PASS first, more gaps reduced, fewer credits, fewer actions."""
    return sorted(
        plans,
        key=lambda p: (
            p.expected_result.get("status") != "PASS",
            -int(p.expected_result.get("gaps_reduced", 0)),
            float(p.expected_result.get("credits_change", 0.0)),
            len(p.actions),
            p.plan_hash,
        ),
    )


class RecoveryPlanner:
    """Deterministic constraint-search recovery planner."""

    VERSION = "1.0.0"

    def __init__(self, simulator):
        self._simulator = simulator

    def _candidate_actions(self, snapshot) -> tuple:
        context = self._simulator.context
        program = context.knowledge_repo.get_program(snapshot.program_id)
        match = context.matcher_service.resolve(context.transcript, program)
        missing_courses = []
        missing_by_module = {}
        for req in match.required_courses:
            if req.matched:
                continue
            missing_courses.append(req.canonical_course)
            if req.module:
                missing_by_module.setdefault(req.module, []).append(req.canonical_course)
        failed_courses = [
            (c.course_name, c.credits)
            for c in context.transcript.courses
            if not c.is_passed
        ]
        return generate_candidate_actions(
            snapshot,
            snapshot.coverage,
            missing_courses=tuple(missing_courses),
            missing_by_module=missing_by_module,
            failed_courses=tuple(failed_courses),
        )

    def generate(self, snapshot, goal: RecoveryGoal, max_actions=None) -> list[RecoveryPlan]:
        """Search all candidate combinations; return ranked PASS plans."""
        if goal.target_status not in ("PASS", "GRADUATE"):
            return []
        budget = max_actions or goal.max_actions()
        actions = self._candidate_actions(snapshot)
        if not actions:
            return []

        plans = []
        for size in range(1, min(len(actions), budget) + 1):
            for combo in itertools.combinations(actions, size):
                scenario = build_scenario(
                    snapshot.snapshot_id,
                    [action.to_operation() for action in combo],
                )
                result = self._simulator.simulate(snapshot, scenario)
                if result.projected_snapshot.status != "PASS":
                    continue
                plans.append(self._build_plan(snapshot, goal, combo, result))
        return rank_plans(plans)

    def plan(self, snapshot, goal: RecoveryGoal, max_actions=None) -> PlannerResult:
        """Planner output with outcome and deterministic plan_hash."""
        plans = self.generate(snapshot, goal, max_actions=max_actions)
        return PlannerResult.from_plans(snapshot.snapshot_id, goal, plans)

    def _build_plan(self, snapshot, goal, actions, result) -> RecoveryPlan:
        gaps_reduced = sum(
            1
            for change in result.diff.evidence_changes
            if change.status_a == "FAIL" and change.status_b == "PASS"
        )
        expected_result = {
            "status": result.projected_snapshot.status,
            "risk_level": result.projected_risk.risk_level.value,
            "status_change": list(result.diff.status_change),
            "credits_change": round(result.diff.credits_change, 4),
            "gaps_reduced": gaps_reduced,
            "deadline": goal.deadline,
        }
        evidence = [
            {
                "type": "status_change",
                "before": snapshot.status,
                "after": result.projected_snapshot.status,
            },
            {
                "type": "risk_change",
                "before": result.base_risk.risk_level.value,
                "after": result.projected_risk.risk_level.value,
            },
            {"type": "simulation_hash", "hash": result.simulation_hash},
        ]
        for change in result.diff.evidence_changes:
            if change.status_a == "FAIL" and change.status_b == "PASS":
                evidence.append(
                    {"type": "requirement_satisfied", "requirement": change.rule}
                )
        return RecoveryPlan(
            base_snapshot_hash=snapshot.snapshot_id,
            actions=tuple(actions),
            final_simulation_hash=result.simulation_hash,
            expected_result=expected_result,
            evidence=tuple(evidence),
        )
