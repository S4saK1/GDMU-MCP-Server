"""Program Semantic Parser — training_programs 原始 JSON → CurriculumModel（Commit 7.2 Step 2）。

分类规则**全部来自数据字段**（module_name / category / 课程名前缀结构标记），
禁止课程名硬编码；无法判断 → UNKNOWN。

结构标记（数据格式 token，非课程名）：
  - category/module 含「方向」→ TRACK
  - category/module 含「证书」→ CERTIFICATE
  - 课程名前缀「实践内容/专业实践」→ PRACTICE
  - 课程名前缀「专业方向课程」→ TRACK
  - module_name 含「必修」→ MANDATORY
  - module_name 含「选修」→ OPTIONAL
  - 其余 → UNKNOWN
"""

from __future__ import annotations

from typing import Any

from .model import CurriculumModel, CurriculumModule, ModuleType

# 数据格式占位行（小计/汇总行），非课程
_SKIP_PREFIXES = ("小计",)

_PRACTICE_PREFIXES = ("实践内容", "专业实践")
_TRACK_PREFIX = "专业方向课程"


def _classify(module_name: str, category: str, raw_name: str) -> ModuleType:
    """按数据字段分类（类别优先 → 名称结构标记 → 模块级）。"""
    mod_text = f"{module_name} {category}"
    if "方向" in mod_text:
        return ModuleType.TRACK
    if "证书" in mod_text:
        return ModuleType.CERTIFICATE
    if raw_name.startswith(_TRACK_PREFIX):
        return ModuleType.TRACK
    if raw_name.startswith(_PRACTICE_PREFIXES):
        return ModuleType.PRACTICE
    if "必修" in module_name or "required" in module_name.lower():
        return ModuleType.MANDATORY
    if "选修" in module_name or "elective" in module_name.lower():
        return ModuleType.OPTIONAL
    return ModuleType.UNKNOWN


def parse_curriculum(program_json: dict) -> CurriculumModel:
    """training_programs 原始 JSON → CurriculumModel。

    按语义模块聚合课程（模块名 = category，类别为空时回退 module_name）。
    """
    major = str(program_json.get("major", "") or "")
    grade = str(program_json.get("grade", "") or "")
    total = float(program_json.get("total_required_credits", 0.0) or 0.0)

    # 语义模块累积器：按 (category × type) 分组，同一 category 不同类型互不覆盖
    modules: dict[tuple, dict] = {}

    def _acc(category: str, module_name: str, mtype: ModuleType) -> dict:
        key = (category or module_name, mtype)
        if key not in modules:
            modules[key] = {
                "name": category or module_name,
                "category": module_name,
                "type": mtype,
                "required": 0.0,
                "courses": [],
                "listed": 0.0,
            }
        return modules[key]

    for src_module in program_json.get("modules", []):
        module_name = str(src_module.get("module_name", "") or "")
        required = float(src_module.get("required_credits") or 0.0)
        for course in src_module.get("courses", []):
            raw_name = str(course.get("course_name", "") or "").strip()
            if not raw_name or raw_name.startswith(_SKIP_PREFIXES):
                continue
            category = str(course.get("category", "") or "")
            mtype = _classify(module_name, category, raw_name)
            acc = _acc(category, module_name, mtype)
            acc["courses"].append(raw_name)
            acc["listed"] += float(course.get("credits") or 0.0)
            # 声明要求：模块级 required（首个非零）
            if required and not acc["required"]:
                acc["required"] = required

    # 名称消歧：同一 category 出现多个 type 时追加 type 后缀（如 专业选修课（PRACTICE））
    name_counts: dict[str, int] = {}
    for acc in modules.values():
        name_counts[acc["name"]] = name_counts.get(acc["name"], 0) + 1
    for acc in modules.values():
        if name_counts[acc["name"]] > 1:
            acc["name"] = f"{acc['name']}（{acc['type'].value}）"

    result_modules = []
    for acc in modules.values():
        result_modules.append(
            CurriculumModule(
                name=acc["name"],
                category=acc["category"],
                module_type=acc["type"],
                required_credits=acc["required"],
                courses=tuple(sorted(set(acc["courses"]))),
                metadata={"listed_credits": round(acc["listed"], 2)},
            )
        )
    result_modules.sort(key=lambda m: (m.module_type.value, m.name))
    return CurriculumModel(
        major=major, grade=grade, total_credits=total, modules=tuple(result_modules)
    )
