"""Planner benchmark runner (Epic 5.4 / ADR-0029).

Runs every case under validation/benchmarks/planner_v1/cases through the
RecoveryPlanner (which itself routes through WhatIfSimulator) and writes:

    metrics.json       per-case outcome + top plan + plan_hash
    report.md          human-readable summary
    plan_hashes.txt    sorted plan hashes (replay artifact)

Usage:
    python validation/benchmarks/planner_v1/run.py
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

_FILE = Path(__file__).resolve()
_VALIDATION_ROOT = _FILE.parents[2]
_PROJECT_ROOT = _VALIDATION_ROOT.parent
_ADE_ROOT = _PROJECT_ROOT / "packages" / "ade"

for p in [str(_VALIDATION_ROOT), str(_ADE_ROOT), str(_PROJECT_ROOT)]:
    if p not in sys.path:
        sys.path.insert(0, p)

from adapter.transcript_adapter import TranscriptAdapter
from audit.pipeline import run_audit
from decision.pipeline import run_decision
from decision.services.matcher_service import OntologyMatcherService
from knowledge.builder import build_projection
from knowledge.ontology.repository import OntologyRepository
from knowledge.repository import KnowledgeRepository
from planner.models import RecoveryGoal
from planner.planner import RecoveryPlanner
from simulation.simulator import SimulationContext, WhatIfSimulator

HERE = _FILE.parent
CASES_DIR = HERE / "cases"
RULES_JSON = HERE / "rules.json"
MANIFEST_PATH = HERE / "manifest.json"
DATA_DIR = _ADE_ROOT / "data" / "plans" / "gdmru"
SEED_PATH = _ADE_ROOT / "knowledge" / "ontology" / "data" / "nursing_seed.json"


def load_cases() -> list[dict]:
    cases = []
    for path in sorted(CASES_DIR.glob("case_*.json")):
        cases.append(json.loads(path.read_text(encoding="utf-8")))
    return cases


def build_env():
    db = str(Path(tempfile.mkdtemp(prefix="planner_")) / "kb.sqlite")
    build_projection(DATA_DIR, db_path=db)
    repo = KnowledgeRepository(db)
    plan = min(DATA_DIR.glob("*.json"))
    ontology = OntologyRepository.from_compiled_json(plan, SEED_PATH)
    matcher = OntologyMatcherService(ontology)
    return repo, matcher


def run_case(env, case: dict):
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
    planner = RecoveryPlanner(simulator)
    return planner.plan(snapshot, goal), snapshot


def main() -> None:
    env = build_env()
    cases = load_cases()
    entries = []
    for case in cases:
        result, snapshot = run_case(env, case)
        top = result.plans[0] if result.plans else None
        entries.append(
            {
                "id": case["id"],
                "outcome": result.outcome,
                "base_status": snapshot.status,
                "top_plan_status": top.expected_result.get("status") if top else None,
                "action_count": len(top.actions) if top else 0,
                "action_kinds": sorted({a.kind for a in top.actions}) if top else [],
                "plan_hash": top.plan_hash if top else "",
            }
        )

    plan_hashes = sorted(e["plan_hash"] for e in entries if e["plan_hash"])
    metrics = {
        "benchmark_id": "planner-v1",
        "case_count": len(cases),
        "feasible": sum(1 for e in entries if e["outcome"] == "PLANS_FOUND"),
        "infeasible": sum(1 for e in entries if e["outcome"] == "NO_FEASIBLE_PLAN"),
        "cases": entries,
    }
    (HERE / "metrics.json").write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (HERE / "plan_hashes.txt").write_text("\n".join(plan_hashes) + "\n", encoding="utf-8")

    lines = ["# Planner Benchmark (planner_v1)", ""]
    for case, entry in zip(cases, entries):
        lines.append(
            f"- {case['id']}: {entry['outcome']} "
            f"(actions={entry['action_count']}, plan={entry['plan_hash'][:12] or '-'})"
        )
    (HERE / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"ran {len(cases)} cases: {metrics['feasible']} feasible, {metrics['infeasible']} infeasible")


if __name__ == "__main__":
    main()
