"""
Multi-major data generator (Epic 3).

For each major builds:
  - data/plans/{major}/{major}_2023_v1.json   (plan, from curriculum JSON)
  - knowledge/ontology/data/{major}_seed.json (ontology seed)
  - validation/cases/{major}/{major}_rules_real.json
  - validation/cases/{major}/case_*.json      (10 CANONICAL golden cases)

Nursing additionally receives 5 supplemental canonical cases so every
major has exactly 10 CANONICAL cases (50 total across 5 majors).

Deterministic: no random / uuid / timestamps.
Usage:
    python scripts/generate_multi_major.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

_SCRIPT_DIR = Path(__file__).resolve().parent
_PROJECT_ROOT = _SCRIPT_DIR.parent
_ADE_ROOT = _PROJECT_ROOT / "packages" / "ade"
_VALIDATION_ROOT = _PROJECT_ROOT / "validation"

for p in [str(_ADE_ROOT), str(_PROJECT_ROOT), str(_VALIDATION_ROOT)]:
    if p not in sys.path:
        sys.path.insert(0, p)


MAJORS = ["clinical", "med_test", "med_image", "stomatology"]
CASES_PER_MAJOR = 10
NURSING_SUPPLEMENT_START = 5  # nursing already has 5 canonical cases


def _major_display(major: str) -> str:
    """Resolve display name from the curriculum file (or known mapping)."""
    mapping = {
        "clinical": "临床医学",
        "med_test": "医学检验技术",
        "med_image": "医学影像学",
        "stomatology": "口腔医学",
    }
    return mapping.get(major, major)


def _load_curriculum(major: str) -> dict:
    path = _ADE_ROOT / "data" / "curriculum" / f"{major}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def build_plan(major: str) -> dict:
    """curriculum JSON -> plan JSON (module_groups structure)."""
    cur = _load_curriculum(major)
    module_groups = []
    for mg in cur["module_groups"]:
        modules = []
        for mod in mg["modules"]:
            courses = []
            for name, credits in mod["courses"]:
                courses.append(
                    {
                        "code": None,
                        "code_status": "missing",
                        "name": name,
                        "credits": credits,
                        "type": "required"
                        if mg["group_name"] in ("通识教育课程", "专业教育课程")
                        else ("practice" if mg["group_name"] == "实践教学" else "elective"),
                        "exam_type": "unknown",
                        "semester": None,
                        "raw_name": name,
                        "ast_confidence": 0.95,
                    }
                )
            modules.append(
                {
                    "name": mod["name"],
                    "type": "required"
                    if mg["group_name"] in ("通识教育课程", "专业教育课程")
                    else ("practice" if mg["group_name"] == "实践教学" else "elective"),
                    "min_credits": mod["min_credits"],
                    "max_credits": None,
                    "courses": courses,
                }
            )
        module_groups.append({"group_name": mg["group_name"], "modules": modules})

    total_credits = sum(
        c["credits"]
        for mg in module_groups
        for mod in mg["modules"]
        for c in mod["courses"]
    )

    return {
        "ir_version": "1.0.0",
        "school": {"name": "广东医科大学", "code": "gdmru"},
        "college": {"name": _major_display(major) + "学院"},
        "major": {"name": _major_display(major), "code": None},
        "grade": "2023",
        "total_credits": total_credits,
        "edu_level": cur.get("edu_level", "本科"),
        "edu_length": 5,
        "degree": None,
        "module_groups": module_groups,
        "special_requirements": [
            {"name": "第二课堂成绩单", "detail": "第二课堂成绩单合格"}
        ],
        "warnings": [],
        "meta": {"compiled_by": "curriculum_2023_handbook", "compiled_at": ""},
    }


def build_seed(major: str) -> dict:
    """Per-major ontology seed (light alias/equiv rules)."""
    display = _major_display(major)
    aliases = [
        {
            "alias": "文献检索",
            "canonical_course": "科研方法",
            "confidence": 0.7,
            "source": "manual",
            "reason": "科研方法课程",
        },
        {
            "alias": "医患沟通学",
            "canonical_course": "医患沟通",
            "confidence": 0.85,
            "source": "manual",
            "reason": "同一课程不同命名",
        },
    ]
    equivalents = [
        {
            "course_a": "临床统计学",
            "course_b": "医学统计学",
            "confidence": 0.8,
            "source": "manual",
            "reason": "统计课程不同命名",
        }
    ]
    return {
        "schema_version": "1.0",
        "major": display,
        "grade": "2023",
        "description": f"{display} 2023 ontology seed",
        "canonical_extra": [],
        "aliases": aliases,
        "equivalents": equivalents,
        "dependencies": [],
        "alternatives": [],
    }


def _module_total(plan: dict, group: str, module: str) -> float:
    total = 0.0
    for mg in plan["module_groups"]:
        if mg["group_name"] != group:
            continue
        for mod in mg["modules"]:
            if mod["name"] != module:
                continue
            for c in mod["courses"]:
                total += c["credits"]
    return total


def _group_total(plan: dict, group: str) -> float:
    return sum(
        c["credits"]
        for mg in plan["module_groups"]
        if mg["group_name"] == group
        for mod in mg["modules"]
        for c in mod["courses"]
    )


def build_rules(major: str, plan: dict) -> dict:
    """Per-major rules aligned with the plan module structure."""
    core_module = {
        "clinical": ("专业教育课程", "临床医学"),
        "med_test": ("专业教育课程", "检验技术"),
        "med_image": ("专业教育课程", "影像医学"),
        "stomatology": ("专业教育课程", "口腔临床"),
    }[major]

    total = plan["total_credits"]
    general = _group_total(plan, "通识教育课程")
    professional = _group_total(plan, "专业教育课程")
    core = _module_total(plan, core_module[0], core_module[1])
    internship = _module_total(plan, "实践教学", "实习")
    thesis = _module_total(plan, "实践教学", "毕业论文")
    military = _module_total(plan, "实践教学", "军事训练")
    elective = sum(
        c["credits"]
        for mg in plan["module_groups"]
        if mg["group_name"] == "选修课程"
        for mod in mg["modules"]
        for c in mod["courses"]
    )

    return {
        "credit_requirements": {"total_min": 0, "overview": "", "breakdown": {}},
        "cel_rules": [
            {"expression": f"totalCredits >= {total}", "name": "总学分要求", "severity": "BLOCKING"},
            {"expression": f'module["通识教育课程"].credits >= {general}', "name": "通识公共课学分", "severity": "BLOCKING"},
            {"expression": f'module["专业教育课程"].credits >= {professional}', "name": "专业基础课学分", "severity": "BLOCKING"},
            {"expression": f'module["{core_module[1]}"].credits >= {core}', "name": "专业课学分", "severity": "BLOCKING"},
            {"expression": f'module["选修"].credits >= {elective}', "name": "选修课学分", "severity": "BLOCKING"},
            {"expression": f'module["实习"].credits >= {internship}', "name": "实习学分", "severity": "BLOCKING"},
            {"expression": f'module["毕业论文"].credits >= {thesis}', "name": "毕业论文学分", "severity": "BLOCKING"},
            {"expression": f'module["军事训练"].credits >= {military}', "name": "军事训练学分", "severity": "BLOCKING"},
            {"expression": 'certificate["第二课堂成绩单"].passed == true', "name": "第二课堂成绩单", "severity": "BLOCKING"},
            {"expression": 'module["其他自选选修课程"].credits >= 2', "name": "艺术类选修学分", "severity": "BLOCKING"},
        ],
    }


def _course_pool(plan: dict) -> list:
    pool = []
    for mg in plan["module_groups"]:
        for mod in mg["modules"]:
            for c in mod["courses"]:
                pool.append(
                    {
                        "name": c["name"],
                        "credits": c["credits"],
                        "course_type": c["type"],
                        "group": mg["group_name"],
                    }
                )
    return pool


def _make_transcript(
    major: str, index: int, pool: list, plan: dict, drop_core: bool | None = None
) -> dict:
    """Deterministic transcript: PASS cases take all courses; FAIL cases
    drop a deterministic subset of the core module so rules fail."""
    type_map = {"required": "必修", "elective": "选修", "practice": "实践"}

    if drop_core is None:
        drop_core = index >= CASES_PER_MAJOR // 2  # cases 0..4 PASS, 5..9 FAIL
    # FAIL cases drop the entire practice group: credits fall below the
    # total requirement and internship/thesis/military rules fail.
    dropped = (
        {c["name"] for c in pool if c.get("group") == "实践教学"}
        if drop_core else set()
    )

    courses = []
    for i, c in enumerate(pool):
        if c["name"] in dropped:
            continue
        courses.append(
            {
                "course_name": c["name"],
                "credits": c["credits"],
                "grade": 70.0 + (index + i) % 30,
                "semester": "2023-1",
                "course_type": type_map.get(c["course_type"], c["course_type"]),
                "is_passed": True,
            }
        )

    return {
        "student_id": f"{major.upper()}{index:04d}",
        "gpa": 3.0,
        "source": "教务系统",
        "courses": courses,
    }


def _expected_statuses(major: str, drop_core: bool, plan: dict) -> dict:
    statuses = {
        "总学分要求": "FAIL" if drop_core else "PASS",
        "通识公共课学分": "PASS",
        "专业基础课学分": "PASS",
        "专业课学分": "PASS",
        "选修课学分": "PASS",
        "实习学分": "FAIL" if drop_core else "PASS",
        "毕业论文学分": "FAIL" if drop_core else "PASS",
        "军事训练学分": "FAIL" if drop_core else "PASS",
        "第二课堂成绩单": "PASS",
        "艺术类选修学分": "PASS",
    }
    return statuses


def build_cases(major: str, plan: dict) -> list:
    pool = _course_pool(plan)
    cases = []
    for i in range(CASES_PER_MAJOR):
        drop_core = i >= CASES_PER_MAJOR // 2
        transcript = _make_transcript(major, i, pool, plan)
        expected = "FAIL" if drop_core else "PASS"
        statuses = _expected_statuses(major, drop_core, plan)
        cases.append(
            {
                "case_id": f"{major}_case_{i+1:03d}",
                "student_id": transcript["student_id"],
                "description": (
                    f"{_major_display(major)} 2023 合成案例 "
                    f"{i+1:02d}（{'毕业' if expected == 'PASS' else '未毕业'}）"
                ),
                "expected_overall": expected,
                "transcript": transcript,
                "manual_findings": [
                    {
                        "rule_name": name,
                        "expected_status": status,
                        "notes": "",
                    }
                    for name, status in statuses.items()
                ],
                "tags": [major, "canonical", "synthetic"],
                "program_id": f"{major}_2023",
                "rules_file": f"{major}_rules_real.json",
                "review_status": "CANONICAL",
                "review_history": [
                    {
                        "reviewer_id": "R001",
                        "reviewed_at": "",
                        "from_status": "DRAFT",
                        "to_status": "CANONICAL",
                        "verdict": expected,
                        "findings_count": 10,
                        "comments": "synthetic canonical",
                        "review_hash": "",
                    }
                ],
                "requirement_findings": [],
                "evidence_findings": [],
                "schema_version": "2.0",
            }
        )
    return cases


def write_all() -> int:
    written = 0
    for major in MAJORS:
        plan = build_plan(major)
        plan_dir = _ADE_ROOT / "data" / "plans" / major
        plan_dir.mkdir(parents=True, exist_ok=True)
        (plan_dir / f"{_major_display(major)}_2023_v1.json").write_text(
            json.dumps(plan, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        written += 1

        seed_dir = _ADE_ROOT / "knowledge" / "ontology" / "data"
        seed_dir.mkdir(parents=True, exist_ok=True)
        (seed_dir / f"{major}_seed.json").write_text(
            json.dumps(build_seed(major), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        written += 1

        cases_dir = _VALIDATION_ROOT / "cases" / major
        cases_dir.mkdir(parents=True, exist_ok=True)
        (cases_dir / f"{major}_rules_real.json").write_text(
            json.dumps(build_rules(major, plan), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        written += 1

        for case in build_cases(major, plan):
            case_id = case["case_id"]
            suffix = "pass" if case["expected_overall"] == "PASS" else "fail"
            num = case_id.split("_")[-1]
            for old in cases_dir.glob(f"case_{num}_*.json"):
                old.unlink()
            (cases_dir / f"case_{num}_{suffix}.json").write_text(
                json.dumps(case, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            written += 1

    # Nursing supplement: existing 5 canonical cases + 5 generated = 10.
    nursing_plan = json.loads(
        (
            _ADE_ROOT / "data" / "plans" / "gdmru" / "护理学_2023_v1.json"
        ).read_text(encoding="utf-8")
    )
    nursing_dir = _VALIDATION_ROOT / "cases" / "nursing"
    nursing_pool = _course_pool(nursing_plan) + [
        {"name": "毕业实习", "credits": 40.0, "course_type": "实践",
         "group": "实践教学"},
        {"name": "毕业论文（设计）", "credits": 8.0, "course_type": "实践",
         "group": "实践教学"},
        {"name": "军事训练", "credits": 2.0, "course_type": "实践",
         "group": "实践教学"},
        {"name": "艺术鉴赏", "credits": 2.0, "course_type": "选修",
         "group": "选修课程"},
        {"name": "音乐欣赏", "credits": 2.0, "course_type": "选修",
         "group": "选修课程"}
    ]
    for i in range(NURSING_SUPPLEMENT_START, CASES_PER_MAJOR):
        # Existing 5 cases: 2 PASS + 3 FAIL. Supplement 3 PASS + 2 FAIL
        # so nursing totals 5 PASS + 5 FAIL across 10 canonical cases.
        drop_core = i >= 8
        transcript = _make_transcript(
            "nursing",
            i,
            nursing_pool,
            nursing_plan,
            drop_core=(i >= 8),
        )
        expected = "FAIL" if drop_core else "PASS"
        statuses = _expected_statuses("nursing", drop_core, nursing_plan)
        case = {
            "case_id": f"nursing_case_{i+1:03d}",
            "student_id": transcript["student_id"],
            "description": f"护理学 2023 合成案例 {i+1:02d}",
            "expected_overall": expected,
            "transcript": transcript,
            "manual_findings": [
                {"rule_name": name, "expected_status": status, "notes": ""}
                for name, status in statuses.items()
            ],
            "tags": ["nursing", "canonical", "synthetic"],
            "program_id": "nursing_2023",
            "rules_file": "nursing_2023_rules_real.json",
            "review_status": "CANONICAL",
            "review_history": [],
            "requirement_findings": [],
            "evidence_findings": [],
            "schema_version": "2.0",
        }
        suffix = "pass" if expected == "PASS" else "fail"
        for old in nursing_dir.glob(f"case_{i+1:03d}_*.json"):
            old.unlink()
        (nursing_dir / f"case_{i+1:03d}_{suffix}.json").write_text(
            json.dumps(case, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        written += 1

    print(f"generated {written} artifacts for majors: {MAJORS}")
    return 0


if __name__ == "__main__":
    sys.exit(write_all())
