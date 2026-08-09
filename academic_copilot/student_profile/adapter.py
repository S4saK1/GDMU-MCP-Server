"""CourseRecordAdapter — ADE CourseRecord → AcademicProfile（Commit 24 Step 3）。

把 ADE 成绩单课程（CourseRecord：course_name / credits / grade / semester /
is_passed）转换为 Student Academic Profile Layer 的课程投影与聚合数字：

输入：course_name / credits / grade / semester（鸭子类型——接受 ADE
      CourseRecord 或任何具备同名字段的只读对象，**不 import ADE**）
输出：completed_courses（ProfileCourse 序列）/
      credits_completed（PASSED 学分之和）/
      gpa（学分加权 GPA，复用 intelligence.compute_gpa，**不重写规则**）

边界：
- **禁止修改 ADE**：本模块只读输入，零写入、零 import 副作用；
- 无数值成绩的课程不参与 GPA（返回 None 不伪造数字）；
- 不及格课程（grade < 60）绩点 0.0，参与 GPA 加权（如实反映学业表现）；
- credits_completed 只统计 is_passed 课程（与 ADE StudentProfile 同口径）。
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from academic_copilot.intelligence.analyzer import (
    classify_gpa,
    compute_gpa,
)
from academic_copilot.student_profile.model import (
    ProfileCourse,
    StudentAcademicProfile,
)

__all__ = ["CourseRecordAdapter"]


class _CourseListView:
    """课程序列 → compute_gpa 需要的 profile 鸭子形态（只读视图）。

    intelligence.compute_gpa 的契约是 profile.completed_courses；这里把
    CourseRecord 序列包装成该契约，**规则本身仍复用**（不重写分段表）。
    """

    __slots__ = ("completed_courses",)

    def __init__(self, courses: Sequence[Any]):
        self.completed_courses: tuple = tuple(courses or ())


class CourseRecordAdapter:
    """ADE 成绩单课程 → Student Academic Profile（只读投影 + 确定性聚合）。

    鸭子类型输入：只需 course_name / credits / grade / semester / is_passed
    五个只读属性（ADE CourseRecord 天然满足），因此**不依赖 ADE**。
    """

    # ── 单课程投影 ────────────────────────────────────────

    @staticmethod
    def from_course_record(course: Any) -> ProfileCourse:
        """一门 ADE CourseRecord → ProfileCourse（脱敏投影）。

        映射：course_name → course_name；credits → credits；
              grade（float|None）→ grade；semester → semester（字符串）；
              is_passed → is_passed。课程代码 / 来源等 ADE 内部字段不投影
              （画像层不消费，也避免携带敏感上下文）。
        """
        grade = getattr(course, "grade", None)
        return ProfileCourse(
            course_name=str(getattr(course, "course_name", "") or ""),
            course_id=str(getattr(course, "course_code", "") or ""),
            credits=float(getattr(course, "credits", 0.0) or 0.0),
            grade=float(grade) if grade is not None else None,
            semester=str(getattr(course, "semester", "") or ""),
            is_passed=bool(getattr(course, "is_passed", True)),
        )

    # ── 序列投影 ──────────────────────────────────────────

    def convert(self, courses: Sequence[Any]) -> tuple[ProfileCourse, ...]:
        """成绩单课程序列 → ProfileCourse 元组（确定性：保持输入顺序）。"""
        return tuple(self.from_course_record(c) for c in courses or ())

    # ── 聚合数字（确定性）────────────────────────────────

    @staticmethod
    def credits_completed(courses: Sequence[Any]) -> float:
        """已获学分 = PASSED 课程学分之和（round 2；与 ADE 同口径）。"""
        return round(
            sum(
                float(getattr(c, "credits", 0.0) or 0.0)
                for c in courses or ()
                if getattr(c, "is_passed", True)
            ),
            2,
        )

    @staticmethod
    def gpa(courses: Sequence[Any]) -> float | None:
        """学分加权 GPA（4.0 标尺）——**复用** intelligence.compute_gpa。

        - 只统计有数值成绩的课程；不及格课程 0.0 分点参与加权；
        - 无数值成绩 → None（不伪造数字）；
        - round(…, 4)，保证 profile_hash 可复现。
        """
        return compute_gpa(_CourseListView(courses))

    # ── 完整转换：CourseRecord 序列 → StudentAcademicProfile ──

    def build(
        self,
        courses: Sequence[Any],
        *,
        student_id_hash: str,
        major: str,
        major_code: str,
        grade: str = "",
        academic_year: str = "",
        credits_required: float = 0.0,
        risk_level: str = "LOW",
        created_at: str = "",
    ) -> StudentAcademicProfile:
        """ADE CourseRecord 序列 → StudentAcademicProfile。

        聚合口径（全部确定性）：
        - completed_courses = convert(courses)；
        - credits_completed = PASSED 学分之和；
        - gpa = compute_gpa（复用 Commit 23 规则）；
        - gpa_level = classify_gpa(gpa)（复用 Commit 23 分类）；
        - graduation_progress 由模型按 credits_completed / credits_required
          推导（clamp 0-1）。
        """
        converted = self.convert(courses)
        gpa = self.gpa(courses)
        return StudentAcademicProfile(
            student_id_hash=student_id_hash,
            major=major,
            major_code=major_code,
            grade=grade,
            academic_year=academic_year,
            completed_courses=converted,
            credits_completed=self.credits_completed(courses),
            credits_required=float(credits_required or 0.0),
            gpa=gpa,
            gpa_level=classify_gpa(gpa),
            risk_level=risk_level,
            created_at=created_at,
        )
