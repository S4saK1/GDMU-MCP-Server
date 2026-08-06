"""Tests: Epic 5.3 - What-if simulation over the real nursing rules fixture."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from audit.pipeline import run_audit
from audit.replay import AuditDiff
from decision.pipeline import run_decision
from decision.services.matcher_service import OntologyMatcherService
from knowledge.builder import build_projection
from knowledge.ontology.repository import OntologyRepository
from knowledge.repository import KnowledgeRepository
from risk.models import RiskAssessment, RiskLevel
from simulation.scenario import add_course, build_scenario
from simulation.simulator import SimulationContext, WhatIfSimulator
from student.models import CourseRecord, TranscriptSnapshot

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "plans" / "gdmru"
RULES_REAL = Path(__file__).resolve().parent / "fixtures" / "nursing_2023_rules.json"
SEED_PATH = (
    Path(__file__).resolve().parent.parent
    / "knowledge" / "ontology" / "data" / "nursing_seed.json"
)


def _real_transcript():
    return TranscriptSnapshot(
        student_id="S2023001",
        courses=[
            CourseRecord("军事理论", credits=2.0, grade=80.0, is_passed=True),
            CourseRecord("毕业实习", credits=40.0, grade=90.0, is_passed=True),
            CourseRecord("毕业论文（设计）", credits=8.0, grade=85.0, is_passed=True),
            CourseRecord("医学统计学", credits=3.0, grade=80.0, is_passed=True),
            CourseRecord("大学英语Ⅰ", credits=3.0, grade=80.0, is_passed=True),
            CourseRecord("公共基础课X", credits=60.0, grade=80.0, is_passed=True),
        ],
    )


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    db = str(tmp_path_factory.mktemp("sim_real_kb") / "kb.sqlite")
    build_projection(DATA_DIR, db_path=db)
    repo = KnowledgeRepository(db)
    plan = min(DATA_DIR.glob("*.json"))
    ontology = OntologyRepository.from_compiled_json(plan, SEED_PATH)
    matcher = OntologyMatcherService(ontology)
    return repo, matcher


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


def test_real_rules_simulation_deterministic(env):
    transcript = _real_transcript()
    snapshot = _audit(env, transcript, RULES_REAL)
    sim = _simulator(env, transcript, RULES_REAL)
    scenario = build_scenario(snapshot.snapshot_id, [add_course("医学统计学", 5.0)])
    r1 = sim.simulate(snapshot, scenario)
    r2 = sim.simulate(snapshot, scenario)
    assert r1.to_dict() == r2.to_dict()
    assert r1.simulation_hash == r2.simulation_hash
    json.dumps(r1.to_dict(), ensure_ascii=False)


def test_real_rules_base_snapshot_unchanged(env):
    transcript = _real_transcript()
    snapshot = _audit(env, transcript, RULES_REAL)
    before = json.dumps(snapshot.to_dict(), sort_keys=True, ensure_ascii=False)
    sim = _simulator(env, transcript, RULES_REAL)
    sim.simulate(snapshot, build_scenario(snapshot.snapshot_id, [add_course("医学统计学", 5.0)]))
    after = json.dumps(snapshot.to_dict(), sort_keys=True, ensure_ascii=False)
    assert before == after


def test_real_rules_diff_and_explanation(env):
    transcript = _real_transcript()
    snapshot = _audit(env, transcript, RULES_REAL)
    sim = _simulator(env, transcript, RULES_REAL)
    result = sim.simulate(snapshot, build_scenario(snapshot.snapshot_id, [add_course("医学统计学", 5.0)]))
    assert isinstance(result.diff, AuditDiff)
    assert len(result.diff.status_change) == 2
    assert "Status:" in result.explanation
    assert "Risk:" in result.explanation
    assert result.diff.snapshot_a_id == snapshot.snapshot_id


def test_real_rules_risk_assessment_present(env):
    transcript = _real_transcript()
    snapshot = _audit(env, transcript, RULES_REAL)
    sim = _simulator(env, transcript, RULES_REAL)
    result = sim.simulate(snapshot, build_scenario(snapshot.snapshot_id, [add_course("医学统计学", 5.0)]))
    assert isinstance(result.base_risk, RiskAssessment)
    assert isinstance(result.projected_risk, RiskAssessment)
    assert result.projected_risk.risk_level in (RiskLevel.LOW, RiskLevel.MEDIUM, RiskLevel.HIGH)
    assert result.projected_risk.snapshot_id == result.projected_snapshot.snapshot_id


def test_real_rules_default_rule_set_simulation(env):
    transcript = _real_transcript()
    snapshot = _audit(env, transcript, None)  # default totalCredits rule
    sim = _simulator(env, transcript, None)
    result = sim.simulate(snapshot, build_scenario(snapshot.snapshot_id, [add_course("医学统计学", 5.0)]))
    assert result.projected_snapshot.status in ("PASS", "FAIL")
    assert result.simulation_hash
    assert result.diff.snapshot_b_id == result.projected_snapshot.snapshot_id
