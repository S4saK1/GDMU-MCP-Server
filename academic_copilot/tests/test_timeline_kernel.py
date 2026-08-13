# ruff: noqa: S101  （pytest 断言；占位键名非真实凭据）
"""测试：Kernel 集成 + MCP + CLI + Regression（Commit 39 Step 6/7/8，section F/G/H/J）。

F. Kernel（≥10）：get_academic_timeline / get_recent_academic_events /
   只读 / 懒装配。
G. MCP（≥5）：academic.get_academic_timeline（limit / 非法 limit / 无写参数）。
H. CLI（≥5）：timeline / recent / --json / 空历史 / hash footer。
J. Regression（≥5）：Timeline 不改变 Academic Core 任何 hash、不写 DB。
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from academic_copilot.kernel import CopilotKernel
from academic_copilot.mcp import ACADEMIC_TOOL_SPECS, AcademicToolHandler
from academic_copilot.snapshot_history import (
    AcademicSnapshotService,
    ImmutableSnapshotRepository,
)
from academic_copilot.student_source.model import (
    SourceCourseRecord,
    StudentDataSnapshot,
)
from academic_copilot.tests.test_identity_session import _chain_hashes

_REPO = Path(__file__).resolve().parents[2]
_SCRIPTS = _REPO / "scripts"
_DATA_DIR = Path(__file__).resolve().parents[1] / "data"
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
def kernel(tmp_path) -> CopilotKernel:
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
    return CopilotKernel(
        application=None, state_repo=None, cj_source=None, grxx_source=None,
        snapshot_repo=repo,
    )


# ═══ F. Kernel（11）══════════════════════════════════════


def test_kernel_timeline_events(kernel):
    timeline = kernel.get_academic_timeline(_COMPLETE_HASH)
    assert timeline["event_count"] >= 4
    types = {e["event_type"] for e in timeline["events"]}
    assert "SNAPSHOT_CAPTURED" in types
    assert "STATUS_CHANGED" in types


def test_kernel_timeline_shape(kernel):
    timeline = kernel.get_academic_timeline(_COMPLETE_HASH)
    assert set(timeline) == {"student_hash", "event_count", "events", "timeline_hash"}
    event_keys = set(timeline["events"][0])
    assert {
        "event_id", "seq", "snapshot_digest", "session_id", "event_type",
        "title", "summary", "details", "before", "after", "captured_at",
        "event_hash",
    } <= event_keys


def test_kernel_timeline_empty(kernel):
    timeline = kernel.get_academic_timeline("f" * 16)
    assert timeline["event_count"] == 0
    assert timeline["events"] == []
    assert len(timeline["timeline_hash"]) == 64


def test_kernel_recent_events(kernel):
    recent = kernel.get_recent_academic_events(_COMPLETE_HASH, limit=2)
    assert recent["event_count"] == 2
    assert len(recent["events"]) == 2


def test_kernel_recent_default_limit(kernel):
    recent = kernel.get_recent_academic_events(_COMPLETE_HASH)
    assert 1 <= recent["event_count"] <= 10


def test_kernel_recent_invalid_limit(kernel):
    from academic_copilot.timeline.errors import InvalidTimelineError

    with pytest.raises(InvalidTimelineError):
        kernel.get_recent_academic_events(_COMPLETE_HASH, limit=0)


def test_kernel_timeline_read_only(kernel, tmp_path):
    """查询前后 snapshot history DB byte-identical。"""
    db = tmp_path / "snap.sqlite"
    before = db.read_bytes()
    kernel.get_academic_timeline(_COMPLETE_HASH)
    kernel.get_recent_academic_events(_COMPLETE_HASH, limit=1)
    assert db.read_bytes() == before


def test_kernel_timeline_no_derived_hashes_needed(kernel):
    """Timeline 事件不要求 derived hashes（Refresh 未计算也正常）。"""
    timeline = kernel.get_academic_timeline(_COMPLETE_HASH)
    for e in timeline["events"]:
        assert "profile_hash" not in e


def test_kernel_bare_construct_no_db_side_effect(tmp_path):
    default_db = _DATA_DIR / "academic_snapshots.sqlite"
    existed = default_db.exists()
    CopilotKernel(
        application=None, state_repo=None, cj_source=None, grxx_source=None
    )
    assert default_db.exists() == existed


def test_kernel_timeline_hash_repeatable(kernel):
    a = kernel.get_academic_timeline(_COMPLETE_HASH)
    b = kernel.get_academic_timeline(_COMPLETE_HASH)
    assert a == b


def test_kernel_timeline_after_refresh(tmp_path):
    """refresh 后 Timeline 自动包含新快照（动态派生，无需缓存失效）。"""
    repo = ImmutableSnapshotRepository(tmp_path / "snap.sqlite")
    kernel = CopilotKernel(
        application=None, state_repo=None, cj_source=None, grxx_source=None,
        snapshot_repo=repo,
    )
    kernel.refresh_student_snapshot(_COMPLETE_HASH, source="fixture")
    before = kernel.get_academic_timeline(_COMPLETE_HASH)["event_count"]
    # fixture 学生已有一致数据 → unchanged → 事件数不变
    kernel.refresh_student_snapshot(_COMPLETE_HASH, source="fixture")
    after = kernel.get_academic_timeline(_COMPLETE_HASH)["event_count"]
    assert before == after


# ═══ G. MCP（5）══════════════════════════════════════════


def test_mcp_timeline_tool_present():
    names = {s["name"] for s in ACADEMIC_TOOL_SPECS}
    assert "academic.get_academic_timeline" in names
    spec = next(
        s for s in ACADEMIC_TOOL_SPECS if s["name"] == "academic.get_academic_timeline"
    )
    assert spec["inputSchema"]["required"] == ["student_hash"]
    # 只允许 student_hash + limit：无 refresh / source / write 参数
    assert set(spec["inputSchema"]["properties"]) == {"student_hash", "limit"}


def test_mcp_timeline_call(kernel):
    handler = AcademicToolHandler(kernel)
    result = handler.call(
        "academic.get_academic_timeline", {"student_hash": _COMPLETE_HASH}
    )
    assert result["ok"] is True
    assert result["data"]["event_count"] >= 4


def test_mcp_timeline_limit(kernel):
    handler = AcademicToolHandler(kernel)
    result = handler.call(
        "academic.get_academic_timeline",
        {"student_hash": _COMPLETE_HASH, "limit": 1},
    )
    assert result["ok"] is True
    assert result["data"]["event_count"] == 1


def test_mcp_timeline_invalid_limit(kernel):
    handler = AcademicToolHandler(kernel)
    result = handler.call(
        "academic.get_academic_timeline",
        {"student_hash": _COMPLETE_HASH, "limit": -2},
    )
    assert result["ok"] is False
    assert result["error"]["code"] == "INVALID_TIMELINE"


def test_mcp_no_timeline_write_tools():
    """MCP 无 refresh/source-switch/write 相关 timeline 工具。"""
    names = {s["name"] for s in ACADEMIC_TOOL_SPECS}
    for name in names:
        if "timeline" in name:
            assert "refresh" not in name
    assert "academic.refresh_academic_timeline" not in names


# ═══ H. CLI（5）══════════════════════════════════════════


def _run_cli(db: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(  # noqa: S603
        [sys.executable, str(_SCRIPTS / "academic_timeline.py"), "--db", str(db), *args],
        cwd=str(_REPO), capture_output=True, text=True, timeout=120, check=False,
    )


@pytest.fixture
def seeded_db(tmp_path) -> Path:
    db = tmp_path / "cli.sqlite"
    history = AcademicSnapshotService(repository=ImmutableSnapshotRepository(db))
    history.capture(_snapshot(), captured_at="2025-09-01T00:00:00+00:00")
    history.capture(_snapshot(status="GRADUATED"), captured_at="2026-07-01T00:00:00+00:00")
    return db


def test_cli_timeline_markdown(seeded_db):
    result = _run_cli(seeded_db, "timeline", _COMPLETE_HASH)
    assert result.returncode == 0, result.stderr
    assert "# Academic Timeline" in result.stdout
    assert "STATUS_CHANGED" in result.stdout
    assert "timeline_hash：" in result.stdout


def test_cli_recent(seeded_db):
    result = _run_cli(seeded_db, "recent", _COMPLETE_HASH, "--limit", "2")
    assert result.returncode == 0, result.stderr
    assert "STATUS_CHANGED" in result.stdout


def test_cli_timeline_json(seeded_db):
    result = _run_cli(seeded_db, "timeline", _COMPLETE_HASH, "--json")
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data["student_hash"] == _COMPLETE_HASH
    assert len(data["timeline_hash"]) == 64


def test_cli_timeline_no_history(seeded_db):
    result = _run_cli(seeded_db, "timeline", "f" * 16)
    assert result.returncode == 0, result.stderr
    assert "（暂无事件）" in result.stdout


def test_cli_recent_json(seeded_db):
    result = _run_cli(seeded_db, "recent", _COMPLETE_HASH, "--limit", "2", "--json")
    data = json.loads(result.stdout)
    assert data["event_count"] == 2


# ═══ J. Regression（5）═══════════════════════════════════


def test_dashboard_hash_unchanged_by_timeline(kernel):
    before = kernel.get_academic_dashboard(_COMPLETE_HASH, source="gdmu")[
        "dashboard_hash"
    ]
    kernel.get_academic_timeline(_COMPLETE_HASH)
    after = kernel.get_academic_dashboard(_COMPLETE_HASH, source="gdmu")[
        "dashboard_hash"
    ]
    assert before == after


def test_chain_hashes_unchanged_by_timeline(tmp_path):
    """profile/context/plan/explanation hash 在 timeline 查询前后不变。"""
    from academic_copilot.student_source.gdmu import GDMUStudentDataSource

    snap = GDMUStudentDataSource().get_snapshot(_COMPLETE_HASH)
    before = _chain_hashes(snap)
    repo = ImmutableSnapshotRepository(tmp_path / "s.sqlite")
    AcademicSnapshotService(repository=repo).capture(snap)
    AcademicTimelineServiceForTest(repo).query()
    after = _chain_hashes(snap)
    assert before == after


class AcademicTimelineServiceForTest:
    def __init__(self, repo):
        from academic_copilot.timeline import AcademicTimelineService

        self._service = AcademicTimelineService(repository=repo)

    def query(self):
        self._service.get_timeline(_COMPLETE_HASH)
        self._service.get_recent_events(_COMPLETE_HASH, limit=1)


def test_existing_snapshot_apis_unchanged(kernel):
    """Commit 38 API 行为不变：history / diff / refresh。"""
    before = kernel.get_snapshot_history(_COMPLETE_HASH)
    kernel.get_academic_timeline(_COMPLETE_HASH)
    after = kernel.get_snapshot_history(_COMPLETE_HASH)
    assert before == after


def test_timeline_does_not_touch_governance_dbs(kernel, tmp_path):
    import hashlib

    governance = (
        "knowledge_registry.sqlite", "knowledge_release.sqlite",
        "knowledge_audit.sqlite", "student_state.sqlite",
    )
    before = {
        name: hashlib.sha256((_DATA_DIR / name).read_bytes()).hexdigest()
        for name in governance if (_DATA_DIR / name).exists()
    }
    kernel.get_academic_timeline(_COMPLETE_HASH)
    after = {
        name: hashlib.sha256((_DATA_DIR / name).read_bytes()).hexdigest()
        for name in governance if (_DATA_DIR / name).exists()
    }
    assert after == before


def test_timeline_never_modifies_snapshot_db(kernel, tmp_path):
    """Timeline 查询后历史记录数 / 最新记录不变。"""
    repo = kernel._snapshot_service().repository
    count_before = repo.count(_COMPLETE_HASH)
    latest_before = repo.get_latest(_COMPLETE_HASH)
    kernel.get_academic_timeline(_COMPLETE_HASH)
    assert repo.count(_COMPLETE_HASH) == count_before
    assert repo.get_latest(_COMPLETE_HASH) == latest_before
