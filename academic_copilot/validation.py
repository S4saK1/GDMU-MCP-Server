"""Data quality checker — 只做数据质量检查，禁止任何毕业判定。

validate_profile() 在数据进入 ADE 之前把关：
  - 课程数量 > 0
  - 学分 >= 0（课程级与总量级）
  - major 存在
  - grade（年级）存在

不含任何 PASS/FAIL / 风险 / 建议逻辑；判定全部留在 ADE。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ValidationReport:
    """质量检查结果：errors 非空即 ok=False。"""

    ok: bool
    errors: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "errors": list(self.errors),
            "warnings": list(self.warnings),
        }


class ProfileValidationError(Exception):
    """数据质量不合格（进入 ADE 前拦截）。

    统一错误契约：code="INVALID_PROFILE" + detail（人类可读原因）。
    """

    code = "INVALID_PROFILE"

    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail

    def to_dict(self) -> dict:
        return {"code": self.code, "detail": self.detail}


def validate_profile(profile: Any) -> ValidationReport:
    """检查 StudentProfile（或鸭子类型对象）的数据质量。"""
    errors: list[str] = []
    warnings: list[str] = []

    courses = tuple(getattr(profile, "completed_courses", ()) or ())
    if not courses:
        errors.append("completed_courses 为空：未获取到任何课程成绩")
    else:
        if any(float(c.credits) < 0 for c in courses):
            errors.append("存在负学分课程")
        graded = [c for c in courses if c.grade is None and c.grade_level is None]
        if len(graded) == len(courses):
            warnings.append("全部课程无成绩（可能为占位数据）")

    if float(getattr(profile, "credits_earned", 0.0) or 0.0) < 0:
        errors.append("credits_earned 为负")

    major = str(getattr(profile, "major", "") or "").strip()
    if not major:
        errors.append("major 缺失：学籍信息缺少专业（zymc）")

    grade = str(getattr(profile, "grade", "") or "").strip()
    if not grade:
        errors.append("grade 缺失：学籍信息缺少年级（nj）")

    return ValidationReport(
        ok=not errors, errors=tuple(errors), warnings=tuple(warnings)
    )
