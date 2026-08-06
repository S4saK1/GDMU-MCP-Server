"""Tests: Stage 5.6 - MCP adapter (ADR-0031)."""

import inspect
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from adapters.mcp.schemas import TOOL_SPECS, tool_names
from adapters.mcp.tools import MCPToolset
from application.academic_service import AcademicCopilotApplication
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
    db = str(tmp_path_factory.mktemp("mcp_kb") / "kb.sqlite")
    build_projection(DATA_DIR, db_path=db)
    repo = KnowledgeRepository(db)
    plan = min(DATA_DIR.glob("*.json"))
    ontology = OntologyRepository.from_compiled_json(plan, SEED_PATH)
    matcher = OntologyMatcherService(ontology)
    return repo, matcher


def _toolset(env):
    repo, matcher = env
    application = AcademicCopilotApplication(repo, matcher, rules_json_path=RULES_JSON)
    return MCPToolset(application)


def _profile(case_id: str) -> StudentProfile:
    transcript = _transcript_from_case(case_id)
    return StudentProfile.from_transcript(
        "S2023001", transcript, major="护理学", grade="2023"
    )


def test_tool_specs_five_tools():
    names = tool_names()
    assert names == [
        "academic.get_status",
        "academic.check_risk",
        "academic.what_if",
        "academic.plan_recovery",
        "academic.explain_decision",
    ]
    assert len(TOOL_SPECS) == 5


def test_get_status_tool(env):
    result = _toolset(env).get_status(_profile("case_01"))
    assert result["tool"] == "academic.get_status"
    assert result["type"] == "GRADUATION_STATUS"
    assert result["hash"]
    json.dumps(result, ensure_ascii=False)


def test_check_risk_tool(env):
    result = _toolset(env).check_risk(_profile("case_01"))
    assert result["tool"] == "academic.check_risk"
    assert len(result["facts"]) >= 3


def test_what_if_tool(env):
    result = _toolset(env).what_if(
        _profile("case_04"),
        [{"type": "ADD_COURSE", "course": "医学统计学", "credits": 3.0}],
    )
    assert result["tool"] == "academic.what_if"
    assert result["status"] == "PASS"
    assert result["simulation_hash"]


def test_plan_recovery_tool(env):
    result = _toolset(env).plan_recovery(_profile("case_01"), {})
    assert result["tool"] == "academic.plan_recovery"
    assert result["plans"]
    assert result["plan_hash"]


def test_explain_decision_tool(env):
    result = _toolset(env).explain_decision(_profile("case_01"))
    assert result["tool"] == "academic.explain_decision"
    assert "无法毕业" in result["summary"]
    assert result["explanation"]


def test_tools_only_call_application(env, monkeypatch):
    repo, matcher = env
    application = AcademicCopilotApplication(repo, matcher, rules_json_path=RULES_JSON)
    calls = []
    real_status = application.get_student_status

    def spy(profile):
        calls.append("get_student_status")
        return real_status(profile)

    monkeypatch.setattr(application, "get_student_status", spy)
    toolset = MCPToolset(application)
    toolset.get_status(_profile("case_01"))
    assert calls == ["get_student_status"]


def test_mcp_results_deterministic(env):
    toolset = _toolset(env)
    r1 = toolset.get_status(_profile("case_01"))
    r2 = toolset.get_status(_profile("case_01"))
    assert r1 == r2


def test_mcp_boundary_no_engine_imports():
    import adapters.mcp.schemas as schemas_module
    import adapters.mcp.tools as tools_module

    for module in (schemas_module, tools_module):
        source = inspect.getsource(module)
        assert "run_decision" not in source
        assert "run_audit" not in source
        assert "sqlite3" not in source
        assert "RuleCompiler" not in source
    tools_source = inspect.getsource(tools_module)
    assert "AcademicCopilotApplication" in tools_source


def test_list_tools_contract(env):
    specs = _toolset(env).list_tools()
    assert [s["name"] for s in specs] == tool_names()
