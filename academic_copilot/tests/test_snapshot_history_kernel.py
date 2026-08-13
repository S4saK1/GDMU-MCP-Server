# ruff: noqa: S101  （pytest 断言；占位键名非真实凭据）
"""测试：Kernel 集成 + Session 集成 + Determinism + Regression + CLI（Commit 38）。

G. Kernel（≥10）：get_snapshot_history / get_latest_snapshot /
   get_snapshot_diff / refresh_student_snapshot / 懒装配 / 错误契约。
H. Session integration（≥5）：同 digest → 同 session；异 digest → 异 session；
   session == Commit 37 compute_session_id；跨 source 不同。
I. Determinism（≥10）：captured_at 不进 digest / diff_hash 时间无关 /
   查询可重复 / 同内容同 digest。
K. Regression（≥5）：历史层不污染 Academic Core 任何 hash。
CLI（≥4）：history / latest / diff / refresh 子命令（--db 隔离）。
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from academic_copilot.identity import (
    AcademicSession,
    StudentIdentity,
    compute_session_id,
)
from academic_copilot.kernel import CopilotKernel
from academic_copilot.snapshot_history import AcademicSnapshotService
from academic_copilot.snapshot_history.errors import SnapshotNotFoundError
from academic_copilot.snapshot_history.repository import ImmutableSnapshotRepository
from academic_copilot.student_source.errors import StudentNotFoundError
from academic_copilot.student_source.model import (
    SourceCourseRecord,
    StudentDataSnapshot,
)
from academic_copilot.tests.test_identity_session import _chain_hashes

_REPO = Path(__file__).resolve().parents[2]
_SCRIPTS = _REPO / "scripts"
_DATA_DIR = Path(__file__).resolve().parents[1] / "data"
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


@pytest.fixture
def kernel(tmp_path) -> CopilotKernel:
    return CopilotKernel(
        application=None,
        state_repo=None,
        cj_source=None,
        grxx_source=None,
        snapshot_repo=ImmutableSnapshotRepository(tmp_path / "snap.sqlite"),
    )


# ═══ G. Kernel（12）══════════════════════════════════════


def test_kernel_history_empty_for_unknown(kernel):
    view = kernel.get_snapshot_history("f" * 16)
    assert view["count"] == 0
    assert view["snapshots"] == []


def test_kernel_latest_none_for_unknown(kernel):
    assert kernel.get_latest_snapshot("f" * 16) is None


def test_kernel_refresh_captured(kernel):
    result = kernel.refresh_student_snapshot(_COMPLETE_HASH)
    assert result["status"] == "captured"
    assert kernel.get_snapshot_history(_COMPLETE_HASH)["count"] == 1


def test_kernel_refresh_unchanged(kernel):
    kernel.refresh_student_snapshot(_COMPLETE_HASH)
    result = kernel.refresh_student_snapshot(_COMPLETE_HASH)
    assert result["status"] == "unchanged"
    assert kernel.get_snapshot_history(_COMPLETE_HASH)["count"] == 1


def test_kernel_history_record_shape(kernel):
    kernel.refresh_student_snapshot(_COMPLETE_HASH, source="fixture")
    record = kernel.get_snapshot_history(_COMPLETE_HASH)["snapshots"][0]
    for key in (
        "student_hash", "source_name", "snapshot_digest", "session_id",
        "captured_at", "seq", "academic_snapshot",
        "profile_hash", "context_hash", "plan_hash",
        "explanation_hash", "dashboard_hash",
    ):
        assert key in record, f"缺少字段: {key}"
    assert record["source_name"] == "fixture"
    assert len(record["snapshot_digest"]) == 64


def test_kernel_diff_two_snapshots(kernel):
    """手工写入两条不同快照 → diff 缺省 = 最近两条。"""
    service = kernel._snapshot_service()
    service.capture(_snapshot(major="英语"))
    service.capture(_snapshot(major="临床医学", status="AT_RISK"))
    diff = kernel.get_snapshot_diff(_COMPLETE_HASH)
    assert diff["major_before"] == "英语"
    assert diff["major_after"] == "临床医学"
    assert diff["status_before"] == "ACTIVE"
    assert diff["status_after"] == "AT_RISK"
    assert diff["snapshot_changed"] is True


def test_kernel_diff_first_snapshot_all_added(kernel):
    service = kernel._snapshot_service()
    service.capture(_snapshot(courses=(_course("ENG001"), _course("ENG002", "高数", 4.0)), credits=6.0))
    diff = kernel.get_snapshot_diff(_COMPLETE_HASH)
    assert diff["before_digest"] == ""
    assert len(diff["added_courses"]) == 2
    assert diff["snapshot_changed"] is True


def test_kernel_diff_unknown_after(kernel):
    with pytest.raises(SnapshotNotFoundError):
        kernel.get_snapshot_diff(_COMPLETE_HASH, after_digest="a" * 64)


def test_kernel_diff_unknown_before(kernel):
    service = kernel._snapshot_service()
    service.capture(_snapshot())
    with pytest.raises(SnapshotNotFoundError):
        kernel.get_snapshot_diff(
            _COMPLETE_HASH, before_digest="a" * 64
        )


def test_kernel_diff_no_history(kernel):
    with pytest.raises(SnapshotNotFoundError):
        kernel.get_snapshot_diff(_COMPLETE_HASH)


def test_kernel_diff_explicit_digests(kernel):
    service = kernel._snapshot_service()
    a = _snapshot(major="英语")
    b = _snapshot(major="临床医学")
    service.capture(a)
    service.capture(b)
    diff = kernel.get_snapshot_diff(
        _COMPLETE_HASH, before_digest=a.digest(), after_digest=b.digest()
    )
    assert diff["major_before"] == "英语"
    assert diff["major_after"] == "临床医学"


def test_kernel_refresh_unknown_student(kernel):
    with pytest.raises(StudentNotFoundError):
        kernel.refresh_student_snapshot("f" * 16, source="gdmu")


def test_kernel_bare_construct_does_not_write_db(tmp_path):
    """懒装配：裸 kernel 构造不创建默认快照库文件。"""
    default_db = _DATA_DIR / "academic_snapshots.sqlite"
    existed_before = default_db.exists()
    CopilotKernel(application=None, state_repo=None, cj_source=None, grxx_source=None)
    assert default_db.exists() == existed_before


# ═══ H. Session integration（6）══════════════════════════


def test_session_same_digest_same_session_id(kernel):
    service = kernel._snapshot_service()
    snap = _snapshot()
    r1 = service.capture(snap, captured_at="2025-01-01T00:00:00+00:00")
    r2 = service.capture(snap, captured_at="2026-01-01T00:00:00+00:00")
    assert r1.session_id == r2.session_id
    assert r1.seq == r2.seq  # 幂等：同 digest 只有一条


def test_session_different_digest_different_session_id(kernel):
    service = kernel._snapshot_service()
    a = service.capture(_snapshot(major="英语"))
    b = service.capture(_snapshot(major="临床医学"))
    assert a.session_id != b.session_id


def test_session_id_matches_academic_session(kernel):
    service = kernel._snapshot_service()
    snap = _snapshot()
    rec = service.capture(snap)
    session = AcademicSession.create(
        StudentIdentity(_COMPLETE_HASH, "fixture"), snap, source_name="fixture"
    )
    assert rec.session_id == session.digest()


def test_session_id_matches_commit37_formula(kernel):
    snap = _snapshot()
    expected = compute_session_id(
        StudentIdentity(_COMPLETE_HASH, "fixture").digest(), snap.digest()
    )
    record = kernel._snapshot_service().capture(snap)
    assert record.session_id == expected


def test_session_cross_source_differs(kernel):
    """同学生不同 source + 不同内容 → 不同 digest + 不同 session。"""
    service = kernel._snapshot_service()
    a = service.capture(_snapshot(major="英语"), source_name="fixture")
    b = service.capture(_snapshot(major="临床医学"), source_name="gdmu")
    assert a.session_id != b.session_id
    assert a.snapshot_digest != b.snapshot_digest


def test_session_captured_at_irrelevant(kernel):
    service = kernel._snapshot_service()
    a = service.capture(_snapshot(), captured_at="2025-01-01T00:00:00+00:00")
    b = service.capture(
        _snapshot(major="临床医学"),
        captured_at="2026-06-06T12:00:00+00:00",
        source_name="gdmu",
    )
    # 同内容同 source → 幂等返回同一记录、同 session
    assert a.session_id == service.capture(_snapshot()).session_id
    # 内容不同 → digest 不同 → session 不同（captured_at 与 session 无关）
    assert a.session_id != b.session_id


# ═══ I. Determinism（10）═════════════════════════════════


def test_record_digest_equals_snapshot_digest(kernel):
    snap = _snapshot()
    rec = kernel._snapshot_service().capture(snap)
    assert rec.snapshot_digest == snap.digest()


def test_captured_at_not_in_snapshot_digest(kernel):
    service = kernel._snapshot_service()
    snap = _snapshot()
    a = service.capture(snap, captured_at="2025-01-01T00:00:00+00:00")
    b = service.capture(snap, captured_at="2026-01-01T00:00:00+00:00")
    assert a.snapshot_digest == b.snapshot_digest


def test_captured_at_not_in_derived_hashes(tmp_path):
    snap = _snapshot()
    kernel = CopilotKernel(
        application=None, state_repo=None, cj_source=None, grxx_source=None,
        snapshot_repo=ImmutableSnapshotRepository(tmp_path / "s.sqlite"),
    )
    service = kernel._snapshot_service()
    derived = {k: "a" * 64 for k in (
        "profile_hash", "context_hash", "plan_hash",
        "explanation_hash", "dashboard_hash",
    )}
    a = service.capture(snap, captured_at="2025-01-01T00:00:00+00:00", derived_hashes=derived)
    b = service.capture(snap, captured_at="2026-01-01T00:00:00+00:00", derived_hashes=derived)
    assert a.profile_hash == b.profile_hash
    assert a.dashboard_hash == b.dashboard_hash


def test_diff_hash_time_independent(kernel):
    service = kernel._snapshot_service()
    a = _snapshot(major="英语")
    b = _snapshot(major="临床医学")
    service.capture(a, captured_at="2025-01-01T00:00:00+00:00")
    service.capture(b, captured_at="2026-01-01T00:00:00+00:00")
    d1 = kernel.get_snapshot_diff(_COMPLETE_HASH)
    d2 = kernel.get_snapshot_diff(_COMPLETE_HASH)
    assert d1["diff_hash"] == d2["diff_hash"]


def test_same_content_same_digest():
    a = _snapshot(major="英语")
    b = _snapshot(major="英语")
    assert a.digest() == b.digest()


def test_same_content_different_construction_same_digest():
    a = _snapshot(courses=(_course("ENG001", "英语", 2.0, 80.0),), credits=2.0)
    b = StudentDataSnapshot.from_dict(a.to_dict())
    assert a.digest() == b.digest()


def test_to_dict_deterministic(kernel):
    service = kernel._snapshot_service()
    service.capture(_snapshot())
    rec = service.get_latest(_COMPLETE_HASH)
    assert rec.to_dict() == rec.to_dict()


def test_kernel_history_repeatable(kernel):
    kernel.refresh_student_snapshot(_COMPLETE_HASH)
    assert kernel.get_snapshot_history(_COMPLETE_HASH) == kernel.get_snapshot_history(
        _COMPLETE_HASH
    )


def test_kernel_diff_hash_repeatable(kernel):
    service = kernel._snapshot_service()
    service.capture(_snapshot(major="英语"))
    service.capture(_snapshot(major="临床医学"))
    d1 = kernel.get_snapshot_diff(_COMPLETE_HASH)
    d2 = kernel.get_snapshot_diff(_COMPLETE_HASH)
    assert d1 == d2


def test_session_id_stable_across_creates(kernel):
    a = kernel.create_academic_session(_COMPLETE_HASH)
    b = kernel.create_academic_session(_COMPLETE_HASH)
    assert a.digest() == b.digest()


def test_captured_at_not_in_diff_hash_fields():
    from academic_copilot.snapshot_history import compute_snapshot_diff

    diff = compute_snapshot_diff(_snapshot(), _snapshot(major="临床医学"))
    seed = diff.to_dict()
    assert "captured_at" not in seed
    assert "seq" not in seed
    assert "session_id" not in seed


# ═══ K. Regression（6）═══════════════════════════════════


def test_chain_hashes_unchanged_by_capture(tmp_path):
    """capture 前后：profile/context/plan/explanation/dashboard hash 全部不变。"""
    from academic_copilot.student_source.gdmu import GDMUStudentDataSource

    snap = GDMUStudentDataSource().get_snapshot(_COMPLETE_HASH)
    before = _chain_hashes(snap)
    service = AcademicSnapshotService(
        repository=ImmutableSnapshotRepository(tmp_path / "s.sqlite")
    )
    service.capture(snap)
    after = _chain_hashes(snap)
    assert before == after


def test_session_creation_does_not_change_dashboard_hash(kernel):
    before = kernel.get_academic_dashboard(_COMPLETE_HASH, source="gdmu")[
        "dashboard_hash"
    ]
    kernel.create_academic_session(_COMPLETE_HASH, source="gdmu")
    after = kernel.get_academic_dashboard(_COMPLETE_HASH, source="gdmu")[
        "dashboard_hash"
    ]
    assert before == after


def test_history_persistence_does_not_change_dashboard_hash(kernel):
    before = kernel.get_academic_dashboard(_COMPLETE_HASH, source="gdmu")[
        "dashboard_hash"
    ]
    kernel._snapshot_service().capture(
        _snapshot(major="英语")
    )
    after = kernel.get_academic_dashboard(_COMPLETE_HASH, source="gdmu")[
        "dashboard_hash"
    ]
    assert before == after


def test_refresh_does_not_change_dashboard_hash(kernel):
    before = kernel.get_academic_dashboard(_COMPLETE_HASH, source="gdmu")[
        "dashboard_hash"
    ]
    kernel.refresh_student_snapshot(_COMPLETE_HASH, source="gdmu")
    after = kernel.get_academic_dashboard(_COMPLETE_HASH, source="gdmu")[
        "dashboard_hash"
    ]
    assert before == after


def test_fixture_snapshot_digest_stable():
    from academic_copilot.student_source.fixture import FixtureStudentDataSource

    source = FixtureStudentDataSource()
    assert source.get_snapshot(_COMPLETE_HASH).digest() == source.get_snapshot(
        _COMPLETE_HASH
    ).digest()


def test_gdmu_snapshot_digest_stable():
    from academic_copilot.student_source.gdmu import GDMUStudentDataSource

    source = GDMUStudentDataSource()
    assert source.get_snapshot(_COMPLETE_HASH).digest() == source.get_snapshot(
        _COMPLETE_HASH
    ).digest()


# ═══ CLI（4）═════════════════════════════════════════════


def _run_cli(db: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(  # noqa: S603
        [sys.executable, str(_SCRIPTS / "academic_snapshot.py"), "--db", str(db), *args],
        cwd=str(_REPO),
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


@pytest.fixture
def seeded_db(tmp_path) -> Path:
    """预置两条快照历史（service 直写，与 CLI 共用同一 --db 文件）。"""
    db = tmp_path / "cli.sqlite"
    service = AcademicSnapshotService(repository=ImmutableSnapshotRepository(db))
    service.capture(_snapshot(major="英语"))
    service.capture(_snapshot(major="临床医学", status="AT_RISK"))
    return db


def test_cli_history(seeded_db):
    result = _run_cli(seeded_db, "history", _COMPLETE_HASH)
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data["count"] == 2


def test_cli_latest(seeded_db):
    result = _run_cli(seeded_db, "latest", _COMPLETE_HASH)
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert len(data["snapshot_digest"]) == 64


def test_cli_diff(seeded_db):
    result = _run_cli(seeded_db, "diff", _COMPLETE_HASH)
    assert result.returncode == 0, result.stderr
    assert "专业: 英语 → 临床医学" in result.stdout
    assert "diff_hash:" in result.stdout


def test_cli_refresh_explicit(seeded_db):
    result = _run_cli(seeded_db, "refresh", _COMPLETE_HASH, "--source", "fixture")
    assert result.returncode == 0, result.stderr
    assert "状态: captured（已捕获新快照）" in result.stdout
