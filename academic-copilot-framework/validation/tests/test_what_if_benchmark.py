"""Tests: Epic 5.3 - what_if_v1 benchmark cases (ADR-0028).

Executes all 10 benchmark cases through the WhatIfSimulator over the real
nursing knowledge projection and verifies status changes, replayable
simulation hashes, snapshot immutability, and explainable diffs.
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
from simulation.scenario import add_course, build_scenario, remove_course, update_course_status
from simulation.simulator import SimulationContext, WhatIfSimulator

BENCH_ROOT = _VALIDATION_ROOT / "benchmarks" / "what_if_v1"
CASES_DIR = BENCH_ROOT / "cases"
RULES_JSON = BENCH_ROOT / "rules.json"
MANIFEST_JSON = BENCH_ROOT / "manifest.json"
DATA_DIR = _ADE_ROOT / "data" / "plans" / "gdmru"
SEED_PATH = _ADE_ROOT / "knowledge" / "ontology" / "data" / "nursing_seed.json"

VALID_OPERATION_TYPES = {"ADD_COURSE", "REMOVE_COURSE", "UPDATE_COURSE_STATUS"}


def _load_cases() -> list[dict]:
    cases = []
    for path in sorted(CASES_DIR.glob("case_*.json")):
        cases.append(json.loads(path.read_text(encoding="utf-8")))
    return cases


def _operation_from_dict(op: dict):
    op_type = op["type"]
    if op_type == "ADD_COURSE":
        return add_course(op["course"], op.get("credits", 0.0), grade=op.get("grade"))
    if op_type == "REMOVE_COURSE":
        return remove_course(op["course"])
    if op_type == "UPDATE_COURSE_STATUS":
        return update_course_status(
            op["course"],
            is_passed=op.get("is_passed"),
            grade=op.get("grade"),
            credits=op.get("credits"),
        )
    raise ValueError(f"unknown operation type: {op_type}")


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    db = str(tmp_path_factory.mktemp("whatif_kb") / "kb.sqlite")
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
    scenario = build_scenario(
        snapshot.snapshot_id,
        [_operation_from_dict(op) for op in case["scenario"]["operations"]],
        description=case["scenario"].get("description", ""),
    )
    result = simulator.simulate(snapshot, scenario)
    return result, snapshot


def test_manifest_lists_at_least_10_cases():
    manifest = json.loads(MANIFEST_JSON.read_text(encoding="utf-8"))
    assert manifest["case_count"] >= 10
    assert len(manifest["case_ids"]) == manifest["case_count"]
    for case_id in manifest["case_ids"]:
        assert (CASES_DIR / f"{case_id.replace('what_if_case_', 'case_')}.json").exists()


def test_all_case_files_valid_schema():
    cases = _load_cases()
    assert len(cases) >= 10
    for case in cases:
        assert case["id"].startswith("what_if_case_")
        assert "transcript" in case and "courses" in case["transcript"]
        assert "scenario" in case and "operations" in case["scenario"]
        assert "expect" in case and "status_change" in case["expect"]
        for op in case["scenario"]["operations"]:
            assert op["type"] in VALID_OPERATION_TYPES


@pytest.mark.parametrize("case", _load_cases(), ids=lambda c: c["id"])
def test_each_case_reaches_expected_status_change(env, case):
    result, snapshot = _run_case(env, case)
    expected = tuple(case["expect"]["status_change"])
    assert (snapshot.status, result.projected_snapshot.status) == expected


@pytest.mark.parametrize("case", _load_cases(), ids=lambda c: c["id"])
def test_each_case_simulation_hash_replayable(env, case):
    r1, _ = _run_case(env, case)
    r2, _ = _run_case(env, case)
    assert r1.simulation_hash == r2.simulation_hash
    assert r1.digest() == r2.digest()


def test_benchmark_preserves_real_snapshots(env):
    for case in _load_cases():
        result, snapshot = _run_case(env, case)
        before = json.dumps(snapshot.to_dict(), sort_keys=True, ensure_ascii=False)
        after = json.dumps(result.base_snapshot.to_dict(), sort_keys=True, ensure_ascii=False)
        assert before == after


@pytest.mark.parametrize("case", _load_cases(), ids=lambda c: c["id"])
def test_each_case_diff_explainable(env, case):
    result, _ = _run_case(env, case)
    assert result.diff.status_change == tuple(case["expect"]["status_change"])
    assert "Status:" in result.explanation
    assert "Risk:" in result.explanation
    assert result.diff.snapshot_a_id == result.base_snapshot.snapshot_id
    assert result.diff.snapshot_b_id == result.projected_snapshot.snapshot_id
