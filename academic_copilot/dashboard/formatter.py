"""Academic Dashboard — Markdown 格式化器（Commit 28 Step 4）。

把 AcademicDashboard 的只读输出格式化为 Markdown（CLI / 展示用）。
**纯函数**：输入 AcademicDashboard（或 dict）→ str，零副作用、零依赖。

风格复用 academic_view/formatter.py（Commit 24）：`# 标题` + `- 字段`
列表 + `| 表格 |` + 空行分隔 + 结尾换行——不重复创建 formatter 规范。
"""

from __future__ import annotations

from typing import Any

__all__ = ["format_dashboard_markdown"]


def format_dashboard_markdown(dashboard: Any) -> str:
    """AcademicDashboard → Markdown（基本信息 / 学业进度 / GPA /
    风险等级 / 当前问题 / 建议）。

    - 只输出 dashboard 既有字段（11 字段契约），不臆造内容；
    - gpa 无数值成绩 → 如实标注「暂无」；
    - explanations / recommendations 为空 → 如实标注「（无）」。
    """
    data = dashboard.to_dict() if hasattr(dashboard, "to_dict") else dict(dashboard)
    credits = data.get("credits") or {}
    gpa = data.get("gpa")
    gpa_line = f"{gpa:.2f}" if gpa is not None else "暂无数值成绩（不伪造）"

    lines: list[str] = [
        "# Academic Copilot Dashboard",
        "",
        "## 基本信息",
        "",
        f"- 专业：{data.get('major', '')}",
        f"- 学业状态：{data.get('academic_status', '')}",
        "",
        "## 学业进度",
        "",
        f"- 已完成学分：{credits.get('completed_credits', 0)}",
        f"- 总学分：{credits.get('required_credits', 0)}",
        f"- 剩余学分：{credits.get('remaining_credits', 0)}",
        "",
        "## GPA",
        "",
        gpa_line,
        "",
        "## 风险等级",
        "",
        f"- {data.get('risk_level', '')}",
        f"- {data.get('risk_summary', '')}",
        "",
        "## 当前问题",
        "",
    ]
    explanations = data.get("explanations") or ()
    if explanations:
        for item in explanations:
            lines.append(
                f"- **{item.get('title', '')}**：{item.get('description', '')}"
            )
    else:
        lines.append("- （无）")
    lines.extend(["", "## 建议", ""])
    recommendations = data.get("recommendations") or ()
    if recommendations:
        for action in recommendations:
            lines.append(f"- {action.get('text', '')}")
    else:
        lines.append("- （无）")
    lines.append("")
    lines.append(f"> dashboard_hash：{data.get('dashboard_hash', '')}")
    return "\n".join(lines) + "\n"
