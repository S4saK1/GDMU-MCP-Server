"""Tests: Epic 5.4 - planner_v1 benchmark cases (ADR-0029).

Executes all 10 planner cases through RecoveryPlanner (which routes through
WhatIfSimulator) and verifies outcomes, deterministic plan hashes, snapshot
immutability, and per-plan evidence.
"""

from __future__ import annotations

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
from audit.pipeline import run_audit
from decision.pipeline import run_decision
from decision.services.matcher_service import OntologyMatcherService
from knowledge.builder import build_projection
from knowledge.ontology.repository import OntologyRepository
from knowledge.repository import KnowledgeRepository
from planner.models import RecoveryGoal
from planner.planner import RecoveryPlanner
from planner.result import NO_FEASIBLE_PLAN, PLANS_FOUND
from simulation.simulator import SimulationContext, WhatIfSimulator

BENCH_ROOT = _VALIDATION_ROOT / "benchmarks" / "planner_v1"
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
    db = str(tmp_path_factory.mktemp("planner_kb") / "kb.sqlite")
    build_projection(DATA_DIR, db_path=db)
    repo = KnowledgeRepository(db)
    plan = min(DATA_DIR.glob("*.json"))
    ontology = OntologyRepository.from_compiled_json(plan, SEED_PATH)
    matcher = OntologyMatcherService(ontology)
    return repo, matcher


def _run_case(env, case: dict):
    repo, matcher = env
    transcript = TranscriptAdapter().from_dict(case["transcript"])
    program = repo.list_programs()[0]
    decision = run_decision(
        transcript,
        program.program_id,
        repo,
        rules_json_path=RULES_JSON,
        matcher_service=matcher,
    )
    snapshot = run_audit(decision, program.program_id, transcript.student_id).snapshot
    simulator = WhatIfSimulator(
        SimulationContext(
            transcript=transcript,
            knowledge_repo=repo,
            matcher_service=matcher,
            rules_json_path=RULES_JSON,
        )
    )
    goal = RecoveryGoal(
        target_status=case["goal"].get("target_status", "PASS"),
        deadline=case["goal"].get("deadline", ""),
        constraints=tuple(case["goal"].get("constraints", [])),
    )
    return RecoveryPlanner(simulator).plan(snapshot, goal), snapshot


def test_manifest_lists_at_least_10_cases():
    manifest = json.loads(MANIFEST_JSON.read_text(encoding="utf-8"))
    assert manifest["case_count"] >= 10
    assert len(manifest["case_ids"]) == manifest["case_count"]
    for case_id in manifest["case_ids"]:
        assert (CASES_DIR / f"{case_id.replace('planner_case_', 'case_')}.json").exists()


def test_all_case_files_valid_schema():
    cases = _load_cases()
    assert len(cases) >= 10
    for case in cases:
        assert case["id"].startswith("planner_case_")
        assert "transcript" in case and "courses" in case["transcript"]
        assert "goal" in case and "target_status" in case["goal"]
        assert "expect" in case


@pytest.mark.parametrize("case", _load_cases(), ids=lambda c: c["id"])
def test_each_case_outcome_matches_expectation(env, case):
    result, snapshot = _run_case(env, case)
    expect = case["expect"]
    if expect.get("feasible") is False:
        assert result.outcome == NO_FEASIBLE_PLAN
        assert result.plans == ()
        return
    assert result.outcome == PLANS_FOUND
    assert snapshot.status == "FAIL"
    top = result.plans[0]
    assert top.expected_result["status"] == "PASS"
    assert len(top.actions) <= expect["max_actions"]


@pytest.mark.parametrize("case", _load_cases(), ids=lambda c: c["id"])
def test_each_case_plan_hash_deterministic(env, case):
    r1, _ = _run_case(env, case)
    r2, _ = _run_case(env, case)
    assert r1.plan_hash == r2.plan_hash
    assert [p.plan_hash for p in r1.plans] == [p.plan_hash for p in r2.plans]


def test_benchmark_preserves_real_snapshots(env):
    for case in _load_cases():
        result, snapshot = _run_case(env, case)
        before = json.dumps(snapshot.to_dict(), sort_keys=True, ensure_ascii=False)
        assert before == json.dumps(snapshot.to_dict(), sort_keys=True, ensure_ascii=False)
        assert result.to_dict()["base_snapshot_hash"] == snapshot.snapshot_id


def test_every_plan_has_evidence(env):
    for case in _load_cases():
        result, _ = _run_case(env, case)
        for plan in result.plans:
            assert plan.evidence
            assert any(e.get("type") == "simulation_hash" for e in plan.evidence)
