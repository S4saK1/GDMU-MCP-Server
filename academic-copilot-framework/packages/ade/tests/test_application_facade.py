"""Tests: Stage 5.6 - AcademicCopilotFacade + session flow (ADR-0031)."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from application.facade import AcademicCopilotFacade
from decision.services.matcher_service import OntologyMatcherService
from knowledge.builder import build_projection
from knowledge.ontology.repository import OntologyRepository
from knowledge.repository import KnowledgeRepository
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
    db = str(tmp_path_factory.mktemp("facade_kb") / "kb.sqlite")
    build_projection(DATA_DIR, db_path=db)
    repo = KnowledgeRepository(db)
    plan = min(DATA_DIR.glob("*.json"))
    ontology = OntologyRepository.from_compiled_json(plan, SEED_PATH)
    matcher = OntologyMatcherService(ontology)
    return repo, matcher


def _facade(env):
    repo, matcher = env
    return AcademicCopilotFacade(repo, matcher, rules_json_path=RULES_JSON)


def _profile(case_id: str) -> StudentProfile:
    transcript = _transcript_from_case(case_id)
    return StudentProfile.from_transcript(
        "S2023001", transcript, major="护理学", grade="2023"
    )


def test_facade_create_session(env):
    facade = _facade(env)
    session = facade.create_session(_profile("case_01"))
    assert session.student_hash == _profile("case_01").student_id_hash
    assert session.snapshot_hash
    assert session.context_hash
    assert session.created_from == "api"


def test_facade_answer_session_returns_response(env):
    facade = _facade(env)
    profile = _profile("case_01")
    session = facade.create_session(profile)
    response = facade.answer_session(session, profile, "我还能毕业吗？")
    assert response.type == "GRADUATION_STATUS"
    assert response.decision["status"] == "FAIL"


def test_facade_session_mismatch_raises(env):
    facade = _facade(env)
    session = facade.create_session(_profile("case_01"))
    transcript = _transcript_from_case("case_01")
    other = StudentProfile.from_transcript(
        "S9999999", transcript, major="护理学", grade="2023"
    )
    with pytest.raises(ValueError, match="session/student mismatch"):
        facade.answer_session(session, other, "我还能毕业吗？")


def test_facade_session_context_mismatch_raises(env):
    facade = _facade(env)
    profile = _profile("case_01")
    other_session = facade.create_session(_profile("case_02"))
    with pytest.raises(ValueError, match="session context mismatch"):
        facade.answer_session(other_session, profile, "我还能毕业吗？")


def test_facade_pass_through_status(env):
    response = _facade(env).get_student_status(_profile("case_01"))
    assert response.type == "GRADUATION_STATUS"


def test_facade_pass_through_simulate(env):
    result = _facade(env).simulate(
        _profile("case_04"),
        {"operations": [{"type": "ADD_COURSE", "course": "医学统计学", "credits": 3.0}]},
    )
    assert result.projected_snapshot.status == "PASS"


def test_facade_pass_through_plan(env):
    result = _facade(env).generate_plan(_profile("case_01"), {})
    assert result.plans


def test_facade_deterministic_session(env):
    facade = _facade(env)
    s1 = facade.create_session(_profile("case_01"))
    s2 = facade.create_session(_profile("case_01"))
    assert s1.session_hash == s2.session_hash
    assert s1.context_hash == s2.context_hash
