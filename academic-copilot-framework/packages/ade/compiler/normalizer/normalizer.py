"""
Normalizer — ADE Compiler

Converts AST → IR.
IR is IMMUTABLE after generation — no downstream module may modify it.

See ADR-0006 §IR Immutability.
"""

from __future__ import annotations
from datetime import datetime, timezone

from compiler.ast.nodes import (
    DocumentNode, ASTNode, NodeType,
    ModuleGroupNode, ModuleSectionNode, CourseEntryNode,
    SpecialRequirementNode, MetaSectionNode, CodeStatus,
)
from compiler.ir.models import (
    IRDocument, IRModuleGroup, IRModule, IRCourse,
    IRSchool, IRCollege, IRMajor, IRMeta, IRSpecialRequirement,
)
from compiler.errors import ErrorCode, NormalizeError, IRImmutableViolation


def ast_to_ir(ast_root: DocumentNode) -> IRDocument:
    """
    Convert an AST DocumentNode to an immutable IRDocument.

    Raises:
        NormalizeError: if module type cannot be inferred
    """
    # ── School / College / Major ──
    school: IRSchool = {
        "name": ast_root.school_name or "未知学校",
        "code": "gdmru",
    }
    college: IRCollege = {"name": ast_root.college_name or "未知学院"}
    major: IRMajor = {"name": ast_root.major_name or "未知专业", "code": None}

    # ── Meta ──
    total_credits = 0.0
    edu_length = 4
    degree = None
    for child in ast_root.children:
        if isinstance(child, MetaSectionNode):
            total_credits = child.total_credits or total_credits
            edu_length = child.edu_length or edu_length
            degree = child.degree or degree

    # ── Module groups ──
    module_groups: list[IRModuleGroup] = []
    warnings: list[str] = []

    for child in ast_root.children:
        if not isinstance(child, ModuleGroupNode):
            continue

        modules: list[IRModule] = []
        for sub in child.children:
            if not isinstance(sub, ModuleSectionNode):
                continue

            # Infer module type if unknown
            mod_type = sub.module_type
            if mod_type == "unknown":
                mod_type = _infer_module_type(sub.module_name, sub.raw_text)
                if mod_type == "unknown":
                    warnings.append(f"无法推断模块类型: {sub.module_name}")

            courses: list[IRCourse] = []
            for c in sub.children:
                if not isinstance(c, CourseEntryNode):
                    continue
                courses.append({
                    "code": c.course_code,
                    "code_status": c.code_status.value,
                    "name": c.course_name,
                    "credits": c.credits or 0.0,
                    "type": "required" if mod_type in ("required", "practice") else "elective",
                    "exam_type": c.exam_type,
                    "semester": c.recommended_semester,
                    "raw_name": c.course_name,
                    "ast_confidence": c.parser_confidence,
                })

            min_credits = sub.min_credits or sum(c["credits"] for c in courses)
            modules.append({
                "name": sub.module_name,
                "type": mod_type,
                "min_credits": min_credits,
                "max_credits": None if mod_type != "practice" else min_credits,
                "courses": courses,
            })

        if modules:
            module_groups.append({
                "group_name": child.group_name,
                "modules": modules,
            })

    # ── Special requirements ──
    special_reqs: list[IRSpecialRequirement] = []
    for child in ast_root.children:
        if isinstance(child, SpecialRequirementNode):
            special_reqs.append({
                "name": child.req_name,
                "detail": child.req_detail,
            })

    # ── Meta ──
    meta: IRMeta = {
        "source_file": ast_root.meta.get("source_file", "unknown.pdf"),
        "compiled_at": datetime.now(timezone.utc).isoformat(),
        "pipeline_version": "0.1.0",
        "parser_confidence": ast_root.parser_confidence,
    }

    return IRDocument(
        ir_version="1.0.0",
        school=school,
        college=college,
        major=major,
        grade=ast_root.grade or "未知",
        total_credits=total_credits,
        edu_level="本科",
        edu_length=edu_length,
        degree=degree,
        module_groups=module_groups,
        special_requirements=special_reqs,
        warnings=warnings,
        meta=meta,
    )


def _infer_module_type(name: str, raw_text: str) -> str:
    """Infer module type from name and raw text. Returns 'unknown' if ambiguous."""
    text = name + raw_text
    # 实践类
    if any(kw in text for kw in ("实习", "实训", "实验", "实践")):
        return "practice"
    # 创新类
    if any(kw in text for kw in ("创新", "创业")):
        return "innovation"
    # 必修 vs 选修
    if "选修" in text:
        return "elective"
    if "必修" in text or "核心" in text:
        return "required"
    return "unknown"


# ── IR Immutability Guard ──
_IR_SEALED: set[int] = set()


def seal_ir(ir: IRDocument) -> None:
    """Mark an IR as sealed. Any subsequent mutation attempt will raise."""
    _IR_SEALED.add(id(ir))


def assert_ir_mutable(ir: IRDocument) -> None:
    """Raise if IR has been sealed. Called before any mutation."""
    if id(ir) in _IR_SEALED:
        raise IRImmutableViolation(
            ErrorCode.E0401_IR_IMMUTABLE_VIOLATION,
            "IR is sealed and immutable. Create a new IR instead of mutating.",
        )
