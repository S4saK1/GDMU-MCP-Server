"""培养方案解析器 — 课程分类（Commit 7.1.1 Step 3）。

parse_program_requirement(plan_json)     — ADE plan JSON（module_groups 结构）
parse_training_program_requirement(json) — training_programs 源方案（含 category 级信息）

分类规则（纯结构，禁止硬编码课程名）：
  - 模块/类别含「方向」→ track
  - 模块/类别含「证书」→ certificate
  - 模块名含「必修」/ type=required → mandatory
  - 模块名含「选修」/ type=elective → optional
  - 无法分类 → unknown（如实记录，不猜测）

注意：ADE plan JSON 已扁平化（仅必修课/选修课两组），方向/证书信息在
源方案 category 中——两者分别解析，审计脚本对比展示差异。
"""

from __future__ import annotations

from typing import Any

from .model import GraduationRequirement


def _classify(*texts: str) -> str:
    """按结构关键词分类。"""
    joined = " ".join(t for t in texts if t)
    lower = joined.lower()
    if "方向" in joined or "track" in lower:
        return "track"
    if "证书" in joined or "certificate" in lower:
        return "certificate"
    if "必修" in joined or "required" in lower:
        return "mandatory"
    if "选修" in joined or "elective" in lower:
        return "optional"
    return "unknown"


def _buckets():
    return {
        "mandatory": [],
        "optional": [],
        "track": [],
        "certificate": [],
        "unknown": [],
    }


def _buckets_seen():
    return {k: set() for k in _buckets()}


def _assemble(required_credits: float, buckets: dict, per_course: dict,
              declared: dict, listed: dict) -> GraduationRequirement:
    """declared=模块声明要求学分；listed=课程清单学分合计（可能不一致，如实记录）。"""
    return GraduationRequirement(
        required_credits=float(required_credits or 0.0),
        mandatory_credits=float(declared.get("mandatory", 0.0) or 0.0),
        optional_credits=float(declared.get("optional", 0.0) or 0.0),
        mandatory_listed_credits=float(listed.get("mandatory", 0.0) or 0.0),
        optional_listed_credits=float(listed.get("optional", 0.0) or 0.0),
        mandatory_courses=tuple(sorted(buckets["mandatory"])),
        optional_courses=tuple(sorted(buckets["optional"])),
        track_courses=tuple(sorted(buckets["track"])),
        certificate_courses=tuple(sorted(buckets["certificate"])),
        unknown_courses=tuple(sorted(buckets["unknown"])),
    )


def parse_program_requirement(plan_json: dict) -> GraduationRequirement:
    """ADE plan JSON → GraduationRequirement（按 module_groups 结构分类）。"""
    buckets = _buckets()
    seen = _buckets_seen()
    per_course: dict[str, float] = {}
    declared: dict[str, float] = {}
    listed: dict[str, float] = {}
    for group in plan_json.get("module_groups", []):
        group_name = group.get("group_name", "")
        for module in group.get("modules", []):
            module_name = module.get("name", "")
            module_type = module.get("type", "")
            bucket = _classify(group_name, module_name, module_type)
            min_credits = float(module.get("min_credits") or 0.0)
            if bucket in ("mandatory", "optional") and min_credits:
                declared.setdefault(bucket, min_credits)
            for course in module.get("courses", []):
                name = str(course.get("name", "")).strip()
                if not name or name in seen[bucket]:
                    continue
                seen[bucket].add(name)
                buckets[bucket].append(name)
                per_course[name] = float(course.get("credits") or 0.0)
                listed[bucket] = listed.get(bucket, 0.0) + per_course[name]
    return _assemble(plan_json.get("total_credits", 0.0), buckets, per_course, declared, listed)


def parse_training_program_requirement(source_json: dict) -> GraduationRequirement:
    """training_programs 源方案 JSON → GraduationRequirement（含 category 级分类）。

    方向课程由 category「专业方向选修课」（含「方向」）识别——结构规则，非课程名硬编码。
    """
    buckets = _buckets()
    seen = _buckets_seen()
    per_course: dict[str, float] = {}
    declared: dict[str, float] = {}
    listed: dict[str, float] = {}
    for module in source_json.get("modules", []):
        module_name = module.get("module_name", "")
        required = float(module.get("required_credits") or 0.0)
        for course in module.get("courses", []):
            raw_name = str(course.get("course_name", "")).strip()
            if not raw_name:
                continue
            category = str(course.get("category", "") or "")
            bucket = _classify(module_name, category, raw_name)
            if bucket in ("mandatory", "optional") and required:
                declared.setdefault(bucket, required)
            if raw_name in seen[bucket]:
                continue
            seen[bucket].add(raw_name)
            buckets[bucket].append(raw_name)
            per_course[raw_name] = float(course.get("credits") or 0.0)
            listed[bucket] = listed.get(bucket, 0.0) + per_course[raw_name]
    return _assemble(
        source_json.get("total_required_credits", 0.0), buckets, per_course, declared, listed
    )
