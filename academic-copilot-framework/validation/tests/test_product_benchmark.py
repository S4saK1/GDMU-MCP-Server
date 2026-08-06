"""Tests: Stage 5.6 - product_v1 end-to-end benchmark (ADR-0031)."""

from __future__ import annotations

import inspect
import json
import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
_VALIDATION_ROOT = Path(__file__).resolve().parent.parent
_ADE_ROOT = _PROJECT_ROOT / "packages" / "ade"

for p in [str(_VALIDATION_ROOT), str(_ADE_ROOT), str(_PROJECT_ROOT)]:
    if p not in sys.path:
        sys.path.insert(0, p)

import pytest
from adapter.transcript_adapter import TranscriptAdapter
from api.contracts import request_from_dict, request_to_query, response_from_copilot
from application.academic_service import AcademicCopilotApplication
from application.facade import AcademicCopilotFacade
from copilot.intent import QueryIntent
from decision.services.matcher_service import OntologyMatcherService
from knowledge.builder import build_projection
from knowledge.ontology.repository import OntologyRepository
from knowledge.repository import KnowledgeRepository
from student.profile import StudentProfile

BENCH_ROOT = _VALIDATION_ROOT / "benchmarks" / "product_v1"
CASES_DIR = BENCH_ROOT / "cases"
RULES_JSON = BENCH_ROOT / "rules.json"
MANIFEST_JSON = BENCH_ROOT / "manifest.json"
DATA_DIR = _ADE_ROOT / "data" / "plans" / "gdmru"
SEED_PATH = _ADE_ROOT / "knowledge" / "ontology" / "data" / "nursing_seed.json"


def _load_cases() -> list[dict]:
    cases = []
    for path in sorted(CASES_DIR.glob("case_*.json")):
        cases.append(json.loads(path.read_text(encoding="utf-8")))
    return cases


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    db = str(tmp_path_factory.mktemp("product_kb") / "kb.sqlite")
    build_projection(DATA_DIR, db_path=db)
    repo = KnowledgeRepository(db)
    plan = min(DATA_DIR.glob("*.json"))
    ontology = OntologyRepository.from_compiled_json(plan, SEED_PATH)
    matcher = OntologyMatcherService(ontology)
    return repo, matcher


def _run_case(env, case: dict) -> dict:
    repo, matcher = env
    transcript = TranscriptAdapter().from_dict(case["transcript"])
    profile = StudentProfile.from_transcript(
        "S2023001", transcript, major=case["major"], grade=case["grade"]
    )
    application = AcademicCopilotApplication(repo, matcher, rules_json_path=RULES_JSON)
    facade = AcademicCopilotFacade(repo, matcher, rules_json_path=RULES_JSON)
    flow = case["flow"]

    if flow["type"] == "query":
        session = facade.create_session(profile)
        response = facade.answer_session(
            session,
            profile,
            flow["text"],
            intent=QueryIntent(flow["intent"]),
            parameters=flow.get("parameters", {}),
        )
        return {
            "intent": response.type,
            "status": response.decision.get("status", ""),
            "hash": response.response_hash,
            "evidence": response.evidence,
            "sources": response.sources,
            "actions": response.actions,
            "facts": response.facts,
        }
    if flow["type"] == "what_if":
        result = application.simulate(profile, flow.get("parameters", {}))
        return {
            "intent": flow["intent"],
            "status": result.projected_snapshot.status,
            "hash": result.simulation_hash,
            "evidence": ({"type": "simulation", "id": result.simulation_hash},),
            "sources": ({"kind": "simulation", "id": result.simulation_hash},),
            "actions": (),
            "facts": (),
        }
    if flow["type"] == "plan":
        goal = flow.get("parameters", {}).get("goal", {})
        result = application.generate_plan(profile, goal)
        return {
            "intent": flow["intent"],
            "status": result.outcome,
            "hash": result.plan_hash,
            "evidence": tuple(result.plans[0].evidence) if result.plans else (),
            "sources": ({"kind": "planner", "id": result.plan_hash},),
            "actions": tuple(result.plans),
            "facts": (),
        }
    if flow["type"] == "contract":
        request = request_from_dict(
            {"student_hash": profile.student_id_hash, "query": flow["text"]}
        )
        query = request_to_query(request)
        context = application.context_for(profile)
        response = application.answer(query, context)
        api = response_from_copilot(response)
        return {
            "intent": response.type,
            "status": api.status,
            "hash": api.hash,
            "evidence": api.evidence,
            "sources": response.sources,
            "actions": api.actions,
            "facts": api.facts,
        }
    raise ValueError(f"unknown flow type: {flow['type']}")


def test_manifest_lists_at_least_10_cases():
    manifest = json.loads(MANIFEST_JSON.read_text(encoding="utf-8"))
    assert manifest["case_count"] >= 10
    assert len(manifest["case_ids"]) == manifest["case_count"]
    for case_id in manifest["case_ids"]:
        assert (CASES_DIR / f"{case_id.replace('product_case_', 'case_')}.json").exists()


def test_all_case_files_valid_schema():
    cases = _load_cases()
    assert len(cases) >= 10
    for case in cases:
        assert case["id"].startswith("product_case_")
        assert "transcript" in case and "courses" in case["transcript"]
        assert "flow" in case and "type" in case["flow"] and "text" in case["flow"]
        assert "expect" in case


@pytest.mark.parametrize("case", _load_cases(), ids=lambda c: c["id"])
def test_each_case_flow_matches_expectation(env, case):
    result = _run_case(env, case)
    expect = case["expect"]
    assert result["intent"] == expect["intent"]
    if "decision_status" in expect:
        assert result["status"] == expect["decision_status"]
    if "evidence_min" in expect:
        assert len(result["evidence"]) >= expect["evidence_min"]
    if "facts_min" in expect:
        assert len(result["facts"]) >= expect["facts_min"]
    if "actions_min" in expect:
        assert len(result["actions"]) >= expect["actions_min"]
    assert result["hash"]


@pytest.mark.parametrize("case", _load_cases(), ids=lambda c: c["id"])
def test_each_case_replay_deterministic(env, case):
    r1 = _run_case(env, case)
    r2 = _run_case(env, case)
    assert r1["hash"] == r2["hash"]


@pytest.mark.parametrize("case", _load_cases(), ids=lambda c: c["id"])
def test_each_case_carries_evidence(env, case):
    result = _run_case(env, case)
    assert result["evidence"], case["id"]
    assert result["sources"], case["id"]


def test_full_replay_hashes_stable(env):
    cases = _load_cases()
    hashes1 = sorted(_run_case(env, case)["hash"] for case in cases)
    hashes2 = sorted(_run_case(env, case)["hash"] for case in cases)
    assert hashes1 == hashes2


def test_product_architecture_boundary():
    import adapters.mcp.tools as mcp_tools_module
    import api.contracts as contracts_module
    import api.schemas as schemas_module
    import application.academic_service as academic_service_module
    import application.facade as facade_module
    import application.session as session_module

    for module in (
        academic_service_module,
        facade_module,
        contracts_module,
        schemas_module,
        session_module,
        mcp_tools_module,
    ):
        source = inspect.getsource(module)
        assert "sqlite3" not in source
        assert "RuleCompiler" not in source
        assert "json.load" not in source
        assert ".read_text(" not in source
        assert "run_decision" not in source
        assert "run_audit" not in source

    mcp_source = inspect.getsource(mcp_tools_module)
    assert "AcademicCopilotApplication" in mcp_source
