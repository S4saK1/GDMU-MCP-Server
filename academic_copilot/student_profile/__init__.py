"""Student Academic Profile — Personal Academic Knowledge System（Commit 25）
+ Student Academic Profile Layer（Commit 24）。

把 Commit 23 知识数据集 + Commit 24 展示层扩展到**学生个人学业画像**：

Commit 25（既有读模型，保持不变）：
- model.py      CompletedCourse / StudentProfile（fixture 哈希 id，不存敏感信息）/
                GraduationProgress / ModuleProgress / MissingRequirement
- matcher.py    AcademicProgressAnalyzer（成绩单 + 知识包 → 毕业进度）
- service.py    StudentProfileService / StudentAcademicView（get_profile /
                get_progress / get_missing_courses / get_completed_courses）
- formatter.py  Markdown 格式化

Commit 24（Student Academic Profile Layer，本层新增）：
- model.py      ProfileCourse / StudentAcademicProfile（student_id_hash /
                major / major_code / grade / academic_year / completed_courses /
                credits_completed / credits_required / gpa / gpa_level /
                graduation_progress / risk_level / created_at / profile_hash）
- adapter.py    CourseRecordAdapter（ADE CourseRecord → 画像课程投影 +
                credits_completed + gpa，复用 Commit 23 GPA 规则）
- validator.py  ProfileValidator（数据质量校验 + PII 检查，只读）
- builder.py    ProfileBuilder（Transcript → Knowledge Dataset →
                Academic Profile → AcademicAnalyzer → AcademicInsight）

定位：**只读个人学业知识层**。零写入、零状态流转：不修改成绩 / 培养方案 /
registry / release / audit / ADE；无 Agent / 无 LLM / 无 RAG / 无向量数据库；
数据源为 data/students/ **fixture**（禁止真实学生信息）。
"""

from academic_copilot.student_profile.adapter import CourseRecordAdapter
from academic_copilot.student_profile.builder import ProfileBuilder
from academic_copilot.student_profile.formatter import format_progress_markdown
from academic_copilot.student_profile.matcher import AcademicProgressAnalyzer
from academic_copilot.student_profile.model import (
    COURSE_STATUSES,
    CompletedCourse,
    GraduationProgress,
    MissingRequirement,
    ModuleProgress,
    ProfileCourse,
    StudentAcademicProfile,
    StudentProfile,
)
from academic_copilot.student_profile.service import (
    DEFAULT_VERSION,
    StudentAcademicView,
    StudentNotFoundError,
    StudentProfileService,
)
from academic_copilot.student_profile.validator import (
    ProfileValidationReport,
    ProfileValidator,
)

__all__ = [
    "COURSE_STATUSES",
    "DEFAULT_VERSION",
    "AcademicProgressAnalyzer",
    "CompletedCourse",
    "CourseRecordAdapter",
    "GraduationProgress",
    "MissingRequirement",
    "ModuleProgress",
    "ProfileBuilder",
    "ProfileCourse",
    "ProfileValidationReport",
    "ProfileValidator",
    "StudentAcademicProfile",
    "StudentAcademicView",
    "StudentNotFoundError",
    "StudentProfile",
    "StudentProfileService",
    "format_progress_markdown",
]
