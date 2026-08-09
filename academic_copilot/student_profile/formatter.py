"""Student Academic Profile — Markdown 格式化器（Commit 25）。

把 StudentAcademicView 的只读输出格式化为 Markdown（CLI/展示用）。
纯字符串构建，零副作用、零依赖。
"""

from __future__ import annotations

from typing import Any

__all__ = ["format_progress_markdown"]


def format_progress_markdown(view: Any) -> str:
    """学业进度 → Markdown（学生信息 + 进度 + 缺口）。"""
    profile = view.get_profile()
    progress = view.get_progress()
    lines: list[str] = [
        f"# 学业进度 — {profile.get('name', '')}（{profile.get('major', '')}）",
        "",
        f"- 专业：{profile.get('major', '')}（{profile.get('major_code', '')}）",
        f"- 入学年级：{profile.get('grade', '')}｜学年：{profile.get('academic_year', '')}",
        f"- **已获学分：{progress.get('earned_credit', 0)} / "
        f"{progress.get('total_credit', 0)}**"
        f"（完成率 {progress.get('completion_rate', 0):.2%}）",
        "",
        "## 模块进度",
        "",
        "| 模块 | 要求学分 | 已获学分 | 课程 | 状态 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for module in progress.get("module_progress", ()):
        lines.append(
            f"| {module.get('name', '')} | {module.get('required_credits', 0)} | "
            f"{module.get('earned_credits', 0)} | "
            f"{module.get('passed_course_count', 0)}/{module.get('course_count', 0)} | "
            f"{'✅ 完成' if module.get('completed') else '⏳ 进行中'} |"
        )
    missing = progress.get("missing_requirements", ())
    if missing:
        lines.extend(["", "## 未完成毕业要求", ""])
        for item in missing:
            lines.append(
                f"- {item.get('name', '')}：缺 {item.get('missing_credits', 0)} 学分"
                f"（还缺 {item.get('missing_course_count', 0)} 门课程）"
            )
    else:
        lines.extend(["", "> 毕业要求全部完成 ✅"])
    return "\n".join(lines) + "\n"
