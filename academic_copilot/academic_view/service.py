"""AcademicViewService — 只读学术知识视图服务（Commit 24 Step 5）。

把 Commit 23 的真实知识数据集投影为展示查询：

    get_major_profile(major, version)        → AcademicProfile（专业概览）
    get_courses(major, version, module="")   → [CourseView]（课程列表，可过滤模块）
    get_courses_by_module(major, version, m) → [CourseView]（指定模块课程）
    get_graduation_summary(major, version)   → 毕业要求摘要
    find_course(major, version, name)        → CourseView | None（课程 → 模块归属）

只读 data/knowledge 数据集（DatasetLoader + DatasetValidator）；
**零写入、零状态流转**：不触碰 registry / release / audit / ADE，
不参与任何毕业判定，无 Agent / 无 LLM。

major 支持专业名 / 专业代码 / 名称(代码) 三种形态（DatasetLoader.load_major_any）。
"""

from __future__ import annotations

from typing import Any

from academic_copilot.academic_view.model import (
    AcademicProfile,
    CourseView,
    ModuleSummary,
)
from academic_copilot.knowledge_dataset.loader import DatasetLoader
from academic_copilot.knowledge_dataset.model import MajorKnowledgePackage
from academic_copilot.knowledge_dataset.validator import DatasetValidator

__all__ = ["AcademicViewService"]


class AcademicViewService:
    """Academic Knowledge View 只读查询服务。"""

    def __init__(
        self,
        loader: DatasetLoader | None = None,
        validator: DatasetValidator | None = None,
    ):
        self._loader = loader or DatasetLoader()
        self._validator = validator or DatasetValidator()

    # ── 加载 ──────────────────────────────────────────────

    def _load(self, major: str, version: str) -> MajorKnowledgePackage:
        return self._loader.load_major_any(major, version)

    # ── 专业概览 ──────────────────────────────────────────

    def get_major_profile(self, major: str, version: str) -> dict:
        """专业概览 → AcademicProfile.to_dict()（展示查询）。"""
        package = self._load(major, version)
        module_summary = tuple(
            ModuleSummary(
                module=m.module,
                name=m.name,
                credits=m.required_credits,
                course_count=len(package.courses_by_category(m.module)),
                type=m.type or package.module_type(m.module),
                rules=tuple(r.to_dict() for r in m.rules),
            )
            for m in package.modules
        )
        profile = AcademicProfile(
            major=package.name,
            major_code=package.major_code,
            college=package.college,
            degree=package.degree,
            duration=package.duration,
            version=package.version,
            academic_year=package.academic_year,
            total_credit=package.total_credits,
            course_count=len(package.courses),
            module_summary=module_summary,
            graduation_requirements=package.requirements,
            source_type=package.source_type,
            source_note=package.source_note,
            validation_ok=self._validator.validate(package).ok,
        )
        return profile.to_dict()

    # ── 课程视图 ──────────────────────────────────────────

    def get_courses(
        self, major: str, version: str, module: str = ""
    ) -> list[dict]:
        """课程列表（确定性：按 id 排序）。module 可传模块标识或显示名；空=全部。"""
        package = self._load(major, version)
        module_key = self._resolve_module_key(package, module)
        views: list[CourseView] = []
        for course in sorted(package.courses, key=lambda c: c.id):
            if module_key == "":  # 指定了模块但未匹配 → 空列表（严格过滤）
                break
            if module_key is not None and course.module != module_key:
                continue
            views.append(self._to_course_view(package, course))
        return [v.to_dict() for v in views]

    def get_courses_by_module(
        self, major: str, version: str, module: str
    ) -> list[dict]:
        """指定模块的课程列表（module 传标识或显示名）。"""
        return self.get_courses(major, version, module=module)

    def find_course(
        self, major: str, version: str, course_name: str
    ) -> dict | None:
        """课程 → 模块归属查询（按课程名精确匹配；未找到返回 None）。"""
        package = self._load(major, version)
        name = str(course_name).strip()
        for course in package.courses:
            if course.name == name:
                return self._to_course_view(package, course).to_dict()
        return None

    # ── 毕业要求 ──────────────────────────────────────────

    def get_graduation_summary(self, major: str, version: str) -> dict:
        """毕业要求摘要：总学分 + 必修/选修/实践/论文学分 + 模块要求。"""
        package = self._load(major, version)
        requirements = dict(package.requirements or {})
        return {
            "major": package.name,
            "major_code": package.major_code,
            "version": package.version,
            "total_credit": package.total_credits,
            "source_type": package.source_type,
            "requirements": requirements,
            "modules": [
                {
                    "module": m.module,
                    "name": m.name,
                    "credits": m.required_credits,
                    "type": m.type or package.module_type(m.module),
                    "course_count": len(package.courses_by_category(m.module)),
                }
                for m in package.modules
            ],
        }

    # ── 内部 ──────────────────────────────────────────────

    @staticmethod
    def _resolve_module_key(package: MajorKnowledgePackage, module: str) -> str | None:
        """module 参数（标识或显示名）→ 模块标识；空 → None（=全部）；未匹配 → ""（=空列表）。"""
        key = str(module).strip()
        if not key:
            return None
        for m in package.modules:
            if m.module == key or m.name == key:
                return m.module
        return ""

    @staticmethod
    def _to_course_view(package: MajorKnowledgePackage, course: Any) -> CourseView:
        module_name = ""
        for m in package.modules:
            if m.module == course.module:
                module_name = m.name
                break
        return CourseView(
            course_id=course.id,
            course_name=course.name,
            credits=course.credits,
            semester=course.semester,
            course_type=package.course_type(course),
            module=course.module,
            module_name=module_name,
        )
