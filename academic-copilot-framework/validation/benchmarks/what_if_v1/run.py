"""What-if benchmark runner (Epic 5.3 / ADR-0028).

Runs every case under validation/benchmarks/what_if_v1/cases through the
WhatIfSimulator against the real nursing knowledge projection and writes:

    metrics.json        per-case status_change + simulation_hash
    report.md           human-readable summary
    replay_hash.txt     single replay hash over all case hashes

Usage:
    python validation/benchmarks/what_if_v1/run.py
"""

from __future__ import annotations

import hashlib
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
from simulation.scenario import add_course, build_scenario, remove_course, update_course_status
from simulation.simulator import SimulationContext, WhatIfSimulator

HERE = _FILE.parent
CASES_DIR = HERE / "cases"
RULES_JSON = HERE / "rules.json"
MANIFEST_PATH = HERE / "manifest.json"
DATA_DIR = _ADE_ROOT / "data" / "plans" / "gdmru"
SEED_PATH = _ADE_ROOT / "knowledge" / "ontology" / "data" / "nursing_seed.json"


def operation_from_dict(op: dict):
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


def scenario_from_case(snapshot_id: str, case: dict):
    operations = [operation_from_dict(op) for op in case["scenario"]["operations"]]
    return build_scenario(
        snapshot_id,
        operations,
        description=case["scenario"].get("description", ""),
    )


def load_cases() -> list[dict]:
    cases = []
    for path in sorted(CASES_DIR.glob("case_*.json")):
        cases.append(json.loads(path.read_text(encoding="utf-8")))
    return cases


def build_env():
    db = str(Path(tempfile.mkdtemp(prefix="what_if_")) / "kb.sqlite")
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
    scenario = scenario_from_case(snapshot.snapshot_id, case)
    result = simulator.simulate(snapshot, scenario)
    return result, snapshot


def replay_hash(results) -> str:
    seed = "|".join(sorted(r.simulation_hash for r, _ in results))
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()


def main() -> None:
    env = build_env()
    cases = load_cases()
    results = [run_case(env, case) for case in cases]
    overall_hash = replay_hash(results)

    metrics = {
        "benchmark_id": "what-if-v1",
        "case_count": len(cases),
        "passed": sum(1 for r, _ in results if r.projected_snapshot.status == "PASS"),
        "failed": sum(1 for r, _ in results if r.projected_snapshot.status == "FAIL"),
        "cases": [
            {
                "id": r.scenario.scenario_id,
                "status_change": list(r.diff.status_change),
                "risk_change": [
                    r.base_risk.risk_level.value,
                    r.projected_risk.risk_level.value,
                ],
                "simulation_hash": r.simulation_hash,
            }
            for r, _ in results
        ],
        "replay_hash": overall_hash,
    }
    (HERE / "metrics.json").write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (HERE / "replay_hash.txt").write_text(overall_hash + "\n", encoding="utf-8")

    lines = ["# What-if Benchmark (what_if_v1)", ""]
    for case, (result, _) in zip(cases, results):
        lines.append(
            f"- {case['id']}: {result.diff.status_change[0]} -> "
            f"{result.diff.status_change[1]} (replay {result.simulation_hash[:12]})"
        )
    lines.append("")
    lines.append(f"Replay hash: {overall_hash}")
    (HERE / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"ran {len(cases)} cases, replay_hash={overall_hash}")


if __name__ == "__main__":
    main()
