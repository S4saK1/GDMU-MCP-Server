"""AcademicTimelineEvent / AcademicTimeline — Timeline 数据模型（Commit 39）。

把 Commit 38 的 Immutable Snapshot History 组织为**用户可以理解的历史事件**
（Timeline = Derived Read Model，Snapshot History = Source of Truth）：

    Snapshot A → Snapshot B → Snapshot C
        ↓ diff(A,B) / diff(B,C)
    AcademicTimelineEvent（7 种 event_type）
        ↓ 按 seq 排序
    AcademicTimeline（timeline_hash = SHA256(ordered event hashes)）

**Timeline Event 不是 Diff**：
- AcademicSnapshotDiff = 两个 Snapshot 之间的原始数据差异；
- AcademicTimelineEvent = 用户可读的历史事件（title / summary / details）。

例如 diff 的 `changed_courses: [{grade: 58 → 78}]` 生成一条
`COURSE_CHANGED`（details.course_name + changes.grade.before/after），
但**绝不**推断「GPA 提升 0.3」——任何 GPA / Risk / Graduation /
Planning 推导都是 Intelligence（Commit 40+ 范畴）。

事件类型（Enum）：
    SNAPSHOT_CAPTURED  每个 Snapshot 在 Timeline 中定位（基线/每次捕获）
    COURSE_ADDED       新增课程
    COURSE_REMOVED     移除课程
    COURSE_CHANGED     课程字段变化（grade/credits/semester/status/...）
    CREDIT_CHANGED     已获学分变化（纯减法 delta，不推导风险）
    STATUS_CHANGED     学籍状态变化（如 ACTIVE → GRADUATED，不解释毕业）
    MAJOR_CHANGED      专业名/专业代码变化（不解释转专业）

**Determinism**：
- `event_hash` = SHA256(student_hash, snapshot_digest, event_type,
  canonical(details))——**不含 captured_at / generated_at / 随机 UUID**；
- `event_id` = SHA256(canonical(全稳定字段))——同内容必然同 id；
- `timeline_hash` = SHA256(canonical(ordered [event_hash, ...]))——
  同一历史必然相同；仅时间 metadata 改变不变；新增 Snapshot 则变。

**边界**：
- 只读派生层：不修改 snapshot_history DB / 不 refresh / 不 acquisition；
- 不 import Academic Core / Intelligence / ADE / 网络库；
- PII-free：只回声 student_hash（确定性脱敏哈希）。
"""

from __future__ import annotations

import enum
import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any

from academic_copilot.timeline.errors import (
    InvalidTimelineError,
    InvalidTimelineEventError,
)

__all__ = [
    "AcademicTimeline",
    "AcademicTimelineEvent",
    "TimelineEventType",
    "compute_timeline_hash",
]

# student_hash 形态（与全项目同口径：16 位 fixture 哈希或 64 位 SHA-256）
_HEX_HASH = re.compile(r"^[0-9a-fA-F]{16,64}$")

# sha256 摘要形态（64 hex，小写）
_SHA256_HEX = re.compile(r"^[0-9a-f]{64}$")


def _canonical_json(value: Any) -> str:
    """确定性 JSON：sort_keys + ensure_ascii=False（与既有层同风格）。"""
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def _sha256(seed: Any) -> str:
    """确定性 64-hex 摘要（canonical JSON + sha256）。"""
    return hashlib.sha256(_canonical_json(seed).encode("utf-8")).hexdigest()


def _normalize_student_hash(value: str) -> str:
    if not isinstance(value, str):
        raise InvalidTimelineEventError("student_hash 必须为字符串")
    key = value.strip().lower()
    if not _HEX_HASH.fullmatch(key):
        raise InvalidTimelineEventError(
            "student_hash 必须为确定性 hex 哈希（16-64 hex），绝不允许 PII"
        )
    return key


def _normalize_hash64(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not _SHA256_HEX.fullmatch(value.strip().lower()):
        raise InvalidTimelineEventError(
            f"{field_name} 必须为 64 位 hex（sha256 摘要）"
        )
    return value.strip().lower()


class TimelineEventType(enum.Enum):
    """Timeline 事件类型（7 种，全部是数据层事件，非 Intelligence）。"""

    SNAPSHOT_CAPTURED = "SNAPSHOT_CAPTURED"
    COURSE_ADDED = "COURSE_ADDED"
    COURSE_REMOVED = "COURSE_REMOVED"
    COURSE_CHANGED = "COURSE_CHANGED"
    CREDIT_CHANGED = "CREDIT_CHANGED"
    STATUS_CHANGED = "STATUS_CHANGED"
    MAJOR_CHANGED = "MAJOR_CHANGED"


# 事件生成顺序（同一 snapshot 对内确定性的输出顺序）
_EVENT_TYPE_ORDER = (
    TimelineEventType.COURSE_ADDED,
    TimelineEventType.COURSE_REMOVED,
    TimelineEventType.COURSE_CHANGED,
    TimelineEventType.CREDIT_CHANGED,
    TimelineEventType.STATUS_CHANGED,
    TimelineEventType.MAJOR_CHANGED,
)


def compute_event_hash(
    student_hash: str,
    snapshot_digest: str,
    event_type: TimelineEventType,
    details: dict,
) -> str:
    """确定性 event_hash：SHA256(四元组)，**不含任何时间 / 随机**。

    规则（Commit 39 section 十二）：
        SHA256(student_hash, snapshot_digest, event_type, canonical(details))

    - student_hash：脱敏标识（回声，稳定字段）；
    - snapshot_digest：事件所属（after）Snapshot 的 digest；
    - event_type：枚举值字符串；
    - details：结构化细节 dict（sort_keys 序列化，字段序无关）；
    - captured_at / generated_at / 随机 UUID **绝不参与**。
    """
    return _sha256(
        {
            "student_hash": str(student_hash or "").strip().lower(),
            "snapshot_digest": str(snapshot_digest or "").strip().lower(),
            "event_type": event_type.value,
            "details": dict(details or {}),
        }
    )


@dataclass(frozen=True)
class AcademicTimelineEvent:
    """一条用户可读的 Timeline 事件（纯数据、确定性、PII-free）。

    Attributes:
        student_hash: 学生标识（确定性脱敏哈希）。
        seq: 所属（after）Snapshot 的 repository 插入序列（capture
            order；SNAPSHOT_CAPTURED 为该快照自身 seq）。
        snapshot_digest: 所属（after）Snapshot digest（64-hex）。
        session_id: Commit 37 确定性 session（回声记录）。
        event_type: TimelineEventType（7 种数据层事件）。
        title: 短标题（确定性模板，如「课程成绩发生变化」）。
        summary: 一句话摘要（确定性模板，如「综合英语 IV 成绩 72 → 86」）。
        details: 结构化细节（按事件类型；只含实际发生变化的字段）。
        before / after: 该事件涉及的前/后标量或课程 dict（无则 None）。
        captured_at: 显示用 metadata（**不进 event_hash / event_id**）。
        event_id: 全稳定字段指纹（SHA256，时间无关）。
        event_hash: spec 十二四元组指纹（SHA256，时间无关）。

    保证：frozen / immutable / deterministic / PII-free。
    """

    student_hash: str
    seq: int | None
    snapshot_digest: str
    session_id: str
    event_type: TimelineEventType
    title: str
    summary: str
    details: dict = field(default_factory=dict)
    before: Any = None
    after: Any = None
    captured_at: str | None = None
    event_id: str = ""
    event_hash: str = ""

    def __post_init__(self):
        object.__setattr__(
            self, "student_hash", _normalize_student_hash(self.student_hash)
        )
        if self.seq is not None and (
            not isinstance(self.seq, int)
            or isinstance(self.seq, bool)
            or self.seq < 0
        ):
            raise InvalidTimelineEventError("seq 必须为非负整数或 None")
        object.__setattr__(
            self,
            "snapshot_digest",
            _normalize_hash64(self.snapshot_digest, "snapshot_digest"),
        )
        object.__setattr__(
            self, "session_id", _normalize_hash64(self.session_id, "session_id")
        )
        if not isinstance(self.event_type, TimelineEventType):
            raise InvalidTimelineEventError(
                "event_type 必须为 TimelineEventType 枚举"
            )
        if self.captured_at is not None and not isinstance(self.captured_at, str):
            raise InvalidTimelineEventError("captured_at 必须为字符串或 None")
        object.__setattr__(self, "details", dict(self.details or {}))
        expected_hash = compute_event_hash(
            self.student_hash,
            self.snapshot_digest,
            self.event_type,
            self.details,
        )
        if self.event_hash and self.event_hash != expected_hash:
            raise InvalidTimelineEventError(
                "event_hash 与稳定字段不一致（captured_at 不得参与）"
            )
        object.__setattr__(self, "event_hash", expected_hash)
        if not self.event_id:
            object.__setattr__(
                self,
                "event_id",
                _sha256(
                    {
                        "student_hash": self.student_hash,
                        "seq": self.seq,
                        "snapshot_digest": self.snapshot_digest,
                        "session_id": self.session_id,
                        "event_type": self.event_type.value,
                        "title": self.title,
                        "summary": self.summary,
                        "details": self.details,
                        "before": _jsonable(self.before),
                        "after": _jsonable(self.after),
                    }
                ),
            )
        elif not _SHA256_HEX.fullmatch(str(self.event_id)):
            raise InvalidTimelineEventError("event_id 必须为 64 位 hex")

    # ── 序列化（确定性字段序）────────────────────────────

    def to_dict(self) -> dict:
        """确定性输出（captured_at 为显示 metadata，不进 hash 但可展示）。"""
        return {
            "event_id": self.event_id,
            "student_hash": self.student_hash,
            "seq": self.seq,
            "snapshot_digest": self.snapshot_digest,
            "session_id": self.session_id,
            "event_type": self.event_type.value,
            "title": self.title,
            "summary": self.summary,
            "details": dict(self.details),
            "before": _jsonable(self.before),
            "after": _jsonable(self.after),
            "captured_at": self.captured_at,
            "event_hash": self.event_hash,
        }


def compute_timeline_hash(student_hash: str, event_hashes: Any) -> str:
    """确定性 timeline_hash：SHA256(canonical(student_hash, ordered event hashes))。

    - 同一历史（相同事件序列）→ 相同 timeline_hash；
    - 仅时间 metadata（captured_at）改变 → **不变**（event_hash 时间无关）；
    - 新增 Snapshot → 事件序列变化 → timeline_hash 变化；
    - 删除不允许（Snapshot History append-only）。
    """
    return _sha256(
        {
            "student_hash": str(student_hash or "").strip().lower(),
            "events": [str(h) for h in (event_hashes or ())],
        }
    )


@dataclass(frozen=True)
class AcademicTimeline:
    """一名学生的完整（或子集）Timeline（只读派生模型）。

    Attributes:
        student_hash: 学生标识（确定性脱敏哈希）。
        events: 按生成顺序（= capture order，seq 递增）排列的事件元组。
        timeline_hash: SHA256(ordered event hashes)——时间无关、可复现。
    """

    student_hash: str
    events: tuple = field(default_factory=tuple)
    timeline_hash: str = ""

    def __post_init__(self):
        object.__setattr__(
            self, "student_hash", _normalize_student_hash(self.student_hash)
        )
        events = tuple(self.events)
        for event in events:
            if not isinstance(event, AcademicTimelineEvent):
                raise InvalidTimelineError(
                    "events 必须是 AcademicTimelineEvent 实例"
                )
            if event.student_hash != self.student_hash:
                raise InvalidTimelineError(
                    "事件 student_hash 与 Timeline 不一致（禁止跨学生混入）"
                )
        object.__setattr__(self, "events", events)
        if not self.timeline_hash:
            object.__setattr__(
                self,
                "timeline_hash",
                compute_timeline_hash(
                    self.student_hash, [e.event_hash for e in events]
                ),
            )
        elif not _SHA256_HEX.fullmatch(str(self.timeline_hash)):
            raise InvalidTimelineError("timeline_hash 必须为 64 位 hex")

    def to_dict(self) -> dict:
        """确定性输出（字段序固定；无任何时间字段参与 hash）。"""
        return {
            "student_hash": self.student_hash,
            "event_count": len(self.events),
            "events": [e.to_dict() for e in self.events],
            "timeline_hash": self.timeline_hash,
        }


# ── 内部 ─────────────────────────────────────────────────


def _jsonable(value: Any) -> Any:
    """before/after 归一为可 JSON 序列化（dict 原样；None 保留）。"""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict):
        return dict(value)
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    to_dict = getattr(value, "to_dict", None)
    if callable(to_dict):
        return to_dict()
    return str(value)
