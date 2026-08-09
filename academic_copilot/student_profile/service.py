"""StudentProfileService / StudentAcademicView — 学生学业读模型（Commit 25 Step 6）。

- StudentProfileService：加载 data/students/ fixture 学生档案 + 知识包 → 视图；
- StudentAcademicView：只读展示视图 —— get_profile() / get_progress() /
  get_missing_courses() / get_completed_courses()。

只读：不修改成绩 / 培养方案 / registry / release / audit；
数据源为 **fixture**（data/students/*.json，禁止真实学生信息）。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from academic_copilot.knowledge_dataset.loader import DatasetLoader
from academic_copilot.student_profile.matcher import AcademicProgressAnalyzer
from academic_copilot.student_profile.model import (
    GraduationProgress,
    StudentProfile,
)

# 数据集版本缺省（与 data/knowledge/<code>_<name>/<version> 布局一致）
DEFAULT_VERSION = "2025"

_STUDENTS_DIR = Path(__file__).resolve().parents[1] / "data" / "students"

__all__ = ["StudentAcademicView", "StudentProfileService"]


class StudentNotFoundError(ValueError):
    """学生档案不存在（fixture 未找到）。"""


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
    """学生档案加载 + 进度分析（只读）。"""

    def __init__(
        self,
        students_dir: str | Path | None = None,
        loader: DatasetLoader | None = None,
        analyzer: AcademicProgressAnalyzer | None = None,
    ):
        self._students_dir = Path(students_dir) if students_dir else _STUDENTS_DIR
        self._loader = loader or DatasetLoader()
        self._analyzer = analyzer or AcademicProgressAnalyzer()

    # ── 学生加载 ──────────────────────────────────────────

    def list_students(self) -> list[dict]:
        """fixture 学生清单（只读元数据，确定性排序）。"""
        students: list[dict] = []
        if not self._students_dir.exists():
            return students
        for path in sorted(self._students_dir.glob("*.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if not isinstance(data, dict):
                continue
            students.append(
                {
                    "student_id": str(data.get("student_id") or ""),
                    "name": str(data.get("name") or ""),
                    "major": str(data.get("major") or ""),
                    "major_code": str(data.get("major_code") or ""),
                    "file": str(path),
                }
            )
        return students

    def load_student(self, student: str) -> StudentProfile:
        """按标识加载 fixture 学生档案（文件名 stem 或 student_id）。"""
        key = str(student).strip()
        if not key:
            raise StudentNotFoundError("student 标识为空")
        if not self._students_dir.exists():
            raise StudentNotFoundError(
                f"学生数据目录不存在: {self._students_dir}"
            )
        # stem 候选：原始 key / 去 student_ 前缀 / 去 _student 后缀 / student_ 前缀补全
        stems = {key}
        if key.startswith("student_"):
            stems.add(key[len("student_"):])
        if key.endswith("_student"):
            stems.add(key[:-len("_student")])
        stems.add(f"student_{key}")
        candidates = [
            p
            for stem in sorted(stems)
            for p in (self._students_dir / f"{stem}.json",
                      self._students_dir / f"student_{stem}.json")
            if p.exists()
        ]
        if not candidates:
            # 兜底：student_id 字段匹配
            candidates = [
                p for p in sorted(self._students_dir.glob("*.json"))
                if self._student_id_of(p) == key
            ]
        if not candidates:
            raise StudentNotFoundError(f"学生档案不存在: {key}")
        data = json.loads(candidates[0].read_text(encoding="utf-8"))
        return StudentProfile.from_dict(data)

    @staticmethod
    def _student_id_of(path: Path) -> str:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return str(data.get("student_id") or "")
        except (OSError, json.JSONDecodeError):
            return ""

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
