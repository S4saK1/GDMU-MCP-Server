"""AcademicContextBuilder — Academic Copilot Context 只读组合器（Commit 25）。

把三层只读资产组合为 AcademicCopilotContext：

    Student Transcript + Knowledge Dataset
        │  （ProfileBuilder：adapter → StudentAcademicProfile → AcademicAnalyzer）
        ▼
    StudentAcademicProfile + AcademicInsight（student_profile + intelligence 层）
        │  （AcademicViewService：知识包 → AcademicProfile 只读视图）
        ▼
    AcademicCopilotContext{student, knowledge, intelligence, context_hash}

- `build(profile, package)`：成绩单（鸭子类型）+ 知识包 → Context
  （**复用** ProfileBuilder.build_with_insight 与
  AcademicViewService.get_major_profile，不重写任何规则）；
- `build_for_student(student, major, version)`：学生 → Context
  （StudentDataSource 注入时直接消费 StudentDataSnapshot——鸭子直进
  ProfileBuilder；缺省走 StudentProfileService，其加载同样委托
  FixtureStudentDataSource，单入口不变；版本缺省 2025，major 缺省用
  学生档案 major_code——与 StudentProfileService.build_view 同口径）。

只读：零写入、零状态流转、无 LLM / 无 RAG / 无向量数据库；不 import ADE
（鸭子类型输入）；不触碰任何仓库。学生标识一律确定性脱敏哈希
（fixture student_id → student_id_hash），不保存敏感信息。
"""

from __future__ import annotations

from typing import Any

from academic_copilot.academic_view import AcademicViewService
from academic_copilot.context.model import AcademicCopilotContext
from academic_copilot.knowledge_dataset.loader import DatasetLoader
from academic_copilot.student_profile.builder import ProfileBuilder
from academic_copilot.student_profile.model import StudentProfile
from academic_copilot.student_profile.service import (
    DEFAULT_VERSION,
    StudentProfileService,
)
from academic_copilot.student_source.source import StudentDataSource

__all__ = ["AcademicContextBuilder"]


class _DuckCourse:
    """fixture CompletedCourse → 画像层鸭子课程（is_passed 由 status 推导）。

    CompletedCourse 只暴露 .passed 属性；CourseRecordAdapter / AcademicAnalyzer
    契约要求 .is_passed（缺省 getattr 兜底 True 会误判未通过课程）→ 显式
    投影，不修改既有层。semester 统一为字符串（与 ProfileCourse 口径一致）。
    """

    __slots__ = (
        "course_code",
        "course_name",
        "credits",
        "grade",
        "is_passed",
        "semester",
    )

    def __init__(self, course: Any):
        self.course_name = str(getattr(course, "course_name", "") or "")
        self.course_code = str(getattr(course, "course_id", "") or "")
        self.credits = float(getattr(course, "credits", 0.0) or 0.0)
        grade = getattr(course, "grade", None)
        self.grade = float(grade) if grade is not None else None
        self.semester = str(getattr(course, "semester", "") or "")
        self.is_passed = bool(getattr(course, "passed", False))


class _DuckProfile:
    """fixture StudentProfile → 画像层鸭子档案（student_id → student_id_hash）。

    ProfileBuilder.build 契约要求 .student_id_hash（StudentAcademicProfile
    hex 校验）；fixture 档案只存确定性哈希 student_id（不存敏感信息）→
    直接回声，不新增字段。
    """

    __slots__ = ("completed_courses", "grade", "major", "student_id_hash")

    def __init__(self, profile: StudentProfile):
        self.student_id_hash = str(profile.student_id or "")
        self.major = str(profile.major or "")
        self.grade = str(profile.grade or "")
        self.completed_courses: tuple = tuple(
            _DuckCourse(c) for c in profile.completed_courses
        )


class AcademicContextBuilder:
    """Academic Copilot Context 组合器（无状态，只读；确定性输出）。"""

    def __init__(
        self,
        profile_builder: ProfileBuilder | None = None,
        view_service: AcademicViewService | None = None,
        students: StudentProfileService | None = None,
        loader: DatasetLoader | None = None,
        source: StudentDataSource | None = None,
    ):
        self._profile_builder = profile_builder or ProfileBuilder()
        self._view_service = view_service or AcademicViewService()
        self._students = students or StudentProfileService()
        self._loader = loader or DatasetLoader()
        # 数据源注入（Commit 31）：给定 source → build_for_student 直接消费
        # StudentDataSnapshot（鸭子直进 ProfileBuilder）；缺省保留 students
        # 路径——其加载本身已委托 FixtureStudentDataSource，fixture 单入口不变。
        self._source = source

    # ── 成绩单 + 知识包 → Context ─────────────────────────

    def build(self, profile: Any, package: Any) -> AcademicCopilotContext:
        """成绩单（鸭子）+ 知识包 → AcademicCopilotContext。

        - student 段：ProfileBuilder.build_with_insight（复用 Commit 24
          画像链路 + Commit 23 规则引擎）；
        - knowledge 段：AcademicViewService.get_major_profile（复用
          Commit 24 展示层投影：模块摘要 + 毕业要求 + 数据集校验）；
        - intelligence 段：AcademicInsight（risk_level 已回填画像）。

        确定性：同输入 → 同 context_hash（三源全部来自确定性层）。
        """
        result = self._profile_builder.build_with_insight(profile, package)
        academic_profile = result["profile"]
        knowledge = self._view_service.get_major_profile(
            package.major, package.version
        )
        return AcademicCopilotContext(
            student_hash=academic_profile.student_id_hash,
            student=academic_profile,
            knowledge=knowledge,
            intelligence=result["insight"],
        )

    # ── 学生 → Context（Commit 31：优先 StudentDataSource 快照）──

    def build_for_student(
        self, student: str, major: str = "", version: str = ""
    ) -> AcademicCopilotContext:
        """学生 + 培养方案 → AcademicCopilotContext（只读）。

        - student：学生标识（fixture stem 或 student_hash，StudentDataSource
          同口径）；student_id → student_hash（确定性脱敏哈希）；
        - source 注入：StudentDataSnapshot 鸭子直进 ProfileBuilder；
          缺省：StudentProfileService 加载（内部同样委托
          FixtureStudentDataSource，单入口不变）；
        - major 缺省 → 用学生档案 major_code（允许显式对照任意培养方案，
          只读）；version 缺省 → 2025（DEFAULT_VERSION）；
        - 学生不存在 → StudentNotFoundError；专业/版本未收录 →
          DatasetLoadError（fail-fast，不静默补全、不臆造数据）。
        """
        if self._source is not None:
            snapshot = self._source.get_snapshot(student)
            version = version or DEFAULT_VERSION
            major_key = str(major).strip() or snapshot.major_code
            package = self._loader.load_major_any(major_key, version)
            return self.build(snapshot, package)
        profile = self._students.load_student(student)
        version = version or DEFAULT_VERSION
        major_key = str(major).strip() or profile.major_code
        package = self._loader.load_major_any(major_key, version)
        return self.build(_DuckProfile(profile), package)
