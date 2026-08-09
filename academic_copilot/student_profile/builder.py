"""ProfileBuilder — 学生学业画像构建器（Commit 24 Step 4）。

流程（规格 Step 4）：

    Student Transcript
        │  （ADE StudentProfile.completed_courses）
        ▼
    Knowledge Dataset
        │  （MajorKnowledgePackage：major / courses / graduation）
        ▼
    Academic Profile
        │  （StudentAcademicProfile：credits / gpa / gpa_level / progress）
        ▼
    Academic Intelligence
        │  （Commit 23 AcademicAnalyzer → KnowledgeContext）
        ▼
    AcademicInsight（risks / recommendations / risk_level / insight_hash）

- `build(profile, package)`：成绩单 + 知识包 → StudentAcademicProfile
  （复用 CourseRecordAdapter 与 Commit 23 GPA 规则，不重写）；
- `analyze(academic_profile, package)`：画像 + 知识包 → AcademicInsight
  （KnowledgeContext 从知识包装配：total / MANDATORY 模块要求与完成 /
  核心课程清单；graduation_status=UNKNOWN——本层不接触 ADE，如实声明
  「毕业判定未知」而非伪造回声）；
- `build_with_insight(profile, package)`：完整链路，risk_level 回填画像。

只读：零写入、零状态流转、无 LLM / 无 RAG / 无向量数据库；不 import ADE。
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from academic_copilot.curriculum.attribution import normalize_name  # 复用，不重写
from academic_copilot.intelligence.analyzer import (
    AcademicAnalyzer,
    KnowledgeContext,
)
from academic_copilot.intelligence.model import AcademicInsight
from academic_copilot.knowledge_dataset.model import MajorKnowledgePackage
from academic_copilot.student_profile.adapter import CourseRecordAdapter
from academic_copilot.student_profile.matcher import AcademicProgressAnalyzer
from academic_copilot.student_profile.model import StudentAcademicProfile

__all__ = ["ProfileBuilder"]


class ProfileBuilder:
    """学生学业画像构建器（无状态，只读；确定性输出）。"""

    def __init__(self) -> None:
        self._adapter = CourseRecordAdapter()
        self._analyzer = AcademicAnalyzer()
        self._progress_analyzer = AcademicProgressAnalyzer()

    # ── 成绩单 + 知识包 → 学业画像 ────────────────────────

    def build(
        self,
        profile: Any,
        package: MajorKnowledgePackage,
    ) -> StudentAcademicProfile:
        """ADE StudentProfile（鸭子类型）+ 知识包 → StudentAcademicProfile。

        - completed_courses / credits_completed / gpa：CourseRecordAdapter；
        - credits_required：知识包 total_credits；
        - major / major_code / academic_year：知识包元数据（数据集口径）；
        - grade：学生入学年级（profile.grade）。
        """
        return self._adapter.build(
            profile.completed_courses,
            student_id_hash=str(getattr(profile, "student_id_hash", "") or ""),
            major=package.name,
            major_code=package.major_code,
            grade=str(getattr(profile, "grade", "") or ""),
            academic_year=package.academic_year,
            credits_required=package.total_credits,
        )

    # ── 知识包 → 只读知识上下文（AcademicAnalyzer 输入）───

    def build_context(
        self,
        courses: Any,
        package: MajorKnowledgePackage,
    ) -> KnowledgeContext:
        """从知识包装配 KnowledgeContext（毕业判定如实置 UNKNOWN）。

        - total_required_credits = package.total_credits；
        - mandatory_required / completed：MANDATORY 模块要求学分 / 已完成
          学分（复用 AcademicProgressAnalyzer 模块匹配，**不重写**）；
        - core_courses：MANDATORY 模块课程清单（normalize_name 规范化名）；
        - graduation_status = "UNKNOWN"：本层无 ADE 回声，不伪造毕业判定。
        """
        mandatory_modules = [
            m
            for m in package.modules
            if package.module_type(m.module) == "MANDATORY"
        ]
        mandatory_required = round(
            sum(float(m.required_credits or 0.0) for m in mandatory_modules), 4
        )
        progress = self._progress_analyzer.analyze_transcript(courses, package)
        mandatory_completed = round(
            sum(
                float(mp.earned_credits or 0.0)
                for mp in progress.module_progress
                if mp.type == "MANDATORY"
            ),
            4,
        )
        core_courses = tuple(
            sorted(
                {
                    normalize_name(str(c.name))
                    for m in mandatory_modules
                    for c in package.courses_by_category(m.module)
                }
            )
        )
        return KnowledgeContext(
            major=package.major,
            version=package.version,
            total_required_credits=float(package.total_credits or 0.0),
            mandatory_required_credits=mandatory_required,
            mandatory_completed_credits=mandatory_completed,
            core_courses=core_courses,
            graduation_status="UNKNOWN",
        )

    # ── 画像 + 知识包 → AcademicInsight（Commit 23）───────

    def analyze(
        self,
        academic_profile: StudentAcademicProfile,
        package: MajorKnowledgePackage,
    ) -> AcademicInsight:
        """画像 + 知识包 → AcademicInsight（确定性规则，零副作用）。"""
        context = self.build_context(academic_profile.completed_courses, package)
        return self._analyzer.analyze(academic_profile, context)

    # ── 完整链路：画像 + 洞察 ─────────────────────────────

    def build_with_insight(
        self,
        profile: Any,
        package: MajorKnowledgePackage,
    ) -> dict:
        """成绩单 + 知识包 → {profile, insight}；risk_level 回填画像。

        - profile：StudentAcademicProfile（risk_level = insight 整体风险）；
        - insight：AcademicInsight（AcademicAnalyzer 输出）。
        返回 dict 保持确定性（同输入同输出；created_at 不参与 profile_hash）。
        """
        academic_profile = self.build(profile, package)
        insight = self.analyze(academic_profile, package)
        academic_profile = replace(
            academic_profile,
            risk_level=insight.risk_level.value,
        )
        return {"profile": academic_profile, "insight": insight}
