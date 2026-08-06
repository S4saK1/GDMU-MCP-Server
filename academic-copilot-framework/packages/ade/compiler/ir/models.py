"""
IR Models — ADE Compiler

Intermediate Representation between AST and final JSON.
IR is IMMUTABLE once generated. Downstream modules (Validator, Compiler)
may only READ IR, never WRITE.

See ADR-0006 §IR Immutability for rationale.
"""

from __future__ import annotations
from typing import TypedDict, Optional


class IRCourse(TypedDict):
    code: Optional[str]
    code_status: str            # "missing" | "generated" | "confirmed" | "mapped" | "deprecated"
    name: str
    credits: float
    type: str                   # "required" | "elective"
    exam_type: str
    semester: Optional[int]
    raw_name: str
    ast_confidence: float


class IRModule(TypedDict):
    name: str
    type: str                   # "required" | "elective" | "practice" | "innovation"
    min_credits: float
    max_credits: Optional[float]
    courses: list[IRCourse]


class IRModuleGroup(TypedDict):
    group_name: str
    modules: list[IRModule]


class IRSpecialRequirement(TypedDict):
    name: str
    detail: str


class IRSchool(TypedDict):
    name: str
    code: str


class IRCollege(TypedDict):
    name: str


class IRMajor(TypedDict):
    name: str
    code: Optional[str]


class IRMeta(TypedDict):
    source_file: str
    compiled_at: str
    pipeline_version: str
    parser_confidence: float


class IRDocument(TypedDict):
    ir_version: str             # "1.0.0" — fixed forever
    school: IRSchool
    college: IRCollege
    major: IRMajor
    grade: str
    total_credits: float
    edu_level: str
    edu_length: int
    degree: Optional[str]
    module_groups: list[IRModuleGroup]
    special_requirements: list[IRSpecialRequirement]
    warnings: list[str]
    meta: IRMeta
