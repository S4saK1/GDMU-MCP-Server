"""ADE plan JSON 生成器（Commit 12 Step 2 generator / 12.1 适配 / 12.2 入口）。

CurriculumModel → ADE plan JSON dict（并可选写盘）。

兼容性保证：
- module_groups（ADE loader / mapper / ontology loader 消费）：
  courses 保持 {name, credits, type, ...} IR 结构；
- metadata.modules（kernel 语义层消费）：{name, type(大写枚举), credits, courses[]}；
- 同输入 → 同输出：固定字段 + sort_keys 序列化 + 确定性 artifact_hash
  （无时间戳）。

Commit 12.2：generate_plan() 为正式入口；generate_ade_plan 为向后兼容别名。
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from academic_copilot.curriculum.model import CurriculumModel, ModuleType
from academic_copilot.knowledge_pipeline.model import GeneratedArtifacts
from academic_copilot.knowledge_pipeline.parser import module_course_credits

PIPELINE_VERSION = "1.0.0"

# ModuleType → ADE IR module type（与现有 plan JSON 取值一致）
_IR_TYPE_MAP: dict[ModuleType, str] = {
    ModuleType.MANDATORY: "required",
    ModuleType.OPTIONAL: "elective",
    ModuleType.TRACK: "TRACK",
    ModuleType.PRACTICE: "PRACTICE",
    ModuleType.CERTIFICATE: "CERTIFICATE",
    ModuleType.UNKNOWN: "unknown",
}

_SCHOOL = {"name": "广东医科大学", "code": "gdmru"}


def build_plan_dict(curriculum: CurriculumModel, source_file: str = "") -> dict:
    """CurriculumModel → ADE plan JSON dict（确定性；不写盘）。"""
    module_groups = []
    metadata_modules = []

    for module in curriculum.modules:
        ir_type = _IR_TYPE_MAP[module.module_type]
        course_credits = module_course_credits(module)
        courses = [
            {
                "code": None,
                "code_status": "missing",
                "name": course_name,
                "credits": course_credits.get(course_name, 0.0),
                "type": ir_type,
                "exam_type": "unknown",
                "semester": None,
                "raw_name": course_name,
                "ast_confidence": 1.0,
            }
            for course_name in module.courses
        ]
        module_groups.append(
            {
                "group_name": module.name,
                "modules": [
                    {
                        "name": module.name,
                        "type": ir_type,
                        "min_credits": module.required_credits,
                        "max_credits": None,
                        "courses": courses,
                    }
                ],
            }
        )
        metadata_modules.append(
            {
                "name": module.name,
                "type": module.module_type.value,
                "credits": module.required_credits,
                "courses": list(module.courses),
            }
        )

    # IR 元数据透传（Commit 12.5）：与人工产物一致的 major_code/college/degree 等
    ir_meta = curriculum.metadata or {}

    plan = {
        "ir_version": "1.0.0",
        "school": _SCHOOL,
        "college": {"name": ir_meta.get("college") or ""},
        "major": {"name": curriculum.major, "code": ir_meta.get("major_code")},
        "grade": curriculum.grade,
        "total_credits": curriculum.total_credits,
        "edu_level": ir_meta.get("edu_level") or "本科",
        "edu_length": ir_meta.get("edu_length") or 4,
        "degree": ir_meta.get("degree"),
        "module_groups": module_groups,
        "special_requirements": list(ir_meta.get("special_requirements") or []),
        "warnings": list(ir_meta.get("warnings") or []),
        "meta": {
            "source_file": source_file,
            "generated_by": "knowledge_pipeline",
            "pipeline_version": PIPELINE_VERSION,
        },
        "metadata": {
            "semantic_version": "1",
            "modules": metadata_modules,
        },
    }
    return plan


def artifact_hash(plan: dict) -> str:
    """产物确定性哈希：sort_keys + ensure_ascii=False 序列化后的 sha256。"""
    canonical = json.dumps(plan, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def write_plan(plan: dict, output_path: str | Path) -> None:
    """确定性写盘：sort_keys + indent=2 + 末尾换行。"""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(plan, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    path.write_text(text, encoding="utf-8")


def collect_warnings(curriculum: CurriculumModel) -> list[str]:
    """生成侧 warnings（确定性）：UNKNOWN 模块 / 空模块 / 无课程模块。"""
    warnings: list[str] = []
    for module in curriculum.modules:
        if not module.courses:
            warnings.append(f"模块「{module.name}」无课程（空模块，仍保留结构）")
        if module.module_type == ModuleType.UNKNOWN:
            warnings.append(f"模块「{module.name}」为 UNKNOWN 类型，ir type=unknown，请人工确认")
    if not curriculum.modules:
        warnings.append("方案没有任何 module_groups/modules（空方案）")
    return warnings


def generate_plan(
    curriculum: CurriculumModel,
    output_path: str | Path | None = None,
    source_file: str = "",
) -> tuple[dict, GeneratedArtifacts]:
    """CurriculumModel → ADE plan JSON（Commit 12.2 正式入口）。

    输出即旧 ADE schema（major / total_credits / module_groups，旧 loader
    直接消费），并追加语义元数据 metadata{semantic_version:"1", modules}。
    同输入 → 同输出（无时间戳），确定性 artifact_hash。

    output_path 缺省：只返回 dict + 产物信息（不写盘，preview 路径）；
    给出 output_path：确定性写盘。
    """
    plan = build_plan_dict(curriculum, source_file=source_file)
    artifacts = GeneratedArtifacts(
        major=curriculum.major,
        plan_path=str(output_path) if output_path else "",
        semantic_modules=tuple(plan["metadata"]["modules"]),
        warnings=tuple(collect_warnings(curriculum)),
        artifact_hash=artifact_hash(plan),
    )
    if output_path:
        write_plan(plan, output_path)
    return plan, artifacts


def generate_ade_plan(
    curriculum: CurriculumModel,
    output_path: str | Path | None = None,
    source_file: str = "",
) -> tuple[dict, GeneratedArtifacts]:
    """向后兼容别名（Commit 12 Step 2 / 12.1 CLI 与测试继续调用）。"""
    return generate_plan(
        curriculum,
        output_path=output_path,
        source_file=source_file,
    )
