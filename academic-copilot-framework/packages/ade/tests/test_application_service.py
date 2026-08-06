"""Tests: Stage 5.6 - AcademicCopilotApplication (ADR-0031)."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from application.academic_service import AcademicCopilotApplication
from copilot.response import CopilotResponse
from decision.services.matcher_service import OntologyMatcherService
from knowledge.builder import build_projection
from knowledge.ontology.repository import OntologyRepository
from knowledge.repository import KnowledgeRepository
from planner.models import RecoveryGoal
from planner.result import PLANS_FOUND, PlannerResult
from simulation.models import SimulationScenario
from simulation.result import SimulationResult
from student.models import CourseRecord, TranscriptSnapshot
from student.profile import StudentProfile

FRAMEWORK = Path(__file__).resolve().parents[3]
RULES_JSON = FRAMEWORK / "validation" / "benchmarks" / "product_v1" / "rules.json"
DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "plans" / "gdmru"
SEED_PATH = (
    Path(__file__).resolve().parent.parent
    / "knowledge" / "ontology" / "data" / "nursing_seed.json"
)


def _transcript_from_case(case_id: str) -> TranscriptSnapshot:
    path = (
        FRAMEWORK
        / "validation" / "benchmarks" / "product_v1" / "cases" / f"{case_id}.json"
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
    db = str(tmp_path_factory.mktemp("app_kb") / "kb.sqlite")
    build_projection(DATA_DIR, db_path=db)
    repo = KnowledgeRepository(db)
    plan = min(DATA_DIR.glob("*.json"))
    ontology = OntologyRepository.from_compiled_json(plan, SEED_PATH)
    matcher = OntologyMatcherService(ontology)
    return repo, matcher


def _application(env):
    repo, matcher = env
    return AcademicCopilotApplication(repo, matcher, rules_json_path=RULES_JSON)


def _profile(case_id: str) -> StudentProfile:
    transcript = _transcript_from_case(case_id)
    return StudentProfile.from_transcript(
        "S2023001", transcript, major="护理学", grade="2023"
    )


def test_get_student_status_fail(env):
    response = _application(env).get_student_status(_profile("case_01"))
    assert isinstance(response, CopilotResponse)
    assert response.type == "GRADUATION_STATUS"
    assert response.decision["status"] == "FAIL"


def test_get_student_status_pass(env):
    response = _application(env).get_student_status(_profile("case_02"))
    assert response.decision["status"] == "PASS"
    assert "可以毕业" in response.summary


def test_explain_risk_high(env):
    response = _application(env).explain_risk(_profile("case_01"))
    assert response.type == "RISK_EXPLANATION"
    assert len(response.facts) >= 3


def test_simulate_add_course_pass(env):
    result = _application(env).simulate(
        _profile("case_04"),
        {
            "operations": [
                {"type": "ADD_COURSE", "course": "医学统计学", "credits": 3.0, "grade": 85.0}
            ]
        },
    )
    assert isinstance(result, SimulationResult)
    assert result.projected_snapshot.status == "PASS"


def test_simulate_accepts_scenario_object(env):
    application = _application(env)
    profile = _profile("case_04")
    scenario = SimulationScenario(
        base_snapshot_hash="unused",
        operations=(),
    )
    result = application.simulate(profile, scenario)
    assert isinstance(result, SimulationResult)


def test_generate_plan_finds_plans(env):
    result = _application(env).generate_plan(_profile("case_01"), {})
    assert isinstance(result, PlannerResult)
    assert result.outcome == PLANS_FOUND
    assert result.plans


def test_generate_plan_accepts_goal_object(env):
    goal = RecoveryGoal(target_status="PASS", deadline="2027_spring")
    result = _application(env).generate_plan(_profile("case_01"), goal)
    assert result.plans


def test_application_does_not_mutate_profile(env):
    profile = _profile("case_01")
    before = profile.digest()
    application = _application(env)
    application.get_student_status(profile)
    application.explain_risk(profile)
    application.generate_plan(profile, {})
    assert profile.digest() == before


def test_application_deterministic_10_runs(env):
    application = _application(env)
    profile = _profile("case_01")
    hashes = {application.get_student_status(profile).response_hash for _ in range(10)}
    assert len(hashes) == 1
    plan_hashes = {application.generate_plan(profile, {}).plan_hash for _ in range(10)}
    assert len(plan_hashes) == 1


def test_application_routes_through_copilot(env, monkeypatch):
    application = _application(env)
    real_answer = application._copilot.answer
    calls = []

    def spy(query, context):
        calls.append(query.intent.value)
        return real_answer(query, context)

    monkeypatch.setattr(application._copilot, "answer", spy)
    application.get_student_status(_profile("case_01"))
    application.explain_risk(_profile("case_01"))
    assert calls == ["GRADUATION_STATUS", "RISK_EXPLANATION"]


def test_application_returns_domain_results(env):
    application = _application(env)
    assert isinstance(application.simulate(_profile("case_04"), {"operations": []}), SimulationResult)
    assert isinstance(application.generate_plan(_profile("case_01"), {}), PlannerResult)


def test_application_builds_query_without_pii(env):
    response = _application(env).get_student_status(_profile("case_01"))
    serialized = json.dumps(response.to_dict(), ensure_ascii=False)
    assert "S2023001" not in serialized
