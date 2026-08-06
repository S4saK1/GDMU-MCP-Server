"""
RC-4 Demo Dataset generator.

Produces demo/students/{alice,bob,charlie}.json and demo/majors/*.json.
Students are deterministic, PII-free, and ready to load (no import step).

Run:  python scripts/generate_demo.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

_SCRIPT = Path(__file__).resolve()
_PROJECT_ROOT = _SCRIPT.parent.parent
_ADE_ROOT = _PROJECT_ROOT / "packages" / "ade"

for p in [str(_ADE_ROOT), str(_PROJECT_ROOT)]:
    if p not in sys.path:
        sys.path.insert(0, p)


DEMO_ROOT = _PROJECT_ROOT / "demo"


def _plan_courses(plan: dict) -> list:
    type_map = {"required": "必修", "elective": "选修", "practice": "实践"}
    courses = []
    for mg in plan.get("module_groups", []):
        for mod in mg.get("modules", []):
            for c in mod.get("courses", []):
                courses.append(
                    {
                        "course_name": c["name"],
                        "credits": c["credits"],
                        "grade": 75.0 + len(courses) % 25,
                        "semester": "2023-1",
                        "course_type": type_map.get(c.get("type", ""), c.get("type", "")),
                        "is_passed": True,
                    }
                )
    return courses


def _nursing_plan() -> dict:
    files = sorted((_ADE_ROOT / "data" / "plans" / "gdmru").glob("*.json"))
    return json.loads(files[0].read_text(encoding="utf-8"))


def _clinical_plan() -> dict:
    files = sorted((_ADE_ROOT / "data" / "plans" / "clinical").glob("*.json"))
    return json.loads(files[0].read_text(encoding="utf-8"))


def _student(student_id: str, major: str, grade: str, courses: list) -> dict:
    return {
        "student_id": student_id,
        "major": major,
        "grade": grade,
        "courses": courses,
    }


def build_students() -> dict:
    nursing = _nursing_plan()
    clinical = _clinical_plan()
    nursing_courses = _plan_courses(nursing)
    clinical_courses = _plan_courses(clinical)

    # Alice: on the edge - missing the last 0.5 credits.
    alice_courses = []
    for i, c in enumerate(nursing_courses):
        if i == 7:  # drop one 2.5-credit course
            continue
        alice_courses.append(c)
    alice = _student("demo-alice-001", "nursing", "2023", alice_courses)

    # Bob: at risk - missing the entire clinical module.
    bob_courses = [
        c for i, c in enumerate(nursing_courses)
        if not (i >= 16 and i < 32)  # skip the 护理学 core block
    ]
    bob = _student("demo-bob-002", "nursing", "2023", bob_courses)

    # Charlie: recovering - missing internship only; a plan can fix it.
    charlie_courses = [
        c for c in clinical_courses
        if c["course_name"] not in ("毕业实习", "毕业论文（设计）")
    ]
    charlie = _student("demo-charlie-003", "clinical", "2023", charlie_courses)

    return {"alice.json": alice, "bob.json": bob, "charlie.json": charlie}


def build_majors() -> dict:
    majors = {}
    for major, plan in (
        ("nursing", _nursing_plan()),
        ("clinical", _clinical_plan()),
        ("med_image", None),
    ):
        if plan is None:
            files = sorted(
                (_ADE_ROOT / "data" / "plans" / major).glob("*.json")
            )
            plan = json.loads(files[0].read_text(encoding="utf-8"))
        majors[f"{major}.json"] = {
            "major": plan.get("major", {}).get("name", major),
            "grade": plan.get("grade", "2023"),
            "total_credits": plan.get("total_credits", 0),
            "course_count": sum(
                len(m.get("courses", []))
                for mg in plan.get("module_groups", [])
                for m in mg.get("modules", [])
            ),
        }
    return majors


def write_all() -> int:
    students_dir = DEMO_ROOT / "students"
    majors_dir = DEMO_ROOT / "majors"
    students_dir.mkdir(parents=True, exist_ok=True)
    majors_dir.mkdir(parents=True, exist_ok=True)

    for name, data in build_students().items():
        (students_dir / name).write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    for name, data in build_majors().items():
        (majors_dir / name).write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    print("demo dataset written:", students_dir, majors_dir)
    return 0


if __name__ == "__main__":
    sys.exit(write_all())
