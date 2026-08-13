"""Academic Dashboard View Layer（Commit 28 — Academic Dashboard View Layer）。

组合 Commit 25 AcademicContext + Commit 26 AcademicPlan + Commit 27
AcademicExplanation + StudentProfile 为**学生视角综合学业状态展示**：

    AcademicContext → AcademicPlanner → AcademicPlan
                                              → AcademicExplanationBuilder → AcademicExplanation
        │                    │                     │
        └────────────────────┴─────────┬───────────┘
                              AcademicDashboardBuilder.build(student_profile, context, plan, explanation)
                                              │
                                              ▼
                        AcademicDashboard{student_hash, major, academic_status, credits,
                                          gpa, risk_level, risk_summary, plan_summary,
                                          explanations, recommendations, dashboard_hash}
                                              │  formatter（纯函数）
                                              ▼
                                          Markdown（MCP / CLI 展示）

- model.py     AcademicDashboard（frozen，11 字段）+ compute_dashboard_hash
               （SHA256(student_hash, profile_hash, context_hash, plan_hash,
               explanation_hash)——禁止 timestamp / random / PII）
- builder.py   AcademicDashboardBuilder（只组合不重算，鸭子输入，不 import ADE）
- formatter.py format_dashboard_markdown（纯函数，复用 academic_view 风格）

定位：**Academic Copilot Presentation Layer**（View Model / Read Model /
Formatter / Dashboard Query）。零写入、零状态流转；无 Agent / 无 LLM /
无 RAG / 无向量数据库 / 无自动决策 / 无自动修改成绩 / 无自动选课 /
无自动毕业审核。上层（kernel / mcp / CLI）组合本层输出展示查询。
"""

from academic_copilot.dashboard.builder import AcademicDashboardBuilder
from academic_copilot.dashboard.formatter import format_dashboard_markdown
from academic_copilot.dashboard.model import (
    AcademicDashboard,
    compute_dashboard_hash,
)

__all__ = [
    "AcademicDashboard",
    "AcademicDashboardBuilder",
    "compute_dashboard_hash",
    "format_dashboard_markdown",
]
