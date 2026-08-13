"""AcademicExplanationBuilder — 确定性解释构建器（Commit 27 Step 5）。

把 Commit 26 AcademicPlan + Commit 25 AcademicContext 只读装配为
AcademicExplanation：

    AcademicPlan（缺口 / 缺失课程 / 风险分级）
      + AcademicContext（intelligence 段：gpa / 必修缺口）
        │  build(plan, context)
        ▼
    AcademicExplanation{student_hash, major, risk_level,
                        explanations[ExplanationItem...], summary,
                        explanation_hash}

- **同输入 → 同 hash / 同输出**（explanation_hash 时间无关、可复现）；
- 输入鸭子类型：plan 需 student_hash / major / risk_level / credits_* /
  missing_courses；context 需 .intelligence（to_dict 或 dict，gpa 与
  MANDATORY_CREDITS risk）——不 import ADE；
- 必修缺口**复用** planning.rules.extract_mandatory_shortfall（不重写）；
- 零副作用：不写任何仓库、不修改输入、不自动选课、无 LLM。
"""

from __future__ import annotations

from typing import Any

from academic_copilot.explanation.model import AcademicExplanation
from academic_copilot.explanation.rules import (
    build_explanations,
    build_summary,
)
from academic_copilot.planning.rules import extract_mandatory_shortfall

__all__ = ["AcademicExplanationBuilder"]


class AcademicExplanationBuilder:
    """解释构建器（无状态，只读；确定性输出）。"""

    def build(self, plan: Any, context: Any) -> AcademicExplanation:
        """AcademicPlan + AcademicContext → AcademicExplanation。

        推导（全部确定性）：
        - student_hash / major / risk_level：回声 plan（口径一致）；
        - required / completed / remaining / missing_courses：plan 段；
        - gpa：context.intelligence.gpa（无数值成绩 → None，不触发 GPA_RISK）；
        - mandatory_shortfall：context.intelligence 段（MANDATORY_CREDITS
          risk，复用 planning.rules 提取）；
        - explanations：rules.build_explanations（固定顺序 + KEEP_PACE 兜底）；
        - summary：rules.build_summary（确定性模板）。
        """
        insight = getattr(context, "intelligence", None)
        if insight is None and isinstance(context, dict):
            insight = context.get("intelligence")
        gpa = getattr(insight, "gpa", None) if insight is not None else None
        if gpa is None and isinstance(insight, dict):
            gpa = insight.get("gpa")
        mandatory_shortfall = extract_mandatory_shortfall(insight or {})

        explanations = build_explanations(
            required_credit=float(
                getattr(plan, "required_credits", 0.0) or 0.0
            ),
            completed_credit=float(
                getattr(plan, "completed_credits", 0.0) or 0.0
            ),
            remaining_credit=float(
                getattr(plan, "remaining_credits", 0.0) or 0.0
            ),
            missing_courses=getattr(plan, "missing_courses", ()) or (),
            gpa=gpa,
            mandatory_shortfall=mandatory_shortfall,
        )
        risk_level = getattr(plan, "risk_level", "LOW")
        summary = build_summary(risk_level, explanations)

        return AcademicExplanation(
            student_hash=str(getattr(plan, "student_hash", "") or ""),
            major=str(getattr(plan, "major", "") or ""),
            risk_level=risk_level,
            explanations=explanations,
            summary=summary,
        )
