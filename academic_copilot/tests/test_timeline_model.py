# ruff: noqa: S101  （pytest 断言；占位键名非真实凭据）
"""测试：Timeline 数据模型（Commit 39 Step 2，section A Model ≥15）。

覆盖：TimelineEventType 枚举 / AcademicTimelineEvent 字段 / 校验 /
event_hash 确定性（captured_at 隔离）/ event_id / AcademicTimeline /
timeline_hash / PII-free。
"""

from __future__ import annotations

import json
from dataclasses import FrozenInstanceError

import pytest

from academic_copilot.timeline.errors import (
    InvalidTimelineError,
    InvalidTimelineEventError,
)
from academic_copilot.timeline.model import (
    AcademicTimeline,
    AcademicTimelineEvent,
    TimelineEventType,
    compute_event_hash,
    compute_timeline_hash,
)

_COMPLETE_HASH = "0b15863394cc9d1a"
_DEMO_HASH = "e3b8bdfe1d68a13a"


# ═══ 测试辅助 ─────────────────────────────────────────────


def _event(
    event_type=TimelineEventType.SNAPSHOT_CAPTURED,
    details=None,
    **kwargs,
) -> AcademicTimelineEvent:
    defaults = {
        "student_hash": _COMPLETE_HASH,
        "seq": 1,
        "snapshot_digest": "a" * 64,
        "session_id": "b" * 64,
        "event_type": event_type,
        "title": "标题",
        "summary": "摘要",
        "details": details if details is not None else {"snapshot_digest": "a" * 64},
    }
    defaults.update(kwargs)
    return AcademicTimelineEvent(**defaults)


# ═══ A. 枚举（3）═════════════════════════════════════════


def test_event_type_enum_has_seven_types():
    assert {t.value for t in TimelineEventType} == {
        "SNAPSHOT_CAPTURED",
        "COURSE_ADDED",
        "COURSE_REMOVED",
        "COURSE_CHANGED",
        "CREDIT_CHANGED",
        "STATUS_CHANGED",
        "MAJOR_CHANGED",
    }


def test_event_type_values_stable():
    assert TimelineEventType.SNAPSHOT_CAPTURED.value == "SNAPSHOT_CAPTURED"
    assert TimelineEventType.CREDIT_CHANGED.value == "CREDIT_CHANGED"


def test_event_type_is_enum():
    assert isinstance(_event().event_type, TimelineEventType)


# ═══ A. 事件基础（6）═════════════════════════════════════


def test_event_construction():
    e = _event()
    assert e.student_hash == _COMPLETE_HASH
    assert e.seq == 1
    assert e.snapshot_digest == "a" * 64
    assert e.session_id == "b" * 64
    assert e.event_type is TimelineEventType.SNAPSHOT_CAPTURED
    assert e.title == "标题"
    assert e.summary == "摘要"


def test_event_frozen():
    e = _event()
    with pytest.raises(FrozenInstanceError):
        e.title = "x"  # type: ignore[misc]


def test_event_hash_64_hex():
    assert len(_event().event_hash) == 64
    int(_event().event_hash, 16)


def test_event_id_64_hex():
    assert len(_event().event_id) == 64


def test_event_hash_formula_matches_spec():
    """event_hash = SHA256(student_hash, snapshot_digest, event_type, details)。"""
    e = _event(details={"course_name": "英语"})
    assert e.event_hash == compute_event_hash(
        _COMPLETE_HASH, "a" * 64, TimelineEventType.SNAPSHOT_CAPTURED,
        {"course_name": "英语"},
    )


def test_event_to_dict_shape():
    d = _event().to_dict()
    assert set(d) == {
        "event_id", "student_hash", "seq", "snapshot_digest", "session_id",
        "event_type", "title", "summary", "details", "before", "after",
        "captured_at", "event_hash",
    }


# ═══ A. 校验（6）═════════════════════════════════════════


def test_rejects_invalid_student_hash():
    with pytest.raises(InvalidTimelineEventError):
        _event(student_hash="张三")
    with pytest.raises(InvalidTimelineEventError):
        _event(student_hash="2023010001")


def test_rejects_invalid_digests():
    with pytest.raises(InvalidTimelineEventError):
        _event(snapshot_digest="not-hex")
    with pytest.raises(InvalidTimelineEventError):
        _event(session_id="short")


def test_rejects_invalid_seq():
    with pytest.raises(InvalidTimelineEventError):
        _event(seq=-1)


def test_rejects_wrong_event_type():
    with pytest.raises(InvalidTimelineEventError):
        _event(event_type="COURSE_ADDED")  # 字符串不是枚举


def test_rejects_mismatched_event_hash():
    with pytest.raises(InvalidTimelineEventError):
        _event(event_hash="f" * 64)


def test_captured_at_must_be_str_or_none():
    with pytest.raises(InvalidTimelineEventError):
        _event(captured_at=123)


# ═══ A. event determinism / created_at isolation（5）═════


def test_event_hash_deterministic():
    a = _event(details={"course_name": "英语", "grade": {"before": 72, "after": 86}})
    b = _event(details={"course_name": "英语", "grade": {"before": 72, "after": 86}})
    assert a.event_hash == b.event_hash
    assert a.event_id == b.event_id


def test_captured_at_not_in_event_hash():
    a = _event(captured_at="2025-09-01T00:00:00+00:00")
    b = _event(captured_at="2026-01-01T00:00:00+00:00")
    assert a.event_hash == b.event_hash
    assert a.event_id == b.event_id


def test_captured_at_is_display_metadata():
    a = _event(captured_at="2025-09-01T00:00:00+00:00")
    b = _event(captured_at="2026-01-01T00:00:00+00:00")
    assert a.to_dict()["captured_at"] != b.to_dict()["captured_at"]
    assert a.event_hash == b.event_hash


def test_event_hash_changes_with_details():
    a = _event(details={"course_name": "英语"})
    b = _event(details={"course_name": "高数"})
    assert a.event_hash != b.event_hash


def test_event_hash_changes_with_type():
    a = _event(event_type=TimelineEventType.COURSE_ADDED)
    b = _event(event_type=TimelineEventType.COURSE_REMOVED)
    assert a.event_hash != b.event_hash


# ═══ A. AcademicTimeline（6）═════════════════════════════


def test_timeline_construction():
    tl = AcademicTimeline(student_hash=_COMPLETE_HASH, events=(_event(), _event(seq=2)))
    assert tl.student_hash == _COMPLETE_HASH
    assert len(tl.events) == 2
    assert len(tl.timeline_hash) == 64


def test_timeline_empty_allowed():
    tl = AcademicTimeline(student_hash=_COMPLETE_HASH)
    assert tl.events == ()
    assert len(tl.timeline_hash) == 64


def test_timeline_hash_formula():
    """timeline_hash = SHA256(canonical(student_hash, ordered event hashes))。"""
    events = (_event(seq=1), _event(seq=2))
    tl = AcademicTimeline(student_hash=_COMPLETE_HASH, events=events)
    assert tl.timeline_hash == compute_timeline_hash(
        _COMPLETE_HASH, [e.event_hash for e in events]
    )


def test_timeline_rejects_cross_student_events():
    with pytest.raises(InvalidTimelineError):
        AcademicTimeline(
            student_hash=_COMPLETE_HASH,
            events=(_event(student_hash=_DEMO_HASH),),
        )


def test_timeline_rejects_non_event_items():
    with pytest.raises(InvalidTimelineError):
        AcademicTimeline(student_hash=_COMPLETE_HASH, events=("not-an-event",))  # type: ignore[arg-type]


def test_timeline_to_dict_shape():
    d = AcademicTimeline(
        student_hash=_COMPLETE_HASH, events=(_event(),)
    ).to_dict()
    assert set(d) == {"student_hash", "event_count", "events", "timeline_hash"}
    assert d["event_count"] == 1
    assert len(d["events"][0]["event_hash"]) == 64


# ═══ A. 序列化 / PII（4）═════════════════════════════════


def test_event_json_serializable():
    json.dumps(_event().to_dict(), ensure_ascii=False)


def test_timeline_json_serializable():
    json.dumps(
        AcademicTimeline(student_hash=_COMPLETE_HASH, events=(_event(),)).to_dict(),
        ensure_ascii=False,
    )


def test_event_to_dict_deterministic():
    assert _event().to_dict() == _event().to_dict()


def test_no_pii_keys_in_event():
    d = _event().to_dict()
    for token in ("name", "xm", "phone", "id_card", "password", "cookie",
                  "token", "student_id", "2023010001"):
        assert token not in d
