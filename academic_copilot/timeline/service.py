"""AcademicTimelineService — Snapshot History → Academic Timeline（Commit 39）。

Timeline 是**纯只读派生模型**（Derived Read Model）：

    Snapshot History（ImmutableSnapshotRepository，Source of Truth）
        ↓ get_history()（按 seq = capture order）
    diff(A, B) → AcademicSnapshotDiff（Commit 38 原样复用，零重算）
        ↓ 事件生成（纯模板映射，无任何 Intelligence）
    AcademicTimelineEvent（7 种）→ 按生成顺序排列 → AcademicTimeline

硬性边界（本模块**零写入、零网络、零 acquisition**）：
- 只读 repository.get_history() / record.academic_snapshot；
- 绝不修改 snapshot_history DB / 不 update / 不 delete / 不重新 capture /
  不 refresh / 不调用 StudentDataSource；
- Timeline 从历史 Snapshot **动态构建**，不持久化为第二个 SQLite；
- 事件生成只做「diff 数据 → 标题/摘要/细节模板」的机械映射——
  **绝不推导 GPA / Risk / Graduation / Planning**。

事件生成规则（每对 Snapshot A→B，确定性顺序）：
    COURSE_ADDED → COURSE_REMOVED → COURSE_CHANGED → CREDIT_CHANGED
    → STATUS_CHANGED → MAJOR_CHANGED → SNAPSHOT_CAPTURED(B)
首快照（无 before）只生成 SNAPSHOT_CAPTURED（建立基线——不把首快照的
全部课程标为 added）。

查询接口：
- get_timeline(student_hash)：完整 Timeline（事件按 seq 递增）；
- get_recent_events(student_hash, limit)：时间尾部的最近 N 条；
- get_between(student_hash, start, end)：seq 区间 [start, end]
  （end=0 → 无上界，到最新）。
"""

from __future__ import annotations

from typing import Any

from academic_copilot.snapshot_history.diff import compute_snapshot_diff
from academic_copilot.snapshot_history.repository import (
    ImmutableSnapshotRepository,
)
from academic_copilot.student_source.model import StudentDataSnapshot
from academic_copilot.timeline.errors import InvalidTimelineError
from academic_copilot.timeline.model import (
    AcademicTimeline,
    AcademicTimelineEvent,
    TimelineEventType,
)

__all__ = ["AcademicTimelineService"]

# 课程变化字段 → 显示标签（summary 用；只映射 diff 已报告的字段）
_FIELD_LABELS = {
    "course_id": "课程编号",
    "course_name": "课程名称",
    "credits": "学分",
    "grade": "成绩",
    "semester": "学期",
    "status": "状态",
}


def _fmt_number(value: Any) -> str:
    """数字展示：float 用 g 格式（2.0 → "2"），None → "-"。"""
    if value is None:
        return "-"
    if isinstance(value, float):
        return f"{value:g}"
    return str(value)


class AcademicTimelineService:
    """只读 Timeline 服务（依赖 ImmutableSnapshotRepository）。"""

    def __init__(
        self, repository: ImmutableSnapshotRepository | None = None
    ):
        self._repository = repository or ImmutableSnapshotRepository()

    @property
    def repository(self) -> ImmutableSnapshotRepository:
        return self._repository

    # ── 查询接口 ─────────────────────────────────────────

    def get_timeline(self, student_hash: str) -> AcademicTimeline:
        """完整 Timeline：history（seq ASC）→ 逐对 diff → 事件。

        空历史 → 空 Timeline（events=[], timeline_hash 确定性；**不是错误**）。
        """
        records = self._repository.get_history(student_hash)
        events = self._build_events(records)
        return AcademicTimeline(student_hash=student_hash, events=events)

    def get_recent_events(
        self, student_hash: str, limit: int = 10
    ) -> AcademicTimeline:
        """最近 N 条事件（时间尾部，保持生成顺序）。

        - limit < 1 → 抛错（不静默吞参数错误）；
        - limit >= 事件总数 → 返回完整 Timeline。
        """
        if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
            raise InvalidTimelineError("limit 必须为正整数")
        timeline = self.get_timeline(student_hash)
        tail = timeline.events[-limit:]
        return AcademicTimeline(student_hash=student_hash, events=tail)

    def get_between(
        self, student_hash: str, start: int, end: int = 0
    ) -> AcademicTimeline:
        """seq 区间 [start, end] 内的事件（含边界；end=0 → 到最新）。

        - start 必须 ≥ 1；end == 0 表示无上界，否则 end ≥ start；
        - 区间内无事件 → 空 Timeline。
        """
        if not isinstance(start, int) or isinstance(start, bool) or start < 1:
            raise InvalidTimelineError("start 必须为正整数（≥1）")
        if end != 0 and (
            not isinstance(end, int)
            or isinstance(end, bool)
            or end < start
        ):
            raise InvalidTimelineError(
                "end 必须为 0（无上界）或 ≥ start"
            )
        timeline = self.get_timeline(student_hash)
        selected = tuple(
            e
            for e in timeline.events
            if e.seq is not None and e.seq >= start and (end == 0 or e.seq <= end)
        )
        return AcademicTimeline(student_hash=student_hash, events=selected)

    # ── 事件构建（纯模板，无 Intelligence）───────────────

    def _build_events(
        self, records: Any,
    ) -> tuple[AcademicTimelineEvent, ...]:
        """记录序列（seq ASC）→ 事件序列（确定性）。"""
        events: list[AcademicTimelineEvent] = []
        previous: Any = None
        for record in records:
            if previous is None:
                events.append(_snapshot_captured_event(record))
            else:
                try:
                    before_snapshot = StudentDataSnapshot.from_dict(
                        previous.academic_snapshot
                    )
                    after_snapshot = StudentDataSnapshot.from_dict(
                        record.academic_snapshot
                    )
                except (TypeError, ValueError, AttributeError) as e:
                    raise InvalidTimelineError(
                        "历史 payload 损坏，无法重建 StudentDataSnapshot"
                    ) from e
                diff = compute_snapshot_diff(before_snapshot, after_snapshot)
                events.extend(
                    _diff_to_events(diff, previous, record)
                )
                events.append(_snapshot_captured_event(record))
            previous = record
        return tuple(events)


# ── 事件模板（确定性；before/after 记录用于 major_code 与 metadata）──


def _snapshot_captured_event(record: Any) -> AcademicTimelineEvent:
    """SNAPSHOT_CAPTURED：每个 Snapshot 在 Timeline 中定位。

    details = {snapshot_digest, session_id, seq}；captured_at 只作为
    顶层显示 metadata，**不进 event_hash**。
    """
    details = {
        "snapshot_digest": record.snapshot_digest,
        "session_id": record.session_id,
        "seq": record.seq,
    }
    return AcademicTimelineEvent(
        student_hash=record.student_hash,
        seq=record.seq,
        snapshot_digest=record.snapshot_digest,
        session_id=record.session_id,
        event_type=TimelineEventType.SNAPSHOT_CAPTURED,
        title="学业快照",
        summary=f"第 {record.seq} 次学业快照已捕获",
        details=details,
        before=None,
        after=None,
        captured_at=record.captured_at,
    )


def _diff_to_events(
    diff: Any, before_record: Any, after_record: Any
) -> list[AcademicTimelineEvent]:
    """A→B diff → 事件（COURSE_ADDED → ... → MAJOR_CHANGED，确定性顺序）。"""
    student_hash = diff.student_hash
    seq = after_record.seq
    snapshot_digest = after_record.snapshot_digest
    session_id = after_record.session_id
    captured_at = after_record.captured_at

    events: list[AcademicTimelineEvent] = []

    for course in diff.added_courses:
        events.append(
            AcademicTimelineEvent(
                student_hash=student_hash,
                seq=seq,
                snapshot_digest=snapshot_digest,
                session_id=session_id,
                event_type=TimelineEventType.COURSE_ADDED,
                title="新增课程",
                summary=(
                    f"{course.get('course_name') or course.get('course_id')}"
                    f"（+{_fmt_number(course.get('credits'))} 学分）"
                ),
                details=_course_details(course),
                before=None,
                after=_jsonable(course),
                captured_at=captured_at,
            )
        )

    for course in diff.removed_courses:
        events.append(
            AcademicTimelineEvent(
                student_hash=student_hash,
                seq=seq,
                snapshot_digest=snapshot_digest,
                session_id=session_id,
                event_type=TimelineEventType.COURSE_REMOVED,
                title="移除课程",
                summary=(
                    course.get("course_name") or course.get("course_id")
                ),
                details=_course_details(course),
                before=_jsonable(course),
                after=None,
                captured_at=captured_at,
            )
        )

    for item in diff.changed_courses:
        changes = {
            field_name: {
                "before": _jsonable(item["before"].get(field_name)),
                "after": _jsonable(item["after"].get(field_name)),
            }
            for field_name in item["changes"]
        }
        course_name = (
            item["after"].get("course_name")
            or item["after"].get("course_id")
            or item.get("course_key")
        )
        parts = [
            f"{_FIELD_LABELS.get(f, f)} {_fmt_number(c['before'])} → "
            f"{_fmt_number(c['after'])}"
            for f, c in changes.items()
        ]
        events.append(
            AcademicTimelineEvent(
                student_hash=student_hash,
                seq=seq,
                snapshot_digest=snapshot_digest,
                session_id=session_id,
                event_type=TimelineEventType.COURSE_CHANGED,
                title="课程发生变化",
                summary=f"{course_name}：{'；'.join(parts)}",
                details={
                    "course_id": str(item["after"].get("course_id") or ""),
                    "course_name": str(course_name),
                    "changes": changes,
                },
                before=_jsonable(item["before"]),
                after=_jsonable(item["after"]),
                captured_at=captured_at,
            )
        )

    if diff.credits_before != diff.credits_after:
        events.append(
            AcademicTimelineEvent(
                student_hash=student_hash,
                seq=seq,
                snapshot_digest=snapshot_digest,
                session_id=session_id,
                event_type=TimelineEventType.CREDIT_CHANGED,
                title="学分变化",
                summary=(
                    f"学分 {_fmt_number(diff.credits_before)} → "
                    f"{_fmt_number(diff.credits_after)}"
                    f"（{diff.credit_delta:+g}）"
                ),
                details={
                    "before": diff.credits_before,
                    "after": diff.credits_after,
                    "delta": diff.credit_delta,
                },
                before=diff.credits_before,
                after=diff.credits_after,
                captured_at=captured_at,
            )
        )

    if diff.status_before != diff.status_after:
        events.append(
            AcademicTimelineEvent(
                student_hash=student_hash,
                seq=seq,
                snapshot_digest=snapshot_digest,
                session_id=session_id,
                event_type=TimelineEventType.STATUS_CHANGED,
                title="学籍状态变化",
                summary=f"{diff.status_before} → {diff.status_after}",
                details={
                    "before": diff.status_before,
                    "after": diff.status_after,
                },
                before=diff.status_before,
                after=diff.status_after,
                captured_at=captured_at,
            )
        )

    major_code_before = str(
        before_record.academic_snapshot.get("major_code") or ""
    )
    major_code_after = str(
        after_record.academic_snapshot.get("major_code") or ""
    )
    if (
        diff.major_before != diff.major_after
        or major_code_before != major_code_after
    ):
        events.append(
            AcademicTimelineEvent(
                student_hash=student_hash,
                seq=seq,
                snapshot_digest=snapshot_digest,
                session_id=session_id,
                event_type=TimelineEventType.MAJOR_CHANGED,
                title="专业变化",
                summary=(
                    f"{diff.major_before or '-'} → {diff.major_after or '-'}"
                ),
                details={
                    "major_before": diff.major_before,
                    "major_after": diff.major_after,
                    "major_code_before": major_code_before,
                    "major_code_after": major_code_after,
                },
                before=diff.major_before,
                after=diff.major_after,
                captured_at=captured_at,
            )
        )

    return events


# ── 内部 ─────────────────────────────────────────────────


def _course_details(course: Any) -> dict:
    """课程 dict → details（course_id/course_name/credits/grade/semester/status）。"""
    return {
        "course_id": str(course.get("course_id") or ""),
        "course_name": str(course.get("course_name") or ""),
        "credits": course.get("credits"),
        "grade": course.get("grade"),
        "semester": course.get("semester"),
        "status": str(course.get("status") or ""),
    }


def _jsonable(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict):
        return dict(value)
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    return str(value)
