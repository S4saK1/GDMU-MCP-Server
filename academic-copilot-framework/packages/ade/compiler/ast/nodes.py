"""
AST Node Types — ADE Compiler

Each node carries: node_type, raw_text, parser_confidence, source_location.

See ADR-0006 for full design rationale.
"""

from dataclasses import dataclass, field
from typing import Optional
from enum import Enum


class CodeStatus(str, Enum):
    """课程代码状态机。"""
    MISSING    = "missing"     # PDF 中无课程代码
    GENERATED  = "generated"   # 自动生成，待人工确认
    CONFIRMED  = "confirmed"   # 人工确认
    MAPPED     = "mapped"      # 从别名库反查
    DEPRECATED = "deprecated"  # 旧代码已废弃


class NodeType(str, Enum):
    DOCUMENT            = "document"
    META_SECTION        = "meta_section"
    MODULE_GROUP        = "module_group"
    MODULE_SECTION      = "module_section"
    COURSE_ENTRY        = "course_entry"
    SPECIAL_REQUIREMENT = "special_requirement"
    UNKNOWN             = "unknown"


@dataclass
class SourceLocation:
    """PDF 中的原文位置——支持跳转和高亮。"""
    page: int
    line_start: int
    line_end: int
    bbox: Optional[list[float]] = None  # [x0, y0, x1, y1]


@dataclass
class ASTNode:
    raw_text: str = ""
    node_type: NodeType = NodeType.UNKNOWN
    parser_confidence: float = 1.0
    source_location: Optional[SourceLocation] = None


@dataclass
class DocumentNode(ASTNode):
    node_type: NodeType = NodeType.DOCUMENT
    school_name: Optional[str] = None
    college_name: Optional[str] = None
    major_name: Optional[str] = None
    grade: Optional[str] = None
    meta: dict = field(default_factory=dict)
    children: list[ASTNode] = field(default_factory=list)


@dataclass
class MetaSectionNode(ASTNode):
    node_type: NodeType = NodeType.META_SECTION
    total_credits: Optional[float] = None
    edu_length: Optional[int] = None
    degree: Optional[str] = None


@dataclass
class ModuleGroupNode(ASTNode):
    node_type: NodeType = NodeType.MODULE_GROUP
    group_name: str = ""
    children: list[ASTNode] = field(default_factory=list)


@dataclass
class ModuleSectionNode(ASTNode):
    node_type: NodeType = NodeType.MODULE_SECTION
    module_name: str = ""
    module_type: str = "unknown"  # "required" | "elective" | "practice" | "innovation" | "unknown"
    min_credits: Optional[float] = None
    children: list[ASTNode] = field(default_factory=list)


@dataclass
class CourseEntryNode(ASTNode):
    node_type: NodeType = NodeType.COURSE_ENTRY
    course_name: str = ""
    course_code: Optional[str] = None
    code_status: CodeStatus = CodeStatus.MISSING
    credits: Optional[float] = None
    exam_type: str = "unknown"
    recommended_semester: Optional[int] = None


@dataclass
class SpecialRequirementNode(ASTNode):
    node_type: NodeType = NodeType.SPECIAL_REQUIREMENT
    req_name: str = ""
    req_detail: str = ""
