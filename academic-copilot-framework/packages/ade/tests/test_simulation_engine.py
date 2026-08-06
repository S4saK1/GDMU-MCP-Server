"""Tests: Epic 5.3 - What-if simulation engine (ADR-0028).

Runs the simulator over the real nursing knowledge projection with a compact
benchmark rule set (total credits >= 185, 实习 >= 40, 毕业论文 >= 8).
"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from audit.pipeline import run_audit
from audit.replay import AuditDiff
from decision.pipeline import run_decision
from decision.result import DecisionResult
from decision.services.matcher_service import OntologyMatcherService
from knowledge.builder import build_projection
from knowledge.ontology.repository import OntologyRepository
from knowledge.repository import KnowledgeRepository
from risk.models import RiskAssessment
from simulation.scenario import add_course, build_scenario, remove_course, update_course_status
from simulation.simulator import SimulationContext, WhatIfSimulator
from student.models import CourseRecord, TranscriptSnapshot

FRAMEWORK = Path(__file__).resolve().parents[3]
RULES_JSON = FRAMEWORK / "validation" / "benchmarks" / "what_if_v1" / "rules.json"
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
    ]
    courses.extend(_course(name, credits) for name, credits in FILLER)
    return TranscriptSnapshot(student_id="S2023001", courses=courses)


def _transcript_without(transcript, *names):
    return TranscriptSnapshot(
        student_id=transcript.student_id,
        courses=[c for c in transcript.courses if c.course_name not in names],
    )


def _replace_course(transcript, course):
    courses = [
        course if c.course_name == course.course_name else c
        for c in transcript.courses
    ]
    return TranscriptSnapshot(student_id=transcript.student_id, courses=courses)


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    db = str(tmp_path_factory.mktemp("sim_kb") / "kb.sqlite")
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


def _simulator(env, transcript):
    repo, matcher = env
    return WhatIfSimulator(
        SimulationContext(
            transcript=transcript,
            knowledge_repo=repo,
            matcher_service=matcher,
            rules_json_path=RULES_JSON,
        )
    )


def test_case01_add_course_fail_to_pass(env):
    transcript = _transcript_without(_base_transcript(), "公共基础课H")  # 183 -> FAIL
    snapshot = _audit(env, transcript)
    assert snapshot.status == "FAIL"
    sim = _simulator(env, transcript)
    scenario = build_scenario(snapshot.snapshot_id, [add_course("医学统计学", 2.0, grade=80.0)])
    result = sim.simulate(snapshot, scenario)
    assert result.projected_snapshot.status == "PASS"
    assert result.diff.status_change == ("FAIL", "PASS")
    assert "FAIL -> PASS" in result.explanation


def test_case02_remove_internship_pass_to_fail(env):
    transcript = _base_transcript()  # 198 -> PASS
    snapshot = _audit(env, transcript)
    assert snapshot.status == "PASS"
    sim = _simulator(env, transcript)
    scenario = build_scenario(snapshot.snapshot_id, [remove_course("毕业实习")])
    result = sim.simulate(snapshot, scenario)
    assert result.projected_snapshot.status == "FAIL"
    assert result.diff.status_change == ("PASS", "FAIL")


def test_case03_update_course_status_fail_to_pass(env):
    transcript = _replace_course(
        _base_transcript(), _course("毕业论文（设计）", 8.0, grade=50.0, is_passed=False)
    )
    snapshot = _audit(env, transcript)
    assert snapshot.status == "FAIL"
    sim = _simulator(env, transcript)
    scenario = build_scenario(
        snapshot.snapshot_id,
        [update_course_status("毕业论文（设计）", is_passed=True, grade=85.0)],
    )
    result = sim.simulate(snapshot, scenario)
    assert result.projected_snapshot.status == "PASS"
    assert result.diff.status_change == ("FAIL", "PASS")


def test_case10_update_thesis_credits_fail_to_pass(env):
    transcript = _replace_course(
        _base_transcript(), _course("毕业论文（设计）", 4.0, grade=85.0, is_passed=True)
    )
    snapshot = _audit(env, transcript)
    assert snapshot.status == "FAIL"
    sim = _simulator(env, transcript)
    scenario = build_scenario(
        snapshot.snapshot_id,
        [update_course_status("毕业论文（设计）", credits=8.0)],
    )
    result = sim.simulate(snapshot, scenario)
    assert result.projected_snapshot.status == "PASS"
    assert result.diff.status_change == ("FAIL", "PASS")


def test_simulation_hash_replayable_10_runs(env):
    transcript = _transcript_without(_base_transcript(), "公共基础课H")
    snapshot = _audit(env, transcript)
    sim = _simulator(env, transcript)
    scenario = build_scenario(snapshot.snapshot_id, [add_course("医学统计学", 2.0)])
    hashes = {sim.simulate(snapshot, scenario).simulation_hash for _ in range(10)}
    assert len(hashes) == 1


def test_base_snapshot_immutable(env):
    transcript = _base_transcript()
    snapshot = _audit(env, transcript)
    before = json.dumps(snapshot.to_dict(), sort_keys=True, ensure_ascii=False)
    sim = _simulator(env, transcript)
    sim.simulate(snapshot, build_scenario(snapshot.snapshot_id, [remove_course("毕业实习")]))
    after = json.dumps(snapshot.to_dict(), sort_keys=True, ensure_ascii=False)
    assert before == after
    assert len(transcript.courses) == 10


def test_scenario_must_match_base_snapshot(env):
    transcript = _base_transcript()
    snapshot = _audit(env, transcript)
    sim = _simulator(env, transcript)
    scenario = build_scenario("0" * 16, [add_course("医学统计学", 2.0)])
    with pytest.raises(ValueError, match="scenario bound"):
        sim.simulate(snapshot, scenario)


def test_simulate_reuses_replay_engine_diff(env):
    transcript = _transcript_without(_base_transcript(), "公共基础课H")
    snapshot = _audit(env, transcript)
    sim = _simulator(env, transcript)
    result = sim.simulate(snapshot, build_scenario(snapshot.snapshot_id, [add_course("医学统计学", 2.0)]))
    assert isinstance(result.diff, AuditDiff)
    assert result.diff.snapshot_a_id == snapshot.snapshot_id
    assert result.diff.snapshot_b_id == result.projected_snapshot.snapshot_id


def test_simulate_outputs_risk_and_decision(env):
    transcript = _transcript_without(_base_transcript(), "公共基础课H")
    snapshot = _audit(env, transcript)
    sim = _simulator(env, transcript)
    result = sim.simulate(snapshot, build_scenario(snapshot.snapshot_id, [add_course("医学统计学", 2.0)]))
    assert isinstance(result.base_risk, RiskAssessment)
    assert isinstance(result.projected_risk, RiskAssessment)
    assert isinstance(result.decision, DecisionResult)
    assert result.decision.status in ("PASS", "FAIL")
    assert result.projected_snapshot.status == result.decision.status


def test_virtual_transcript_applies_operations(env):
    transcript = _base_transcript()
    snapshot = _audit(env, transcript)
    sim = _simulator(env, transcript)
    scenario = build_scenario(
        snapshot.snapshot_id,
        [
            add_course("医学统计学", 2.0, grade=80.0),
            remove_course("公共基础课A"),
            update_course_status("毕业论文（设计）", is_passed=False),
        ],
    )
    virtual = sim.virtual_transcript(snapshot, scenario)
    names = [c.course_name for c in virtual.courses]
    assert "医学统计学" in names
    assert "公共基础课A" not in names
    thesis = next(c for c in virtual.courses if c.course_name == "毕业论文（设计）")
    assert thesis.is_passed is False
    assert virtual.total_credits_earned == 172.0


def test_simulation_result_deterministic_and_serializable(env):
    transcript = _transcript_without(_base_transcript(), "公共基础课H")
    snapshot = _audit(env, transcript)
    sim = _simulator(env, transcript)
    scenario = build_scenario(snapshot.snapshot_id, [add_course("医学统计学", 2.0)])
    r1 = sim.simulate(snapshot, scenario)
    r2 = sim.simulate(snapshot, scenario)
    assert r1.to_dict() == r2.to_dict()
    assert r1.digest() == r2.digest()
    assert hash(r1) == hash(r2)
    json.dumps(r1.to_dict(), ensure_ascii=False)


def test_simulation_result_contains_diff_and_explanation(env):
    transcript = _transcript_without(_base_transcript(), "公共基础课H")
    snapshot = _audit(env, transcript)
    sim = _simulator(env, transcript)
    result = sim.simulate(snapshot, build_scenario(snapshot.snapshot_id, [add_course("医学统计学", 2.0)]))
    payload = result.to_dict()
    assert "diff" in payload
    assert "explanation" in payload
    assert "simulation_hash" in payload
    assert "FAIL -> PASS" in result.explanation
    assert "Credits" in result.explanation


def test_scenario_deterministic_across_recreation(env):
    transcript = _transcript_without(_base_transcript(), "公共基础课H")
    snapshot = _audit(env, transcript)
    sim = _simulator(env, transcript)
    s1 = build_scenario(snapshot.snapshot_id, [add_course("医学统计学", 2.0)])
    s2 = build_scenario(snapshot.snapshot_id, [add_course("医学统计学", 2.0)])
    assert s1.scenario_hash == s2.scenario_hash
    assert sim.simulate(snapshot, s1).simulation_hash == sim.simulate(snapshot, s2).simulation_hash
