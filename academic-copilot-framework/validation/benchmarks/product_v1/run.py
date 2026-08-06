"""Product E2E benchmark runner (Stage 5.6 / ADR-0031).

Runs every case under validation/benchmarks/product_v1/cases through the
full product flow (Application + Facade + API contract) and writes:

    metrics.json    per-case flow + intent + status + hash
    report.md       human-readable summary
    hashes.txt      sorted hashes (replay artifact)

Usage:
    python validation/benchmarks/product_v1/run.py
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
from api.contracts import request_from_dict, request_to_query, response_from_copilot
from application.academic_service import AcademicCopilotApplication
from application.facade import AcademicCopilotFacade
from copilot.intent import QueryIntent
from decision.services.matcher_service import OntologyMatcherService
from knowledge.builder import build_projection
from knowledge.ontology.repository import OntologyRepository
from knowledge.repository import KnowledgeRepository
from student.profile import StudentProfile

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
    db = str(Path(tempfile.mkdtemp(prefix="product_")) / "kb.sqlite")
    build_projection(DATA_DIR, db_path=db)
    repo = KnowledgeRepository(db)
    plan = min(DATA_DIR.glob("*.json"))
    ontology = OntologyRepository.from_compiled_json(plan, SEED_PATH)
    matcher = OntologyMatcherService(ontology)
    return repo, matcher


def run_case(env, case: dict) -> dict:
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
            "id": case["id"],
            "flow": "query",
            "intent": response.type,
            "status": response.decision.get("status", ""),
            "hash": response.response_hash,
            "evidence_count": len(response.evidence),
            "action_count": len(response.actions),
        }
    if flow["type"] == "what_if":
        result = application.simulate(profile, flow.get("parameters", {}))
        return {
            "id": case["id"],
            "flow": "what_if",
            "intent": flow["intent"],
            "status": result.projected_snapshot.status,
            "hash": result.simulation_hash,
            "evidence_count": len(result.diff.evidence_changes) + 1,
            "action_count": len(flow.get("parameters", {}).get("operations", [])),
        }
    if flow["type"] == "plan":
        goal = flow.get("parameters", {}).get("goal", {})
        result = application.generate_plan(profile, goal)
        return {
            "id": case["id"],
            "flow": "plan",
            "intent": flow["intent"],
            "status": result.outcome,
            "hash": result.plan_hash,
            "evidence_count": len(result.plans[0].evidence) if result.plans else 0,
            "action_count": len(result.plans[0].actions) if result.plans else 0,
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
            "id": case["id"],
            "flow": "contract",
            "intent": response.type,
            "status": api.status,
            "hash": api.hash,
            "evidence_count": len(api.evidence),
            "action_count": len(api.actions),
        }
    raise ValueError(f"unknown flow type: {flow['type']}")


def main() -> None:
    env = build_env()
    cases = load_cases()
    entries = [run_case(env, case) for case in cases]
    hashes = sorted(e["hash"] for e in entries)
    metrics = {
        "benchmark_id": "product-v1",
        "case_count": len(cases),
        "cases": entries,
    }
    (HERE / "metrics.json").write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (HERE / "hashes.txt").write_text("\n".join(hashes) + "\n", encoding="utf-8")

    lines = ["# Product Benchmark (product_v1)", ""]
    for case, entry in zip(cases, entries):
        lines.append(
            f"- {case['id']}: {entry['flow']} {entry['intent']} "
            f"status={entry['status']} hash={entry['hash'][:12]}"
        )
    (HERE / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"ran {len(cases)} product cases, hashes={len(hashes)}")


if __name__ == "__main__":
    main()
