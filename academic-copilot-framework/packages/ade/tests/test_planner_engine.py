"""Tests: Epic 5.4 - Recovery planner engine (ADR-0029)."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from audit.pipeline import run_audit
from decision.pipeline import run_decision
from decision.services.matcher_service import OntologyMatcherService
from knowledge.builder import build_projection
from knowledge.ontology.repository import OntologyRepository
from knowledge.repository import KnowledgeRepository
from planner.actions import RetakeCourseAction, add_course_action
from planner.models import RecoveryGoal, RecoveryPlan
from planner.planner import RecoveryPlanner, rank_plans
from planner.result import NO_FEASIBLE_PLAN, PLANS_FOUND
from simulation.simulator import SimulationContext, WhatIfSimulator
from student.models import CourseRecord, TranscriptSnapshot

FRAMEWORK = Path(__file__).resolve().parents[3]
RULES_JSON = FRAMEWORK / "validation" / "benchmarks" / "planner_v1" / "rules.json"
DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "plans" / "gdmru"
SEED_PATH = (
    Path(__file__).resolve().parent.parent
    / "knowledge" / "ontology" / "data" / "nursing_seed.json"
)

FILLER = [
    ("公共基础课A", 20.0),
    ("公共基础课B", 20.0),
    ("公共基础课C", 20.0),
    ("公共基础课D", 20.0),
    ("公共基础课E", 20.0),
    ("公共基础课F", 20.0),
    ("公共基础课G", 15.0),
    ("公共基础课H", 15.0),
]


def _course(name, credits, grade=85.0, is_passed=True):
    return CourseRecord(name, credits=credits, grade=grade, is_passed=is_passed, course_type="必修")


def _base_transcript():
    courses = [
        _course("毕业实习", 40.0),
        _course("毕业论文（设计）", 8.0),
        _course("医学统计学", 3.0),
    ]
    courses.extend(_course(name, credits) for name, credits in FILLER)
    return TranscriptSnapshot(student_id="S2023001", courses=courses)


def _transcript_without(transcript, *names):
    return TranscriptSnapshot(
        student_id=transcript.student_id,
        courses=[c for c in transcript.courses if c.course_name not in names],
    )


def _with_failed(transcript, name):
    courses = [
        _course(name, c.credits, grade=50.0, is_passed=False) if c.course_name == name else c
        for c in transcript.courses
    ]
    return TranscriptSnapshot(student_id=transcript.student_id, courses=courses)


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    db = str(tmp_path_factory.mktemp("planner_kb") / "kb.sqlite")
    build_projection(DATA_DIR, db_path=db)
    repo = KnowledgeRepository(db)
    plan = min(DATA_DIR.glob("*.json"))
    ontology = OntologyRepository.from_compiled_json(plan, SEED_PATH)
    matcher = OntologyMatcherService(ontology)
    return repo, matcher


def _audit(env, transcript):
    repo, matcher = env
    program = repo.list_programs()[0]
    decision = run_decision(
        transcript,
        program.program_id,
        repo,
        rules_json_path=RULES_JSON,
        matcher_service=matcher,
    )
    return run_audit(decision, program.program_id, transcript.student_id).snapshot


def _planner(env, transcript):
    repo, matcher = env
    simulator = WhatIfSimulator(
        SimulationContext(
            transcript=transcript,
            knowledge_repo=repo,
            matcher_service=matcher,
            rules_json_path=RULES_JSON,
        )
    )
    return RecoveryPlanner(simulator)


def test_case01_planner_finds_single_add_plan(env):
    transcript = _transcript_without(_base_transcript(), "公共基础课A")  # 181 -> FAIL
    snapshot = _audit(env, transcript)
    assert snapshot.status == "FAIL"
    plans = _planner(env, transcript).generate(snapshot, RecoveryGoal())
    assert plans
    top = plans[0]
    assert top.expected_result["status"] == "PASS"
    assert len(top.actions) == 1
    assert top.actions[0].kind == "ADD_COURSE"


def test_case02_planner_finds_three_action_plan(env):
    transcript = _transcript_without(
        _base_transcript(), "毕业实习", "毕业论文（设计）", "公共基础课A", "公共基础课H"
    )
    snapshot = _audit(env, transcript)
    assert snapshot.status == "FAIL"
    plans = _planner(env, transcript).generate(snapshot, RecoveryGoal())
    assert plans
    top = plans[0]
    assert top.expected_result["status"] == "PASS"
    assert len(top.actions) == 3
    kinds = {a.kind for a in top.actions}
    assert "SCHEDULE_INTERNSHIP" in kinds
    assert "ADD_COURSE" in kinds


def test_planner_returns_no_feasible_under_max_actions(env):
    transcript = _transcript_without(
        _base_transcript(),
        "毕业实习",
        "毕业论文（设计）",
        "医学统计学",
        "公共基础课A",
        "公共基础课H",
    )
    snapshot = _audit(env, transcript)
    goal = RecoveryGoal(target_status="PASS", constraints=("max_actions:3",))
    assert _planner(env, transcript).generate(snapshot, goal) == []
    result = _planner(env, transcript).plan(snapshot, goal)
    assert result.outcome == NO_FEASIBLE_PLAN


def test_retake_plan_present_and_ranked_by_credit_change(env):
    transcript = _with_failed(_base_transcript(), "公共基础课A")  # 181 -> FAIL
    snapshot = _audit(env, transcript)
    plans = _planner(env, transcript).generate(snapshot, RecoveryGoal())
    assert any(any(isinstance(a, RetakeCourseAction) for a in p.actions) for p in plans)
    top = plans[0]
    assert top.expected_result["status"] == "PASS"
    credit_changes = [p.expected_result.get("credits_change", 1e9) for p in plans]
    assert top.expected_result["credits_change"] == min(credit_changes)


def _plan(expected_result, actions=(), final_hash="h"):
    return RecoveryPlan(
        base_snapshot_hash="b" * 16,
        actions=actions,
        final_simulation_hash=final_hash,
        expected_result=expected_result,
    )


def test_rank_plans_orders_by_pass():
    plans = [
        _plan({"status": "FAIL", "gaps_reduced": 1, "credits_change": 1.0}),
        _plan({"status": "PASS", "gaps_reduced": 1, "credits_change": 1.0}),
    ]
    assert [p.expected_result["status"] for p in rank_plans(plans)] == ["PASS", "FAIL"]


def test_rank_plans_orders_by_gaps_reduced():
    plans = [
        _plan({"status": "PASS", "gaps_reduced": 1, "credits_change": 1.0}),
        _plan({"status": "PASS", "gaps_reduced": 3, "credits_change": 1.0}),
    ]
    assert [p.expected_result["gaps_reduced"] for p in rank_plans(plans)] == [3, 1]


def test_rank_plans_orders_by_credits_then_actions():
    a = add_course_action("A", 1.0)
    b = add_course_action("B", 1.0)
    c = add_course_action("C", 1.0)
    plans = [
        _plan({"status": "PASS", "gaps_reduced": 1, "credits_change": 5.0}, actions=(a, b)),
        _plan({"status": "PASS", "gaps_reduced": 1, "credits_change": 3.0}, actions=(a,)),
        _plan({"status": "PASS", "gaps_reduced": 1, "credits_change": 3.0}, actions=(a, b, c)),
    ]
    ranked = rank_plans(plans)
    assert ranked[0] is plans[1]
    assert ranked[1] is plans[2]
    assert ranked[2] is plans[0]


def test_plan_hash_deterministic_10_runs(env):
    transcript = _transcript_without(_base_transcript(), "公共基础课A")
    snapshot = _audit(env, transcript)
    planner = _planner(env, transcript)
    goal = RecoveryGoal(target_status="PASS", deadline="2027_spring")
    hashes = {tuple(p.plan_hash for p in planner.generate(snapshot, goal)) for _ in range(10)}
    assert len(hashes) == 1


def test_planner_result_plan_hash_deterministic_10_runs(env):
    transcript = _transcript_without(_base_transcript(), "公共基础课A")
    snapshot = _audit(env, transcript)
    planner = _planner(env, transcript)
    goal = RecoveryGoal(target_status="PASS", deadline="2027_spring")
    hashes = {planner.plan(snapshot, goal).plan_hash for _ in range(10)}
    assert len(hashes) == 1


def test_planner_routes_through_simulator(env):
    transcript = _transcript_without(_base_transcript(), "公共基础课A")
    snapshot = _audit(env, transcript)
    simulator = _planner(env, transcript)._simulator
    real = simulator.simulate
    calls = []

    def spy(snapshot_, scenario):
        result = real(snapshot_, scenario)
        calls.append((snapshot_.snapshot_id, scenario.scenario_hash, result.simulation_hash))
        return result

    simulator.simulate = spy
    plans = RecoveryPlanner(simulator).generate(snapshot, RecoveryGoal())
    assert calls, "planner must call the simulator"
    simulated_hashes = {c[2] for c in calls}
    assert all(p.final_simulation_hash in simulated_hashes for p in plans)


def test_every_plan_has_evidence(env):
    transcript = _transcript_without(_base_transcript(), "公共基础课A")
    snapshot = _audit(env, transcript)
    plans = _planner(env, transcript).generate(snapshot, RecoveryGoal())
    for plan in plans:
        assert plan.evidence
        assert any(e.get("type") == "status_change" for e in plan.evidence)
        assert any(e.get("type") == "simulation_hash" for e in plan.evidence)


def test_plan_carries_final_simulation_hash_matching_result(env):
    transcript = _transcript_without(_base_transcript(), "公共基础课A")
    snapshot = _audit(env, transcript)
    planner = _planner(env, transcript)
    plan = planner.generate(snapshot, RecoveryGoal())[0]
    from simulation.scenario import build_scenario

    scenario = build_scenario(snapshot.snapshot_id, [a.to_operation() for a in plan.actions])
    result = planner._simulator.simulate(snapshot, scenario)
    assert result.simulation_hash == plan.final_simulation_hash


def test_goal_target_graduate_accepted(env):
    transcript = _transcript_without(_base_transcript(), "公共基础课A")
    snapshot = _audit(env, transcript)
    goal = RecoveryGoal(target_status="GRADUATE", deadline="2027_spring")
    plans = _planner(env, transcript).generate(snapshot, goal)
    assert plans
    assert plans[0].expected_result["status"] == "PASS"


def test_generate_does_not_mutate_snapshot(env):
    import json

    transcript = _transcript_without(_base_transcript(), "公共基础课A")
    snapshot = _audit(env, transcript)
    before = json.dumps(snapshot.to_dict(), sort_keys=True, ensure_ascii=False)
    _planner(env, transcript).generate(snapshot, RecoveryGoal())
    after = json.dumps(snapshot.to_dict(), sort_keys=True, ensure_ascii=False)
    assert before == after


def test_planner_result_found_outcome(env):
    transcript = _transcript_without(_base_transcript(), "公共基础课A")
    snapshot = _audit(env, transcript)
    result = _planner(env, transcript).plan(snapshot, RecoveryGoal())
    assert result.outcome == PLANS_FOUND
    assert result.plans
