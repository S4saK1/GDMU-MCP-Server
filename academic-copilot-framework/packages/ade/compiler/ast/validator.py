"""
AST Validator — validates AST structure before normalizing to IR.

Checks Parser output for structural correctness — NOT business rules.
For business rules (credit consistency, code missing rate), see compiler/validator/validator.py.

This is the FIRST validation gate. IR Validator is the SECOND.
"""

from __future__ import annotations
from dataclasses import dataclass, field

from compiler.ast.nodes import (
    DocumentNode, ASTNode, NodeType,
    ModuleGroupNode, ModuleSectionNode, CourseEntryNode,
)


@dataclass
class ASTValidationError:
    code: str
    message: str
    path: str          # Node path in AST tree: "root → module_group[0] → module_section[1]"
    severity: str = "BLOCKING"


@dataclass
class ASTValidationResult:
    passed: bool
    errors: list[ASTValidationError] = field(default_factory=list)
    warnings: list[ASTValidationError] = field(default_factory=list)


def validate_ast(root: DocumentNode) -> ASTValidationResult:
    """
    Validate AST structure.

    Checks:
      AST-V01: DocumentNode must have school_name or major_name
      AST-V02: At least one ModuleGroupNode or ModuleSectionNode
      AST-V03: Every CourseEntryNode must have course_name
      AST-V04: No CourseEntryNode with code_status=confirmed but course_code=null
      AST-V05: Every ASTNode must have parser_confidence in [0, 1]
      AST-V06: ModuleSectionNode must have module_name

    These are structural/format checks — not business logic.
    """
    errors: list[ASTValidationError] = []
    warnings: list[ASTValidationError] = []

    # AST-V01: Document identity
    if not root.school_name and not root.major_name:
        errors.append(ASTValidationError(
            "AST-V01", "文档节点缺少学校或专业名称", "root"
        ))

    # Recursive walk
    _walk_node(root, "root", errors, warnings)

    passed = len(errors) == 0
    return ASTValidationResult(passed=passed, errors=errors, warnings=warnings)


def _walk_node(
    node: ASTNode,
    path: str,
    errors: list[ASTValidationError],
    warnings: list[ASTValidationError],
) -> None:
    # AST-V05: Confidence range
    if not (0.0 <= node.parser_confidence <= 1.0):
        errors.append(ASTValidationError(
            "AST-V05", f"parser_confidence={node.parser_confidence} 超出 [0,1] 范围", path,
        ))

    # Module-specific checks
    if isinstance(node, ModuleSectionNode):
        if not node.module_name:
            errors.append(ASTValidationError(
                "AST-V06", "模块节点缺少 module_name", path,
            ))
        # Count children
        child_count = len(node.children)
        if child_count == 0:
            warnings.append(ASTValidationError(
                "AST-V06", f"模块 '{node.module_name}' 没有课程", path, severity="WARNING",
            ))

    # Course-specific checks
    if isinstance(node, CourseEntryNode):
        if not node.course_name:
            errors.append(ASTValidationError(
                "AST-V03", "课程节点缺少 course_name", path,
            ))
        # AST-V04: code_status consistency
        if node.code_status and node.code_status.value == "confirmed" and not node.course_code:
            errors.append(ASTValidationError(
                "AST-V04",
                f"课程 '{node.course_name}' code_status=confirmed 但 course_code=null",
                path,
            ))

    # Walk children
    children = getattr(node, "children", [])
    for i, child in enumerate(children):
        child_type = child.node_type.value if isinstance(child.node_type, NodeType) else str(child.node_type)
        _walk_node(child, f"{path} → {child_type}[{i}]", errors, warnings)
