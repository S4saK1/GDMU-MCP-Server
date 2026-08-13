"""AcademicPlanner — 确定性学业规划器（Commit 26 Step 5）。

把 Commit 25 Academic Copilot Context 只读装配为 AcademicPlan：

    AcademicContext（AcademicCopilotContext，Commit 25）
        │  student 段：credits_completed / credits_required
        │  knowledge 段：major（数据集口径）
        │  intelligence 段：缺失核心课程 / 必修缺口（Commit 23 规则输出）
        ▼
    AcademicPlanner.plan(context)  ← 纯规则装配（rules.py），零写入
        ▼
    AcademicPlan{student_hash, major, completed_credits, required_credits,
                 remaining_credits, missing_courses, risk_level,
                 recommended_actions, plan_hash}

- plan.risk_level 用**本层规则**（rules.classify_risk，Step 4 规格），
  不等同 intelligence 段整体风险（Commit 23 规则表口径不同）；
- 全部输出来自 context 三段只读数据 + 确定性规则；**不修改 context**、
  不修改数据库 / 成绩 / 培养方案，**不自动选课**；
- 输入鸭子类型：context 只需 .student_hash / .student（credits_*）/
  .intelligence（to_dict 或 dict）/ .knowledge（dict）——不 import ADE。

本模块零副作用：不写任何仓库、不触发任何状态流转、不调外部服务。
"""

from __future__ import annotations

from typing import Any

from academic_copilot.planning.model import AcademicPlan
from academic_copilot.planning.rules import (
    build_actions,
    classify_risk,
    credit_gap,
    extract_mandatory_shortfall,
    extract_missing_core,
)

__all__ = ["AcademicPlanner"]


class AcademicPlanner:
    """学业规划器（无状态，只读；确定性输出）。"""

    def plan(self, context: Any) -> AcademicPlan:
        """AcademicContext → AcademicPlan（Commit 26 Step 5）。

        推导（全部确定性）：
        - completed_credits = student 段 credits_completed；
        - required_credits = student 段 credits_required（知识包 total_credits）；
        - remaining_credits = credit_gap(required, completed)（clamp 0）；
        - missing_courses = intelligence 段缺失核心课程（排序去重）；
        - risk_level = classify_risk(remaining, missing_courses)
          （**本层规则**：HIGH 缺核心或剩余>=20 / MEDIUM 10-20 / LOW <10）；
        - recommended_actions = build_actions(...)（确定性建议）。
        """
        student = getattr(context, "student", None)
        insight = getattr(context, "intelligence", None)
        knowledge = getattr(context, "knowledge", None) or {}

        completed = round(float(getattr(student, "credits_completed", 0.0) or 0.0), 2)
        required = round(float(getattr(student, "credits_required", 0.0) or 0.0), 2)
        remaining = credit_gap(required, completed)

        missing_core = extract_missing_core(insight)
        mandatory_shortfall = extract_mandatory_shortfall(insight)
        risk = classify_risk(remaining, missing_core)
        actions = build_actions(
            remaining,
            mandatory_shortfall,
            missing_core,
            required_credits=required,
            completed_credits=completed,
        )
        major = str(knowledge.get("major") or "") or str(
            getattr(student, "major", "") or ""
        )

        return AcademicPlan(
            student_hash=str(getattr(context, "student_hash", "") or ""),
            major=major,
            completed_credits=completed,
            required_credits=required,
            remaining_credits=remaining,
            missing_courses=missing_core,
            risk_level=risk,
            recommended_actions=actions,
        )
