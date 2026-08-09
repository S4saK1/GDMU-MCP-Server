"""CurriculumModule — 培养方案语义模块模型（Commit 7.2 Step 1）。

语义层只负责「分类 + 呈现」，不参与任何毕业判定；判定仍由 ADE 全权负责。
module_type 由数据字段（category/type/module）推导，禁止课程名硬编码。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class ModuleType(str, Enum):
    MANDATORY = "MANDATORY"
    OPTIONAL = "OPTIONAL"
    TRACK = "TRACK"
    PRACTICE = "PRACTICE"
    CERTIFICATE = "CERTIFICATE"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class CurriculumModule:
    """一个语义模块：课程清单 + 要求学分 + 完成学分。"""

    name: str
    category: str
    module_type: ModuleType
    required_credits: float
    courses: tuple = ()
    metadata: dict = field(default_factory=dict)

    def __post_init__(self):
        object.__setattr__(self, "courses", tuple(self.courses))

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "category": self.category,
            "type": self.module_type.value,
            "required_credits": self.required_credits,
            "courses": list(self.courses),
            "metadata": dict(self.metadata),
        }


@dataclass(frozen=True)
class CurriculumModel:
    """完整培养方案的语义视图。

    metadata：培养方案 IR 元数据（major_code / college / degree / edu_level /
    edu_length / special_requirements / warnings 等透传字段，Commit 12.5），
    语义层不消费；generator 用它输出与人工产物一致的 plan 元数据。
    """

    major: str
    grade: str
    total_credits: float
    modules: tuple = ()
    metadata: dict = field(default_factory=dict)

    def __post_init__(self):
        object.__setattr__(self, "modules", tuple(self.modules))

    def to_dict(self) -> dict:
        return {
            "major": self.major,
            "grade": self.grade,
            "total_credits": self.total_credits,
            "modules": [m.to_dict() for m in self.modules],
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_semantic_dicts(
        cls,
        major: str,
        grade: str,
        total_credits: float,
        modules: list[dict],
    ) -> "CurriculumModel":
        """从 plan metadata.modules（{name,type,credits,courses}）构造。"""
        return cls(
            major=major,
            grade=grade,
            total_credits=float(total_credits or 0.0),
            modules=tuple(
                CurriculumModule(
                    name=str(m.get("name", "")),
                    category="",
                    module_type=ModuleType(m.get("type", "UNKNOWN")),
                    required_credits=float(m.get("credits") or 0.0),
                    courses=tuple(m.get("courses", ())),
                )
                for m in modules
            ),
        )
