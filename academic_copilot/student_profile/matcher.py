"""AcademicProgressAnalyzer — 毕业进度分析器（Commit 25 Step 5）。

输入：Student Transcript（StudentProfile.completed_courses）+ MajorKnowledgePackage
输出：GraduationProgress（total_credit / earned_credit / completion_rate /
      completed_modules / missing_requirements / missing_courses / ...）

匹配规则（只读，确定性）：
- 课程匹配复用 curriculum.attribution.normalize_name（全角/罗马数字/空白归一化），
  **不重复实现归一化**；精确名优先，归一化名兜底；
- 学分口径：earned_credit = PASSED 课程学分之和（含未匹配课程）；
  模块 earned = 该模块匹配到的 PASSED 课程学分（重修去重，只计一次）；
- 模块完成口径（课程口径）：模块列举课程**全部修读通过**即完成
  （真实方案模块 min_credits 可能高于列举课程学分和，如 英语 必修课 90 vs 列举 77，
  故按课程口径判定完成，学分缺口在 missing_requirements 如实报告）；
- required_credits == 0 的模块（如 证书/方向）不参与完成/缺口判定（展示性模块）。

只读：不修改成绩、不修改培养方案、不写任何存储；无 Agent / 无 LLM。
"""

from __future__ import annotations

from typing import Any

from academic_copilot.curriculum.attribution import normalize_name  # 复用，不重写
from academic_copilot.knowledge_dataset.model import MajorKnowledgePackage
from academic_copilot.student_profile.model import (
    CompletedCourse,
    GraduationProgress,
    MissingRequirement,
    ModuleProgress,
    StudentProfile,
)

__all__ = ["AcademicProgressAnalyzer"]


class AcademicProgressAnalyzer:
    """毕业进度分析器（纯计算，只读）。"""

    def analyze(
        self,
        student: StudentProfile,
        package: MajorKnowledgePackage,
    ) -> GraduationProgress:
        """学生档案 + 知识包 → GraduationProgress。"""
        return self.analyze_transcript(student.completed_courses, package)

    def analyze_transcript(
        self,
        courses: tuple | list,
        package: MajorKnowledgePackage,
    ) -> GraduationProgress:
        """成绩单（CompletedCourse 序列）+ 知识包 → GraduationProgress。"""
        # 归一化课程索引（方案课程：归一化名 → 课程）
        plan_index: dict[str, Any] = {}
        for course in package.courses:
            plan_index.setdefault(normalize_name(course.name), course)
        # 每模块方案课程归一化名集合（完成判定）
        module_course_norms: dict[str, set[str]] = {}
        for module in package.modules:
            module_course_norms[module.module] = {
                normalize_name(c.name)
                for c in package.courses_by_category(module.module)
            }

        passed = [c for c in courses if c.passed]
        passed_sorted = sorted(
            passed, key=lambda c: (c.course_name, c.course_id)
        )
        module_earned: dict[str, float] = {}
        module_passed_norms: dict[str, set[str]] = {}
        unmatched: list[dict] = []
        matched = 0
        earned_credit = 0.0
        seen_norm: set[str] = set()
        for course in passed_sorted:
            norm = normalize_name(course.course_name)
            plan_course = plan_index.get(norm)
            if plan_course is None:
                unmatched.append(
                    {"course_name": course.course_name, "credits": course.credits}
                )
                earned_credit += course.credits  # 未匹配课程也是已获学分
                continue
            if norm in seen_norm:  # 重修去重：同一课程只计一次（模块学分与总学分同口径）
                continue
            seen_norm.add(norm)
            matched += 1
            earned_credit += course.credits
            module = plan_course.module
            module_earned[module] = module_earned.get(module, 0.0) + course.credits
            module_passed_norms.setdefault(module, set()).add(norm)

        # 模块进度
        module_progress: list[ModuleProgress] = []
        completed_modules: list[str] = []
        missing_requirements: list[MissingRequirement] = []
        for module in package.modules:
            module_courses = package.courses_by_category(module.module)
            passed_count = len(
                module_passed_norms.get(module.module, set())
                & module_course_norms[module.module]
            )
            earned = round(module_earned.get(module.module, 0.0), 2)
            all_passed = (
                bool(module_courses)
                and passed_count == len(module_courses)
            )
            completed = module.required_credits > 0 and all_passed
            progress = ModuleProgress(
                module=module.module,
                name=module.name,
                type=module.type or package.module_type(module.module),
                required_credits=module.required_credits,
                earned_credits=earned,
                course_count=len(module_courses),
                passed_course_count=passed_count,
                completed=completed,
            )
            module_progress.append(progress)
            if module.required_credits <= 0:
                continue  # 展示性模块（0 学分）不参与完成/缺口判定
            if completed:
                completed_modules.append(module.name)
            else:
                missing_requirements.append(
                    MissingRequirement(
                        module=module.module,
                        name=module.name,
                        required_credits=module.required_credits,
                        earned_credits=earned,
                        missing_credits=round(
                            max(0.0, module.required_credits - earned), 2
                        ),
                        missing_course_count=len(module_courses) - passed_count,
                    )
                )

        # 缺口课程：方案课程中未修读通过的全部课程（确定性按 id 排序）
        missing_courses = [
            {
                "course_id": c.id,
                "course_name": c.name,
                "credits": c.credits,
                "module": c.module,
                "module_name": next(
                    (m.name for m in package.modules if m.module == c.module), ""
                ),
                "type": package.course_type(c),
            }
            for c in sorted(package.courses, key=lambda c: c.id)
            if normalize_name(c.name) not in seen_norm
        ]

        earned_credit = round(earned_credit, 2)
        total = package.total_credits
        return GraduationProgress(
            major=package.name,
            major_code=package.major_code,
            version=package.version,
            total_credit=total,
            earned_credit=earned_credit,
            completion_rate=(
                round(min(1.0, earned_credit / total), 4) if total > 0 else 0.0
            ),
            module_progress=tuple(module_progress),
            completed_modules=tuple(completed_modules),
            missing_requirements=tuple(missing_requirements),
            missing_courses=tuple(missing_courses),
            matched_courses=matched,
            unmatched_courses=tuple(unmatched),
        )
