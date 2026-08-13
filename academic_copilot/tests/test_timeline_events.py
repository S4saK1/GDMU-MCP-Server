# ruff: noqa: S101  （pytest 断言；占位键名非真实凭据）
"""测试：Timeline 事件生成 + 顺序（Commit 39 Step 3，section B/E）。

B. Event Generation（≥25）：7 种事件类型逐一生成规则 / details /
   before/after / 不重复生成等价事件 / 不计算 Intelligence。
E. Ordering（≥10）：capture order（seq）/ 对内固定顺序 / 跨对交错 /
   原始顺序保留 / 确定性。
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
from academic_copilot.timeline.model import TimelineEventType

_COMPLETE_HASH = "0b15863394cc9d1a"


# ═══ 测试辅助 ─────────────────────────────────────────────


def _course(course_id="ENG001", name="英语", credits=2.0, grade=80.0,
            semester="1", status="PASSED") -> SourceCourseRecord:
    return SourceCourseRecord(
        course_id=course_id, course_name=name, credits=credits,
        grade=grade, semester=semester, status=status,
    )


def _snapshot(
    major="英语",
    major_code="050201",
    courses=None,
    credits=None,
    status="ACTIVE",
) -> StudentDataSnapshot:
    return StudentDataSnapshot(
        student_hash=_COMPLETE_HASH,
        major=major,
        major_code=major_code,
        completed_courses=tuple(courses) if courses is not None else (_course(),),
        credits_earned=credits if credits is not None else 2.0,
        current_status=status,
    )


def _timeline_of(tmp_path, *snapshots):
    """snapshots → 历史 → Timeline 事件元组（每张快照 capture 一次）。"""
    repo = ImmutableSnapshotRepository(tmp_path / "snap.sqlite")
    service = AcademicSnapshotService(repository=repo)
    for snap in snapshots:
        service.capture(snap, captured_at=None)
    timeline = AcademicTimelineService(repository=repo).get_timeline(_COMPLETE_HASH)
    return timeline.events


def _types(events):
    return [e.event_type for e in events]


# ═══ B. 基线 / Snapshot 事件（6）═════════════════════════


def test_single_snapshot_only_captured(tmp_path):
    events = _timeline_of(tmp_path, _snapshot())
    assert _types(events) == [TimelineEventType.SNAPSHOT_CAPTURED]


def test_first_snapshot_is_baseline_no_course_added(tmp_path):
    """首快照 49 门课不产生 COURSE_ADDED（基线，不刷屏）。"""
    courses = tuple(_course(f"ENG{i:03d}") for i in range(10))
    events = _timeline_of(tmp_path, _snapshot(courses=courses, credits=20.0))
    assert _types(events) == [TimelineEventType.SNAPSHOT_CAPTURED]


def test_captured_details(tmp_path):
    events = _timeline_of(tmp_path, _snapshot())
    details = events[0].details
    assert set(details) == {"snapshot_digest", "session_id", "seq"}
    assert len(details["snapshot_digest"]) == 64
    assert len(details["session_id"]) == 64
    assert details["seq"] == 1


def test_captured_summary_contains_seq(tmp_path):
    events = _timeline_of(tmp_path, _snapshot())
    assert "第 1 次" in events[0].summary


def test_each_snapshot_has_captured_event(tmp_path):
    """N 张快照 → N 个 SNAPSHOT_CAPTURED。"""
    events = _timeline_of(
        tmp_path,
        _snapshot(),
        _snapshot(major="临床医学", major_code="100201"),
        _snapshot(major="临床医学", major_code="100201", status="GRADUATED"),
    )
    captured = [e for e in events if e.event_type is TimelineEventType.SNAPSHOT_CAPTURED]
    assert len(captured) == 3


def test_captured_carries_after_snapshot_identity(tmp_path):
    events = _timeline_of(tmp_path, _snapshot(), _snapshot(major="临床医学"))
    major = next(e for e in events if e.event_type is TimelineEventType.MAJOR_CHANGED)
    captured = [
        e for e in events if e.event_type is TimelineEventType.SNAPSHOT_CAPTURED
    ][1]
    assert captured.snapshot_digest == major.snapshot_digest
    assert captured.session_id == major.session_id
    assert captured.seq == 2


# ═══ B. COURSE_ADDED / COURSE_REMOVED（6）════════════════


def test_course_added_event(tmp_path):
    events = _timeline_of(
        tmp_path,
        _snapshot(),
        _snapshot(courses=(_course("ENG001"), _course("ENG002", "高数", 4.0)), credits=6.0),
    )
    added = [e for e in events if e.event_type is TimelineEventType.COURSE_ADDED]
    assert len(added) == 1
    assert added[0].details["course_id"] == "ENG002"
    assert added[0].details["course_name"] == "高数"
    assert added[0].details["credits"] == 4.0
    assert added[0].after["course_id"] == "ENG002"
    assert added[0].before is None


def test_course_added_details_full_contract(tmp_path):
    events = _timeline_of(
        tmp_path,
        _snapshot(),
        _snapshot(courses=(_course("ENG002", "高数", 4.0, grade=88.0),), credits=4.0),
    )
    added = next(e for e in events if e.event_type is TimelineEventType.COURSE_ADDED)
    assert set(added.details) == {
        "course_id", "course_name", "credits", "grade", "semester", "status",
    }


def test_course_added_summary(tmp_path):
    events = _timeline_of(
        tmp_path,
        _snapshot(),
        _snapshot(courses=(_course("ENG002", "高数", 4.0),), credits=4.0),
    )
    added = next(e for e in events if e.event_type is TimelineEventType.COURSE_ADDED)
    assert "高数" in added.summary
    assert "4" in added.summary


def test_course_removed_event(tmp_path):
    events = _timeline_of(
        tmp_path,
        _snapshot(courses=(_course("ENG001"), _course("ENG002", "高数")), credits=4.0),
        _snapshot(courses=(_course("ENG001"),), credits=2.0),
    )
    removed = [e for e in events if e.event_type is TimelineEventType.COURSE_REMOVED]
    assert len(removed) == 1
    assert removed[0].details["course_id"] == "ENG002"
    assert removed[0].before["course_id"] == "ENG002"
    assert removed[0].after is None


def test_added_removed_not_duplicated(tmp_path):
    """同对变化只生成一种事件，不重复（added ≠ removed 双写）。"""
    events = _timeline_of(
        tmp_path,
        _snapshot(),
        _snapshot(courses=(_course("ENG001"), _course("ENG002", "高数")), credits=4.0),
    )
    assert _types(events).count(TimelineEventType.COURSE_ADDED) == 1
    assert _types(events).count(TimelineEventType.COURSE_REMOVED) == 0


# ═══ B. COURSE_CHANGED（8）═══════════════════════════════


def _changed_pair():
    """(before_snapshot, after_snapshot)：仅 grade 变化。"""
    before = _snapshot(courses=(_course("ENG001", grade=58.0),))
    after = _snapshot(courses=(_course("ENG001", grade=78.0),))
    return before, after


def test_grade_changed_event(tmp_path):
    before, after = _changed_pair()
    events = _timeline_of(tmp_path, before, after)
    changed = [e for e in events if e.event_type is TimelineEventType.COURSE_CHANGED]
    assert len(changed) == 1
    assert changed[0].details["course_name"] == "英语"
    assert changed[0].details["changes"] == {
        "grade": {"before": 58.0, "after": 78.0},
    }


def test_course_changed_before_after(tmp_path):
    before, after = _changed_pair()
    events = _timeline_of(tmp_path, before, after)
    changed = next(e for e in events if e.event_type is TimelineEventType.COURSE_CHANGED)
    assert changed.before["grade"] == 58.0
    assert changed.after["grade"] == 78.0
    assert changed.before["course_id"] == "ENG001"


def test_changed_only_actual_fields(tmp_path):
    before = _snapshot(courses=(_course("ENG001", grade=58.0),))
    after = _snapshot(courses=(_course("ENG001", grade=78.0),))
    events = _timeline_of(tmp_path, before, after)
    changed = next(e for e in events if e.event_type is TimelineEventType.COURSE_CHANGED)
    assert set(changed.details["changes"]) == {"grade"}


def test_credits_field_changed(tmp_path):
    before = _snapshot(courses=(_course("ENG001", credits=2.0),), credits=2.0)
    after = _snapshot(courses=(_course("ENG001", credits=3.0),), credits=3.0)
    events = _timeline_of(tmp_path, before, after)
    changed = next(e for e in events if e.event_type is TimelineEventType.COURSE_CHANGED)
    assert changed.details["changes"]["credits"] == {"before": 2.0, "after": 3.0}


def test_semester_field_changed(tmp_path):
    before = _snapshot(courses=(_course("ENG001", semester="1"),))
    after = _snapshot(courses=(_course("ENG001", semester="2"),))
    events = _timeline_of(tmp_path, before, after)
    changed = next(e for e in events if e.event_type is TimelineEventType.COURSE_CHANGED)
    assert changed.details["changes"]["semester"] == {"before": "1", "after": "2"}


def test_course_status_field_changed(tmp_path):
    before = _snapshot(courses=(_course("ENG001", status="PASSED"),))
    after = _snapshot(courses=(_course("ENG001", status="FAILED"),), credits=0.0)
    events = _timeline_of(tmp_path, before, after)
    changed = next(e for e in events if e.event_type is TimelineEventType.COURSE_CHANGED)
    assert changed.details["changes"]["status"] == {
        "before": "PASSED", "after": "FAILED",
    }


def test_multiple_changed_fields_one_event(tmp_path):
    """grade + credits 同时变 → 一条 COURSE_CHANGED（不拆多条）。"""
    before = _snapshot(courses=(_course("ENG001", credits=2.0, grade=58.0),), credits=2.0)
    after = _snapshot(courses=(_course("ENG001", credits=3.0, grade=78.0),), credits=3.0)
    events = _timeline_of(tmp_path, before, after)
    changed = [e for e in events if e.event_type is TimelineEventType.COURSE_CHANGED]
    assert len(changed) == 1
    assert set(changed[0].details["changes"]) == {"credits", "grade"}


def test_no_gpa_risk_graduation_in_details(tmp_path):
    """COURSE_CHANGED 不携带 gpa_delta / risk_delta / graduation_delta。"""
    before, after = _changed_pair()
    events = _timeline_of(tmp_path, before, after)
    for e in events:
        text = str(e.details).lower()
        for token in ("gpa", "risk", "graduation", "predict", "trend"):
            assert token not in text


# ═══ B. CREDIT_CHANGED（5）═══════════════════════════════


def test_credit_changed_event(tmp_path):
    before = _snapshot(courses=(_course("ENG001"),), credits=2.0)
    after = _snapshot(courses=(_course("ENG001"), _course("ENG002", "高数", 4.0)), credits=6.0)
    events = _timeline_of(tmp_path, before, after)
    credit = [e for e in events if e.event_type is TimelineEventType.CREDIT_CHANGED]
    assert len(credit) == 1
    assert credit[0].details == {"before": 2.0, "after": 6.0, "delta": 4.0}
    assert credit[0].before == 2.0
    assert credit[0].after == 6.0


def test_credit_delta_is_plain_subtraction(tmp_path):
    before = _snapshot(courses=(_course("ENG001"), _course("ENG002", "高数")), credits=4.0)
    after = _snapshot(courses=(_course("ENG001"),), credits=2.0)
    events = _timeline_of(tmp_path, before, after)
    credit = next(e for e in events if e.event_type is TimelineEventType.CREDIT_CHANGED)
    assert credit.details["delta"] == -2.0


def test_no_credit_event_when_unchanged(tmp_path):
    before = _snapshot(courses=(_course("ENG001", grade=58.0),), credits=2.0)
    after = _snapshot(courses=(_course("ENG001", grade=78.0),), credits=2.0)
    events = _timeline_of(tmp_path, before, after)
    assert TimelineEventType.CREDIT_CHANGED not in _types(events)


def test_credit_changed_no_risk_derivation(tmp_path):
    before = _snapshot(courses=(_course("ENG001"),), credits=2.0)
    after = _snapshot(courses=(_course("ENG001"), _course("ENG002", "高数", 4.0)), credits=6.0)
    events = _timeline_of(tmp_path, before, after)
    credit = next(e for e in events if e.event_type is TimelineEventType.CREDIT_CHANGED)
    for token in ("risk", "gpa", "graduation"):
        assert token not in str(credit.details).lower()


def test_credit_summary_format(tmp_path):
    before = _snapshot(courses=(_course("ENG001"),), credits=2.0)
    after = _snapshot(courses=(_course("ENG001"), _course("ENG002", "高数", 4.0)), credits=6.0)
    events = _timeline_of(tmp_path, before, after)
    credit = next(e for e in events if e.event_type is TimelineEventType.CREDIT_CHANGED)
    assert "2 → 6" in credit.summary
    assert "+4" in credit.summary


# ═══ B. STATUS_CHANGED / MAJOR_CHANGED（6）═══════════════


def test_status_changed_event(tmp_path):
    before = _snapshot(status="ACTIVE")
    after = _snapshot(status="GRADUATED")
    events = _timeline_of(tmp_path, before, after)
    status = [e for e in events if e.event_type is TimelineEventType.STATUS_CHANGED]
    assert len(status) == 1
    assert status[0].details == {"before": "ACTIVE", "after": "GRADUATED"}
    assert status[0].before == "ACTIVE"
    assert status[0].after == "GRADUATED"


def test_no_status_event_when_unchanged(tmp_path):
    before = _snapshot(status="ACTIVE")
    after = _snapshot(major="临床医学", major_code="100201", status="ACTIVE")
    events = _timeline_of(tmp_path, before, after)
    assert TimelineEventType.STATUS_CHANGED not in _types(events)


def test_status_changed_no_graduation_interpretation(tmp_path):
    """ACTIVE → GRADUATED 只报告数据变化，不解释「已毕业」。"""
    before = _snapshot(status="ACTIVE")
    after = _snapshot(status="GRADUATED")
    events = _timeline_of(tmp_path, before, after)
    status = next(e for e in events if e.event_type is TimelineEventType.STATUS_CHANGED)
    assert "毕业" not in status.title
    assert "已毕业" not in status.summary


def test_major_changed_event(tmp_path):
    before = _snapshot(major="英语", major_code="050201")
    after = _snapshot(major="临床医学", major_code="100201")
    events = _timeline_of(tmp_path, before, after)
    major = [e for e in events if e.event_type is TimelineEventType.MAJOR_CHANGED]
    assert len(major) == 1
    assert major[0].details == {
        "major_before": "英语",
        "major_after": "临床医学",
        "major_code_before": "050201",
        "major_code_after": "100201",
    }


def test_major_code_only_change_triggers(tmp_path):
    """专业名相同但 major_code 变化 → 仍生成 MAJOR_CHANGED。"""
    before = _snapshot(major="英语", major_code="050201")
    after = _snapshot(major="英语", major_code="050299")
    events = _timeline_of(tmp_path, before, after)
    assert TimelineEventType.MAJOR_CHANGED in _types(events)


def test_major_changed_no_interpretation(tmp_path):
    before = _snapshot(major="英语")
    after = _snapshot(major="临床医学")
    events = _timeline_of(tmp_path, before, after)
    major = next(e for e in events if e.event_type is TimelineEventType.MAJOR_CHANGED)
    assert "转专业" not in major.title
    assert "成功" not in major.summary


# ═══ B. 不重复生成 / diff 失败（4）═══════════════════════


def test_no_duplicate_equivalent_events(tmp_path):
    """grade 变化只生成 COURSE_CHANGED，不额外生成任何等价事件。"""
    before = _snapshot(courses=(_course("ENG001", grade=58.0),))
    after = _snapshot(courses=(_course("ENG001", grade=78.0),))
    events = _timeline_of(tmp_path, before, after)
    types = _types(events)
    assert types.count(TimelineEventType.COURSE_CHANGED) == 1
    assert TimelineEventType.CREDIT_CHANGED not in types
    assert TimelineEventType.STATUS_CHANGED not in types
    assert TimelineEventType.MAJOR_CHANGED not in types


def test_unchanged_snapshot_no_diff_events(tmp_path):
    """同内容重复捕获（仓库幂等去重）→ 只有 SNAPSHOT_CAPTURED。"""
    repo = ImmutableSnapshotRepository(tmp_path / "snap.sqlite")
    service = AcademicSnapshotService(repository=repo)
    service.capture(_snapshot())
    service.capture(_snapshot())  # 同 digest → 幂等
    timeline = AcademicTimelineService(repository=repo).get_timeline(_COMPLETE_HASH)
    assert _types(timeline.events) == [TimelineEventType.SNAPSHOT_CAPTURED]


def test_diff_failure_raises(tmp_path):
    """历史 payload 结构非法（合法 JSON 但无法重建）→ InvalidTimelineError。"""
    import sqlite3

    repo = ImmutableSnapshotRepository(tmp_path / "snap.sqlite")
    service = AcademicSnapshotService(repository=repo)
    service.capture(_snapshot())
    service.capture(_snapshot(major="临床医学"))
    conn = sqlite3.connect(str(repo.db_path))
    conn.execute(
        "UPDATE academic_snapshots SET academic_snapshot = "
        "'{\"student_hash\": \"not-hex\"}' WHERE seq = 1"
    )
    conn.commit()
    conn.close()
    with pytest.raises(InvalidTimelineError):
        AcademicTimelineService(repository=repo).get_timeline(_COMPLETE_HASH)


def test_empty_history_no_events(tmp_path):
    repo = ImmutableSnapshotRepository(tmp_path / "snap.sqlite")
    timeline = AcademicTimelineService(repository=repo).get_timeline(_COMPLETE_HASH)
    assert timeline.events == ()


# ═══ E. Ordering（12）════════════════════════════════════


def _three_pair_events(tmp_path):
    """3 张快照：A 基线 / B 加课+学分 / C 状态+专业。"""
    a = _snapshot()
    b = _snapshot(
        courses=(_course("ENG001"), _course("ENG002", "高数", 4.0)),
        credits=6.0,
    )
    c = _snapshot(
        major="临床医学", major_code="100201", status="GRADUATED",
        courses=(_course("ENG001"), _course("ENG002", "高数", 4.0)),
        credits=6.0,
    )
    return _timeline_of(tmp_path, a, b, c)


def test_events_sorted_by_seq(tmp_path):
    events = _three_pair_events(tmp_path)
    seqs = [e.seq for e in events]
    assert seqs == sorted(seqs)


def test_within_pair_fixed_order(tmp_path):
    events = _timeline_of(
        tmp_path,
        _snapshot(),
        _snapshot(
            courses=(_course("ENG001", grade=90.0), _course("ENG002", "高数", 4.0)),
            credits=6.0, status="AT_RISK",
        ),
    )
    pair = [e for e in events if e.seq == 2]
    assert _types(pair) == [
        TimelineEventType.COURSE_ADDED,
        TimelineEventType.COURSE_CHANGED,
        TimelineEventType.CREDIT_CHANGED,
        TimelineEventType.STATUS_CHANGED,
        TimelineEventType.SNAPSHOT_CAPTURED,
    ]


def test_captured_is_last_within_pair(tmp_path):
    events = _three_pair_events(tmp_path)
    for seq in (1, 2, 3):
        pair = [e for e in events if e.seq == seq]
        assert pair[-1].event_type is TimelineEventType.SNAPSHOT_CAPTURED


def test_pair_interleaving_chronological(tmp_path):
    """seq=2 的全部事件先于 seq=3 的全部事件。"""
    events = _three_pair_events(tmp_path)
    max_seq2 = max(e.seq for e in events if e.seq == 2)
    min_seq3 = min(e.seq for e in events if e.seq == 3)
    assert max_seq2 < min_seq3


def test_added_courses_preserve_after_order(tmp_path):
    before = _snapshot()
    after = _snapshot(
        courses=(_course("ENG001"), _course("ENG002", "高数"), _course("ENG003", "线代")),
        credits=7.0,
    )
    events = _timeline_of(tmp_path, before, after)
    added = [e for e in events if e.event_type is TimelineEventType.COURSE_ADDED]
    assert [e.details["course_id"] for e in added] == ["ENG002", "ENG003"]


def test_removed_courses_preserve_before_order(tmp_path):
    before = _snapshot(
        courses=(_course("ENG001"), _course("ENG002", "高数"), _course("ENG003", "线代")),
        credits=7.0,
    )
    after = _snapshot(courses=(_course("ENG001"),), credits=2.0)
    events = _timeline_of(tmp_path, before, after)
    removed = [e for e in events if e.event_type is TimelineEventType.COURSE_REMOVED]
    assert [e.details["course_id"] for e in removed] == ["ENG002", "ENG003"]


def test_changed_courses_order(tmp_path):
    before = _snapshot(
        courses=(_course("ENG001", grade=1.0), _course("ENG002", "高数", grade=2.0))
    )
    after = _snapshot(
        courses=(_course("ENG001", grade=9.0), _course("ENG002", "高数", grade=9.0))
    )
    events = _timeline_of(tmp_path, before, after)
    changed = [e for e in events if e.event_type is TimelineEventType.COURSE_CHANGED]
    assert [e.details["course_id"] for e in changed] == ["ENG001", "ENG002"]


def test_ordering_deterministic_across_calls(tmp_path):
    a = _three_pair_events(tmp_path)
    b = _three_pair_events(tmp_path)
    assert [e.event_id for e in a] == [e.event_id for e in b]


def test_ordering_by_seq_not_captured_at(tmp_path):
    """captured_at 缺失（None）仍按 seq 排序。"""
    a = _snapshot()
    b = _snapshot(major="临床医学")
    repo = ImmutableSnapshotRepository(tmp_path / "snap.sqlite")
    service = AcademicSnapshotService(repository=repo)
    service.capture(a, captured_at=None)
    service.capture(b, captured_at=None)
    timeline = AcademicTimelineService(repository=repo).get_timeline(_COMPLETE_HASH)
    seqs = [e.seq for e in timeline.events]
    assert seqs == sorted(seqs)
    assert seqs[-1] == 2  # 最新事件属于 seq=2
    assert timeline.events[0].seq == 1  # 首事件是 seq=1 的基线捕获


def test_recent_events_keep_order(tmp_path):
    events = _three_pair_events(tmp_path)
    service = AcademicTimelineService(
        repository=ImmutableSnapshotRepository(
            tmp_path / "snap.sqlite"
        )
    )
    recent = service.get_recent_events(_COMPLETE_HASH, limit=3)
    assert [e.event_id for e in recent.events] == [
        e.event_id for e in events[-3:]
    ]


def test_between_events_keep_order(tmp_path):
    _three_pair_events(tmp_path)
    service = AcademicTimelineService(
        repository=ImmutableSnapshotRepository(
            tmp_path / "snap.sqlite"
        )
    )
    between = service.get_between(_COMPLETE_HASH, 2, 2)
    assert [e.seq for e in between.events] == [2] * len(between.events)
