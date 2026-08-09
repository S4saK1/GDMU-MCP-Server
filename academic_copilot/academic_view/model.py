"""Academic View — 只读展示层数据模型（Commit 24）。

Academic Copilot = Academic Knowledge Interface：把 Commit 23 的真实知识数据集
投影为面向查询/展示的只读模型：

- AcademicProfile  专业概览（major / major_code / college / degree / duration /
                    total_credit / module_summary / course_count / graduation_requirements）
- ModuleSummary    模块摘要（module / name / credits / course_count / type / rules）
- CourseView       课程视图（course_id / course_name / credits / semester /
                    course_type / module / module_name）

全部 frozen dataclass（不可变，确定性 to_dict）。**零写入**：本层只读数据集，
不触碰 registry / release / audit / ADE，无 Agent / 无 LLM。
"""

from __future__ import annotations

from dataclasses import dataclass, field

__all__ = ["AcademicProfile", "CourseView", "ModuleSummary"]


@dataclass(frozen=True)
class ModuleSummary:
    """毕业模块摘要（展示用：模块 + 要求学分 + 课程数）。"""

    module: str
    name: str
    credits: float
    course_count: int = 0
    type: str = ""
    rules: tuple = field(default_factory=tuple)

    def __post_init__(self):
        object.__setattr__(self, "rules", tuple(self.rules))

    def to_dict(self) -> dict:
        return {
            "module": self.module,
            "name": self.name,
            "credits": self.credits,
            "course_count": self.course_count,
            "type": self.type,
            "rules": [dict(r) for r in self.rules],
        }


@dataclass(frozen=True)
class AcademicProfile:
    """专业概览（Commit 24 Step 3 展示模型）。"""

    major: str
    major_code: str
    college: str
    degree: str
    duration: int
    version: str
    academic_year: str
    total_credit: float
    course_count: int
    module_summary: tuple = field(default_factory=tuple)
    graduation_requirements: dict = field(default_factory=dict)
    source_type: str = ""
    source_note: str = ""
    validation_ok: bool = True

    def __post_init__(self):
        object.__setattr__(self, "module_summary", tuple(self.module_summary))
        object.__setattr__(
            self, "graduation_requirements", dict(self.graduation_requirements)
        )

    @property
    def major_display(self) -> str:
        """registry 风格字符串（如 英语(050201)）。"""
        return f"{self.major}({self.major_code})"

    def to_dict(self) -> dict:
        return {
            "major": self.major,
            "major_code": self.major_code,
            "college": self.college,
            "degree": self.degree,
            "duration": self.duration,
            "version": self.version,
            "academic_year": self.academic_year,
            "total_credit": self.total_credit,
            "course_count": self.course_count,
            "modules": [m.to_dict() for m in self.module_summary],
            "graduation_requirements": dict(self.graduation_requirements),
            "source_type": self.source_type,
            "source_note": self.source_note,
            "validation_ok": self.validation_ok,
        }


@dataclass(frozen=True)
class CourseView:
    """课程视图（Commit 24 Step 4 展示模型）。"""

    course_id: str
    course_name: str
    credits: float
    semester: int | None = None
    course_type: str = "required"
    module: str = ""
    module_name: str = ""

    @property
    def required(self) -> bool:
        return self.course_type == "required"

    def to_dict(self) -> dict:
        return {
            "course_id": self.course_id,
            "course_name": self.course_name,
            "credits": self.credits,
            "semester": self.semester,
            "course_type": self.course_type,
            "module": self.module,
            "module_name": self.module_name,
        }
