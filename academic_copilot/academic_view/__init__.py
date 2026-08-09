"""Academic View — Academic Copilot 知识展示层（Commit 24）。

把 Commit 23 的真实知识数据集投影为只读展示模型：

- model.py      AcademicProfile / ModuleSummary / CourseView（frozen dataclass）
- service.py    AcademicViewService（get_major_profile / get_courses /
                get_courses_by_module / get_graduation_summary / find_course）
- formatter.py  Markdown 格式化（CLI 展示）

定位：**只读查询层**（Academic Knowledge Interface）。零写入、零状态流转：
不触碰 registry / release / audit / ADE；无 Agent / 无 LLM / 无 RAG /
无向量数据库。上层（kernel / mcp / scripts）组合本层做展示查询。
"""

from academic_copilot.academic_view.formatter import (
    format_courses_markdown,
    format_graduation_markdown,
    format_profile_markdown,
)
from academic_copilot.academic_view.model import (
    AcademicProfile,
    CourseView,
    ModuleSummary,
)
from academic_copilot.academic_view.service import AcademicViewService

__all__ = [
    "AcademicProfile",
    "AcademicViewService",
    "CourseView",
    "ModuleSummary",
    "format_courses_markdown",
    "format_graduation_markdown",
    "format_profile_markdown",
]
