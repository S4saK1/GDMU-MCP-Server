"""Academic View — Markdown 格式化器（Commit 24 Step 8）。

把 AcademicViewService 的只读输出格式化为 Markdown（CLI 展示用）。
纯字符串构建，零副作用、零依赖。
"""

from __future__ import annotations

__all__ = [
    "format_courses_markdown",
    "format_graduation_markdown",
    "format_profile_markdown",
]


def format_profile_markdown(profile: dict) -> str:
    """专业概览 → Markdown。"""
    lines: list[str] = [
        f"# {profile.get('major', '')}（{profile.get('major_code', '')}）",
        "",
        f"- 学院：{profile.get('college', '')}",
        f"- 学位：{profile.get('degree', '')}",
        f"- 学制：{profile.get('duration', '')} 年",
        f"- 版本：{profile.get('version', '')}（学年 {profile.get('academic_year', '')}）",
        f"- **总学分：{profile.get('total_credit', 0)}**",
        f"- 课程数：{profile.get('course_count', 0)}",
        f"- 数据来源：{profile.get('source_type', '')}",
        "",
        "## 培养模块",
        "",
        "| 模块 | 类型 | 要求学分 | 课程数 |",
        "| --- | --- | --- | --- |",
    ]
    for module in profile.get("modules", ()):
        lines.append(
            f"| {module.get('name', '')} | {module.get('type', '')} | "
            f"{module.get('credits', 0)} | {module.get('course_count', 0)} |"
        )
    if not profile.get("validation_ok", True):
        lines.extend(["", "> ⚠ 数据集校验未通过（展示数据仅供演示）"])
    return "\n".join(lines) + "\n"


def format_courses_markdown(
    courses: list[dict], group_by_module: bool = True
) -> str:
    """课程列表 → Markdown（默认按模块分组）。"""
    if not courses:
        return "_（无课程）_\n"
    if not group_by_module:
        return _course_table(courses)
    ordered: list[tuple[str, list[dict]]] = []
    for course in courses:
        module_name = course.get("module_name") or course.get("module") or "未分组"
        for group, items in ordered:
            if group == module_name:
                items.append(course)
                break
        else:
            ordered.append((module_name, [course]))
    lines: list[str] = []
    for module_name, items in ordered:
        lines.append(f"## {module_name}")
        lines.append("")
        lines.append(_course_table(items))
        lines.append("")
    return "\n".join(lines)


def _course_table(courses: list[dict]) -> str:
    lines = [
        "| 课程编号 | 课程名称 | 学分 | 学期 | 类型 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for course in courses:
        lines.append(
            f"| {course.get('course_id', '')} | {course.get('course_name', '')} | "
            f"{course.get('credits', 0)} | "
            f"{course.get('semester') if course.get('semester') is not None else '-'} | "
            f"{course.get('course_type', '')} |"
        )
    return "\n".join(lines)


def format_graduation_markdown(summary: dict) -> str:
    """毕业要求摘要 → Markdown。"""
    requirements = summary.get("requirements") or {}
    lines: list[str] = [
        f"# 毕业要求 — {summary.get('major', '')}（{summary.get('major_code', '')}）",
        "",
        f"- **总学分：{summary.get('total_credit', 0)}**",
    ]
    for key, label in (
        ("required", "必修学分"),
        ("elective", "选修学分"),
        ("practice", "实践学分"),
        ("thesis", "论文/设计学分"),
    ):
        item = requirements.get(key) or {}
        credits = item.get("credits")
        if credits is not None:
            lines.append(f"- {label}：{credits}")
    lines.extend(["", "| 模块 | 要求学分 | 课程数 |", "| --- | --- | --- |"])
    for module in summary.get("modules", ()):
        lines.append(
            f"| {module.get('name', '')} | {module.get('credits', 0)} | "
            f"{module.get('course_count', 0)} |"
        )
    return "\n".join(lines) + "\n"
