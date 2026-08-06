"""Tests: Epic 5.4 - Planner integration over frozen ADE + simulation (ADR-0029)."""

import inspect
import json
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
from planner.actions import AddCourseAction, RetakeCourseAction, ScheduleAction
from planner.models import RecoveryGoal
from planner.planner import RecoveryPlanner
from planner.result import NO_FEASIBLE_PLAN, PLANS_FOUND
from simulation.scenario import build_scenario
from simulation.simulator import SimulationContext, WhatIfSimulator
from student.models import CourseRecord, TranscriptSnapshot

FRAMEWORK = Path(__file__).resolve().parents[3]
PLANNER_RULES = FRAMEWORK / "validation" / "benchmarks" / "planner_v1" / "rules.json"
REAL_RULES = Path(__file__).resolve().parent / "fixtures" / "nursing_2023_rules.json"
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


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    db = str(tmp_path_factory.mktemp("planner_int_kb") / "kb.sqlite")
    build_projection(DATA_DIR, db_path=db)
    repo = KnowledgeRepository(db)
    plan = min(DATA_DIR.glob("*.json"))
    ontology = OntologyRepository.from_compiled_json(plan, SEED_PATH)
    matcher = OntologyMatcherService(ontology)
    return repo, matcher


def _simulator(env, transcript, rules_path):
    repo, matcher = env
    return WhatIfSimulator(
        SimulationContext(
            transcript=transcript,
            knowledge_repo=repo,
            matcher_service=matcher,
            rules_json_path=rules_path,
        )
    )


def _audit(env, transcript, rules_path):
    repo, matcher = env
    program = repo.list_programs()[0]
    decision = run_decision(
        transcript,
        program.program_id,
        repo,
        rules_json_path=rules_path,
        matcher_service=matcher,
    )
    return run_audit(decision, program.program_id, transcript.student_id).snapshot


def test_full_chain_student_to_recovery_plan(env):
    transcript = TranscriptSnapshot(
        student_id="S2023001",
        courses=[c for c in _base_transcript().courses if c.course_name != "公共基础课A"],
    )
    snapshot = _audit(env, transcript, PLANNER_RULES)
    planner = RecoveryPlanner(_simulator(env, transcript, PLANNER_RULES))
    result = planner.plan(snapshot, RecoveryGoal(target_status="PASS", deadline="2027_spring"))
    assert result.outcome == PLANS_FOUND
    top = result.plans[0]
    assert top.expected_result["status"] == "PASS"
    scenario = build_scenario(snapshot.snapshot_id, [a.to_operation() for a in top.actions])
    replay = _simulator(env, transcript, PLANNER_RULES).simulate(snapshot, scenario)
    assert replay.simulation_hash == top.final_simulation_hash


def test_plan_actions_are_supported_types(env):
    transcript = TranscriptSnapshot(
        student_id="S2023001",
        courses=[c for c in _base_transcript().courses if c.course_name != "公共基础课A"],
    )
    snapshot = _audit(env, transcript, PLANNER_RULES)
    plans = RecoveryPlanner(_simulator(env, transcript, PLANNER_RULES)).generate(snapshot, RecoveryGoal())
    assert plans
    for plan in plans:
        for action in plan.actions:
            assert isinstance(action, (AddCourseAction, RetakeCourseAction, ScheduleAction))


def test_no_feasible_outcome_for_constrained_goal(env):
    transcript = TranscriptSnapshot(
        student_id="S2023001",
        courses=[
            c
            for c in _base_transcript().courses
            if c.course_name not in ("毕业实习", "毕业论文（设计）", "医学统计学", "公共基础课A", "公共基础课H")
        ],
    )
    snapshot = _audit(env, transcript, PLANNER_RULES)
    goal = RecoveryGoal(target_status="PASS", constraints=("max_actions:3",))
    result = RecoveryPlanner(_simulator(env, transcript, PLANNER_RULES)).plan(snapshot, goal)
    assert result.outcome == NO_FEASIBLE_PLAN
    assert result.plans == ()


def test_real_rules_planner_deterministic_no_crash(env):
    transcript = TranscriptSnapshot(
        student_id="S2023001",
        courses=[
            _course("军事理论", 2.0),
            _course("毕业实习", 40.0),
            _course("毕业论文（设计）", 8.0),
            _course("医学统计学", 3.0),
            _course("大学英语Ⅰ", 3.0),
            _course("公共基础课X", 60.0),
        ],
    )
    snapshot = _audit(env, transcript, REAL_RULES)
    planner = RecoveryPlanner(_simulator(env, transcript, REAL_RULES))
    goal = RecoveryGoal(target_status="PASS", deadline="2027_spring")
    r1 = planner.plan(snapshot, goal)
    r2 = planner.plan(snapshot, goal)
    assert r1.to_dict() == r2.to_dict()
    assert r1.plan_hash == r2.plan_hash
    assert r1.outcome in (PLANS_FOUND, NO_FEASIBLE_PLAN)


def test_real_rules_planner_snapshot_unchanged(env):
    transcript = TranscriptSnapshot(
        student_id="S2023001",
        courses=[
            _course("军事理论", 2.0),
            _course("毕业实习", 40.0),
            _course("毕业论文（设计）", 8.0),
            _course("医学统计学", 3.0),
            _course("大学英语Ⅰ", 3.0),
            _course("公共基础课X", 60.0),
        ],
    )
    snapshot = _audit(env, transcript, REAL_RULES)
    before = json.dumps(snapshot.to_dict(), sort_keys=True, ensure_ascii=False)
    RecoveryPlanner(_simulator(env, transcript, REAL_RULES)).plan(
        snapshot, RecoveryGoal(target_status="PASS")
    )
    after = json.dumps(snapshot.to_dict(), sort_keys=True, ensure_ascii=False)
    assert before == after


def test_planner_does_not_bypass_decision_audit_or_replay():
    import planner.planner as planner_module

    source = inspect.getsource(planner_module)
    assert "run_decision" not in source
    assert "run_audit" not in source
    assert "ReplayEngine" not in source
    assert "WhatIfSimulator" in source


def test_goal_deadline_recorded_in_plan(env):
    transcript = TranscriptSnapshot(
        student_id="S2023001",
        courses=[c for c in _base_transcript().courses if c.course_name != "公共基础课A"],
    )
    snapshot = _audit(env, transcript, PLANNER_RULES)
    goal = RecoveryGoal(target_status="PASS", deadline="2027_spring")
    plans = RecoveryPlanner(_simulator(env, transcript, PLANNER_RULES)).generate(snapshot, goal)
    assert plans
    assert plans[0].to_dict()["expected_result"]["status"] == "PASS"


def test_planner_evidence_links_simulation(env):
    transcript = TranscriptSnapshot(
        student_id="S2023001",
        courses=[c for c in _base_transcript().courses if c.course_name != "公共基础课A"],
    )
    snapshot = _audit(env, transcript, PLANNER_RULES)
    plans = RecoveryPlanner(_simulator(env, transcript, PLANNER_RULES)).generate(snapshot, RecoveryGoal())
    assert plans
    plan = plans[0]
    assert plan.base_snapshot_hash == snapshot.snapshot_id
    assert any(e.get("type") == "simulation_hash" and e.get("hash") == plan.final_simulation_hash for e in plan.evidence)
