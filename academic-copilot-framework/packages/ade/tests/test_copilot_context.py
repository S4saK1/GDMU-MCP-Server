"""Tests: Stage 5.5 - Copilot context builder (ADR-0030)."""

import json
import sys
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from audit.models import AuditSnapshot
from copilot.context import CopilotContextBuilder
from decision.services.matcher_service import OntologyMatcherService
from knowledge.builder import build_projection
from knowledge.ontology.repository import OntologyRepository
from knowledge.repository import KnowledgeRepository
from planner.models import RecoveryGoal
from risk.models import RiskAssessment
from student.models import CourseRecord, TranscriptSnapshot
from student.profile import StudentProfile
from student.progress import AcademicProgress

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
    db = str(tmp_path_factory.mktemp("copilot_kb") / "kb.sqlite")
    build_projection(DATA_DIR, db_path=db)
    repo = KnowledgeRepository(db)
    plan = min(DATA_DIR.glob("*.json"))
    ontology = OntologyRepository.from_compiled_json(plan, SEED_PATH)
    matcher = OntologyMatcherService(ontology)
    return repo, matcher


def _builder(env):
    repo, matcher = env
    return CopilotContextBuilder(repo, matcher, rules_json_path=RULES_JSON)


def test_builder_builds_full_context(env):
    transcript = _transcript_from_case("case_07")
    context = _builder(env).build("S2023001", transcript, major="护理学", grade="2023")
    assert isinstance(context.profile, StudentProfile)
    assert isinstance(context.progress, AcademicProgress)
    assert isinstance(context.risk, RiskAssessment)
    assert isinstance(context.snapshot, AuditSnapshot)
    assert context.transcript.snapshot_hash() == transcript.snapshot_hash()
    assert context.student_hash == context.profile.student_id_hash


def test_context_is_frozen(env):
    context = _builder(env).build(
        "S2023001", _transcript_from_case("case_07"), major="护理学", grade="2023"
    )
    with pytest.raises(FrozenInstanceError):
        context.profile = None


def test_context_hash_deterministic(env):
    transcript = _transcript_from_case("case_07")
    builder = _builder(env)
    c1 = builder.build("S2023001", transcript, major="护理学", grade="2023")
    c2 = builder.build("S2023001", transcript, major="护理学", grade="2023")
    assert c1.context_hash == c2.context_hash
    assert c1.context_id == c1.context_hash[:16]


def test_context_hash_changes_with_transcript(env):
    builder = _builder(env)
    c1 = builder.build("S2023001", _transcript_from_case("case_07"), major="护理学", grade="2023")
    c2 = builder.build("S2023001", _transcript_from_case("case_01"), major="护理学", grade="2023")
    assert c1.context_hash != c2.context_hash


def test_context_plans_optional(env):
    transcript = _transcript_from_case("case_01")
    builder = _builder(env)
    without = builder.build("S2023001", transcript, major="护理学", grade="2023")
    assert without.plans == ()
    with_plans = builder.build(
        "S2023001",
        transcript,
        major="护理学",
        grade="2023",
        goal=RecoveryGoal(),
        include_plans=True,
    )
    assert with_plans.plans


def test_context_to_dict_json_serializable(env):
    context = _builder(env).build(
        "S2023001", _transcript_from_case("case_07"), major="护理学", grade="2023"
    )
    payload = context.to_dict()
    json.dumps(payload, ensure_ascii=False)
    assert payload["context_hash"] == context.context_hash


def test_builder_calls_decision_and_audit(env, monkeypatch):
    import copilot.context as context_module

    real_decision = context_module.run_decision
    real_audit = context_module.run_audit
    calls = {"decision": 0, "audit": 0}

    def spy_decision(*args, **kwargs):
        calls["decision"] += 1
        return real_decision(*args, **kwargs)

    def spy_audit(*args, **kwargs):
        calls["audit"] += 1
        return real_audit(*args, **kwargs)

    monkeypatch.setattr(context_module, "run_decision", spy_decision)
    monkeypatch.setattr(context_module, "run_audit", spy_audit)
    _builder(env).build(
        "S2023001", _transcript_from_case("case_07"), major="护理学", grade="2023"
    )
    assert calls["decision"] == 1
    assert calls["audit"] == 1


def test_context_no_pii(env):
    context = _builder(env).build(
        "S2023001", _transcript_from_case("case_07"), major="护理学", grade="2023"
    )
    serialized = json.dumps(context.to_dict(), ensure_ascii=False)
    assert "S2023001" not in serialized


def test_context_builder_program_resolution(env):
    repo, _ = env
    transcript = _transcript_from_case("case_07")
    builder = _builder(env)
    program_id = repo.list_programs()[0].program_id
    by_id = builder.build("S2023001", transcript, program_id=program_id)
    by_major = builder.build("S2023001", transcript, major="护理学", grade="2023")
    assert by_id.program.program_id == program_id
    assert by_major.program.program_id == program_id
