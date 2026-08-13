"""Academic Planning Layer（Commit 26 — Academic Planning Layer）。

在 Commit 25 Academic Copilot Context 之上构建**确定性学业规划层**：

    AcademicContext（Commit 25）
        │  AcademicPlanner.plan(context)   ← 只读规则装配，零写入
        ▼
    AcademicPlan{student_hash, major, completed_credits, required_credits,
                 remaining_credits, missing_courses, risk_level,
                 recommended_actions, plan_hash}

- model.py   AcademicPlan（frozen，9 字段）+ compute_plan_hash
             （SHA256 稳定字段，**禁止时间字段**）
- rules.py   确定性规则表（credit gap / 必修缺失 / 核心缺失 /
             risk 分级 / 建议生成，纯函数）
- planner.py AcademicPlanner.plan(context)（鸭子类型输入，不 import ADE）

定位：**只读规划层**。deterministic / read-only / explainable；
零写入、零状态流转：不修改数据库 / 成绩 / 培养方案，不自动选课；
无 Agent / 无 LLM / 无 RAG / 无向量数据库。上层（kernel / mcp）
组合本层输出规划查询。
"""

from academic_copilot.planning.model import AcademicPlan, compute_plan_hash
from academic_copilot.planning.planner import AcademicPlanner
from academic_copilot.planning.rules import (
    build_actions,
    classify_risk,
    credit_gap,
    extract_mandatory_shortfall,
    extract_missing_core,
)

__all__ = [
    "AcademicPlan",
    "AcademicPlanner",
    "build_actions",
    "classify_risk",
    "compute_plan_hash",
    "credit_gap",
    "extract_mandatory_shortfall",
    "extract_missing_core",
]
