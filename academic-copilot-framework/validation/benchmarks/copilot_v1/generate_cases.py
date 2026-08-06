"""Generate the copilot_v1 benchmark cases (Stage 5.5 / ADR-0030).

Deterministic: fixed course lists, no randomness. Re-run to regenerate:

    python validation/benchmarks/copilot_v1/generate_cases.py

Writes:
    validation/benchmarks/copilot_v1/cases/case_01.json .. case_10.json
    validation/benchmarks/copilot_v1/manifest.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CASES_DIR = HERE / "cases"
MANIFEST_PATH = HERE / "manifest.json"

_ADE_ROOT = HERE.parents[2] / "packages" / "ade"
if str(_ADE_ROOT) not in sys.path:
    sys.path.insert(0, str(_ADE_ROOT))

from knowledge.ontology.repository import OntologyRepository

PLAN_DIR = _ADE_ROOT / "data" / "plans" / "gdmru"
SEED_PATH = _ADE_ROOT / "knowledge" / "ontology" / "data" / "nursing_seed.json"

_MODULE_CREDITS = {
    "毕业实习": 40.0,
    "毕业论文（设计）": 8.0,
    "医学统计学": 3.0,
}

FILLER = [
    ("公共基础课A", 20.0),
    ("公共基础课B", 20.0),
    ("公共基础课C", 20.0),
    ("公共基础课D", 20.0),
    ("公共基础课E", 20.0),
    ("公共基础课F", 20.0),
    ("公共基础课G", 15.0),
    ("公共基础课H", 15.0),
]


def _course(name: str, credits: float, grade: float = 85.0, is_passed: bool = True) -> dict:
    return {
        "course_name": name,
        "credits": credits,
        "grade": grade,
        "is_passed": is_passed,
        "course_type": "必修",
    }


def _complete_transcript() -> dict:
    """All 61 ontology canonicals matched, module gates satisfied -> PASS + LOW risk."""
    plan = min(PLAN_DIR.glob("*.json"))
    ontology = OntologyRepository.from_compiled_json(plan, SEED_PATH)
    courses = [
        _course(name, _MODULE_CREDITS.get(name, 4.0))
        for name in ontology.canonical_names()
    ]
    return {"student_id": "S2023001", "courses": courses}


def _mid_transcript() -> dict:
    """Complete transcript minus 医学统计学 -> 公共卫生 module missing -> FAIL."""
    complete = _complete_transcript()
    courses = [c for c in complete["courses"] if "卫生统计学" not in c["course_name"]]
    return {"student_id": "S2023001", "courses": courses}


def _sparse_transcript() -> dict:
    """80 credits, missing internship/thesis/public-health -> FAIL + HIGH risk."""
    courses = [_course(name, credits) for name, credits in FILLER[:4]]
    return {"student_id": "S2023001", "courses": courses}


def _case(case_id: str, name: str, description: str, transcript: dict,
          query: dict, expect: dict) -> dict:
    return {
        "id": case_id,
        "name": name,
        "description": description,
        "major": "护理学",
        "grade": "2023",
        "transcript": transcript,
        "query": query,
        "expect": expect,
    }


def _cases() -> list[dict]:
    complete = _complete_transcript()
    mid = _mid_transcript()
    sparse = _sparse_transcript()
    return [
        _case(
            "copilot_case_01",
            "graduation query -> FAIL",
            "Sparse transcript; graduation status query returns FAIL with evidence.",
            sparse,
            {"text": "还能毕业吗？", "intent": "GRADUATION_STATUS", "parameters": {}},
            {"intent": "GRADUATION_STATUS", "decision_status": "FAIL",
             "evidence_min": 3, "facts_min": 2, "summary_contains": "无法毕业"},
        ),
        _case(
            "copilot_case_02",
            "risk explanation -> high risk reasons",
            "Sparse transcript; risk explanation returns at least three evidence reasons.",
            sparse,
            {"text": "为什么风险高？", "intent": "RISK_EXPLANATION", "parameters": {}},
            {"intent": "RISK_EXPLANATION", "facts_min": 3, "summary_contains": "高"},
        ),
        _case(
            "copilot_case_03",
            "what-if -> add 医学统计学 -> pass",
            "Mid transcript missing only 公共卫生; adding 医学统计学 passes.",
            mid,
            {
                "text": "补医学统计学会怎样？",
                "intent": "WHAT_IF_ANALYSIS",
                "parameters": {
                    "operations": [
                        {"type": "ADD_COURSE", "course": "医学统计学", "credits": 3.0, "grade": 85.0}
                    ]
                },
            },
            {"intent": "WHAT_IF_ANALYSIS", "decision_status": "PASS",
             "evidence_has_simulation": True},
        ),
        _case(
            "copilot_case_04",
            "recovery plan -> actions",
            "Sparse transcript; planner returns at least one recovery plan.",
            sparse,
            {"text": "我应该怎么办？", "intent": "RECOVERY_PLAN", "parameters": {}},
            {"intent": "RECOVERY_PLAN", "actions_min": 1},
        ),
        _case(
            "copilot_case_05",
            "progress summary",
            "Complete transcript; progress summary returns credits facts.",
            complete,
            {"text": "我现在进度如何？", "intent": "PROGRESS_SUMMARY", "parameters": {}},
            {"intent": "PROGRESS_SUMMARY", "facts_min": 3},
        ),
        _case(
            "copilot_case_06",
            "missing requirements",
            "Mid transcript; missing requirements lists gaps.",
            mid,
            {"text": "我还缺什么？", "intent": "MISSING_REQUIREMENTS", "parameters": {}},
            {"intent": "MISSING_REQUIREMENTS", "facts_min": 1},
        ),
        _case(
            "copilot_case_07",
            "graduation query -> PASS",
            "Complete transcript; graduation status query returns PASS.",
            complete,
            {"text": "我现在能毕业吗？", "intent": "GRADUATION_STATUS", "parameters": {}},
            {"intent": "GRADUATION_STATUS", "decision_status": "PASS",
             "summary_contains": "可以毕业"},
        ),
        _case(
            "copilot_case_08",
            "risk explanation -> low",
            "Complete transcript; risk explanation reports low risk.",
            complete,
            {"text": "风险高吗？", "intent": "RISK_EXPLANATION", "parameters": {}},
            {"intent": "RISK_EXPLANATION", "summary_contains": "低"},
        ),
        _case(
            "copilot_case_09",
            "what-if -> remove internship -> fail",
            "Complete transcript; removing internship breaks graduation.",
            complete,
            {
                "text": "删除毕业实习会怎样？",
                "intent": "WHAT_IF_ANALYSIS",
                "parameters": {
                    "operations": [{"type": "REMOVE_COURSE", "course": "毕业实习"}]
                },
            },
            {"intent": "WHAT_IF_ANALYSIS", "decision_status": "FAIL",
             "evidence_has_simulation": True},
        ),
        _case(
            "copilot_case_10",
            "recovery plan with deadline",
            "Sparse transcript with a 2027_spring deadline; planner returns a plan.",
            sparse,
            {
                "text": "明年春天前我应该怎么办？",
                "intent": "RECOVERY_PLAN",
                "parameters": {"deadline": "2027_spring"},
            },
            {"intent": "RECOVERY_PLAN", "actions_min": 1},
        ),
    ]


def _write_manifest(cases: list[dict]) -> None:
    manifest = {
        "benchmark_id": "copilot-v1",
        "benchmark_version": "5.5.0",
        "benchmark_hash": "",
        "ade_version": "Stage 5.5",
        "dataset_version": "2026.08.001",
        "rules_version": "copilot_v1-rules-v1",
        "program_version": "nursing_2023-v1",
        "program_id": "nursing_2023",
        "rules_file": str(HERE / "rules.json"),
        "case_count": len(cases),
        "case_ids": [c["id"] for c in cases],
        "pipeline_version": "5.5.0",
        "generated_at": "",
    }
    MANIFEST_PATH.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def main() -> None:
    CASES_DIR.mkdir(parents=True, exist_ok=True)
    cases = _cases()
    for index, case in enumerate(cases, start=1):
        path = CASES_DIR / f"case_{index:02d}.json"
        path.write_text(
            json.dumps(case, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    _write_manifest(cases)
    print(f"wrote {len(cases)} cases + manifest to {HERE}")


if __name__ == "__main__":
    main()
