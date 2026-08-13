"""StudentProfileService / StudentAcademicView — 学生学业读模型（Commit 25 Step 6）。

- StudentProfileService：加载 data/students/ fixture 学生档案 + 知识包 → 视图；
- StudentAcademicView：只读展示视图 —— get_profile() / get_progress() /
  get_missing_courses() / get_completed_courses()。

只读：不修改成绩 / 培养方案 / registry / release / audit；
数据源为 **fixture**（data/students/*.json，禁止真实学生信息），
读取统一经 **StudentDataSource（FixtureStudentDataSource，Commit 31）**——
本层不再直接扫描目录 / 解析 JSON，只做快照 → 档案的只读投影与视图构建。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from academic_copilot.knowledge_dataset.loader import DatasetLoader
from academic_copilot.student_profile.matcher import AcademicProgressAnalyzer
from academic_copilot.student_profile.model import (
    CompletedCourse,
    GraduationProgress,
    StudentProfile,
)
from academic_copilot.student_source import FixtureStudentDataSource
from academic_copilot.student_source.errors import (  # noqa: F401 —— 再导出保持单类身份
    StudentNotFoundError,
)
from academic_copilot.student_source.model import StudentDataSnapshot
from academic_copilot.student_source.source import StudentDataSource

# 数据集版本缺省（与 data/knowledge/<code>_<name>/<version> 布局一致）
DEFAULT_VERSION = "2025"

_STUDENTS_DIR = Path(__file__).resolve().parents[1] / "data" / "students"

__all__ = ["StudentAcademicView", "StudentProfileService"]


@dataclass(frozen=True)
class StudentAcademicView:
    """学生学业只读视图（Commit 25 Step 6 Read Model）。"""

    student: StudentProfile
    progress: GraduationProgress

    def get_profile(self) -> dict:
        """学生基本信息（student_id 为哈希，不存敏感信息）。"""
        return self.student.to_dict()

    def get_progress(self) -> dict:
        """毕业进度（总学分 / 已获学分 / 完成率 / 模块进度 / 缺口）。"""
        return self.progress.to_dict()

    def get_missing_courses(self) -> list[dict]:
        """未完成课程（方案课程中未修读通过的课程，确定性排序）。"""
        return list(self.progress.missing_courses)

    def get_completed_courses(self) -> list[dict]:
        """已修课程（PASSED 成绩单课程，确定性排序）。"""
        courses = sorted(
            self.student.completed_courses,
            key=lambda c: (c.course_name, c.course_id),
        )
        return [c.to_dict() for c in courses if c.passed]

    def to_dict(self) -> dict:
        return {
            "profile": self.get_profile(),
            "progress": self.get_progress(),
            "missing_courses": self.get_missing_courses(),
            "completed_courses": self.get_completed_courses(),
        }


class StudentProfileService:
    """学生档案加载 + 进度分析（只读；加载委托 StudentDataSource）。"""

    def __init__(
        self,
        students_dir: str | Path | None = None,
        loader: DatasetLoader | None = None,
        analyzer: AcademicProgressAnalyzer | None = None,
        source: StudentDataSource | None = None,
    ):
        self._students_dir = Path(students_dir) if students_dir else _STUDENTS_DIR
        self._loader = loader or DatasetLoader()
        self._analyzer = analyzer or AcademicProgressAnalyzer()
        # 数据源注入（默认 FixtureStudentDataSource；students_dir 兼容旧参数）
        self._source = source or FixtureStudentDataSource(
            fixture_root=self._students_dir
        )

    # ── 学生加载（经 StudentDataSource，Commit 31）────────

    def list_students(self) -> list[dict]:
        """fixture 学生清单（只读元数据，确定性排序；经 StudentDataSource）。

        每行 {student_hash, major, major_code, name}——不含文件路径。
        """
        return self._source.list_students()

    def load_student(self, student: str) -> StudentProfile:
        """按标识加载学生档案（经 StudentDataSource，只读）。

        标识为 fixture stem 或 student_hash（StudentDataSource 同口径）；
        学生不存在 → StudentNotFoundError；数据源损坏 → SourceUnavailableError。
        """
        snapshot = self._source.get_snapshot(student)
        return self._snapshot_to_profile(
            snapshot, name=self._display_name(snapshot.student_hash)
        )

    def _display_name(self, student_hash: str) -> str:
        """演示 label（fixture name 字段；非 PII——仅演示占位名）。"""
        for row in self._source.list_students():
            if str(row.get("student_hash") or "") == student_hash:
                return str(row.get("name") or "")
        return ""

    @staticmethod
    def _snapshot_to_profile(
        snapshot: StudentDataSnapshot, name: str = ""
    ) -> StudentProfile:
        """StudentDataSnapshot → StudentProfile（只读投影，字段一一对应）。

        不新增任何计算：学分由 StudentProfile.earned_credits 属性实时推导；
        不 import ADE（纯数据契约映射）。
        """
        return StudentProfile(
            student_id=snapshot.student_hash,
            name=name,
            major=snapshot.major,
            major_code=snapshot.major_code,
            grade=snapshot.grade,
            academic_year=snapshot.academic_year,
            completed_courses=tuple(
                CompletedCourse(
                    course_id=course.course_id,
                    course_name=course.course_name,
                    credits=course.credits,
                    grade=course.grade,
                    semester=course.semester,
                    status=course.status,
                )
                for course in snapshot.completed_courses
            ),
        )

    # ── 视图构建 ──────────────────────────────────────────

    def build_view(
        self, student: str, major: str = "", version: str = ""
    ) -> StudentAcademicView:
        """学生 + 培养方案 → StudentAcademicView（只读）。

        major 缺省 → 用学生档案的 major_code；version 缺省 → 2025。
        major 显式给出时，允许对照任意培养方案分析（只读，不修改任何数据）。
        """
        profile = self.load_student(student)
        version = version or DEFAULT_VERSION
        if major.strip():
            package = self._loader.load_major_any(major, version)
        else:
            package = self._loader.load_major(profile.major_code, version)
        progress = self._analyzer.analyze(profile, package)
        return StudentAcademicView(student=profile, progress=progress)
