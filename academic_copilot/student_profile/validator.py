"""ProfileValidator — StudentAcademicProfile 数据质量校验（Commit 24 Step 2）。

只做**只读校验**，不做任何判定（不含 PASS/FAIL / 风险 / 建议逻辑——
判定全部留在 Commit 23 AcademicAnalyzer / ADE）。

校验项：
- student_id_hash：确定性 hex（16-64 位），**拒绝明文学号**；
- major 非空；major_code 非空；
- credits_completed / credits_required 非负；gpa ∈ [0, 4] 或 None；
- graduation_progress ∈ [0, 1]；
- completed_courses：课程名非空、学分非负、grade ∈ [0, 100] 或 None、
  semester 为字符串、is_passed 为布尔；
- **PII 检查**：to_dict 不得包含 name / student_id / id_card / phone /
  sfzhm 等敏感键（不保存身份证 / 姓名等敏感信息）。

输出：ProfileValidationReport（ok / errors / warnings），错误可读、确定性排序。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

# student_id_hash 形态（与 model 同口径：16 位 fixture 哈希或 64 位 SHA-256）
_HEX_HASH = re.compile(r"^[0-9a-fA-F]{16,64}$")

# 画像不允许出现的敏感键（不保存身份证/姓名等敏感信息）
_PII_KEYS = frozenset(
    {
        "name",
        "student_id",
        "student_no",
        "id_card",
        "id_number",
        "sfzhm",
        "phone",
        "mobile",
        "xm",
        "xh",
    }
)

__all__ = ["ProfileValidationReport", "ProfileValidator"]


@dataclass(frozen=True)
class ProfileValidationReport:
    """校验结果：errors 非空即 ok=False（与 academic_copilot.validation 同风格）。"""

    ok: bool
    errors: tuple = field(default_factory=tuple)
    warnings: tuple = field(default_factory=tuple)

    def __post_init__(self):
        object.__setattr__(self, "errors", tuple(self.errors))
        object.__setattr__(self, "warnings", tuple(self.warnings))

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "errors": list(self.errors),
            "warnings": list(self.warnings),
        }


class ProfileValidator:
    """StudentAcademicProfile（或 dict）质量校验器（无状态，只读）。"""

    @classmethod
    def validate(cls, profile: Any) -> ProfileValidationReport:
        """校验 StudentAcademicProfile 或其 to_dict 输出 → 报告。"""
        data = profile.to_dict() if hasattr(profile, "to_dict") else dict(profile)
        errors: list[str] = []
        warnings: list[str] = []

        # ── 身份：只允许确定性脱敏哈希 ─────────────────────
        sid = str(data.get("student_id_hash") or "").strip()
        if not sid:
            errors.append("student_id_hash 缺失")
        elif not _HEX_HASH.match(sid):
            errors.append(
                f"student_id_hash 必须是 16-64 位确定性 hex 哈希（拒绝明文学号）: {sid!r}"
            )

        # ── 专业信息 ───────────────────────────────────────
        if not str(data.get("major") or "").strip():
            errors.append("major 缺失")
        if not str(data.get("major_code") or "").strip():
            errors.append("major_code 缺失")

        # ── 数字区间 ───────────────────────────────────────
        credits_completed = _to_float(data.get("credits_completed"))
        credits_required = _to_float(data.get("credits_required"))
        if credits_completed is None or credits_completed < 0.0:
            errors.append("credits_completed 必须为非负数字")
        if credits_required is None or credits_required < 0.0:
            errors.append("credits_required 必须为非负数字")
        elif credits_required == 0.0:
            warnings.append("credits_required 为 0：缺少知识数据集或毕业要求未装配")

        gpa = data.get("gpa")
        if gpa is not None:
            gpa_value = _to_float(gpa)
            if gpa_value is None or not 0.0 <= gpa_value <= 4.0:
                errors.append(f"gpa 必须在 [0, 4] 区间或为 null: {gpa!r}")

        progress = _to_float(data.get("graduation_progress"))
        if progress is None or not 0.0 <= progress <= 1.0:
            errors.append("graduation_progress 必须在 [0, 1] 区间")

        # ── 课程 ───────────────────────────────────────────
        courses = data.get("completed_courses") or ()
        if not isinstance(courses, (list, tuple)):
            errors.append("completed_courses 必须是课程列表")
        else:
            for index, course in enumerate(courses):
                course_errors = cls._validate_course(course, index)
                errors.extend(course_errors)

        # ── PII：不保存敏感信息 ────────────────────────────
        present = sorted(_PII_KEYS & set(data))
        if present:
            errors.append(f"画像包含敏感字段（禁止保存）: {', '.join(present)}")

        return ProfileValidationReport(ok=not errors, errors=errors, warnings=warnings)

    @staticmethod
    def _validate_course(course: Any, index: int) -> list[str]:
        """单门课程字段校验（确定性错误信息）。"""
        errors: list[str] = []
        if not isinstance(course, dict):
            errors.append(f"completed_courses[{index}] 必须是课程对象")
            return errors
        name = str(course.get("course_name") or "").strip()
        if not name:
            errors.append(f"completed_courses[{index}].course_name 缺失")
        credits = _to_float(course.get("credits"))
        if credits is None or credits < 0.0:
            errors.append(f"completed_courses[{index}].credits 必须为非负数字")
        grade = course.get("grade")
        if grade is not None:
            grade_value = _to_float(grade)
            if grade_value is None or not 0.0 <= grade_value <= 100.0:
                errors.append(
                    f"completed_courses[{index}].grade 必须在 [0, 100] 区间或为 null"
                )
        if not isinstance(course.get("semester"), str):
            errors.append(f"completed_courses[{index}].semester 必须是字符串")
        if not isinstance(course.get("is_passed"), bool):
            errors.append(f"completed_courses[{index}].is_passed 必须是布尔值")
        return errors


def _to_float(value: Any) -> float | None:
    """宽松数字解析：数字 / 数字字符串 → float；否则 None。"""
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
