"""
AST Builder — assembles DocumentNode from detected sections and parsed courses.

Phase 4: From SectionReport + CourseParseReport to a complete DocumentNode AST.
Also provides build_ast_from_courses() for direct pipeline integration.
"""

from __future__ import annotations

from compiler.ast.nodes import (
    DocumentNode, NodeType,
    ModuleGroupNode, ModuleSectionNode, CourseEntryNode,
    MetaSectionNode, SpecialRequirementNode,
    SourceLocation, CodeStatus,
)
from compiler.parser.section_detector import SectionReport, DetectedSection
from compiler.parser.course_parser import CourseParseReport, ParsedCourse


# ── Group courses by category ──

_COURSE_CATEGORY_MAP: dict[str, str] = {
    "通识公共课": "通识教育课程",
    "通识公共课程": "通识教育课程",
    "专业基础课": "专业教育课程",
    "专业基础课程": "专业教育课程",
    "专业课": "专业教育课程",
    "专业课程": "专业教育课程",
    "指定选修课": "选修课程",
    "指定选修课程": "选修课程",
    "任意选修课": "选修课程",
    "任意选修课程": "选修课程",
    "专业方向课程": "专业方向课程",
    "专业方向课": "专业方向课程",
}


def build_ast_from_courses(
    section_report: SectionReport,
    courses: list[ParsedCourse],
    source_file: str = "unknown.pdf",
) -> DocumentNode:
    """
    Assemble DocumentNode AST from section report and parsed courses.

    Direct pipeline integration — no intermediate SectionReport sections needed.
    Courses are grouped by their category field.
    """
    meta = section_report.meta

    doc = DocumentNode(
        node_type=NodeType.DOCUMENT,
        raw_text=f"{meta.school_name} {meta.major_name} {meta.grade}",
        parser_confidence=0.94,
        school_name=meta.school_name,
        college_name=meta.college_name,
        major_name=meta.major_name,
        grade=meta.grade,
        meta={"source_file": source_file},
        children=[],
    )

    # ── Meta section ──
    doc.children.append(MetaSectionNode(
        node_type=NodeType.META_SECTION,
        raw_text=f"学制: {meta.edu_length}年  总学分: {meta.total_credits}",
        parser_confidence=0.95,
        total_credits=meta.total_credits,
        edu_length=meta.edu_length,
        degree=meta.degree,
    ))

    # ── Group courses by category → module_group → module ──
    groups: dict[str, dict[str, dict[str, list[ParsedCourse]]]] = {}
    for c in courses:
        group_name = _COURSE_CATEGORY_MAP.get(c.category, "其他课程")
        module_name = c.module or c.category
        if group_name not in groups:
            groups[group_name] = {}
        if module_name not in groups[group_name]:
            groups[group_name][module_name] = {"必修": [], "选修": []}
        nature_key = "必修" if c.nature == "必修" else "选修"
        groups[group_name][module_name][nature_key].append(c)

    # ── Build nodes ──
    for group_name in ["通识教育课程", "专业教育课程", "选修课程", "专业方向课程", "实践教学"]:
        if group_name not in groups:
            continue

        group_node = ModuleGroupNode(
            node_type=NodeType.MODULE_GROUP,
            raw_text=group_name,
            parser_confidence=0.9,
            group_name=group_name,
            children=[],
        )

        for module_name, natures in groups[group_name].items():
            for nature, module_courses in natures.items():
                if not module_courses:
                    continue

                is_required = nature == "必修"
                mod_type = "required" if is_required else "elective"
                mod_credits = sum((c.credits or 0) for c in module_courses)

                mod_node = ModuleSectionNode(
                    node_type=NodeType.MODULE_SECTION,
                    raw_text=f"{module_name} {mod_type}",
                    parser_confidence=0.9,
                    module_name=module_name,
                    module_type=mod_type,
                    min_credits=round(mod_credits, 1),
                    children=[],
                )

                for pc in module_courses:
                    mod_node.children.append(CourseEntryNode(
                        node_type=NodeType.COURSE_ENTRY,
                        raw_text=f"{pc.course_name} {pc.credits}学分",
                        parser_confidence=pc.confidence,
                        course_name=pc.course_name,
                        course_code=pc.course_code,
                        code_status=CodeStatus.MISSING,
                        credits=pc.credits,
                        exam_type=pc.exam_type,
                        recommended_semester=pc.recommended_semester,
                    ))

                group_node.children.append(mod_node)

        doc.children.append(group_node)

    # ── Special requirements ──
    for section in section_report.sections:
        if section.section_type == "special_requirement":
            doc.children.append(SpecialRequirementNode(
                node_type=NodeType.SPECIAL_REQUIREMENT,
                raw_text=section.raw_text,
                parser_confidence=section.confidence,
                req_name=section.name,
                req_detail=section.raw_text,
            ))

    # ── Practice items (实习/论文/军训) ──
    practice_items = [s for s in section_report.sections if s.section_type == "module_section" and s.subtype == "practice"]
    if practice_items or any(s.section_type == "section_boundary" for s in section_report.sections):
        practice_group = ModuleGroupNode(
            node_type=NodeType.MODULE_GROUP,
            raw_text="实践教学",
            parser_confidence=0.9,
            group_name="实践教学",
            children=[],
        )

        practice_credits_map = {"实习": 40.0, "毕业论文": 8.0, "军事训练": 2.0}
        for name, cred in practice_credits_map.items():
            practice_group.children.append(ModuleSectionNode(
                node_type=NodeType.MODULE_SECTION,
                raw_text=f"{name}",
                parser_confidence=0.9,
                module_name=name,
                module_type="practice",
                min_credits=cred,
                children=[],
            ))

        doc.children.append(practice_group)

    return doc
    """
    Assemble a DocumentNode AST from detected sections and parsed courses.

    Assembly logic:
      1. Root = DocumentNode with school/college/major from SectionReport.meta
      2. Meta = MetaSectionNode from DetectedMeta
      3. For each section: create ModuleGroupNode → ModuleSectionNode → CourseEntryNode
      4. Special requirements → SpecialRequirementNode children

    Args:
        sections: Detected sections and meta info
        course_reports: Parsed courses (one per section)
        source_file: Original file name

    Returns:
        DocumentNode — the root of the AST
    """
    meta = sections.meta

    # ── Document metadata ──
    doc = DocumentNode(
        node_type=NodeType.DOCUMENT,
        raw_text=f"{meta.school_name} {meta.major_name} {meta.grade}",
        parser_confidence=_avg_confidence(sections.sections),
        school_name=meta.school_name,
        college_name=meta.college_name,
        major_name=meta.major_name,
        grade=meta.grade,
        meta={"source_file": source_file},
        children=[],
    )

    # ── Meta section ──
    doc.children.append(MetaSectionNode(
        node_type=NodeType.META_SECTION,
        raw_text=f"学制: {meta.edu_length}年  总学分: {meta.total_credits}",
        parser_confidence=0.95,
        total_credits=meta.total_credits,
        edu_length=meta.edu_length,
        degree=meta.degree,
    ))

    # ── Module groups (with nested hierarchy) ──
    current_group: ModuleGroupNode | None = None

    for section in sections.sections:
        if section.section_type == "module_group":
            if current_group:
                doc.children.append(current_group)
            current_group = ModuleGroupNode(
                node_type=NodeType.MODULE_GROUP,
                raw_text=section.raw_text,
                parser_confidence=section.confidence,
                group_name=section.name,
                source_location=SourceLocation(
                    page=section.page_start,
                    line_start=section.line_start,
                    line_end=section.line_start,
                ),
            )

        elif section.section_type == "module_section" and current_group:
            mod_node = ModuleSectionNode(
                node_type=NodeType.MODULE_SECTION,
                raw_text=section.raw_text,
                parser_confidence=section.confidence,
                module_name=section.name,
                module_type=section.subtype or "unknown",
                min_credits=section.min_credits if section.min_credits > 0 else None,
                source_location=SourceLocation(
                    page=section.page_start,
                    line_start=section.line_start,
                    line_end=section.line_start,
                ),
            )

            # Attach parsed courses to this module
            # (Index by section order — simplified for MVP)
            for report in course_reports:
                for pc in report.courses:
                    mod_node.children.append(CourseEntryNode(
                        node_type=NodeType.COURSE_ENTRY,
                        raw_text=" | ".join(pc.raw_row),
                        parser_confidence=pc.confidence,
                        course_name=pc.course_name,
                        course_code=pc.course_code,
                        code_status=CodeStatus.CONFIRMED if pc.course_code else CodeStatus.MISSING,
                        credits=pc.credits,
                        exam_type=pc.exam_type,
                        recommended_semester=pc.recommended_semester,
                    ))

            current_group.children.append(mod_node)

        elif section.section_type == "special_requirement":
            doc.children.append(SpecialRequirementNode(
                node_type=NodeType.SPECIAL_REQUIREMENT,
                raw_text=section.raw_text,
                parser_confidence=section.confidence,
                req_name=section.name,
                req_detail=section.raw_text,
                source_location=SourceLocation(
                    page=section.page_start,
                    line_start=section.line_start,
                    line_end=section.line_start,
                ),
            ))

    # Append last group
    if current_group:
        doc.children.append(current_group)

    return doc


def _avg_confidence(sections: list) -> float:
    if not sections:
        return 0.0
    return round(sum(s.confidence for s in sections) / len(sections), 2)
