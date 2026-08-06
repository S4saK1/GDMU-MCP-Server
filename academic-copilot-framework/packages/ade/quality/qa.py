"""
Knowledge Quality Assurance — ADE Quality Layer

Implements ADR-0012: Four QA dimensions on compiled TrainingPrograms.

QA is NOT Validation. Validation checks schema correctness (hard block).
QA checks business plausibility (soft scoring with confidence levels).

Dimensions:
  ① Semantic QA — course-module assignment plausibility
  ② Duplicate QA — duplicate course detection
  ③ Credit Distribution QA — credit allocation anomalies
  ④ Module Completeness QA — expected module structure coverage

Output: KQAResult with score (0-100) and confidence_level (high/medium/low).
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional
from datetime import datetime


# ═══════════════════════════════════════════════
# Models
# ═══════════════════════════════════════════════

@dataclass
class QAIssue:
    """A single quality issue found during KQA scan."""
    type: str                    # duplicate_course | unexpected_module | low_credit_module | ...
    severity: str                # error | warning | info
    module: Optional[str]        # affected module name
    course: Optional[str]        # affected course name
    detail: str                  # human-readable explanation
    deduction: int               # score deduction (0 for info-only)


@dataclass
class KQAResult:
    """Complete KQA scan result for one TrainingProgram.

    ADR-0014: quality_status is determined by QualityGate, persisted in Registry.
    """
    program_id: str
    score: int = 100               # computed after scan
    max: int = 100
    quality_status: str = ""       # per ADR-0014: READY | ACCEPT_WITH_WARNING | REVIEW_REQUIRED
    graded_at: str = field(default_factory=lambda: datetime.now().isoformat())
    issues: list[QAIssue] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    blocking_issues: int = 0       # count of severity=error issues

    @property
    def confidence_level(self) -> str:
        if self.score >= 90:
            return "high"
        elif self.score >= 70:
            return "medium"
        return "low"

    def to_dict(self) -> dict:
        return {
            "knowledge_quality": {
                "score": self.score,
                "max": self.max,
                "quality_status": self.quality_status,
                "confidence_level": self.confidence_level,
                "blocking_issues": self.blocking_issues,
                "graded_at": self.graded_at,
                "program_id": self.program_id,
                "issues": [
                    {
                        "type": i.type,
                        "severity": i.severity,
                        "module": i.module,
                        "course": i.course,
                        "detail": i.detail,
                        "deduction": i.deduction,
                    }
                    for i in self.issues
                ],
                "warnings": self.warnings,
            }
        }


# ═══════════════════════════════════════════════
# Knowledge Base: Domain classification rules
# ═══════════════════════════════════════════════

# Module type classification by name pattern
MODULE_TYPE_RULES = {
    "公共基础": ["通识", "公共", "基础", "思政", "英语", "体育", "军事", "高等数学", "计算机基础"],
    "专业基础": ["专业基础", "学科基础", "基础医学", "解剖", "生理", "生化", "病理", "药理", "免疫"],
    "专业核心": ["专业核心", "专业必修", "内科", "外科", "妇产", "儿科", "护理", "临床", "诊断", "影像"],
    "实践": ["实践", "实习", "实验", "临床见习", "毕业设计", "毕业论文", "技能训练"],
    "选修": ["选修", "任选", "限选"],
}

# Course name → expected module type (keyword-based)
COURSE_MODULE_HINTS = {
    # Medical core courses should NOT be in 通识/公共模块
    "内科学": ["专业核心"],
    "外科学": ["专业核心"],
    "妇产科学": ["专业核心"],
    "儿科学": ["专业核心"],
    "诊断学": ["专业核心"],
    "护理学基础": ["专业核心", "专业基础"],
    "基础护理学": ["专业基础", "专业核心"],
    "内科护理学": ["专业核心"],
    "外科护理学": ["专业核心"],
    "妇产科护理学": ["专业核心"],
    "儿科护理学": ["专业核心"],
    "急危重症护理学": ["专业核心"],
    "人体解剖学": ["专业基础"],
    "组织胚胎学": ["专业基础"],
    "生理学": ["专业基础"],
    "生物化学": ["专业基础"],
    "病理学": ["专业基础"],
    "药理学": ["专业基础"],
    "医学免疫学": ["专业基础"],
    "医学微生物学": ["专业基础"],

    # General education → expected in 通识/公共模块
    "高等数学": ["公共基础", "专业基础"],
    "大学英语": ["公共基础"],
    "体育": ["公共基础"],
    "马克思主义": ["公共基础"],
    "思想道德": ["公共基础"],
    "形势与政策": ["公共基础"],
    "军事理论": ["公共基础"],
    "计算机": ["公共基础"],
    "大学生心理健康": ["公共基础"],
}

# Expected module structure per major type
EXPECTED_MODULES = {
    "护理学": {
        "required": {"公共基础", "专业核心"},    # 含专业基础（部分 Layout 合并）
        "optional": {"选修"},
        "required_alt": {"专业基础"},              # 替代：有些 Layout 拆成专业基础+专业核心
    },
    "临床医学": {
        "required": {"公共基础", "专业核心"},
        "optional": {"选修"},
        "required_alt": {"专业基础"},
    },
    "default": {
        "required": {"公共基础", "专业核心"},
        "optional": {"选修"},
        "required_alt": {"专业基础"},
    },
}


# ═══════════════════════════════════════════════
# Checkers
# ═══════════════════════════════════════════════

class SemanticChecker:
    """① Semantic QA: Check course-module assignment plausibility."""

    @staticmethod
    def check(ir_document: dict) -> list[QAIssue]:
        issues = []
        major_name = ir_document.get("major", {}).get("name", "")

        for group in ir_document.get("module_groups", []):
            for module in group.get("modules", []):
                module_name = module.get("name", "")
                module_type = module.get("type", "")
                for course in module.get("courses", []):
                    course_name = course.get("name", "")

                    # Check against known hints
                    if course_name in COURSE_MODULE_HINTS:
                        expected = COURSE_MODULE_HINTS[course_name]
                        # Determine actual module classification
                        actual_class = SemanticChecker._classify_module(module_name)

                        if actual_class not in expected and "选修" not in module_name:
                            issues.append(QAIssue(
                                type="unexpected_module_assignment",
                                severity="warning",
                                module=module_name,
                                course=course_name,
                                detail=f"'{course_name}' 预期属于 {expected} 类模块, 但出现在'{module_name}' — 需人工确认",
                                deduction=2,
                            ))

        return issues

    @staticmethod
    def _classify_module(module_name: str) -> str:
        for mtype, keywords in MODULE_TYPE_RULES.items():
            for kw in keywords:
                if kw in module_name:
                    return mtype
        return "unknown"


class DuplicateChecker:
    """② Duplicate QA: Detect duplicate course entries."""

    @staticmethod
    def check(ir_document: dict) -> list[QAIssue]:
        issues = []

        # Collect all courses: (course_name, module_name, credits)
        all_courses: list[tuple[str, str, float]] = []
        for group in ir_document.get("module_groups", []):
            for module in group.get("modules", []):
                module_name = module.get("name", "")
                for course in module.get("courses", []):
                    all_courses.append((
                        course.get("name", ""),
                        module_name,
                        course.get("credits", 0.0),
                    ))

        # Find duplicates
        seen: dict[str, list[tuple[str, float]]] = {}
        for name, module, credits in all_courses:
            if name not in seen:
                seen[name] = []
            seen[name].append((module, credits))

        for name, occurrences in seen.items():
            if len(occurrences) <= 1:
                continue

            # Deduplicate to unique (module, credits) pairs for analysis
            unique_pairs = set(occurrences)
            modules = {m for m, _ in unique_pairs}
            credits_set = {c for _, c in unique_pairs}

            if len(unique_pairs) == 1 and len(occurrences) > 1:
                # Same module, same credits, multiple occurrences → parser error
                m, c = list(unique_pairs)[0]
                severity = "error"
                detail = f"'{name}' 在模块 '{m}' 中出现 {len(occurrences)} 次 (均为 {c}学分) — 疑为 Parser 重复"
                deduction = 10
            elif len(modules) == 1:
                # Same module, different credits (e.g., theory + practice in same module)
                severity = "warning"
                detail = f"'{name}' 在同一模块 '{list(modules)[0]}' 中出现 {len(occurrences)} 次, 学分不同 — 可能为多学期或拆分"
                deduction = 0
            else:
                # Cross-module
                if len(credits_set) > 1:
                    severity = "warning"
                    detail = f"'{name}' 跨模块出现 {len(unique_pairs)} 种组合: {', '.join(f'{m}({c}学分)' for m, c in unique_pairs)} — 可能为理论+实验拆分"
                    deduction = 0
                else:
                    severity = "warning"
                    detail = f"'{name}' 跨模块出现 {len(unique_pairs)} 次, 学分相同 ({list(credits_set)[0]}) — 疑为 Parser 重复或冗余课程"
                    deduction = 3

            issues.append(QAIssue(
                type="duplicate_course",
                severity=severity,
                module=", ".join(modules),
                course=name,
                detail=detail,
                deduction=deduction,
            ))

        return issues


class CreditDistributionChecker:
    """③ Credit Distribution QA: Detect anomalous credit patterns."""

    @staticmethod
    def check(ir_document: dict) -> list[QAIssue]:
        issues = []
        total_credits = ir_document.get("total_credits", 0) or 1.0

        for group in ir_document.get("module_groups", []):
            for module in group.get("modules", []):
                module_name = module.get("name", "")
                courses = module.get("courses", [])
                module_credits = sum(c.get("credits", 0) for c in courses)
                course_count = len(courses)

                # Low credit module — likely incomplete parsing
                if module_credits < 1.0 and course_count == 0:
                    issues.append(QAIssue(
                        type="empty_module",
                        severity="error",
                        module=module_name,
                        course=None,
                        detail=f"模块 '{module_name}' 无课程 — Parser 可能未解析到内容",
                        deduction=10,
                    ))
                elif module_credits < 1.0:
                    issues.append(QAIssue(
                        type="low_credit_module",
                        severity="warning",
                        module=module_name,
                        course=None,
                        detail=f"模块 '{module_name}' 总学分仅 {module_credits} — 可能未完整解析",
                        deduction=5,
                    ))

                # Dominant module (>60% of total)
                if total_credits > 0 and module_credits / total_credits > 0.6:
                    issues.append(QAIssue(
                        type="dominant_module",
                        severity="warning",
                        module=module_name,
                        course=None,
                        detail=f"模块 '{module_name}' 占总学分 {module_credits / total_credits * 100:.0f}% — 结构异常",
                        deduction=3,
                    ))

                # Singleton with tiny credit
                if course_count == 1 and module_credits < 1.0:
                    issues.append(QAIssue(
                        type="suspicious_singleton",
                        severity="warning",
                        module=module_name,
                        course=courses[0].get("name") if courses else None,
                        detail=f"模块 '{module_name}' 仅 1 门课 ({module_credits}学分) — 培训方案结构异常",
                        deduction=2,
                    ))

        return issues


class ModuleCompletenessChecker:
    """④ Module Completeness QA: Check expected module coverage."""

    @staticmethod
    def check(ir_document: dict) -> list[QAIssue]:
        issues = []
        major_name = ir_document.get("major", {}).get("name", "")

        expected = EXPECTED_MODULES.get(
            major_name, EXPECTED_MODULES["default"]
        )
        required_expected = expected["required"]
        optional_expected = expected["optional"]
        required_alt = expected.get("required_alt", set())

        # Collect actual module names
        actual_modules: set[str] = set()
        for group in ir_document.get("module_groups", []):
            for module in group.get("modules", []):
                actual_modules.add(module.get("name", ""))

        # Classify actual modules against expectations
        actual_classified: set[str] = set()
        for name in actual_modules:
            actual_classified.add(ModuleCompletenessChecker._classify_module(name))

        # Check required: each expected type must be present OR its alt must be present
        missing_required = set()
        for req in required_expected:
            if req in actual_classified:
                continue
            # Check if any alt is present
            alts = required_alt if req in required_alt else set()
            if not (alts & actual_classified):
                missing_required.add(req)

        missing_optional = optional_expected - actual_classified

        if missing_required:
            issues.append(QAIssue(
                type="module_coverage_low",
                severity="error",
                module=None,
                course=None,
                detail=f"缺少预期必修模块类型: {', '.join(sorted(missing_required))} — Parser 可能未完整解析",
                deduction=10 * len(missing_required),
            ))

        if missing_optional:
            issues.append(QAIssue(
                type="module_coverage_partial",
                severity="warning",
                module=None,
                course=None,
                detail=f"缺少预期选修模块类型: {', '.join(sorted(missing_optional))}",
                deduction=2 * len(missing_optional),
            ))

        return issues

    @staticmethod
    def _classify_module(module_name: str) -> str:
        for mtype, keywords in MODULE_TYPE_RULES.items():
            for kw in keywords:
                if kw in module_name:
                    return mtype
        return "unknown"


# ═══════════════════════════════════════════════
# KQA Pipeline
# ═══════════════════════════════════════════════

class KnowledgeQA:
    """Run all four QA checkers on a TrainingProgram IR document.

    Returns a KQAResult with score and confidence level.
    """

    def __init__(self):
        self.checkers = [
            SemanticChecker(),
            DuplicateChecker(),
            CreditDistributionChecker(),
            ModuleCompletenessChecker(),
        ]

    def audit(self, ir_document: dict, program_id: str) -> KQAResult:
        """Run full KQA audit on a single TrainingProgram.

        Args:
            ir_document: IR document dict (ADR-0006 §4)
            program_id: program identity hash

        Returns:
            KQAResult with score and issues
        """
        result = KQAResult(program_id=program_id)
        all_issues: list[QAIssue] = []

        for checker in self.checkers:
            issues = checker.check(ir_document)
            all_issues.extend(issues)

        # Sort: errors first, then warnings, then info
        severity_order = {"error": 0, "warning": 1, "info": 2}
        all_issues.sort(key=lambda i: severity_order.get(i.severity, 99))

        # Calculate score (capped at 0)
        total_deduction = sum(i.deduction for i in all_issues)
        blocking = sum(1 for i in all_issues if i.severity == "error")

        result.issues = all_issues
        result.score = max(0, result.max - total_deduction)
        result.blocking_issues = blocking

        # Determine quality_status per ADR-0014 frozen gates
        if result.score >= 90 and blocking == 0:
            result.quality_status = "READY"
        elif result.score >= 70:
            result.quality_status = "ACCEPT_WITH_WARNING"
        else:
            result.quality_status = "REVIEW_REQUIRED"

        return result

    def batch_audit(
        self, programs: list[tuple[str, dict]]
    ) -> list[KQAResult]:
        """Run KQA on multiple programs.

        Args:
            programs: list of (program_id, ir_document) tuples

        Returns:
            list of KQAResult, one per program
        """
        return [self.audit(ir, pid) for pid, ir in programs]
