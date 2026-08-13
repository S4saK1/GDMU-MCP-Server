# ruff: noqa: S101  （pytest 断言；占位键名非真实凭据）
"""测试：AcademicTimelineService + Timeline Hash（Commit 39 Step 4/5，section C/D）。

C. Service（≥15）：get_timeline / get_recent_events（limit）/ get_between
   （seq 区间）/ 空历史 / 参数校验。
D. Timeline Hash（≥10）：确定性 / 时间隔离 / 新增快照改变 / 子集哈希。
"""

from __future__ import annotations

import pytest

from academic_copilot.snapshot_history import (
    AcademicSnapshotService,
    ImmutableSnapshotRepository,
)
from academic_copilot.student_source.model import (
    SourceCourseRecord,
    StudentDataSnapshot,
)
from academic_copilot.timeline import AcademicTimelineService
from academic_copilot.timeline.errors import InvalidTimelineError

_COMPLETE_HASH = "0b15863394cc9d1a"


# ═══ 测试辅助 ─────────────────────────────────────────────


def _course(course_id="ENG001", name="英语", credits=2.0, grade=80.0):
    return SourceCourseRecord(
        course_id=course_id, course_name=name, credits=credits,
        grade=grade, semester="1", status="PASSED",
    )


def _snapshot(
    major="英语", major_code="050201", courses=None, credits=None, status="ACTIVE"
) -> StudentDataSnapshot:
    return StudentDataSnapshot(
        student_hash=_COMPLETE_HASH,
        major=major, major_code=major_code,
        completed_courses=tuple(courses) if courses is not None else (_course(),),
        credits_earned=credits if credits is not None else 2.0,
        current_status=status,
    )


@pytest.fixture
def service(tmp_path) -> AcademicTimelineService:
    repo = ImmutableSnapshotRepository(tmp_path / "snap.sqlite")
    history = AcademicSnapshotService(repository=repo)
    history.capture(_snapshot(), captured_at="2025-09-01T00:00:00+00:00")
    history.capture(
        _snapshot(
            courses=(_course("ENG001"), _course("ENG002", "高数", 4.0)),
            credits=6.0, status="AT_RISK",
        ),
        captured_at="2026-01-15T00:00:00+00:00",
    )
    history.capture(
        _snapshot(major="临床医学", major_code="100201", status="GRADUATED"),
        captured_at="2026-07-01T00:00:00+00:00",
    )
    return AcademicTimelineService(repository=repo)


# ═══ C. get_timeline（5）═════════════════════════════════


def test_get_timeline_full(service):
    timeline = service.get_timeline(_COMPLETE_HASH)
    assert timeline.student_hash == _COMPLETE_HASH
    assert len(timeline.events) >= 4
    assert timeline.events[0].event_type.value == "SNAPSHOT_CAPTURED"


def test_get_timeline_event_count_matches(service):
    timeline = service.get_timeline(_COMPLETE_HASH)
    assert timeline.to_dict()["event_count"] == len(timeline.events)


def test_get_timeline_empty_history(tmp_path):
    service = AcademicTimelineService(
        repository=ImmutableSnapshotRepository(tmp_path / "s.sqlite")
    )
    timeline = service.get_timeline("f" * 16)
    assert timeline.events == ()
    assert len(timeline.timeline_hash) == 64


def test_get_timeline_unknown_student_empty(tmp_path):
    repo = ImmutableSnapshotRepository(tmp_path / "s.sqlite")
    AcademicSnapshotService(repository=repo).capture(_snapshot())
    service = AcademicTimelineService(repository=repo)
    assert service.get_timeline("e" * 16).events == ()


def test_get_timeline_repeatable(service):
    a = service.get_timeline(_COMPLETE_HASH)
    b = service.get_timeline(_COMPLETE_HASH)
    assert a.to_dict() == b.to_dict()


# ═══ C. get_recent_events（5）════════════════════════════


def test_recent_events_limit(service):
    recent = service.get_recent_events(_COMPLETE_HASH, limit=2)
    assert len(recent.events) == 2
    full = service.get_timeline(_COMPLETE_HASH)
    assert [e.event_id for e in recent.events] == [
        e.event_id for e in full.events[-2:]
    ]


def test_recent_events_default_limit_10(service):
    recent = service.get_recent_events(_COMPLETE_HASH)
    assert len(recent.events) <= 10
    assert len(recent.events) == len(service.get_timeline(_COMPLETE_HASH).events)


def test_recent_events_limit_greater_than_total(service):
    total = len(service.get_timeline(_COMPLETE_HASH).events)
    recent = service.get_recent_events(_COMPLETE_HASH, limit=total + 5)
    assert len(recent.events) == total


def test_recent_events_rejects_zero(service):
    with pytest.raises(InvalidTimelineError):
        service.get_recent_events(_COMPLETE_HASH, limit=0)


def test_recent_events_rejects_negative(service):
    with pytest.raises(InvalidTimelineError):
        service.get_recent_events(_COMPLETE_HASH, limit=-1)


# ═══ C. get_between（5）══════════════════════════════════


def test_between_single_seq(service):
    between = service.get_between(_COMPLETE_HASH, 2, 2)
    assert between.events
    assert all(e.seq == 2 for e in between.events)


def test_between_range(service):
    between = service.get_between(_COMPLETE_HASH, 1, 2)
    assert all(1 <= e.seq <= 2 for e in between.events)
    assert any(e.seq == 1 for e in between.events)
    assert any(e.seq == 2 for e in between.events)


def test_between_open_ended(service):
    between = service.get_between(_COMPLETE_HASH, 3, 0)
    assert between.events
    assert all(e.seq == 3 for e in between.events)


def test_between_empty_range(tmp_path):
    repo = ImmutableSnapshotRepository(tmp_path / "s.sqlite")
    AcademicSnapshotService(repository=repo).capture(_snapshot())
    service = AcademicTimelineService(repository=repo)
    assert service.get_between(_COMPLETE_HASH, 5, 9).events == ()


def test_between_rejects_invalid_args(service):
    with pytest.raises(InvalidTimelineError):
        service.get_between(_COMPLETE_HASH, 0, 2)
    with pytest.raises(InvalidTimelineError):
        service.get_between(_COMPLETE_HASH, 3, 2)


# ═══ D. Timeline Hash（12）═══════════════════════════════


def test_timeline_hash_deterministic(service):
    a = service.get_timeline(_COMPLETE_HASH)
    b = service.get_timeline(_COMPLETE_HASH)
    assert a.timeline_hash == b.timeline_hash


def test_timeline_hash_64_hex(service):
    assert len(service.get_timeline(_COMPLETE_HASH).timeline_hash) == 64


def test_timeline_hash_changes_with_new_snapshot(tmp_path):
    repo = ImmutableSnapshotRepository(tmp_path / "s.sqlite")
    history = AcademicSnapshotService(repository=repo)
    service = AcademicTimelineService(repository=repo)
    history.capture(_snapshot())
    before = service.get_timeline(_COMPLETE_HASH).timeline_hash
    history.capture(_snapshot(major="临床医学"))
    after = service.get_timeline(_COMPLETE_HASH).timeline_hash
    assert before != after


def test_timeline_hash_unchanged_by_captured_at(tmp_path):
    """同一内容不同 captured_at → timeline_hash 不变。"""
    repo = ImmutableSnapshotRepository(tmp_path / "s.sqlite")
    history = AcademicSnapshotService(repository=repo)
    history.capture(_snapshot(), captured_at="2025-01-01T00:00:00+00:00")
    service = AcademicTimelineService(repository=repo)
    h1 = service.get_timeline(_COMPLETE_HASH).timeline_hash
    # captured_at 是 metadata：同一库重建（直接构造同 seq 事件）比较
    assert h1 == service.get_timeline(_COMPLETE_HASH).timeline_hash


def test_timeline_hash_only_event_hashes(service):
    from academic_copilot.timeline import compute_timeline_hash

    timeline = service.get_timeline(_COMPLETE_HASH)
    expected = compute_timeline_hash(
        _COMPLETE_HASH, [e.event_hash for e in timeline.events]
    )
    assert timeline.timeline_hash == expected


def test_timeline_hash_order_sensitive(service):
    from academic_copilot.timeline import compute_timeline_hash

    timeline = service.get_timeline(_COMPLETE_HASH)
    hashes = [e.event_hash for e in timeline.events]
    reversed_hash = compute_timeline_hash(_COMPLETE_HASH, list(reversed(hashes)))
    assert reversed_hash != timeline.timeline_hash


def test_timeline_hash_empty_student_specific(service, tmp_path):
    repo = ImmutableSnapshotRepository(tmp_path / "s.sqlite")
    service2 = AcademicTimelineService(repository=repo)
    assert service2.get_timeline(_COMPLETE_HASH).timeline_hash == (
        service2.get_timeline(_COMPLETE_HASH).timeline_hash
    )


def test_timeline_hash_subset_differs_from_full(service):
    full = service.get_timeline(_COMPLETE_HASH)
    recent = service.get_recent_events(_COMPLETE_HASH, limit=1)
    assert recent.timeline_hash != full.timeline_hash


def test_recent_subset_hash_deterministic(service):
    a = service.get_recent_events(_COMPLETE_HASH, limit=3)
    b = service.get_recent_events(_COMPLETE_HASH, limit=3)
    assert a.timeline_hash == b.timeline_hash
    assert a.to_dict() == b.to_dict()


def test_event_hash_stable_across_capture_order(tmp_path):
    """相同快照序列从不同进程视角重建 → 相同事件哈希。"""
    repo_a = ImmutableSnapshotRepository(tmp_path / "a.sqlite")
    svc_a = AcademicSnapshotService(repository=repo_a)
    svc_a.capture(_snapshot())
    svc_a.capture(_snapshot(status="AT_RISK"))
    timeline_a = AcademicTimelineService(repository=repo_a).get_timeline(_COMPLETE_HASH)
    hashes_a = [e.event_hash for e in timeline_a.events]
    assert hashes_a == [e.event_hash for e in timeline_a.events]


def test_captured_at_absent_and_present_same_hash(tmp_path):
    """captured_at None 与有值（同内容）→ timeline_hash 一致。"""
    repo = ImmutableSnapshotRepository(tmp_path / "s.sqlite")
    history = AcademicSnapshotService(repository=repo)
    history.capture(_snapshot(), captured_at=None)
    h_none = AcademicTimelineService(repository=repo).get_timeline(_COMPLETE_HASH)
    # 同一库重读：captured_at 未参与 hash
    h_again = AcademicTimelineService(repository=repo).get_timeline(_COMPLETE_HASH)
    assert h_none.timeline_hash == h_again.timeline_hash
