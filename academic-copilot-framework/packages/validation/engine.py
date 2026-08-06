"""
Validation Layer — M3

Data quality gatekeeper. Runs before Snapshot Builder.
All checks are BLOCKING (P0), WARNING (P1), or INFO (P2).
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any


@dataclass
class ValidationCheck:
    rule_id: str
    name: str
    passed: bool
    severity: str      # BLOCKING | WARNING | INFO
    message: str = ""
    detail: dict = field(default_factory=dict)


@dataclass
class ValidationResult:
    passed: bool
    total_checks: int
    passed_checks: int
    failed_checks: list[ValidationCheck]
    warnings: list[ValidationCheck]


def validate(raw_data: dict) -> ValidationResult:
    """Run all validation checks against raw transcript/student data."""
    checks: list[ValidationCheck] = []

    # V001: Credit sum consistency (BLOCKING)
    courses = raw_data.get("courses", [])
    total_credits = raw_data.get("total_credits", 0)
    sum_credits = sum(float(c.get("credits", 0)) for c in courses)
    if abs(sum_credits - float(total_credits)) > 0.01:
        checks.append(ValidationCheck(
            "V001", "学分总和一致性", False, "BLOCKING",
            f"成绩累加 {sum_credits} ≠ 教务 {total_credits}，差额 {abs(sum_credits - total_credits)}",
            {"expected": total_credits, "actual": sum_credits, "delta": abs(sum_credits - total_credits)},
        ))
    else:
        checks.append(ValidationCheck("V001", "学分总和一致性", True, "BLOCKING"))

    # V002: Required fields completeness (BLOCKING)
    required = ["student_id", "courses"]
    missing = [f for f in required if f not in raw_data]
    checks.append(ValidationCheck(
        "V002", "必填字段完整性", len(missing) == 0, "BLOCKING",
        f"缺少字段: {missing}" if missing else "完整",
    ))

    # V003: Course duplicate detection (BLOCKING)
    codes = [c.get("course_code") for c in courses if c.get("course_code")]
    dupes = [c for c in set(codes) if codes.count(c) > 1]
    checks.append(ValidationCheck(
        "V003", "课程重复检测", len(dupes) == 0, "BLOCKING",
        f"重复课程: {dupes}" if dupes else "无重复",
    ))

    # V004: Anomaly detection (BLOCKING)
    anomalies = []
    for c in courses:
        cr = float(c.get("credits", 0))
        score = c.get("score")
        if cr > 20:
            anomalies.append(f"{c.get('course_code')}: 学分 {cr} > 20")
        if score is not None and float(score) > 100:
            anomalies.append(f"{c.get('course_code')}: 成绩 {score} > 100")
    checks.append(ValidationCheck(
        "V004", "异常值检测", len(anomalies) == 0, "BLOCKING",
        "; ".join(anomalies) if anomalies else "无异常",
    ))

    # V005: Semester count reasonability (WARNING)
    semester_count = len(set(c.get("semester", "") for c in courses if c.get("semester")))
    checks.append(ValidationCheck(
        "V005", "学期连续性", semester_count > 0, "WARNING",
        f"检测到 {semester_count} 个学期" if semester_count > 0 else "无学期数据",
    ))

    # Determine overall pass
    blocking_failed = [c for c in checks if c.severity == "BLOCKING" and not c.passed]
    warnings = [c for c in checks if c.severity == "WARNING" and not c.passed]

    return ValidationResult(
        passed=len(blocking_failed) == 0,
        total_checks=len(checks),
        passed_checks=sum(1 for c in checks if c.passed),
        failed_checks=blocking_failed + warnings,
        warnings=warnings,
    )
