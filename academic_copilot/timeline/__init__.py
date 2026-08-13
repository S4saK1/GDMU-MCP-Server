"""Academic Timeline Layer（Commit 39）——Snapshot History → 用户可读的历史。

    Snapshot History（ImmutableSnapshotRepository，Source of Truth）
        ↓ 只读：get_history → diff(A,B) → 事件模板
    Academic Timeline（Derived Read Model，每次查询动态构建，零持久化）
        ↓
    Timeline View（formatter / CLI / MCP / kernel dict）

把 Commit 38 的 Snapshot A → B → C 组织成「我的学业状态是怎么一步一步
变化的」：

    Timeline:
      2025-09  SNAPSHOT_CAPTURED / COURSE_ADDED / CREDIT_CHANGED
      2026-01  COURSE_CHANGED / STATUS_CHANGED
      2026-07  MAJOR_CHANGED / SNAPSHOT_CAPTURED

核心原则：**Timeline ≠ Diff ≠ Intelligence**。

- Timeline Event 不是 Diff：Diff 是原始数据差异，Event 是用户可读事件
  （title / summary / details 模板）；
- Timeline 是**只读派生模型**：绝不修改 snapshot_history DB、绝不
  refresh / capture / acquisition；Snapshot History 是唯一 Source of Truth；
- Timeline 不进入 Academic Core 任何 hash（dashboard_hash /
  profile_hash / context_hash / plan_hash / explanation_hash 零漂移）；
- Timeline **绝不计算 GPA / Risk / Graduation / Planning / 趋势 / 推荐**。

架构边界：本包只依赖 stdlib + snapshot_history（repository / diff /
model）+ student_source.model + 本包内部；禁止 import acquisition /
webui / mcp / kernel / context / planning / explanation / dashboard /
intelligence / student_profile / ADE / LLM / Agent / RAG / 网络库。

- errors.py   TimelineError 体系（INVALID_TIMELINE_EVENT / INVALID_TIMELINE）
- model.py    TimelineEventType / AcademicTimelineEvent / AcademicTimeline
              （event_hash / timeline_hash 确定性，时间无关）
- service.py  AcademicTimelineService（get_timeline / get_recent_events /
              get_between；事件生成纯模板）
- formatter.py format_timeline_markdown / group_events_by_month（纯函数）
"""

from academic_copilot.timeline.errors import (
    INVALID_TIMELINE,
    INVALID_TIMELINE_EVENT,
    InvalidTimelineError,
    InvalidTimelineEventError,
    TimelineError,
)
from academic_copilot.timeline.formatter import (
    format_timeline_markdown,
    group_events_by_month,
)
from academic_copilot.timeline.model import (
    AcademicTimeline,
    AcademicTimelineEvent,
    TimelineEventType,
    compute_event_hash,
    compute_timeline_hash,
)
from academic_copilot.timeline.service import AcademicTimelineService

__all__ = [
    "INVALID_TIMELINE",
    "INVALID_TIMELINE_EVENT",
    "AcademicTimeline",
    "AcademicTimelineEvent",
    "AcademicTimelineService",
    "InvalidTimelineError",
    "InvalidTimelineEventError",
    "TimelineError",
    "TimelineEventType",
    "compute_event_hash",
    "compute_timeline_hash",
    "format_timeline_markdown",
    "group_events_by_month",
]
