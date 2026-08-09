"""培养方案解析器（Commit 12 / 12.1 Step 3 parser）。

parse_training_program()：培养方案 JSON → **CurriculumModel**（复用语义层模型）。

支持两种输入形态：
- 形态 A（教学大纲风格）：module_groups[].modules[]，type 可选，courses 为
  {name, credits} 对象或 [name, credits] 对；
- 形态 B（已编译 IR 风格）：ir_version + module_groups[].modules[]，
  courses 为 {name, credits, type, ...} 完整对象。

识别 MANDATORY / OPTIONAL / TRACK / PRACTICE / CERTIFICATE / UNKNOWN。
分类规则**全部来自数据字段**（显式 type / category / module 字段），
**禁止课程名硬编码**；无法判断 → UNKNOWN（保留在模型中作为信号）。

课程学分通过 CurriculumModule.metadata["course_credits"] 携带
（CurriculumModule.courses 为课程名元组，语义层口径）。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from academic_copilot.curriculum.model import CurriculumModule, CurriculumModel, ModuleType

# 显式 type 字段 → ModuleType（大小写/中英兼容映射）
_TYPE_ALIASES: dict[str, ModuleType] = {
    "mandatory": ModuleType.MANDATORY,
    "required": ModuleType.MANDATORY,
    "必修": ModuleType.MANDATORY,
    "optional": ModuleType.OPTIONAL,
    "elective": ModuleType.OPTIONAL,
    "选修": ModuleType.OPTIONAL,
    "track": ModuleType.TRACK,
    "方向": ModuleType.TRACK,
    "practice": ModuleType.PRACTICE,
    "实践": ModuleType.PRACTICE,
    "实习": ModuleType.PRACTICE,
    "实训": ModuleType.PRACTICE,
    "certificate": ModuleType.CERTIFICATE,
    "证书": ModuleType.CERTIFICATE,
}

# category / module 字段关键词 → ModuleType（按优先级；与 curriculum/parser.py 同风格）
_KEYWORD_RULES: tuple[tuple[str, ModuleType], ...] = (
    ("方向", ModuleType.TRACK),
    ("证书", ModuleType.CERTIFICATE),
    ("实践", ModuleType.PRACTICE),
    ("实习", ModuleType.PRACTICE),
    ("实训", ModuleType.PRACTICE),
    ("实验", ModuleType.PRACTICE),
    ("必修", ModuleType.MANDATORY),
    ("选修", ModuleType.OPTIONAL),
)


def _classify(module: dict) -> ModuleType:
    """模块分类：显式 type 优先 → category/module 字段关键词 → UNKNOWN。

    只读数据字段（type / name / category / group_name），不读课程名。
    """
    explicit = str(module.get("type") or "").strip().lower()
    for key, mtype in _TYPE_ALIASES.items():
        if key in explicit:
            return mtype
    text = " ".join(str(module.get(k) or "") for k in ("name", "category", "group_name"))
    for keyword, mtype in _KEYWORD_RULES:
        if keyword in text:
            return mtype
    return ModuleType.UNKNOWN


def _to_course(item: Any) -> tuple[str, float]:
    """课程条目归一化：{name, credits} 对象 或 [name, credits] 对 → (name, credits)。"""
    if isinstance(item, dict):
        return str(item.get("name") or "").strip(), float(item.get("credits") or 0.0)
    if isinstance(item, (list, tuple)) and len(item) >= 1:
        credits = float(item[1] or 0.0) if len(item) >= 2 else 0.0
        return str(item[0]).strip(), credits
    if isinstance(item, str):
        return item.strip(), 0.0
    raise ValueError(f"无法识别的课程条目: {item!r}")


def _extract_major_name(program: dict) -> str:
    major = program.get("major")
    if isinstance(major, dict):
        return str(major.get("name") or "").strip()
    return str(major or "").strip()


def _extract_ir_metadata(program: dict) -> dict:
    """IR 元数据透传（Commit 12.5）：major_code/college/degree/edu 等。

    语义层不消费；generator 输出 plan 时使用，保证与人工产物一致。
    """
    major = program.get("major") or {}
    college = program.get("college") or {}
    metadata: dict = {
        "major_code": (
            str(major.get("code") or "").strip()
            if isinstance(major, dict) and major.get("code") is not None
            else None
        ),
        "college": (
            str(college.get("name") or "").strip()
            if isinstance(college, dict)
            else ""
        ),
        "degree": program.get("degree"),
        "edu_level": program.get("edu_level"),
        "edu_length": program.get("edu_length"),
        "special_requirements": program.get("special_requirements") or [],
        "warnings": program.get("warnings") or [],
    }
    return metadata


def _extract_total_credits(program: dict) -> float:
    for key in ("total_credits", "total_required_credits", "total"):
        value = program.get(key)
        if value is not None:
            try:
                return float(value)
            except (TypeError, ValueError):
                continue
    return 0.0


def _extract_required_credits(module: dict) -> float:
    """模块要求学分：min_credits / required_credits / credits 任一。"""
    for key in ("min_credits", "required_credits", "credits"):
        value = module.get(key)
        if value is not None:
            try:
                return float(value)
            except (TypeError, ValueError):
                continue
    return 0.0


def _module_groups_credit_index(program: dict) -> dict[str, float]:
    """全量课程学分索引（normalize 后 → 学分），从 module_groups 建立。"""
    index: dict[str, float] = {}
    for mg in program.get("module_groups", []):
        for module in mg.get("modules", []):
            if not isinstance(module, dict):
                continue
            for item in module.get("courses", []):
                try:
                    name, credits = _to_course(item)
                except ValueError:
                    continue
                if name:
                    index.setdefault(_normalize(name), credits)
    return index


def _build_module(
    name: str, mtype: ModuleType, credits: float, courses: list[tuple[str, float]]
) -> CurriculumModule:
    """ParsedModule 数据 → CurriculumModule（学分经 metadata 携带）。"""
    return CurriculumModule(
        name=name,
        category=name,
        module_type=mtype,
        required_credits=credits,
        courses=tuple(c[0] for c in courses),
        metadata={
            "course_credits": {c[0]: c[1] for c in courses if c[0]},
        },
    )


def _parse_module_groups(program: dict) -> list[CurriculumModule]:
    """module_groups[].modules[] → CurriculumModule 列表（确定性顺序）。"""
    modules: list[CurriculumModule] = []
    for mg in program.get("module_groups", []):
        group_name = str(mg.get("group_name") or "")
        for module in mg.get("modules", []):
            if not isinstance(module, dict):
                continue
            name = str(module.get("name") or "").strip()
            # 模块名缺省回退 group_name（教学大纲单模块分组）
            if not name:
                name = group_name
            if not name:
                continue

            mtype = _classify(module)
            credits = _extract_required_credits(module)
            courses: list[tuple[str, float]] = []
            for item in module.get("courses", []):
                try:
                    course = _to_course(item)
                except ValueError:
                    continue
                if course[0]:
                    courses.append(course)
            modules.append(_build_module(name, mtype, credits, courses))
    return modules


def _parse_metadata_modules(program: dict, metadata_modules: list) -> list[CurriculumModule]:
    """metadata.modules → CurriculumModule（课程学分从 module_groups 反查）。"""
    credit_index = _module_groups_credit_index(program)

    modules: list[CurriculumModule] = []
    for meta in metadata_modules:
        if not isinstance(meta, dict):
            continue
        name = str(meta.get("name") or "").strip()
        if not name:
            continue
        mtype = ModuleType(str(meta.get("type") or "").strip().upper() or "UNKNOWN")
        try:
            mtype = ModuleType(mtype)
        except ValueError:
            mtype = ModuleType.UNKNOWN
        courses = [
            (str(c).strip(), credit_index.get(_normalize(str(c)), 0.0))
            for c in meta.get("courses", [])
            if str(c).strip()
        ]
        modules.append(
            _build_module(
                name,
                mtype,
                float(meta.get("credits") or 0.0),
                courses,
            )
        )
    return modules


def _parse_program_modules(program: dict) -> list[CurriculumModule]:
    """模块划分：IR 形态的 metadata.modules 优先（语义权威，含类型细分）。

    - 有 metadata.modules（name/type/credits/courses[课程名]）→ 以其为模块划分，
      课程学分从 module_groups 按名反查（metadata 不携带学分）；
    - 否则回退 module_groups[].modules[]（教学大纲风格 / 无 metadata 的 IR）。
    """
    metadata = program.get("metadata") or {}
    metadata_modules = metadata.get("modules") if isinstance(metadata, dict) else None
    if metadata_modules:
        return _parse_metadata_modules(program, metadata_modules)
    return _parse_module_groups(program)


def parse_training_program(source: str | Path | dict) -> CurriculumModel:
    """培养方案 JSON（路径或已加载 dict）→ CurriculumModel。

    识别 MANDATORY / OPTIONAL / TRACK / PRACTICE / CERTIFICATE / UNKNOWN；
    UNKNOWN 模块保留在模型中（module_type 即信号），不静默丢弃。

    校验失败抛 ValueError（JSON 解析错误 / 缺 major / 非对象），不静默补全。
    """
    if isinstance(source, dict):
        program = source
    else:
        path = Path(source)
        if not path.exists():
            raise ValueError(f"培养方案文件不存在: {path}")
        try:
            program = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            raise ValueError(f"培养方案 JSON 解析失败: {e}") from e

    if not isinstance(program, dict):
        raise ValueError("培养方案必须是 JSON 对象")
    major = _extract_major_name(program)
    if not major:
        raise ValueError("培养方案缺少 major 字段（字符串或 {name} 对象）")

    return CurriculumModel(
        major=major,
        grade=str(program.get("grade") or "").strip(),
        total_credits=_extract_total_credits(program),
        modules=tuple(_parse_program_modules(program)),
        metadata=_extract_ir_metadata(program),
    )


def _normalize(name: str) -> str:
    """复用 ADE normalizer 做课程名索引键（零复制；与语义层口径一致）。"""
    try:
        from knowledge.ontology.normalizer import normalize_course_name

        return normalize_course_name(name)
    except ImportError:
        return name


def module_course_credits(module: CurriculumModule) -> dict[str, float]:
    """模块课程学分（{课程名: 学分}，解析时存入 metadata）。"""
    credits = module.metadata.get("course_credits") or {}
    return {str(k): float(v) for k, v in credits.items()}
