"""Academic Timeline — Markdown 格式化器（Commit 39）。

把 AcademicTimeline 的只读输出格式化为 Markdown（CLI / 展示用）。
**纯函数**：输入 AcademicTimeline（或 dict）→ str，零副作用、零依赖。

风格复用 dashboard/formatter.py（Commit 28）：`# 标题` + `## 小节` +
`### 事件` + `- 字段` + 结尾 hash 引用行——不重复创建 formatter 规范。

分组规则（**仅展示用，不影响任何 hash**）：
- 按事件 captured_at 的 `YYYY-MM` 分组（显示时新→旧）；
- captured_at 为空（无时间 metadata）→ 归入「未标注时间」组，
  排在最后（确定性）；
- 组内事件保持生成顺序（seq 递增）。

本格式化器只输出 Timeline 既有字段：事件类型 / 标题 / 摘要 / 课程名 /
学分 / 成绩等——**绝不添加任何 AI 推荐 / 趋势 / 解释**。
"""

from __future__ import annotations

from typing import Any

__all__ = ["format_timeline_markdown", "group_events_by_month"]

_UNKNOWN_MONTH = "未标注时间"


def group_events_by_month(events: Any) -> list[tuple[str, list[dict]]]:
    """事件 dict 列表 → [(月份, 事件列表)]（显示顺序：新→旧，确定性）。

    - 月份键 = captured_at[:7]（如 2025-09）；无 captured_at → 未标注时间；
    - 组内保持原顺序；组间按月份字符串降序（未标注时间恒在最后）。
    """
    grouped: dict[str, list[dict]] = {}
    for event in events:
        data = event.to_dict() if hasattr(event, "to_dict") else dict(event)
        captured_at = data.get("captured_at") or ""
        month = str(captured_at)[:7] if captured_at else _UNKNOWN_MONTH
        grouped.setdefault(month, []).append(dict(data))
    months = sorted((m for m in grouped if m != _UNKNOWN_MONTH), reverse=True)
    months.append(_UNKNOWN_MONTH)
    return [(m, grouped[m]) for m in months if m in grouped]


def format_timeline_markdown(timeline: Any) -> str:
    """AcademicTimeline → Markdown（按月份分组，新→旧）。

    - 只输出既有字段（event_type / title / summary / details 关键值）；
    - 空 Timeline → 标题 + 「（暂无事件）」+ hash footer；
    - 末尾引用 timeline_hash（确定性、时间无关）。
    """
    data = timeline.to_dict() if hasattr(timeline, "to_dict") else dict(timeline)
    student_hash = data.get("student_hash", "")
    events = data.get("events") or ()
    timeline_hash = data.get("timeline_hash", "")

    lines: list[str] = [
        "# Academic Timeline",
        "",
        f"> student_hash：{student_hash}",
        "",
    ]
    if not events:
        lines.extend(["- （暂无事件）", ""])
    else:
        for month, month_events in group_events_by_month(events):
            lines.append(f"## {month}")
            lines.append("")
            for event in month_events:
                lines.append(f"### {event.get('event_type', '')}")
                title = event.get("title", "")
                summary = event.get("summary", "")
                line = f"{title}：{summary}" if title and summary else title or summary
                lines.append(line)
                lines.append("")
    lines.append(f"> timeline_hash：{timeline_hash}")
    return "\n".join(lines) + "\n"
