"""Tests: Stage 5.5 - copilot_v1 benchmark cases (ADR-0030).

Executes all 10 copilot cases through AcademicCopilot and verifies intents,
response shapes, evidence, determinism, and the architecture boundary.
"""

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
from copilot.intent import QueryIntent, build_query, detect_intent
from copilot.service import AcademicCopilot
from decision.services.matcher_service import OntologyMatcherService
from knowledge.builder import build_projection
from knowledge.ontology.repository import OntologyRepository
from knowledge.repository import KnowledgeRepository

BENCH_ROOT = _VALIDATION_ROOT / "benchmarks" / "copilot_v1"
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
    db = str(tmp_path_factory.mktemp("copilot_kb") / "kb.sqlite")
    build_projection(DATA_DIR, db_path=db)
    repo = KnowledgeRepository(db)
    plan = min(DATA_DIR.glob("*.json"))
    ontology = OntologyRepository.from_compiled_json(plan, SEED_PATH)
    matcher = OntologyMatcherService(ontology)
    return repo, matcher


def _run_case(env, case: dict):
    repo, matcher = env
    transcript = TranscriptAdapter().from_dict(case["transcript"])
    copilot = AcademicCopilot(repo, matcher, rules_json_path=RULES_JSON)
    context = copilot.build_context(
        "S2023001", transcript, major=case["major"], grade=case["grade"]
    )
    query = build_query(
        f"q-{case['id']}",
        "a" * 64,
        text=case["query"]["text"],
        intent=QueryIntent(case["query"]["intent"]),
        parameters=case["query"].get("parameters", {}),
    )
    return copilot.answer(query, context)


def test_manifest_lists_at_least_10_cases():
    manifest = json.loads(MANIFEST_JSON.read_text(encoding="utf-8"))
    assert manifest["case_count"] >= 10
    assert len(manifest["case_ids"]) == manifest["case_count"]
    for case_id in manifest["case_ids"]:
        assert (CASES_DIR / f"{case_id.replace('copilot_case_', 'case_')}.json").exists()


def test_all_case_files_valid_schema():
    cases = _load_cases()
    assert len(cases) >= 10
    for case in cases:
        assert case["id"].startswith("copilot_case_")
        assert "transcript" in case and "courses" in case["transcript"]
        assert "query" in case and "text" in case["query"] and "intent" in case["query"]
        assert "expect" in case


@pytest.mark.parametrize("case", _load_cases(), ids=lambda c: c["id"])
def test_each_case_intent_matches(case):
    assert detect_intent(case["query"]["text"]) == QueryIntent(case["query"]["intent"])


@pytest.mark.parametrize("case", _load_cases(), ids=lambda c: c["id"])
def test_each_case_response_matches_expectation(env, case):
    response = _run_case(env, case)
    expect = case["expect"]
    assert response.type == expect["intent"]
    if "decision_status" in expect:
        assert response.decision["status"] == expect["decision_status"]
    if "summary_contains" in expect:
        assert expect["summary_contains"] in response.summary
    if "facts_min" in expect:
        assert len(response.facts) >= expect["facts_min"]
    if "evidence_min" in expect:
        assert len(response.evidence) >= expect["evidence_min"]
    if "actions_min" in expect:
        assert len(response.actions) >= expect["actions_min"]
    if expect.get("evidence_has_simulation"):
        assert any(e["source"] == "simulation_engine" for e in response.evidence)
    assert response.evidence
    assert response.sources
    assert response.decision
    assert response.response_hash


@pytest.mark.parametrize("case", _load_cases(), ids=lambda c: c["id"])
def test_each_case_response_hash_deterministic(env, case):
    r1 = _run_case(env, case)
    r2 = _run_case(env, case)
    assert r1.response_hash == r2.response_hash
    assert r1.to_dict() == r2.to_dict()


def test_copilot_architecture_boundary():
    import copilot.context as context_module
    import copilot.explain as explain_module
    import copilot.intent as intent_module
    import copilot.models as models_module
    import copilot.response as response_module
    import copilot.service as service_module

    for module in (
        context_module,
        explain_module,
        intent_module,
        models_module,
        response_module,
        service_module,
    ):
        source = inspect.getsource(module)
        assert "sqlite3" not in source
        assert "RuleCompiler" not in source
        assert "json.load" not in source
        assert ".read_text(" not in source

    context_source = inspect.getsource(context_module)
    assert "run_decision" in context_source
    assert "run_audit" in context_source

    service_source = inspect.getsource(service_module)
    assert "WhatIfSimulator" in service_source
    assert "RecoveryPlanner" in service_source
    assert "total_credits" not in service_source


def test_all_cases_have_evidence_source_decision(env):
    for case in _load_cases():
        response = _run_case(env, case)
        assert response.evidence, case["id"]
        assert response.sources, case["id"]
        assert response.decision, case["id"]
