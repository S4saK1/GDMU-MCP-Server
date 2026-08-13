"""Academic Explanation Layer（Commit 27 — Academic Explanation Layer）。

在 Commit 26 AcademicPlan + Commit 25 AcademicContext 之上构建
**确定性解释层**：

    AcademicContext → AcademicPlanner → AcademicPlan
                                            │  AcademicExplanationBuilder.build(plan, context)
                                            ▼
                      AcademicExplanation{student_hash, major, risk_level,
                                          explanations[ExplanationItem...],
                                          summary, explanation_hash}

- model.py   ExplanationItem（type/title/description/evidence/rule）+
             AcademicExplanation + compute_explanation_hash
             （SHA256 稳定字段，**禁止 timestamp / random / PII**）
- rules.py   确定性解释规则（CREDIT_GAP / CORE_COURSE_MISSING /
             GPA_RISK / MANDATORY_COURSE_MISSING / KEEP_PACE + summary）
- builder.py AcademicExplanationBuilder.build(plan, context)
             （同输入 → 同 hash / 同输出；鸭子类型，不 import ADE）

定位：**只读解释层**。deterministic / structured / explainable /
read-only；零写入、零状态流转；无 Agent / 无 LLM / 无 RAG / 无向量数据库。
上层（kernel / mcp）组合本层输出解释查询。
"""

from academic_copilot.explanation.builder import AcademicExplanationBuilder
from academic_copilot.explanation.model import (
    AcademicExplanation,
    ExplanationItem,
    compute_explanation_hash,
)
from academic_copilot.explanation.rules import (
    EXPLANATION_TYPES,
    GPA_RISK_THRESHOLD,
    build_explanations,
    build_summary,
    explain_core_course_missing,
    explain_credit_gap,
    explain_gpa_risk,
    explain_mandatory_course_missing,
)

__all__ = [
    "EXPLANATION_TYPES",
    "GPA_RISK_THRESHOLD",
    "AcademicExplanation",
    "AcademicExplanationBuilder",
    "ExplanationItem",
    "build_explanations",
    "build_summary",
    "compute_explanation_hash",
    "explain_core_course_missing",
    "explain_credit_gap",
    "explain_gpa_risk",
    "explain_mandatory_course_missing",
]
