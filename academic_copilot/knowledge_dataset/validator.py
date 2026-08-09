"""DatasetValidator — Academic Knowledge Dataset 校验器（Commit 23 修正）。

校验项（确定性顺序，逐项报告）：
1. major_required_fields         major 必填字段 / 格式（name / major_code / degree / duration / version / total_credits）
2. reality_fields                专业真实性字段：source_type（official|imported）/ academic_year / source_note
3. courses_required_fields       课程必填字段 / 学分 > 0 / type 合法 / 集合非空
4. course_unique_ids             课程 id / 课程名唯一
5. graduation_required_fields    毕业模块非空 / 必填字段 / 学分 >= 0 / type 合法
6. rule_types_valid              规则类型已知；must_complete_course 引用存在的课程 id
7. course_reference_valid        课程 module 必须指向已声明的毕业模块
8. credit_consistency            模块 required_credits 之和 ≈ total_credits（真实方案容差 max(1.0, 1%)）
9. course_credit_bound           必修课程学分和 <= total_credits（课程完整性）
10. requirements_consistency     graduation.requirements 与模块学分和一致
11. version_consistency          courses/graduation 的 major_code/major_name/version 与 major 一致

警告级（真实方案允许偏差，不阻断）：
- module_credit_cover：模块列举课程学分和 < required_credits（如 英语必修 90 vs 课程和 77）
- minimum_course_count_rules：课程门数 < 规则要求

只读校验：不修改数据集、不写 registry、不参与任何毕业判定。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from academic_copilot.knowledge_dataset.model import (
    COURSE_TYPES,
    KNOWN_RULE_TYPES,
    SOURCE_TYPES,
    MajorKnowledgePackage,
)

_MAJOR_CODE_RE = re.compile(r"^([0-9]{6}|[0-9]{6}T)$")  # 6 位数字 或 6 位数字+T（特设专业）
_YEAR_RE = re.compile(r"^[0-9]{4}$")
_EPS = 1e-6

# 语义层模块类型（graduation module.type 合法值；空=兜底映射）
_MODULE_TYPES = ("MANDATORY", "OPTIONAL", "PRACTICE", "TRACK", "CERTIFICATE")

__all__ = ["DatasetValidator", "ValidationReport"]


@dataclass(frozen=True)
class ValidationReport:
    """校验报告：ok + 确定性排序的 errors / warnings + 逐项 checks。"""

    errors: tuple = field(default_factory=tuple)
    warnings: tuple = field(default_factory=tuple)
    checks: dict = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.errors

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "errors": list(self.errors),
            "warnings": list(self.warnings),
            "checks": dict(self.checks),
        }


class DatasetValidator:
    """Academic Knowledge Dataset 校验器（只读）。"""

    def validate(self, package: MajorKnowledgePackage) -> ValidationReport:
        errors: list[str] = []
        warnings: list[str] = []

        checks: dict[str, bool] = {
            "major_required_fields": self._check_major(package, errors),
            "reality_fields": self._check_reality(package, errors),
            "courses_required_fields": self._check_courses(package, errors),
            "course_unique_ids": self._check_course_uniqueness(package, errors),
            "graduation_required_fields": self._check_graduation(package, errors),
            "rule_types_valid": self._check_rules(package, errors),
            "course_reference_valid": self._check_references(package, errors),
            "credit_consistency": self._check_credit_consistency(package, errors),
            "course_credit_bound": self._check_course_credit_bound(package, errors),
            "requirements_consistency": self._check_requirements(package, errors),
            "version_consistency": self._check_version(package, errors),
        }
        # 警告级：真实方案允许偏差（不阻断）
        self._check_module_credit_cover(package, warnings)
        self._check_course_count_rules(package, warnings)
        return ValidationReport(
            errors=tuple(errors), warnings=tuple(warnings), checks=checks
        )

    # ── 检查项 ────────────────────────────────────────────

    @staticmethod
    def _check_major(package: MajorKnowledgePackage, errors: list[str]) -> bool:
        passed = True
        if not package.name:
            errors.append("major: 缺少 name")
            passed = False
        if not package.major_code:
            errors.append("major: 缺少 major_code")
            passed = False
        elif not _MAJOR_CODE_RE.match(package.major_code):
            errors.append(f"major: major_code 格式错误（需 6 位数字）: {package.major_code}")
            passed = False
        if not package.college:
            errors.append("major: 缺少 college")
            passed = False
        if not package.degree:
            errors.append("major: 缺少 degree")
            passed = False
        if not package.version:
            errors.append("major: 缺少 version")
            passed = False
        elif not _YEAR_RE.match(package.version):
            errors.append(f"major: version 格式错误（需 4 位数字）: {package.version}")
            passed = False
        if not (1 <= package.duration <= 8):
            errors.append(f"major: duration 必须在 1-8 之间: {package.duration}")
            passed = False
        if package.total_credits <= 0:
            errors.append(f"major: total_credits 必须 > 0: {package.total_credits}")
            passed = False
        return passed

    @staticmethod
    def _check_reality(package: MajorKnowledgePackage, errors: list[str]) -> bool:
        """专业真实性字段：source_type / academic_year / source_note（Commit 23 修正）。"""
        passed = True
        if package.source_type not in SOURCE_TYPES:
            errors.append(
                f"major: source_type 未知（{SOURCE_TYPES}）: {package.source_type}"
            )
            passed = False
        if not package.academic_year:
            errors.append("major: 缺少 academic_year")
            passed = False
        elif not _YEAR_RE.match(package.academic_year):
            errors.append(
                f"major: academic_year 格式错误（需 4 位数字）: {package.academic_year}"
            )
            passed = False
        if not package.source_note:
            errors.append("major: 缺少 source_note（数据来源说明，不得伪造官方声明）")
            passed = False
        return passed

    @staticmethod
    def _check_courses(package: MajorKnowledgePackage, errors: list[str]) -> bool:
        if not package.courses:
            errors.append("course: 课程列表为空（courses 至少 1 门）")
            return False
        passed = True
        for course in package.courses:
            if not course.id:
                errors.append("course: 缺少 id")
                passed = False
            if not course.name:
                errors.append(f"course: 课程缺少 name: {course.id}")
                passed = False
            if course.credits <= 0:
                errors.append(
                    f"course: 学分必须 > 0: {course.id}（{course.name}）"
                )
                passed = False
            if course.type not in COURSE_TYPES:
                errors.append(
                    f"course: type 未知（{COURSE_TYPES}）: {course.id}（{course.type}）"
                )
                passed = False
            if not course.module:
                errors.append(f"course: 缺少 module: {course.id}")
                passed = False
            if course.semester is not None and not (
                1 <= course.semester <= 10
            ):
                errors.append(
                    f"course: semester 必须在 1-10 或 null: {course.id}"
                )
                passed = False
        return passed

    @staticmethod
    def _check_course_uniqueness(
        package: MajorKnowledgePackage, errors: list[str]
    ) -> bool:
        seen_ids: set[str] = set()
        seen_names: set[str] = set()
        passed = True
        for course in package.courses:
            if course.id:
                if course.id in seen_ids:
                    errors.append(f"course id 重复: {course.id}")
                    passed = False
                seen_ids.add(course.id)
            if course.name:
                if course.name in seen_names:
                    errors.append(f"课程名重复: {course.name}")
                    passed = False
                seen_names.add(course.name)
        return passed

    @staticmethod
    def _check_graduation(package: MajorKnowledgePackage, errors: list[str]) -> bool:
        if not package.modules:
            errors.append("graduation: 毕业模块列表为空（modules 至少 1 个）")
            return False
        seen_keys: set[str] = set()
        passed = True
        for module in package.modules:
            if not module.module:
                errors.append("graduation: 缺少 module 标识")
                passed = False
            elif module.module in seen_keys:
                errors.append(f"graduation: module 标识重复: {module.module}")
                passed = False
            seen_keys.add(module.module)
            if not module.name:
                errors.append(f"graduation: 模块缺少 name: {module.module}")
                passed = False
            if module.required_credits < 0:
                errors.append(
                    f"graduation: required_credits 必须 >= 0: {module.module}"
                )
                passed = False
            if module.type and module.type not in _MODULE_TYPES:
                errors.append(
                    f"graduation: module type 未知（{_MODULE_TYPES}）: {module.module}"
                )
                passed = False
        return passed

    @staticmethod
    def _check_rules(package: MajorKnowledgePackage, errors: list[str]) -> bool:
        passed = True
        for module in package.modules:
            for rule in module.rules:
                if rule.type not in KNOWN_RULE_TYPES:
                    errors.append(
                        f"rule: 未知规则类型 {rule.type}（{module.module}）"
                    )
                    passed = False
                if rule.type == "must_complete_course":
                    if not isinstance(rule.value, str):
                        errors.append(
                            f"rule: must_complete_course 的 value 必须是课程 id"
                            f"（{module.module}）"
                        )
                        passed = False
                    elif not any(c.id == rule.value for c in package.courses):
                        errors.append(
                            f"rule: must_complete_course 引用了不存在的课程"
                            f" {rule.value}（{module.module}）"
                        )
                        passed = False
                else:
                    try:
                        value = float(rule.value)
                    except (TypeError, ValueError):
                        errors.append(
                            f"rule: 规则 {rule.type} 的 value 必须是数值（{module.module}）"
                        )
                        passed = False
                        continue
                    if value < 0:
                        errors.append(
                            f"rule: 规则 {rule.type} 的 value 必须 >= 0（{module.module}）"
                        )
                        passed = False
        return passed

    @staticmethod
    def _check_references(package: MajorKnowledgePackage, errors: list[str]) -> bool:
        module_keys = set(package.module_keys)
        passed = True
        for course in package.courses:
            if course.module and course.module not in module_keys:
                errors.append(
                    f"课程 module 未声明: {course.id}（{course.name}）"
                    f" → {course.module}（已声明模块: {sorted(module_keys)}）"
                )
                passed = False
        return passed

    @staticmethod
    def _check_credit_consistency(
        package: MajorKnowledgePackage, errors: list[str]
    ) -> bool:
        """模块 required_credits 之和 ≈ total_credits。

        真实培养方案的模块分解可能有小幅漂移（如 护理学 184 vs 185），
        容差 = max(1.0, 1% × total_credits)；超出容差 → 数据错误。
        """
        module_sum = package.module_credits_sum()
        tolerance = max(1.0, 0.01 * package.total_credits)
        if abs(module_sum - package.total_credits) > tolerance:
            errors.append(
                f"学分一致性: 模块 required_credits 之和 {module_sum} "
                f"!= total_credits {package.total_credits}"
                f"（容差 {tolerance:.1f}）"
            )
            return False
        return True

    @staticmethod
    def _check_course_credit_bound(
        package: MajorKnowledgePackage, errors: list[str]
    ) -> bool:
        """课程完整性：必修课程学分和 <= graduation total credits。"""
        required_sum = package.required_course_credits_sum()
        if required_sum > package.total_credits + _EPS:
            errors.append(
                f"课程完整性: 必修课程学分和 {required_sum} "
                f"> graduation total_credits {package.total_credits}"
            )
            return False
        return True

    @staticmethod
    def _check_requirements(
        package: MajorKnowledgePackage, errors: list[str]
    ) -> bool:
        """graduation.requirements 与模块学分和一致（必修/选修/实践/论文要求）。"""
        requirements = package.requirements or {}
        if not requirements:
            return True
        passed = True

        def _module_sum(mtype: str) -> float:
            return round(
                sum(
                    m.required_credits
                    for m in package.modules
                    if (m.type or "") == mtype
                ),
                2,
            )

        required = requirements.get("required") or {}
        elective = requirements.get("elective") or {}
        practice = requirements.get("practice") or {}
        thesis = requirements.get("thesis") or {}
        if "credits" in required:
            expected = _module_sum("MANDATORY")
            if abs(float(required["credits"]) - expected) > _EPS:
                errors.append(
                    f"requirements: required.credits {required['credits']} "
                    f"!= 必修模块学分和 {expected}"
                )
                passed = False
        if "credits" in elective:
            expected = _module_sum("OPTIONAL") + _module_sum("TRACK") + _module_sum("CERTIFICATE")
            if abs(float(elective["credits"]) - expected) > _EPS:
                errors.append(
                    f"requirements: elective.credits {elective['credits']} "
                    f"!= 选修模块学分和 {expected}"
                )
                passed = False
        if "credits" in practice:
            expected = _module_sum("PRACTICE")
            if abs(float(practice["credits"]) - expected) > _EPS:
                errors.append(
                    f"requirements: practice.credits {practice['credits']} "
                    f"!= 实践模块学分和 {expected}"
                )
                passed = False
        if "credits" in thesis:
            expected = round(
                sum(
                    m.required_credits
                    for m in package.modules
                    if "毕业论文" in m.name
                ),
                2,
            )
            if abs(float(thesis["credits"]) - expected) > _EPS:
                errors.append(
                    f"requirements: thesis.credits {thesis['credits']} "
                    f"!= 毕业论文模块学分和 {expected}"
                )
                passed = False
        return passed

    @staticmethod
    def _check_version(package: MajorKnowledgePackage, errors: list[str]) -> bool:
        meta = package.file_meta or {}
        courses_meta = meta.get("courses") or {}
        graduation_meta = meta.get("graduation") or {}
        passed = True
        for label, m in (("courses.json", courses_meta), ("graduation.json", graduation_meta)):
            if m.get("version") not in (None, "", package.version):
                errors.append(
                    f"版本一致性: {label} version={m.get('version')} "
                    f"!= major.json version={package.version}"
                )
                passed = False
            if m.get("major_code") not in (None, "", package.major_code):
                errors.append(
                    f"版本一致性: {label} major_code={m.get('major_code')} "
                    f"!= major.json major_code={package.major_code}"
                )
                passed = False
            if m.get("major_name") not in (None, "", package.name):
                errors.append(
                    f"版本一致性: {label} major_name={m.get('major_name')} "
                    f"!= major.json name={package.name}"
                )
                passed = False
        if graduation_meta.get("total_credits") is not None and graduation_meta.get(
            "total_credits"
        ) not in (package.total_credits,):
            errors.append(
                f"版本一致性: graduation.json total_credits="
                f"{graduation_meta.get('total_credits')} "
                f"!= major.json total_credits={package.total_credits}"
            )
            passed = False
        return passed

    # ── 警告级检查（真实方案允许偏差）──────────────────────

    @staticmethod
    def _check_module_credit_cover(
        package: MajorKnowledgePackage, warnings: list[str]
    ) -> None:
        """模块列举课程学分和 < required_credits → 警告。

        真实方案常出现模块 min_credits 高于列举课程学分和
        （如 英语 必修课 90 vs 列举课程和 77），故不阻断，仅提示核验。
        """
        for module in package.modules:
            cover = sum(
                c.credits for c in package.courses_by_category(module.module)
            )
            if cover + _EPS < module.required_credits:
                warnings.append(
                    f"模块学分覆盖: {module.module} 列举课程学分和 {round(cover, 2)} "
                    f"< required_credits {module.required_credits}（真实方案常见，请核验）"
                )

    @staticmethod
    def _check_course_count_rules(
        package: MajorKnowledgePackage, warnings: list[str]
    ) -> None:
        """minimum_course_count 规则未满足 → 警告（不阻断）。"""
        for module in package.modules:
            course_count = len(package.courses_by_category(module.module))
            for rule in module.rules:
                if rule.type != "minimum_course_count":
                    continue
                try:
                    required_count = int(float(rule.value))
                except (TypeError, ValueError):
                    continue
                if course_count < required_count:
                    warnings.append(
                        f"minimum_course_count: {module.module} 课程数 {course_count} "
                        f"< 规则要求 {required_count}"
                    )
