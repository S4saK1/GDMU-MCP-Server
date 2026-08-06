"""Generate the what_if_v1 benchmark cases (Epic 5.3 / ADR-0028).

Deterministic: fixed course lists, no randomness. Re-run to regenerate:

    python validation/benchmarks/what_if_v1/generate_cases.py

Writes:
    validation/benchmarks/what_if_v1/cases/case_01.json .. case_10.json
    validation/benchmarks/what_if_v1/manifest.json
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
    """198 credits: 实习 40 + 毕业论文 8 + 150 filler -> PASS."""
    courses = [
        _course("毕业实习", 40.0),
        _course("毕业论文（设计）", 8.0),
    ]
    courses.extend(_course(name, credits) for name, credits in FILLER)
    return {"student_id": "S2023001", "courses": courses}


def _without(transcript: dict, *names: str) -> dict:
    out = json.loads(json.dumps(transcript, ensure_ascii=False))
    out["courses"] = [c for c in out["courses"] if c["course_name"] not in names]
    return out


def _with_course(transcript: dict, course: dict) -> dict:
    out = json.loads(json.dumps(transcript, ensure_ascii=False))
    out["courses"].append(course)
    return out


def _case(case_id: str, name: str, description: str, transcript: dict,
          operations: list, status_change: list) -> dict:
    return {
        "id": case_id,
        "name": name,
        "description": description,
        "transcript": transcript,
        "scenario": {
            "description": description,
            "operations": operations,
        },
        "expect": {
            "status_change": status_change,
        },
    }


def _cases() -> list[dict]:
    t_pass = _base_transcript()

    t_missing_5 = _without(t_pass, "公共基础课H")  # 183 -> FAIL
    t_gap_30 = _without(t_pass, "公共基础课G", "公共基础课H")  # 168 -> FAIL
    t_missing_1 = _without(t_pass, "公共基础课H")  # 183 -> FAIL
    t_thesis_failed = _with_course(
        _without(t_pass, "毕业论文（设计）"),
        _course("毕业论文（设计）", 8.0, grade=50.0, is_passed=False),
    )
    t_thesis_partial = _with_course(
        _without(t_pass, "毕业论文（设计）"),
        _course("毕业论文（设计）", 4.0, grade=85.0, is_passed=True),
    )

    return [
        _case(
            "what_if_case_01",
            "missing course -> add -> pass",
            "Before FAIL (183 credits); ADD 医学统计学 2 credits -> 185 -> PASS.",
            t_missing_5,
            [{"type": "ADD_COURSE", "course": "医学统计学", "credits": 2.0, "grade": 80.0}],
            ["FAIL", "PASS"],
        ),
        _case(
            "what_if_case_02",
            "remove internship -> fail",
            "Before PASS (198 credits); REMOVE 毕业实习 -> 实习 module 0 -> FAIL.",
            t_pass,
            [{"type": "REMOVE_COURSE", "course": "毕业实习"}],
            ["PASS", "FAIL"],
        ),
        _case(
            "what_if_case_03",
            "update grade failed -> passed",
            "Before FAIL (毕业论文 not passed); UPDATE is_passed=True -> PASS.",
            t_thesis_failed,
            [{"type": "UPDATE_COURSE_STATUS", "course": "毕业论文（设计）", "is_passed": True, "grade": 85.0}],
            ["FAIL", "PASS"],
        ),
        _case(
            "what_if_case_04",
            "update grade passed -> failed",
            "Before PASS; UPDATE 公共基础课A is_passed=False -> 178 credits -> FAIL.",
            t_pass,
            [{"type": "UPDATE_COURSE_STATUS", "course": "公共基础课A", "is_passed": False}],
            ["PASS", "FAIL"],
        ),
        _case(
            "what_if_case_05",
            "remove thesis -> fail",
            "Before PASS; REMOVE 毕业论文（设计） -> thesis module 0 -> FAIL.",
            t_pass,
            [{"type": "REMOVE_COURSE", "course": "毕业论文（设计）"}],
            ["PASS", "FAIL"],
        ),
        _case(
            "what_if_case_06",
            "large credit add closes gap",
            "Before FAIL (168 credits); ADD 医学统计学 30 credits -> 198 -> PASS.",
            t_gap_30,
            [{"type": "ADD_COURSE", "course": "医学统计学", "credits": 30.0, "grade": 80.0}],
            ["FAIL", "PASS"],
        ),
        _case(
            "what_if_case_07",
            "remove multiple courses -> fail",
            "Before PASS; REMOVE 公共基础课A + 公共基础课B -> 158 credits -> FAIL.",
            t_pass,
            [
                {"type": "REMOVE_COURSE", "course": "公共基础课A"},
                {"type": "REMOVE_COURSE", "course": "公共基础课B"},
            ],
            ["PASS", "FAIL"],
        ),
        _case(
            "what_if_case_08",
            "insufficient add keeps fail",
            "Before FAIL (183 credits); ADD only 1 credit -> 184 -> still FAIL.",
            t_missing_1,
            [{"type": "ADD_COURSE", "course": "医学统计学", "credits": 1.0, "grade": 80.0}],
            ["FAIL", "FAIL"],
        ),
        _case(
            "what_if_case_09",
            "mixed remove + add keeps fail",
            "Before PASS; REMOVE 毕业实习 + ADD 30 credits -> internship broken -> FAIL.",
            t_pass,
            [
                {"type": "REMOVE_COURSE", "course": "毕业实习"},
                {"type": "ADD_COURSE", "course": "医学统计学", "credits": 30.0, "grade": 80.0},
            ],
            ["PASS", "FAIL"],
        ),
        _case(
            "what_if_case_10",
            "update thesis credits -> pass",
            "Before FAIL (毕业论文 4 credits < 8); UPDATE credits=8 -> PASS.",
            t_thesis_partial,
            [{"type": "UPDATE_COURSE_STATUS", "course": "毕业论文（设计）", "credits": 8.0}],
            ["FAIL", "PASS"],
        ),
    ]


def _write_manifest(cases: list[dict]) -> None:
    manifest = {
        "benchmark_id": "what-if-v1",
        "benchmark_version": "5.3.0",
        "benchmark_hash": "",
        "ade_version": "Stage 5.3",
        "dataset_version": "2026.08.001",
        "rules_version": "what_if_v1-rules-v1",
        "program_version": "nursing_2023-v1",
        "program_id": "nursing_2023",
        "rules_file": str(HERE / "rules.json"),
        "case_count": len(cases),
        "case_ids": [c["id"] for c in cases],
        "pipeline_version": "5.3.0",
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
