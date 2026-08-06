"""MCP tool schemas - ADE Stage 5.6 (ADR-0031)."""

from __future__ import annotations

TOOL_SPECS = (
    {
        "name": "academic.get_status",
        "description": "查询当前毕业状态（FAIL/PASS + 证据）",
        "input": {"student_profile": "StudentProfile"},
    },
    {
        "name": "academic.check_risk",
        "description": "解释当前风险（风险等级 + 证据原因）",
        "input": {"student_profile": "StudentProfile"},
    },
    {
        "name": "academic.what_if",
        "description": "模拟学业方案（如补修/删除课程）",
        "input": {"student_profile": "StudentProfile", "operations": "list[dict]"},
    },
    {
        "name": "academic.plan_recovery",
        "description": "生成补救路径（约束搜索，确定性）",
        "input": {"student_profile": "StudentProfile", "goal": "dict"},
    },
    {
        "name": "academic.explain_decision",
        "description": "人类可读的决策解释",
        "input": {"student_profile": "StudentProfile", "query_text": "str"},
    },
)


def tool_names() -> list[str]:
    return [spec["name"] for spec in TOOL_SPECS]
