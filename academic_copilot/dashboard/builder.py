"""AcademicDashboardBuilder — Dashboard 只读组合器（Commit 28 Step 3）。

把 Commit 25/26/27 三层 + StudentProfile 组合为 AcademicDashboard：

    StudentProfile（context.student：profile_hash）
      + AcademicContext（context_hash / graduation_status / gpa）
      + AcademicPlan（plan_hash / credits / risk / recommendations）
      + AcademicExplanation（explanation_hash / explanations / summary）
        │  build(student_profile, context, plan, explanation)
        ▼
    AcademicDashboard{student_hash, major, academic_status, credits, gpa,
                      risk_level, risk_summary, plan_summary, explanations,
                      recommendations, dashboard_hash}

- **只组合不重算**：GPA / 风险 / 毕业状态等指标全部回声既有层输出，
  本层只组织字段 + 生成确定性 plan_summary 文本（risk_summary 复用
  explanation.summary，不重写）；
- dashboard_hash = SHA256(student_hash, profile_hash, context_hash,
  plan_hash, explanation_hash)（复用五个既有哈希，不重新计算任何指标）；
- 输入鸭子类型（对象或 dict），不 import ADE；
- 零副作用：不写任何仓库、不修改输入、不自动决策 / 选课 / 改成绩。
"""

from __future__ import annotations

from typing import Any

from academic_copilot.dashboard.model import (
    AcademicDashboard,
    compute_dashboard_hash,
)

__all__ = ["AcademicDashboardBuilder"]


def _field(obj: Any, name: str, default: Any = ""):
    """对象或 dict 统一字段访问（鸭子类型）。"""
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _insight_dict(insight: Any) -> dict:
    """intelligence 段 → dict（对象或 dict 统一；None → 空）。"""
    if insight is None:
        return {}
    if isinstance(insight, dict):
        return insight
    if hasattr(insight, "to_dict"):
        return dict(insight.to_dict())
    return {}


def _plan_summary(plan: Any) -> str:
    """规划摘要（确定性模板；只组织已有字段，不重算任何指标）。"""
    remaining = float(_field(plan, "remaining_credits", 0.0) or 0.0)
    missing = tuple(_field(plan, "missing_courses", ()) or ())
    actions = tuple(_field(plan, "recommended_actions", ()) or ())
    return (
        f"剩余学分 {remaining:.1f}；缺失核心课程 {len(missing)} 门；"
        f"建议 {len(actions)} 条。"
    )


class AcademicDashboardBuilder:
    """Dashboard 组合器（无状态，只读；确定性输出）。"""

    def build(
        self,
        student_profile: Any,
        context: Any,
        plan: Any,
        explanation: Any,
    ) -> AcademicDashboard:
        """StudentProfile + Context + Plan + Explanation → AcademicDashboard。

        推导（全部回声 / 组织，零重新计算）：
        - student_hash / major：plan 回声（口径一致）；
        - academic_status：context.intelligence.graduation_status.status
          （无 ADE 回声 → UNKNOWN，不伪造毕业判定）；
        - credits：{completed_credits, required_credits, remaining_credits}
          （plan 回声）；
        - gpa：context.intelligence.gpa（无数值成绩 → None）；
        - risk_level：plan.risk_level 回声；
        - risk_summary：explanation.summary 复用（确定性文本）；
        - plan_summary：_plan_summary 确定性模板；
        - explanations / recommendations：回声（确定性排序由既有层保证）；
        - dashboard_hash：SHA256(五元组既有哈希)。
        """
        insight = _insight_dict(_field(context, "intelligence", None))
        graduation_status = insight.get("graduation_status") or {}
        academic_status = str(
            graduation_status.get("status", "") or "UNKNOWN"
        )
        gpa = insight.get("gpa")

        credits = {
            "completed_credits": float(
                _field(plan, "completed_credits", 0.0) or 0.0
            ),
            "required_credits": float(
                _field(plan, "required_credits", 0.0) or 0.0
            ),
            "remaining_credits": float(
                _field(plan, "remaining_credits", 0.0) or 0.0
            ),
        }
        risk_level = _field(plan, "risk_level", "LOW")
        explanations = tuple(_field(explanation, "explanations", ()) or ())
        recommendations = tuple(
            _field(plan, "recommended_actions", ()) or ()
        )

        student_hash = str(_field(plan, "student_hash", "") or "")
        dashboard_hash = compute_dashboard_hash(
            student_hash,
            str(_field(student_profile, "profile_hash", "") or ""),
            str(_field(context, "context_hash", "") or ""),
            str(_field(plan, "plan_hash", "") or ""),
            str(_field(explanation, "explanation_hash", "") or ""),
        )

        return AcademicDashboard(
            student_hash=student_hash,
            major=str(_field(plan, "major", "") or ""),
            academic_status=academic_status,
            credits=credits,
            gpa=gpa,
            risk_level=risk_level,
            risk_summary=str(_field(explanation, "summary", "") or ""),
            plan_summary=_plan_summary(plan),
            explanations=explanations,
            recommendations=recommendations,
            dashboard_hash=dashboard_hash,
        )
