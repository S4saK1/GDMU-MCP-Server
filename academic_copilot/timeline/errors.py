"""Academic Timeline 层错误契约（Commit 39）。

统一错误体系——Timeline 是纯只读派生层，**不吞异常**：

    TimelineError（基类，继承 ValueError）
    ├── InvalidTimelineEventError   INVALID_TIMELINE_EVENT  事件数据非法（400）
    └── InvalidTimelineError        INVALID_TIMELINE        Timeline 数据非法（400）

约定：查询空历史 → 空 Timeline（`events=[]`，**不是错误**——与学生无
快照历史一致）；参数非法（limit ≤ 0、start > end、未知学生标识）→
按类型抛错。
"""

from __future__ import annotations

__all__ = [
    "INVALID_TIMELINE",
    "INVALID_TIMELINE_EVENT",
    "InvalidTimelineError",
    "InvalidTimelineEventError",
    "TimelineError",
]

INVALID_TIMELINE_EVENT = "INVALID_TIMELINE_EVENT"
INVALID_TIMELINE = "INVALID_TIMELINE"


class TimelineError(ValueError):
    """Timeline 层错误基类（继承 ValueError，兼容既有 catch 契约）。"""

    code = "TIMELINE_ERROR"

    def __init__(self, detail: str = ""):
        super().__init__(detail)
        self.detail = str(detail)

    def to_dict(self) -> dict:
        return {"code": self.code, "detail": self.detail}


class InvalidTimelineEventError(TimelineError):
    """Timeline 事件数据非法（student_hash / digest / hash 不合法）。"""

    code = INVALID_TIMELINE_EVENT


class InvalidTimelineError(TimelineError):
    """AcademicTimeline 数据非法（student_hash / timeline_hash 不合法）。"""

    code = INVALID_TIMELINE
