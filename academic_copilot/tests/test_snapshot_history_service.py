# ruff: noqa: S101  （pytest 断言；占位键名非真实凭据）
"""测试：AcademicSnapshotService + Refresh（Commit 38 Step 4/5，section C/D）。

C. Service（≥15）：capture（幂等）/ get_latest / get_history / get_snapshot /
   resolve_student_snapshot / derived hashes / 一致性 fail-fast。
D. Refresh（≥10）：Source → Snapshot → History；unchanged 不重复写入；
   显式 source 选择；错误契约；不计算派生哈希。
"""

from __future__ import annotations

from datetime import datetime

import pytest

from academic_copilot.identity import AcademicSession, StudentIdentity
from academic_copilot.snapshot_history.errors import (
    InvalidSnapshotRecordError,
    SnapshotNotFoundError,
)
from academic_copilot.snapshot_history.repository import ImmutableSnapshotRepository
from academic_copilot.snapshot_history.service import AcademicSnapshotService
from academic_copilot.student_source.errors import StudentNotFoundError
from academic_copilot.student_source.model import (
    SourceCourseRecord,
    StudentDataSnapshot,
)
from academic_copilot.student_source.registry import SourceRegistryError

_COMPLETE_HASH = "0b15863394cc9d1a"
_DEMO_HASH = "e3b8bdfe1d68a13a"


# ═══ 测试辅助 ─────────────────────────────────────────────


def _course(course_id="ENG001", name="英语", credits=2.0, grade=80.0):
    return SourceCourseRecord(
        course_id=course_id,
        course_name=name,
        credits=credits,
        grade=grade,
        semester="1",
        status="PASSED",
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


@pytest.fixture
def service(tmp_path) -> AcademicSnapshotService:
    return AcademicSnapshotService(
        repository=ImmutableSnapshotRepository(tmp_path / "snap.sqlite")
    )


def _snapshot_variants():
    a = _snapshot(major="英语")
    b = _snapshot(major="英语", courses=(_course("ENG001"), _course("ENG002", "高数", 4.0)), credits=6.0)
    c = _snapshot(major="临床医学", status="AT_RISK")
    return a, b, c


# ═══ C. Service（16）═════════════════════════════════════


def test_capture_creates_record(service):
    snap = _snapshot()
    rec = service.capture(snap, _session(snap))
    assert rec.seq == 1
    assert service.history_count(_COMPLETE_HASH) == 1


def test_capture_returns_stored_record(service):
    snap = _snapshot()
    rec = service.capture(snap, _session(snap))
    assert rec.snapshot_digest == snap.digest()
    assert rec.session_id == _session(snap).digest()


def test_capture_idempotent(service):
    snap = _snapshot()
    first = service.capture(snap, _session(snap))
    second = service.capture(snap, _session(snap))
    assert second.seq == first.seq
    assert service.history_count(_COMPLETE_HASH) == 1


def test_capture_without_session_builds_default(service):
    snap = _snapshot()
    rec = service.capture(snap)
    assert rec.source_name == "fixture"  # registry 默认
    assert rec.session_id == _session(snap).digest()


def test_capture_without_session_explicit_source(service):
    snap = _snapshot()
    rec = service.capture(snap, source_name="gdmu")
    assert rec.source_name == "gdmu"
    assert rec.session_id == _session(snap, source="gdmu").digest()


def test_capture_with_session_source_name(service):
    snap = _snapshot()
    rec = service.capture(snap, _session(snap, source="imported"))
    assert rec.source_name == "imported"


def test_capture_default_captured_at_utc_iso(service):
    rec = service.capture(_snapshot())
    dt = datetime.fromisoformat(rec.captured_at)
    assert dt.tzinfo is not None


def test_capture_captured_at_is_metadata(service):
    snap = _snapshot()
    a = service.capture(snap, captured_at="2025-01-01T00:00:00+00:00")
    b = service.capture(snap, captured_at="2026-01-01T00:00:00+00:00")
    assert a.snapshot_digest == b.snapshot_digest
    assert a.session_id == b.session_id


def test_capture_derived_hashes(service):
    rec = service.capture(
        _snapshot(),
        derived_hashes={
            "profile_hash": "a" * 64,
            "context_hash": "b" * 64,
            "plan_hash": "c" * 64,
            "explanation_hash": "d" * 64,
            "dashboard_hash": "e" * 64,
        },
    )
    assert rec.profile_hash == "a" * 64
    assert rec.dashboard_hash == "e" * 64


def test_capture_rejects_unknown_derived_key(service):
    with pytest.raises(InvalidSnapshotRecordError):
        service.capture(_snapshot(), derived_hashes={"bogus": "a" * 64})


def test_capture_rejects_session_digest_mismatch(service):
    snap = _snapshot()
    other = _snapshot(major="临床医学")
    with pytest.raises(InvalidSnapshotRecordError):
        service.capture(snap, _session(other))


def test_capture_rejects_student_mismatch(service):
    snap = _snapshot()
    other = _snapshot(_DEMO_HASH)
    with pytest.raises(InvalidSnapshotRecordError):
        service.capture(snap, _session(other))


def test_get_latest(service):
    a, b, c = _snapshot_variants()
    for snap in (a, b, c):
        service.capture(snap)
    assert service.get_latest(_COMPLETE_HASH).snapshot_digest == c.digest()
    assert service.get_latest(_DEMO_HASH) is None


def test_get_history(service):
    a, b, c = _snapshot_variants()
    for snap in (a, b, c):
        service.capture(snap)
    history = service.get_history(_COMPLETE_HASH)
    assert [h.snapshot_digest for h in history] == [a.digest(), b.digest(), c.digest()]


def test_get_snapshot(service):
    snap = _snapshot()
    service.capture(snap)
    assert service.get_snapshot(_COMPLETE_HASH, snap.digest()) is not None
    assert service.get_snapshot(_COMPLETE_HASH, "f" * 64) is None


def test_resolve_student_snapshot_rebuilds(service):
    snap = _snapshot(courses=(_course("ENG001"), _course("ENG002", "高数", 4.0)), credits=6.0)
    service.capture(snap)
    rebuilt = service.resolve_student_snapshot(_COMPLETE_HASH, snap.digest())
    assert isinstance(rebuilt, StudentDataSnapshot)
    assert rebuilt.to_dict() == snap.to_dict()


def test_resolve_student_snapshot_unknown_digest(service):
    with pytest.raises(SnapshotNotFoundError):
        service.resolve_student_snapshot(_COMPLETE_HASH, "f" * 64)


# ═══ D. Refresh（10）═════════════════════════════════════


def test_refresh_first_capture(service):
    result = service.refresh(_COMPLETE_HASH, source="fixture")
    assert result["status"] == "captured"
    assert result["student_hash"] == _COMPLETE_HASH
    assert result["source_name"] == "fixture"
    assert result["previous_digest"] == ""
    assert result["history_count"] == 1
    assert result["session_id"]
    assert result["snapshot_digest"]


def test_refresh_unchanged_when_same(service):
    service.refresh(_COMPLETE_HASH, source="fixture")
    result = service.refresh(_COMPLETE_HASH, source="fixture")
    assert result["status"] == "unchanged"
    assert result["history_count"] == 1


def test_refresh_unchanged_does_not_grow_history(service):
    service.refresh(_COMPLETE_HASH, source="fixture")
    service.refresh(_COMPLETE_HASH, source="fixture")
    service.refresh(_COMPLETE_HASH, source="fixture")
    assert service.history_count(_COMPLETE_HASH) == 1


def test_refresh_captures_on_data_change(service, tmp_path):
    """注入可变 fake source：数据变化 → captured，数据回原 → unchanged。"""

    class FakeSource:
        def __init__(self):
            self.major = "英语"
            self.calls = 0

        def get_snapshot(self, student_hash):
            self.calls += 1
            return _snapshot(major=self.major)

        def list_students(self):
            return []

    fake = FakeSource()
    from academic_copilot.student_source.registry import StudentSourceRegistry

    registry = StudentSourceRegistry()
    registry.register("fake", fake)
    svc = AcademicSnapshotService(
        repository=ImmutableSnapshotRepository(tmp_path / "snap.sqlite"),
        source_registry=registry,
    )
    assert svc.refresh(_COMPLETE_HASH, source="fake")["status"] == "captured"
    assert svc.refresh(_COMPLETE_HASH, source="fake")["status"] == "unchanged"
    fake.major = "临床医学"
    changed = svc.refresh(_COMPLETE_HASH, source="fake")
    assert changed["status"] == "captured"
    assert changed["previous_digest"] != changed["snapshot_digest"]
    assert svc.history_count(_COMPLETE_HASH) == 2


def test_refresh_explicit_source_gdmu(service):
    result = service.refresh(_COMPLETE_HASH, source="gdmu")
    assert result["status"] == "captured"
    assert result["source_name"] == "gdmu"


def test_refresh_explicit_source_imported(service):
    result = service.refresh(_COMPLETE_HASH, source="imported")
    assert result["status"] == "captured"
    assert result["source_name"] == "imported"


def test_refresh_unknown_source(service):
    with pytest.raises(SourceRegistryError):
        service.refresh(_COMPLETE_HASH, source="nope")


def test_refresh_unknown_student(service):
    with pytest.raises(StudentNotFoundError):
        service.refresh("f" * 16, source="gdmu")


def test_refresh_does_not_compute_derived_hashes(service):
    service.refresh(_COMPLETE_HASH, source="fixture")
    latest = service.get_latest(_COMPLETE_HASH)
    for key in (
        "profile_hash", "context_hash", "plan_hash",
        "explanation_hash", "dashboard_hash",
    ):
        assert getattr(latest, key) == "", f"refresh 不应计算 {key}"


def test_refresh_cross_source_same_content_dedup(service):
    """fixture 与 gdmu 对同一学生内容相同 → 同 digest → 跨源去重为一条。"""
    service.refresh(_COMPLETE_HASH, source="fixture")
    service.refresh(_COMPLETE_HASH, source="gdmu")
    assert service.history_count(_COMPLETE_HASH) == 1
    latest = service.get_latest(_COMPLETE_HASH)
    assert latest.source_name == "fixture"  # 幂等命中既有记录，不覆盖


def test_two_sources_different_content_two_records(service):
    """同一学生两个 source 内容不同 → 两条独立记录（各自 digest/session）。"""
    a = service.capture(_snapshot(major="英语"), source_name="fixture")
    b = service.capture(_snapshot(major="临床医学"), source_name="gdmu")
    assert service.history_count(_COMPLETE_HASH) == 2
    assert a.snapshot_digest != b.snapshot_digest
    assert a.session_id != b.session_id
