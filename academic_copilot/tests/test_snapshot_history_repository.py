# ruff: noqa: S101  （pytest 断言；占位键名非真实凭据）
"""测试：ImmutableSnapshotRepository（Commit 38 Step 3，section B Repository ≥20）。

覆盖：append-only / 幂等去重（(student_hash, snapshot_digest) 唯一键）/
capture order（seq）/ latest / history / unknown 查询 / 持久化 / 可重复查询 /
无 update / 无 delete / 专用 DB。
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from academic_copilot.identity import AcademicSession, StudentIdentity
from academic_copilot.snapshot_history.errors import InvalidSnapshotRecordError
from academic_copilot.snapshot_history.model import AcademicSnapshotRecord
from academic_copilot.snapshot_history.repository import (
    DEFAULT_SNAPSHOT_DB,
    ImmutableSnapshotRepository,
)
from academic_copilot.student_source.model import (
    SourceCourseRecord,
    StudentDataSnapshot,
)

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


def _record(snapshot, source="fixture", **kwargs) -> AcademicSnapshotRecord:
    identity = StudentIdentity(
        student_hash=snapshot.student_hash, source_name=source
    )
    session = AcademicSession.create(identity, snapshot, source_name=source)
    return AcademicSnapshotRecord.capture(
        snapshot, session, **kwargs
    )


@pytest.fixture
def repo(tmp_path) -> ImmutableSnapshotRepository:
    return ImmutableSnapshotRepository(tmp_path / "snap.sqlite")


def _snapshot_variants():
    """三个内容不同的快照（A/B/C，模拟 Commit 38 主图）。"""
    a = _snapshot(major="英语")
    b = _snapshot(major="英语", courses=(_course("ENG001"), _course("ENG002", "高数", 4.0)), credits=6.0)
    c = _snapshot(major="临床医学", status="AT_RISK")
    return a, b, c


# ═══ B. append-only / 幂等（8）═══════════════════════════


def test_add_returns_record_with_seq(repo):
    snap = _snapshot()
    stored, inserted = repo.add(_record(snap))
    assert inserted is True
    assert stored.seq == 1
    assert stored.snapshot_digest == snap.digest()


def test_add_duplicate_idempotent_no_second_row(repo):
    snap = _snapshot()
    first, _ = repo.add(_record(snap))
    second, inserted = repo.add(_record(snap))
    assert inserted is False
    assert second.seq == first.seq
    assert repo.count(_COMPLETE_HASH) == 1


def test_add_duplicate_does_not_overwrite(repo):
    snap = _snapshot()
    first, _ = repo.add(_record(snap, captured_at="2025-01-01T00:00:00+00:00"))
    second, _ = repo.add(_record(snap, captured_at="2026-01-01T00:00:00+00:00"))
    assert second.captured_at == first.captured_at  # 既有记录原样保留


def test_add_multiple_snapshots_seq_monotonic(repo):
    a, b, c = _snapshot_variants()
    seqs = []
    for snap in (a, b, c):
        stored, _ = repo.add(_record(snap))
        seqs.append(stored.seq)
    assert seqs == sorted(seqs)
    assert len(set(seqs)) == 3


def test_add_rejects_non_record(repo):
    with pytest.raises(InvalidSnapshotRecordError):
        repo.add("not-a-record")  # type: ignore[arg-type]


def test_same_digest_different_student_allowed(repo):
    s1 = _snapshot(_COMPLETE_HASH)
    s2 = _snapshot(_DEMO_HASH)
    # 相同内容但不同学生 → 两条独立记录（唯一键含 student_hash）
    r1, _ = repo.add(_record(s1))
    r2, _ = repo.add(_record(s2))
    assert r1.seq != r2.seq
    assert repo.count(_COMPLETE_HASH) == 1
    assert repo.count(_DEMO_HASH) == 1


def test_duplicate_across_reopen_still_idempotent(repo, tmp_path):
    snap = _snapshot()
    repo.add(_record(snap))
    reopened = ImmutableSnapshotRepository(tmp_path / "snap.sqlite")
    _, inserted = reopened.add(_record(snap))
    assert inserted is False
    assert reopened.count(_COMPLETE_HASH) == 1


def test_exists(repo):
    snap = _snapshot()
    assert not repo.exists(_COMPLETE_HASH, snap.digest())
    repo.add(_record(snap))
    assert repo.exists(_COMPLETE_HASH, snap.digest())
    assert not repo.exists(_DEMO_HASH, snap.digest())


# ═══ B. 只读查询（8）═════════════════════════════════════


def test_get_latest_returns_last_capture(repo):
    a, b, c = _snapshot_variants()
    for snap in (a, b, c):
        repo.add(_record(snap))
    latest = repo.get_latest(_COMPLETE_HASH)
    assert latest is not None
    assert latest.snapshot_digest == c.digest()
    assert latest.seq == repo.count(_COMPLETE_HASH)


def test_get_latest_unknown_student_none(repo):
    assert repo.get_latest(_DEMO_HASH) is None


def test_get_history_capture_order_asc(repo):
    a, b, c = _snapshot_variants()
    for snap in (a, b, c):
        repo.add(_record(snap))
    history = repo.get_history(_COMPLETE_HASH)
    assert [h.snapshot_digest for h in history] == [a.digest(), b.digest(), c.digest()]
    assert [h.seq for h in history] == sorted(h.seq for h in history)


def test_get_history_unknown_student_empty(repo):
    assert repo.get_history(_DEMO_HASH) == []


def test_get_snapshot_by_unique_key(repo):
    a, b, _ = _snapshot_variants()
    repo.add(_record(a))
    repo.add(_record(b))
    hit = repo.get_snapshot(_COMPLETE_HASH, b.digest())
    assert hit is not None
    assert hit.snapshot_digest == b.digest()
    assert repo.get_snapshot(_COMPLETE_HASH, "f" * 64) is None
    assert repo.get_snapshot(_DEMO_HASH, a.digest()) is None


def test_count(repo):
    a, b, c = _snapshot_variants()
    assert repo.count(_COMPLETE_HASH) == 0
    for snap in (a, b, c):
        repo.add(_record(snap))
    assert repo.count(_COMPLETE_HASH) == 3


def test_history_repeatable(repo):
    a, b, c = _snapshot_variants()
    for snap in (a, b, c):
        repo.add(_record(snap))
    assert repo.get_history(_COMPLETE_HASH) == repo.get_history(_COMPLETE_HASH)


def test_get_history_before(repo):
    a, b, c = _snapshot_variants()
    seqs = {}
    for snap in (a, b, c):
        stored, _ = repo.add(_record(snap))
        seqs[snap.digest()] = stored.seq
    prev = repo.get_history_before(_COMPLETE_HASH, seqs[c.digest()])
    assert prev is not None
    assert prev.snapshot_digest == b.digest()
    # 第一条之前没有更早记录
    assert repo.get_history_before(_COMPLETE_HASH, seqs[a.digest()]) is None


# ═══ B. 持久化 / 序列化（6）══════════════════════════════


def test_persistence_across_reopen(repo, tmp_path):
    snap = _snapshot()
    repo.add(_record(snap))
    reopened = ImmutableSnapshotRepository(tmp_path / "snap.sqlite")
    assert reopened.count(_COMPLETE_HASH) == 1
    assert reopened.get_latest(_COMPLETE_HASH).snapshot_digest == snap.digest()


def test_captured_at_none_roundtrip(repo):
    repo.add(_record(_snapshot()))
    stored = repo.get_latest(_COMPLETE_HASH)
    assert stored.captured_at is None


def test_academic_snapshot_payload_roundtrip(repo):
    courses = (_course("ENG001", "英语", 2.0, 80.0), _course("ENG002", "高数", 4.0, 90.0))
    snap = _snapshot(courses=courses, credits=6.0)
    repo.add(_record(snap))
    stored = repo.get_latest(_COMPLETE_HASH)
    assert stored.academic_snapshot == snap.to_dict()
    assert len(stored.academic_snapshot["completed_courses"]) == 2


def test_derived_hashes_roundtrip(repo):
    snap = _snapshot()
    repo.add(
        _record(
            snap,
            derived_hashes={
                "profile_hash": "a" * 64,
                "context_hash": "b" * 64,
                "plan_hash": "c" * 64,
                "explanation_hash": "d" * 64,
                "dashboard_hash": "e" * 64,
            },
        )
    )
    stored = repo.get_latest(_COMPLETE_HASH)
    assert stored.profile_hash == "a" * 64
    assert stored.dashboard_hash == "e" * 64


def test_session_id_and_source_roundtrip(repo):
    snap = _snapshot()
    record = _record(snap, source="gdmu")
    repo.add(record)
    stored = repo.get_latest(_COMPLETE_HASH)
    assert stored.session_id == record.session_id
    assert stored.source_name == "gdmu"


def test_default_db_path_convention():
    assert DEFAULT_SNAPSHOT_DB.name == "academic_snapshots.sqlite"
    assert "academic_snapshots.sqlite" in str(DEFAULT_SNAPSHOT_DB)


# ═══ B. append-only 架构（4）═════════════════════════════


def test_no_update_method():
    for name in ("update", "upsert", "set", "modify"):
        assert not hasattr(ImmutableSnapshotRepository, name)


def test_no_delete_method():
    for name in ("delete", "remove", "purge", "clear"):
        assert not hasattr(ImmutableSnapshotRepository, name)


def test_no_update_delete_sql_in_source():
    text = Path(
        Path(__file__).resolve().parents[1] / "snapshot_history" / "repository.py"
    ).read_text(encoding="utf-8")
    for token in ("UPDATE academic_snapshots", "DELETE FROM academic_snapshots"):
        assert token not in text


def test_unique_constraint_in_schema(repo):
    conn = sqlite3.connect(str(repo.db_path))
    try:
        indexes = conn.execute(
            "PRAGMA index_list(academic_snapshots)"
        ).fetchall()
        unique = [i for i in indexes if i[2] == 1]
        assert unique, "缺少唯一索引（(student_hash, snapshot_digest)）"
    finally:
        conn.close()
