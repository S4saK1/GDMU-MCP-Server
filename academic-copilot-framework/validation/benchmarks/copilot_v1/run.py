"""Copilot benchmark runner (Stage 5.5 / ADR-0030).

Runs every case under validation/benchmarks/copilot_v1/cases through the
AcademicCopilot service and writes:

    metrics.json         per-case intent + decision + response_hash
    report.md            human-readable summary
    response_hashes.txt  sorted response hashes (replay artifact)

Usage:
    python validation/benchmarks/copilot_v1/run.py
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
from copilot.intent import QueryIntent, build_query
from copilot.service import AcademicCopilot
from decision.services.matcher_service import OntologyMatcherService
from knowledge.builder import build_projection
from knowledge.ontology.repository import OntologyRepository
from knowledge.repository import KnowledgeRepository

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
    db = str(Path(tempfile.mkdtemp(prefix="copilot_")) / "kb.sqlite")
    build_projection(DATA_DIR, db_path=db)
    repo = KnowledgeRepository(db)
    plan = min(DATA_DIR.glob("*.json"))
    ontology = OntologyRepository.from_compiled_json(plan, SEED_PATH)
    matcher = OntologyMatcherService(ontology)
    return repo, matcher


def run_case(env, case: dict):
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
    response = copilot.answer(query, context)
    return response, context


def main() -> None:
    env = build_env()
    cases = load_cases()
    entries = []
    for case in cases:
        response, _ = run_case(env, case)
        entries.append(
            {
                "id": case["id"],
                "intent": response.type,
                "decision_status": response.decision.get("status", ""),
                "summary": response.summary,
                "evidence_count": len(response.evidence),
                "action_count": len(response.actions),
                "response_hash": response.response_hash,
            }
        )
    response_hashes = sorted(e["response_hash"] for e in entries)
    metrics = {
        "benchmark_id": "copilot-v1",
        "case_count": len(cases),
        "cases": entries,
    }
    (HERE / "metrics.json").write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (HERE / "response_hashes.txt").write_text(
        "\n".join(response_hashes) + "\n", encoding="utf-8"
    )

    lines = ["# Copilot Benchmark (copilot_v1)", ""]
    for case, entry in zip(cases, entries):
        lines.append(
            f"- {case['id']}: {entry['intent']} "
            f"status={entry['decision_status']} evidence={entry['evidence_count']} "
            f"hash={entry['response_hash'][:12]}"
        )
    (HERE / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"ran {len(cases)} cases, response_hashes={len(response_hashes)}")


if __name__ == "__main__":
    main()
