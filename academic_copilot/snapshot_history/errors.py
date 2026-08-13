"""Snapshot History 层错误契约（Commit 38）。

统一错误体系——历史层**不吞异常**，错误携带稳定 code 向上传播：

    SnapshotHistoryError（基类，继承 ValueError）
    ├── InvalidSnapshotRecordError   INVALID_SNAPSHOT_RECORD  记录数据非法（400）
    └── SnapshotNotFoundError        SNAPSHOT_NOT_FOUND      快照/学生无历史记录（404）

约定：`SnapshotNotFoundError` 用于「未知快照 digest / 无历史学生」的
只读查询（get / diff 的前置解析）；重复 capture 是**幂等**的，不算错误。
"""

from __future__ import annotations

__all__ = [
    "INVALID_SNAPSHOT_RECORD",
    "SNAPSHOT_NOT_FOUND",
    "InvalidSnapshotRecordError",
    "SnapshotHistoryError",
    "SnapshotNotFoundError",
]

INVALID_SNAPSHOT_RECORD = "INVALID_SNAPSHOT_RECORD"
SNAPSHOT_NOT_FOUND = "SNAPSHOT_NOT_FOUND"


class SnapshotHistoryError(ValueError):
    """Snapshot History 层错误基类（继承 ValueError，兼容既有 catch 契约）。

    每个错误携带稳定 code（INVALID_SNAPSHOT_RECORD / SNAPSHOT_NOT_FOUND），
    detail 为可读描述。
    """

    code = "SNAPSHOT_HISTORY_ERROR"

    def __init__(self, detail: str = ""):
        super().__init__(detail)
        self.detail = str(detail)

    def to_dict(self) -> dict:
        return {"code": self.code, "detail": self.detail}


class InvalidSnapshotRecordError(SnapshotHistoryError):
    """Snapshot 记录数据非法（student_hash / digest / 派生哈希不合法）。"""

    code = INVALID_SNAPSHOT_RECORD


class SnapshotNotFoundError(SnapshotHistoryError):
    """快照不存在（未知 digest / 该学生无历史记录）。"""

    code = SNAPSHOT_NOT_FOUND
