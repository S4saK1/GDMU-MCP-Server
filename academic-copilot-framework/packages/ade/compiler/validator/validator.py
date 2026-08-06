"""
Validator — ADE Compiler

Checks IR against configurable thresholds (validator.yaml).
See ADR-0006 §Decision 6.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
import yaml

from compiler.ir.models import IRDocument
from compiler.errors import ErrorCode, ValidationError


DEFAULT_CONFIG = Path(__file__).parent / "validator.yaml"


@dataclass
class ValidatorConfig:
    credit_gap_block: float = 5.0
    credit_gap_warn: float = 2.0
    code_missing_block: float = 50.0
    code_missing_warn: float = 20.0
    module_count_min: int = 2
    ast_confidence_review: float = 0.70

    @classmethod
    def from_yaml(cls, path: Optional[str] = None) -> ValidatorConfig:
        config_path = path or str(DEFAULT_CONFIG)
        with open(config_path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)

        return cls(
            credit_gap_block=float(data["credit_gap"]["block"]),
            credit_gap_warn=float(data["credit_gap"]["warn"]),
            code_missing_block=float(data["code_missing_rate"]["block"]),
            code_missing_warn=float(data["code_missing_rate"]["warn"]),
            module_count_min=int(data["module_count"]["min"]),
            ast_confidence_review=float(data["ast_confidence"]["review_threshold"]),
        )


@dataclass
class ValidationResult:
    passed: bool
    errors: list[ValidationError] = field(default_factory=list)
    warnings: list[ValidationError] = field(default_factory=list)


def validate_ir(ir: IRDocument, config_path: Optional[str] = None) -> ValidationResult:
    """
    Validate an IR document against configurable thresholds.

    Returns ValidationResult — passed=True means no BLOCKING errors exist.
    """
    config = ValidatorConfig.from_yaml(config_path)
    errors: list[ValidationError] = []
    warnings: list[ValidationError] = []

    # ── V-S01: Module count ──
    total_modules = sum(len(mg["modules"]) for mg in ir["module_groups"])
    if total_modules < config.module_count_min:
        errors.append(ValidationError(
            ErrorCode.V0303_MODULE_COUNT_TOO_LOW,
            f"模块总数 {total_modules} < {config.module_count_min}，可能完全解析失败",
            severity="BLOCKING",
        ))

    # ── V-S02: Credit sum consistency ──
    declared = ir["total_credits"]
    computed = 0.0
    for mg in ir["module_groups"]:
        for mod in mg["modules"]:
            computed += mod.get("min_credits", 0.0)

    if declared > 0:
        gap_pct = abs(computed - declared) / declared * 100
        if gap_pct > config.credit_gap_block:
            errors.append(ValidationError(
                ErrorCode.V0301_CREDIT_MISMATCH,
                f"学分总和不一致：声明 {declared}，模块累计 {computed}（偏差 {gap_pct:.1f}%）",
                severity="BLOCKING",
                detail=f"block threshold: {config.credit_gap_block}%",
            ))
        elif gap_pct > config.credit_gap_warn:
            warnings.append(ValidationError(
                ErrorCode.V0351_CREDIT_GAP_WARN,
                f"学分存在差异：声明 {declared}，模块累计 {computed}（偏差 {gap_pct:.1f}%）",
                severity="WARNING",
            ))

    # ── V-S05: Code missing rate ──
    all_courses = []
    for mg in ir["module_groups"]:
        for mod in mg["modules"]:
            all_courses.extend(mod.get("courses", []))

    total_courses = len(all_courses)
    if total_courses > 0:
        missing_count = sum(1 for c in all_courses if c.get("code") is None)
        missing_rate = missing_count / total_courses * 100

        if missing_rate > config.code_missing_block:
            errors.append(ValidationError(
                ErrorCode.V0302_CODE_MISSING_RATE,
                f"课程代码缺失率 {missing_rate:.0f}%（{missing_count}/{total_courses}）> {config.code_missing_block}%",
                severity="BLOCKING",
            ))
        elif missing_rate > config.code_missing_warn:
            warnings.append(ValidationError(
                ErrorCode.V0352_CODE_MISSING_WARN,
                f"课程代码缺失率 {missing_rate:.0f}%（{missing_count}/{total_courses}），建议补充",
                severity="WARNING",
            ))

    # ── V-S06: Duplicate course codes ──
    codes = [c["code"] for c in all_courses if c.get("code")]
    seen = set()
    duplicates = set()
    for code in codes:
        if code in seen:
            duplicates.add(code)
        seen.add(code)
    if duplicates:
        warnings.append(ValidationError(
            ErrorCode.V0353_DUPLICATE_CODE,
            f"重复课程代码：{', '.join(sorted(duplicates))}",
            severity="WARNING",
        ))

    passed = len(errors) == 0
    return ValidationResult(passed=passed, errors=errors, warnings=warnings)
