"""Tests: Epic 5.4 - Planner domain models (ADR-0029)."""

import json
import sys
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from planner.actions import add_course_action, retake_course_action, schedule_internship_action
from planner.models import RecoveryGoal, RecoveryPlan
from planner.result import NO_FEASIBLE_PLAN, PLANS_FOUND, PlannerResult
from simulation.models import SimulationOperationType


def _goal(**overrides):
    values = {
        "target_status": "PASS",
        "deadline": "2027_spring",
        "constraints": (),
    }
    values.update(overrides)
    return RecoveryGoal(**values)


def test_goal_frozen_and_hash_deterministic():
    g1 = _goal()
    g2 = _goal()
    assert g1.goal_hash == g2.goal_hash
    assert hash(g1) == hash(g2)
    with pytest.raises(FrozenInstanceError):
        g1.deadline = "2028_spring"


def test_goal_to_dict_json_serializable():
    goal = _goal(constraints=("max_actions:3",))
    payload = goal.to_dict()
    json.dumps(payload, ensure_ascii=False)
    assert payload["target_status"] == "PASS"
    assert payload["deadline"] == "2027_spring"


def test_goal_constraints_affect_hash():
    assert _goal(constraints=("max_actions:3",)).goal_hash != _goal().goal_hash


def test_add_course_action_builds_operation():
    action = add_course_action("医学统计学", 2.0)
    op = action.to_operation()
    assert action.kind == "ADD_COURSE"
    assert op.type == SimulationOperationType.ADD_COURSE
    assert op.course == "医学统计学"
    assert op.credits == 2.0
    assert op.is_passed is True


def test_retake_course_action_builds_operation():
    action = retake_course_action("内科护理学")
    op = action.to_operation()
    assert action.kind == "RETAKE_COURSE"
    assert op.type == SimulationOperationType.UPDATE_COURSE_STATUS
    assert op.course == "内科护理学"
    assert op.is_passed is True


def test_schedule_action_builds_operation():
    action = schedule_internship_action(credits=40.0)
    op = action.to_operation()
    assert action.kind == "SCHEDULE_INTERNSHIP"
    assert op.type == SimulationOperationType.ADD_COURSE
    assert op.course == "毕业实习"
    assert op.credits == 40.0


def test_action_digest_deterministic():
    a1 = add_course_action("医学统计学", 2.0)
    a2 = add_course_action("医学统计学", 2.0)
    assert a1.digest() == a2.digest()
    assert a1.to_dict() == a2.to_dict()


def test_recovery_plan_frozen_and_hash_deterministic():
    actions = (add_course_action("医学统计学", 2.0),)
    p1 = RecoveryPlan(
        base_snapshot_hash="a" * 16,
        actions=actions,
        final_simulation_hash="s" * 64,
        expected_result={"status": "PASS", "gaps_reduced": 1},
        evidence=({"type": "status_change"},),
    )
    p2 = RecoveryPlan(
        base_snapshot_hash="a" * 16,
        actions=actions,
        final_simulation_hash="s" * 64,
        expected_result={"status": "PASS", "gaps_reduced": 1},
        evidence=({"type": "status_change"},),
    )
    assert p1.plan_hash == p2.plan_hash
    assert p1.plan_id == p1.plan_hash[:16]
    with pytest.raises(FrozenInstanceError):
        p1.actions = ()


def test_recovery_plan_to_dict_and_evidence():
    plan = RecoveryPlan(
        base_snapshot_hash="a" * 16,
        actions=(add_course_action("医学统计学", 2.0),),
        final_simulation_hash="s" * 64,
        expected_result={"status": "PASS"},
        evidence=({"type": "status_change", "before": "FAIL", "after": "PASS"},),
    )
    payload = plan.to_dict()
    json.dumps(payload, ensure_ascii=False)
    assert payload["actions"][0]["kind"] == "ADD_COURSE"
    assert payload["evidence"][0]["type"] == "status_change"
    assert payload["plan_hash"] == plan.plan_hash


def test_planner_result_outcome_and_hash():
    goal = _goal()
    result = PlannerResult(
        base_snapshot_hash="a" * 16,
        goal=goal,
        plans=(),
        outcome=NO_FEASIBLE_PLAN,
    )
    assert result.outcome == NO_FEASIBLE_PLAN
    assert result.plan_hash
    plan = RecoveryPlan(
        base_snapshot_hash="a" * 16,
        final_simulation_hash="s",
        expected_result={"status": "PASS"},
    )
    found = PlannerResult.from_plans("a" * 16, goal, (plan,))
    assert found.outcome == PLANS_FOUND
    empty = PlannerResult.from_plans("a" * 16, goal, ())
    assert empty.outcome == NO_FEASIBLE_PLAN
    json.dumps(found.to_dict(), ensure_ascii=False)
