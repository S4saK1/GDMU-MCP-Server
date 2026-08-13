# ruff: noqa: S101  （pytest 断言；占位键名非真实凭据）
"""测试：AcademicSnapshotRecord 模型（Commit 38 Step 2，section A Model ≥15）。

覆盖：字段分组（identity / payload / derived / lifecycle）/ 校验 / 序列化 /
capture 工厂一致性（fail-fast）/ created_at 隔离 / PII-free。
"""

from __future__ import annotations

import json
from dataclasses import FrozenInstanceError

import pytest

from academic_copilot.identity import (
    AcademicSession,
    StudentIdentity,
    compute_session_id,
)
from academic_copilot.snapshot_history.errors import InvalidSnapshotRecordError
from academic_copilot.snapshot_history.model import (
    DERIVED_HASH_FIELDS,
    AcademicSnapshotRecord,
)
from academic_copilot.student_source.model import (
    SourceCourseRecord,
    StudentDataSnapshot,
)

_COMPLETE_HASH = "0b15863394cc9d1a"
_DEMO_HASH = "e3b8bdfe1d68a13a"


# ═══ 测试辅助 ─────────────────────────────────────────────


def _course(
    course_id="ENG001",
    name="英语",
    credits=2.0,
    grade=80.0,
    semester="1",
    status="PASSED",
) -> SourceCourseRecord:
    return SourceCourseRecord(
        course_id=course_id,
        course_name=name,
        credits=credits,
        grade=grade,
        semester=semester,
        status=status,
    )


def _snapshot(
    student_hash=_COMPLETE_HASH,
    major="英语",
    courses=None,
    credits=None,
    status="ACTIVE",
) -> StudentDataSnapshot:
    return StudentDataSnapshot(
        student_hash=student_hash,
        major=major,
        completed_courses=tuple(courses) if courses is not None else (_course(),),
        credits_earned=credits if credits is not None else 2.0,
        current_status=status,
    )


def _session(snapshot, source="fixture") -> AcademicSession:
    identity = StudentIdentity(
        student_hash=snapshot.student_hash, source_name=source
    )
    return AcademicSession.create(identity, snapshot, source_name=source)


def _record(snapshot=None, session=None, **kwargs) -> AcademicSnapshotRecord:
    snapshot = snapshot or _snapshot()
    session = session or _session(snapshot)
    return AcademicSnapshotRecord.capture(
        snapshot, session, **kwargs
    )


# ═══ A. Model 基础（8）═══════════════════════════════════


def test_capture_factory_builds_full_record():
    snap = _snapshot()
    rec = _record(snap)
    assert rec.student_hash == _COMPLETE_HASH
    assert rec.source_name == "fixture"
    assert rec.snapshot_digest == snap.digest()
    assert rec.session_id == _session(snap).digest()
    assert rec.academic_snapshot == snap.to_dict()
    assert rec.captured_at is None
    assert rec.seq is None


def test_record_frozen():
    rec = _record()
    with pytest.raises(FrozenInstanceError):
        rec.student_hash = "x"  # type: ignore[misc]


def test_to_dict_shape():
    d = _record().to_dict()
    assert set(d) == {
        "student_hash", "source_name", "snapshot_digest", "session_id",
        "captured_at", "seq", "academic_snapshot",
        "profile_hash", "context_hash", "plan_hash",
        "explanation_hash", "dashboard_hash",
    }


def test_to_dict_deterministic():
    a = _record().to_dict()
    b = _record().to_dict()
    assert a == b


def test_to_dict_captured_at_is_metadata():
    d1 = _record(captured_at="2025-01-01T00:00:00+00:00").to_dict()
    d2 = _record(captured_at="2026-06-06T12:00:00+00:00").to_dict()
    for key in (
        "student_hash", "source_name", "snapshot_digest", "session_id",
        "academic_snapshot", "profile_hash", "context_hash", "plan_hash",
        "explanation_hash", "dashboard_hash",
    ):
        assert d1[key] == d2[key], f"captured_at 污染了 {key}"
    assert d1["captured_at"] != d2["captured_at"]


def test_record_json_serializable():
    json.dumps(_record().to_dict(), ensure_ascii=False)


def test_from_dict_roundtrip():
    rec = _record(
        captured_at="2025-01-01T00:00:00+00:00",
        derived_hashes={
            "profile_hash": "a" * 64,
            "context_hash": "b" * 64,
            "plan_hash": "c" * 64,
            "explanation_hash": "d" * 64,
            "dashboard_hash": "e" * 64,
        },
    )
    restored = AcademicSnapshotRecord.from_dict(rec.to_dict())
    assert restored.to_dict() == rec.to_dict()


def test_seq_is_metadata_only():
    snap = _snapshot()
    session = _session(snap)
    rec = AcademicSnapshotRecord(
        student_hash=snap.student_hash,
        source_name=session.identity.source_name,
        snapshot_digest=snap.digest(),
        session_id=session.digest(),
        academic_snapshot=snap.to_dict(),
        seq=7,
    )
    assert rec.seq == 7
    assert rec.snapshot_digest == _record().snapshot_digest


# ═══ A. 校验（8）═════════════════════════════════════════


def test_student_hash_normalized_lowercase():
    rec = _record(snapshot=_snapshot(student_hash=_COMPLETE_HASH.upper()))
    assert rec.student_hash == _COMPLETE_HASH


def test_source_name_normalized_lowercase():
    rec = _record(session=_session(_snapshot(), source="GDMU"))
    assert rec.source_name == "gdmu"


def test_rejects_raw_student_id_and_pii():
    with pytest.raises(InvalidSnapshotRecordError):
        AcademicSnapshotRecord(
            student_hash="2023010001", source_name="fixture",
            snapshot_digest="a" * 64, session_id="b" * 64,
        )
    with pytest.raises(InvalidSnapshotRecordError):
        AcademicSnapshotRecord(
            student_hash="张三", source_name="fixture",
            snapshot_digest="a" * 64, session_id="b" * 64,
        )


def test_rejects_invalid_snapshot_digest():
    with pytest.raises(InvalidSnapshotRecordError):
        AcademicSnapshotRecord(
            student_hash=_COMPLETE_HASH, source_name="fixture",
            snapshot_digest="not-hex", session_id="b" * 64,
        )


def test_rejects_invalid_session_id():
    with pytest.raises(InvalidSnapshotRecordError):
        AcademicSnapshotRecord(
            student_hash=_COMPLETE_HASH, source_name="fixture",
            snapshot_digest="a" * 64, session_id="short",
        )


def test_rejects_invalid_derived_hash():
    with pytest.raises(InvalidSnapshotRecordError):
        _record(
            derived_hashes={"profile_hash": "not-a-64-hex"},
        )


def test_empty_derived_hash_allowed():
    rec = _record(derived_hashes={"profile_hash": ""})
    assert rec.profile_hash == ""


def test_derived_hash_normalized_lowercase():
    rec = _record(derived_hashes={"profile_hash": "A" * 64})
    assert rec.profile_hash == "a" * 64


# ═══ A. capture 工厂一致性（6）═══════════════════════════


def test_capture_rejects_session_snapshot_digest_mismatch():
    snap = _snapshot()
    other = _snapshot(major="临床医学")
    session = _session(other)
    with pytest.raises(InvalidSnapshotRecordError):
        AcademicSnapshotRecord.capture(snap, session)


def test_capture_rejects_student_mismatch():
    snap = _snapshot(_DEMO_HASH)
    session = _session(_snapshot(_COMPLETE_HASH))
    with pytest.raises(InvalidSnapshotRecordError):
        AcademicSnapshotRecord.capture(snap, session)


def test_capture_rejects_unknown_derived_key():
    with pytest.raises(InvalidSnapshotRecordError):
        _record(derived_hashes={"gpa_hash": "a" * 64})


def test_capture_duck_typed_snapshot_missing_digest():
    class Bad:
        student_hash = _COMPLETE_HASH

    with pytest.raises(InvalidSnapshotRecordError):
        AcademicSnapshotRecord.capture(Bad(), _session(_snapshot()))


def test_capture_duck_typed_snapshot_missing_student_hash():
    class Bad:
        def digest(self):
            return "a" * 64

    with pytest.raises(InvalidSnapshotRecordError):
        AcademicSnapshotRecord.capture(Bad(), _session(_snapshot()))


def test_capture_derived_hashes_all_five():
    derived = {k: "a" * 64 for k in DERIVED_HASH_FIELDS}
    rec = _record(derived_hashes=derived)
    assert rec.profile_hash == "a" * 64
    assert rec.dashboard_hash == "a" * 64


# ═══ A. session_id 一致性（4）════════════════════════════


def test_session_id_must_match_commit37_mapping():
    snap = _snapshot()
    session = _session(snap)
    wrong = AcademicSession(
        session_id=compute_session_id("0" * 64, snap.digest()),
        identity=session.identity,
        snapshot_digest=snap.digest(),
    )
    with pytest.raises(InvalidSnapshotRecordError):
        AcademicSnapshotRecord.capture(snap, wrong)


def test_session_id_consistent_with_session_digest():
    snap = _snapshot()
    rec = _record(snap)
    assert rec.session_id == _session(snap).digest()


def test_session_id_stable_same_snapshot():
    rec_a = _record(_snapshot())
    rec_b = _record(_snapshot())
    assert rec_a.session_id == rec_b.session_id


def test_session_id_changes_with_snapshot():
    rec_a = _record(_snapshot(major="英语"))
    rec_b = _record(_snapshot(major="临床医学"))
    assert rec_a.session_id != rec_b.session_id
