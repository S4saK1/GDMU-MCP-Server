"""Tests: Stage 5.5 - AcademicCopilot service (ADR-0030)."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from copilot.intent import QueryIntent, build_query
from copilot.service import AcademicCopilot
from decision.services.matcher_service import OntologyMatcherService
from knowledge.builder import build_projection
from knowledge.ontology.repository import OntologyRepository
from knowledge.repository import KnowledgeRepository
from student.models import CourseRecord, TranscriptSnapshot

FRAMEWORK = Path(__file__).resolve().parents[3]
RULES_JSON = FRAMEWORK / "validation" / "benchmarks" / "copilot_v1" / "rules.json"
DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "plans" / "gdmru"
SEED_PATH = (
    Path(__file__).resolve().parent.parent
    / "knowledge" / "ontology" / "data" / "nursing_seed.json"
)


def _transcript_from_case(case_id: str) -> TranscriptSnapshot:
    path = (
        FRAMEWORK
        / "validation" / "benchmarks" / "copilot_v1" / "cases" / f"{case_id}.json"
    )
    data = json.loads(path.read_text(encoding="utf-8"))
    courses = [
        CourseRecord(
            c["course_name"],
            credits=c["credits"],
            grade=c.get("grade"),
            is_passed=c.get("is_passed", True),
            course_type=c.get("course_type", ""),
        )
        for c in data["transcript"]["courses"]
    ]
    return TranscriptSnapshot(student_id=data["transcript"]["student_id"], courses=courses)


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    db = str(tmp_path_factory.mktemp("copilot_svc_kb") / "kb.sqlite")
    build_projection(DATA_DIR, db_path=db)
    repo = KnowledgeRepository(db)
    plan = min(DATA_DIR.glob("*.json"))
    ontology = OntologyRepository.from_compiled_json(plan, SEED_PATH)
    matcher = OntologyMatcherService(ontology)
    return repo, matcher


@pytest.fixture(scope="module")
def copilot(env):
    repo, matcher = env
    return AcademicCopilot(repo, matcher, rules_json_path=RULES_JSON)


def _context(copilot, case_id, **kwargs):
    transcript = _transcript_from_case(case_id)
    return copilot.build_context(
        "S2023001", transcript, major="护理学", grade="2023", **kwargs
    )


def _query(intent, parameters=None):
    return build_query(
        "q-001",
        "a" * 64,
        intent=intent,
        parameters=parameters or {},
    )


def test_answer_graduation_fail(copilot):
    context = _context(copilot, "case_01")
    response = copilot.answer(_query(QueryIntent.GRADUATION_STATUS), context)
    assert response.type == "GRADUATION_STATUS"
    assert "无法毕业" in response.summary
    assert response.decision["status"] == "FAIL"
    assert response.facts
    assert response.evidence
    assert response.sources


def test_answer_graduation_pass(copilot):
    context = _context(copilot, "case_07")
    response = copilot.answer(_query(QueryIntent.GRADUATION_STATUS), context)
    assert "可以毕业" in response.summary
    assert response.decision["status"] == "PASS"


def test_answer_risk_explanation_high(copilot):
    context = _context(copilot, "case_01")
    response = copilot.answer(_query(QueryIntent.RISK_EXPLANATION), context)
    assert "高" in response.summary
    assert len(response.facts) >= 3
    assert all(e["source"] == "risk_assessment" for e in response.evidence)


def test_answer_risk_explanation_low(copilot):
    context = _context(copilot, "case_07")
    response = copilot.answer(_query(QueryIntent.RISK_EXPLANATION), context)
    assert "低" in response.summary


def test_answer_missing_requirements(copilot):
    context = _context(copilot, "case_03")
    response = copilot.answer(_query(QueryIntent.MISSING_REQUIREMENTS), context)
    assert response.facts
    assert response.decision["missing_courses"] >= 0


def test_answer_progress_summary(copilot):
    context = _context(copilot, "case_07")
    response = copilot.answer(_query(QueryIntent.PROGRESS_SUMMARY), context)
    assert "%" in response.summary
    assert len(response.facts) >= 3


def test_answer_what_if_add_course(copilot):
    context = _context(copilot, "case_03")
    query = _query(
        QueryIntent.WHAT_IF_ANALYSIS,
        {
            "operations": [
                {"type": "ADD_COURSE", "course": "医学统计学", "credits": 3.0, "grade": 85.0}
            ]
        },
    )
    response = copilot.answer(query, context)
    assert response.decision["status"] == "PASS"
    assert any(e["source"] == "simulation_engine" for e in response.evidence)
    assert response.actions


def test_answer_what_if_calls_simulation(copilot, monkeypatch):
    import copilot.service as service_module

    real = service_module.WhatIfSimulator
    calls = []

    class SpySimulator(real):
        def simulate(self, snapshot, scenario):
            calls.append(scenario.scenario_hash)
            return super().simulate(snapshot, scenario)

    monkeypatch.setattr(service_module, "WhatIfSimulator", SpySimulator)
    context = _context(copilot, "case_03")
    query = _query(
        QueryIntent.WHAT_IF_ANALYSIS,
        {"operations": [{"type": "ADD_COURSE", "course": "医学统计学", "credits": 3.0}]},
    )
    copilot.answer(query, context)
    assert calls


def test_answer_recovery_plan(copilot):
    context = _context(copilot, "case_01")
    response = copilot.answer(_query(QueryIntent.RECOVERY_PLAN), context)
    assert response.actions
    assert "plan_hash" in response.decision
    assert any(e["source"] == "planner_engine" for e in response.evidence)


def test_answer_recovery_calls_planner(copilot, monkeypatch):
    import copilot.service as service_module

    real = service_module.RecoveryPlanner
    calls = []

    class SpyPlanner(real):
        def plan(self, snapshot, goal):
            calls.append(goal.deadline)
            return super().plan(snapshot, goal)

    monkeypatch.setattr(service_module, "RecoveryPlanner", SpyPlanner)
    context = _context(copilot, "case_01")
    copilot.answer(_query(QueryIntent.RECOVERY_PLAN), context)
    assert calls


def test_answer_deterministic_10_runs(copilot):
    context = _context(copilot, "case_01")
    query = _query(QueryIntent.GRADUATION_STATUS)
    hashes = {copilot.answer(query, context).response_hash for _ in range(10)}
    assert len(hashes) == 1


def test_answer_does_not_mutate_context(copilot):
    context = _context(copilot, "case_01")
    before = json.dumps(context.snapshot.to_dict(), sort_keys=True, ensure_ascii=False)
    context_hash = context.context_hash
    copilot.answer(_query(QueryIntent.GRADUATION_STATUS), context)
    copilot.answer(_query(QueryIntent.RECOVERY_PLAN), context)
    after = json.dumps(context.snapshot.to_dict(), sort_keys=True, ensure_ascii=False)
    assert before == after
    assert context.context_hash == context_hash


def test_unknown_intent_raises(copilot):
    context = _context(copilot, "case_01")
    query = build_query("q-x", "a" * 64, intent="UNKNOWN")
    with pytest.raises(ValueError, match="unsupported intent"):
        copilot.answer(query, context)


def test_response_carries_evidence_source_decision(copilot):
    context = _context(copilot, "case_01")
    for intent in QueryIntent:
        parameters = {}
        if intent == QueryIntent.WHAT_IF_ANALYSIS:
            parameters = {
                "operations": [{"type": "ADD_COURSE", "course": "医学统计学", "credits": 3.0}]
            }
        response = copilot.answer(_query(intent, parameters), context)
        assert response.evidence, intent
        assert response.sources, intent
        assert response.decision, intent
        assert response.response_hash
