"""Student Academic Profile — Personal Academic Knowledge System（Commit 25）。

把 Commit 23 知识数据集 + Commit 24 展示层扩展到**学生个人学业画像**：

- model.py      CompletedCourse / StudentProfile（fixture 哈希 id，不存敏感信息）/
                GraduationProgress / ModuleProgress / MissingRequirement
- matcher.py    AcademicProgressAnalyzer（成绩单 + 知识包 → 毕业进度）
- service.py    StudentProfileService / StudentAcademicView（get_profile /
                get_progress / get_missing_courses / get_completed_courses）
- formatter.py  Markdown 格式化

定位：**只读个人学业知识层**。零写入、零状态流转：不修改成绩 / 培养方案 /
registry / release / audit / ADE；无 Agent / 无 LLM / 无 RAG / 无向量数据库；
数据源为 data/students/ **fixture**（禁止真实学生信息）。
"""

from academic_copilot.student_profile.formatter import format_progress_markdown
from academic_copilot.student_profile.matcher import AcademicProgressAnalyzer
from academic_copilot.student_profile.model import (
    COURSE_STATUSES,
    CompletedCourse,
    GraduationProgress,
    MissingRequirement,
    ModuleProgress,
    StudentProfile,
)
from academic_copilot.student_profile.service import (
    DEFAULT_VERSION,
    StudentAcademicView,
    StudentNotFoundError,
    StudentProfileService,
)

__all__ = [
    "COURSE_STATUSES",
    "AcademicProgressAnalyzer",
    "CompletedCourse",
    "DEFAULT_VERSION",
    "GraduationProgress",
    "MissingRequirement",
    "ModuleProgress",
    "StudentAcademicView",
    "StudentNotFoundError",
    "StudentProfile",
    "StudentProfileService",
    "format_progress_markdown",
]
