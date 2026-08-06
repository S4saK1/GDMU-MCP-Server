"""Generate the planner_v1 benchmark cases (Epic 5.4 / ADR-0029).

Deterministic: fixed course lists, no randomness. Re-run to regenerate:

    python validation/benchmarks/planner_v1/generate_cases.py

Writes:
    validation/benchmarks/planner_v1/cases/case_01.json .. case_10.json
    validation/benchmarks/planner_v1/manifest.json
"""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
CASES_DIR = HERE / "cases"
MANIFEST_PATH = HERE / "manifest.json"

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


def _base_transcript() -> dict:
    """201 credits: 实习 40 + 毕业论文 8 + 公共卫生 3 + 150 filler -> PASS."""
    courses = [
        _course("毕业实习", 40.0),
        _course("毕业论文（设计）", 8.0),
        _course("医学统计学", 3.0),
    ]
    courses.extend(_course(name, credits) for name, credits in FILLER)
    return {"student_id": "S2023001", "courses": courses}


def _without(transcript: dict, *names: str) -> dict:
    out = json.loads(json.dumps(transcript, ensure_ascii=False))
    out["courses"] = [c for c in out["courses"] if c["course_name"] not in names]
    return out


def _failed(transcript: dict, name: str, grade: float = 50.0) -> dict:
    out = json.loads(json.dumps(transcript, ensure_ascii=False))
    for course in out["courses"]:
        if course["course_name"] == name:
            course["grade"] = grade
            course["is_passed"] = False
    return out


def _case(case_id: str, name: str, description: str, transcript: dict,
          expect: dict, constraints: list | None = None) -> dict:
    return {
        "id": case_id,
        "name": name,
        "description": description,
        "transcript": transcript,
        "goal": {
            "target_status": "PASS",
            "deadline": "2027_spring",
            "constraints": constraints or [],
        },
        "expect": expect,
    }


def _cases() -> list[dict]:
    t_pass = _base_transcript()

    return [
        _case(
            "planner_case_01",
            "missing one course -> add -> pass",
            "Before FAIL (181 credits); planner adds the missing course credits -> PASS.",
            _without(t_pass, "公共基础课A"),
            {"feasible": True, "top_plan_status": "PASS", "max_actions": 1},
        ),
        _case(
            "planner_case_02",
            "missing multiple modules -> 3 actions -> pass",
            "Before FAIL + HIGH risk (118 credits); planner schedules internship, adds thesis and credits -> PASS.",
            _without(t_pass, "毕业实习", "毕业论文（设计）", "公共基础课A", "公共基础课H"),
            {"feasible": True, "top_plan_status": "PASS", "max_actions": 3},
        ),
        _case(
            "planner_case_03",
            "no feasible plan within constraints",
            "Four gaps remain but goal allows at most 3 actions -> NO_FEASIBLE_PLAN.",
            _without(t_pass, "毕业实习", "毕业论文（设计）", "医学统计学", "公共基础课A", "公共基础课H"),
            {"feasible": False, "outcome": "NO_FEASIBLE_PLAN"},
            constraints=["max_actions:3"],
        ),
        _case(
            "planner_case_04",
            "missing thesis only -> add -> pass",
            "Before FAIL (毕业论文 missing); planner adds 毕业论文（设计） -> PASS.",
            _without(t_pass, "毕业论文（设计）"),
            {"feasible": True, "top_plan_status": "PASS", "max_actions": 1},
        ),
        _case(
            "planner_case_05",
            "missing internship only -> schedule -> pass",
            "Before FAIL (实习 missing); planner schedules 毕业实习 -> PASS.",
            _without(t_pass, "毕业实习"),
            {"feasible": True, "top_plan_status": "PASS", "max_actions": 1},
        ),
        _case(
            "planner_case_06",
            "failed course -> retake -> pass",
            "Before FAIL (公共基础课A failed); planner retakes it -> PASS.",
            _failed(t_pass, "公共基础课A"),
            {"feasible": True, "top_plan_status": "PASS", "max_actions": 2},
        ),
        _case(
            "planner_case_07",
            "missing module course -> add mapped course -> pass",
            "Before FAIL (公共卫生 missing); planner adds 医学统计学 -> PASS.",
            _without(t_pass, "医学统计学"),
            {"feasible": True, "top_plan_status": "PASS", "max_actions": 1},
        ),
        _case(
            "planner_case_08",
            "credit gap -> add -> pass",
            "Before FAIL (171 credits); planner adds missing-course credits -> PASS.",
            _without(t_pass, "公共基础课G", "公共基础课H"),
            {"feasible": True, "top_plan_status": "PASS", "max_actions": 1},
        ),
        _case(
            "planner_case_09",
            "missing internship + thesis -> 2 actions -> pass",
            "Before FAIL; planner schedules internship and adds thesis -> PASS.",
            _without(t_pass, "毕业实习", "毕业论文（设计）"),
            {"feasible": True, "top_plan_status": "PASS", "max_actions": 2},
        ),
        _case(
            "planner_case_10",
            "sparse transcript -> 4 actions -> pass",
            "Before FAIL with 5 credits; planner closes all four gaps -> PASS.",
            {"student_id": "S2023001", "courses": [_course("公共基础课A", 5.0)]},
            {"feasible": True, "top_plan_status": "PASS", "max_actions": 4},
        ),
    ]


def _write_manifest(cases: list[dict]) -> None:
    manifest = {
        "benchmark_id": "planner-v1",
        "benchmark_version": "5.4.0",
        "benchmark_hash": "",
        "ade_version": "Stage 5.4",
        "dataset_version": "2026.08.001",
        "rules_version": "planner_v1-rules-v1",
        "program_version": "nursing_2023-v1",
        "program_id": "nursing_2023",
        "rules_file": str(HERE / "rules.json"),
        "case_count": len(cases),
        "case_ids": [c["id"] for c in cases],
        "pipeline_version": "5.4.0",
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
