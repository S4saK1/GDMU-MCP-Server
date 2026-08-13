# ruff: noqa: S101  （pytest 断言；占位键名非真实凭据）
"""测试：Timeline 安全 + 架构（Commit 39 Step 11，section I Security ≥10）。

覆盖：
- timeline/ 禁止 import acquisition / webui server / mcp / kernel / LLM /
  Agent / RAG / requests / urllib.request / socket / http.client；
- 允许 snapshot_history / identity / student_source.model / 本包；
- 零写入：Timeline 查询前后 academic_snapshots.sqlite byte-identical，
  治理库 byte-identical；
- 无 Intelligence / 无 PII / 无凭据 / 无网络。
"""

from __future__ import annotations

import hashlib
import re
import subprocess
import sys
from pathlib import Path

from academic_copilot.snapshot_history import (
    AcademicSnapshotService,
    ImmutableSnapshotRepository,
)
from academic_copilot.student_source.model import (
    SourceCourseRecord,
    StudentDataSnapshot,
)
from academic_copilot.timeline import AcademicTimelineService

_COMPLETE_HASH = "0b15863394cc9d1a"
_TIMELINE_DIR = Path(__file__).resolve().parents[1] / "timeline"
_DATA_DIR = Path(__file__).resolve().parents[1] / "data"
_REPO = Path(__file__).resolve().parents[2]

# 治理 / 缓存库（zero-change：byte-identical）
_GOVERNANCE_DBS = (
    "knowledge_registry.sqlite",
    "knowledge_release.sqlite",
    "knowledge_audit.sqlite",
    "student_state.sqlite",
)

# 禁止 import 的模块（架构红线，section 二十一）
_FORBIDDEN_PATTERNS = tuple(
    re.compile(p)
    for p in (
        r"academic_copilot\.acquisition\b",
        r"academic_copilot\.webui\b",
        r"academic_copilot\.mcp\b",
        r"academic_copilot\.kernel\b",
        r"academic_copilot\.context\b",
        r"academic_copilot\.planning\b",
        r"academic_copilot\.explanation\b",
        r"academic_copilot\.dashboard\b",
        r"academic_copilot\.intelligence\b",
        r"academic_copilot\.student_profile\b",
        r"academic_copilot\.knowledge_[A-Za-z_]+",
        r"academic_copilot\.snapshot(?!_history)",
        r"\brequests\b",
        r"\burllib\.request\b",
        r"\bhttp\.client\b",
        r"\bhttp\.server\b",
        r"\bsocket\b",
        r"\baiohttp\b",
        r"\bhttpx\b",
    )
)

# 允许 import 的顶层（stdlib + snapshot_history + student_source + 本包）
_ALLOWED_IMPORT_PREFIXES = (
    "from __future__",
    "import re",
    "import json",
    "import hashlib",
    "import enum",
    "from dataclasses",
    "from typing",
    "from pathlib",
    "from academic_copilot.snapshot_history",
    "from academic_copilot.student_source",
    "from academic_copilot.timeline",
)


def _module_files():
    return sorted(_TIMELINE_DIR.glob("*.py"))


def _import_lines(text: str):
    return [
        line.strip()
        for line in text.splitlines()
        if line.strip().startswith(("import ", "from "))
    ]


def _snapshot(status="ACTIVE", major="英语"):
    return StudentDataSnapshot(
        student_hash=_COMPLETE_HASH,
        major=major,
        completed_courses=(
            SourceCourseRecord(
                course_id="ENG001", course_name="英语", credits=2.0,
                grade=80.0, semester="1", status="PASSED",
            ),
        ),
        credits_earned=2.0,
        current_status=status,
    )


# ═══ I. 架构 import 红线（4）═════════════════════════════


def test_no_forbidden_imports_in_timeline():
    for path in _module_files():
        for line in _import_lines(path.read_text(encoding="utf-8")):
            for pattern in _FORBIDDEN_PATTERNS:
                assert not pattern.search(line), (
                    f"{path.name}: import 了 {pattern.pattern!r}: {line}"
                )


def test_imports_limited_to_whitelist():
    for path in _module_files():
        for line in _import_lines(path.read_text(encoding="utf-8")):
            assert any(
                line.startswith(prefix) for prefix in _ALLOWED_IMPORT_PREFIXES
            ), f"{path.name}: 非白名单 import: {line}"


def test_no_reverse_dependency_on_kernel():
    for path in _module_files():
        text = path.read_text(encoding="utf-8")
        assert "academic_copilot.kernel" not in text


def test_subprocess_import_no_forbidden_modules():
    code = (
        "import sys; import academic_copilot.timeline; "
        "bad=[m for m in sys.modules if m.split('.')[0] in "
        "('requests','socket','aiohttp','httpx',"
        "'academic_copilot.acquisition','academic_copilot.webui',"
        "'academic_copilot.mcp','academic_copilot.kernel',"
        "'academic_copilot.context','academic_copilot.planning',"
        "'academic_copilot.explanation','academic_copilot.dashboard',"
        "'academic_copilot.intelligence','academic_copilot.student_profile')"
        " or m in ('urllib.request','http.client','http.server')]; "
        "assert not bad, bad"
    )
    env = {"PYTHONIOENCODING": "utf-8"}
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-c", code], cwd=str(_REPO), capture_output=True,
        text=True, env=env, timeout=120, check=False,
    )
    assert result.returncode == 0, result.stderr


# ═══ I. 无 Intelligence / 无凭据 / 无 PII（4）════════════


def test_no_intelligence_logic_in_timeline():
    for path in _module_files():
        text = path.read_text(encoding="utf-8")
        for token in (
            "def gpa", "def risk", "def graduation", "def plan",
            "def predict", "def recommend", "def trend",
            "gpa_delta", "risk_delta", "graduation_delta",
            "risk_level =", "gpa =",
        ):
            assert token not in text, f"{path.name}: {token}"


def test_no_credential_literals():
    for path in _module_files():
        text = path.read_text(encoding="utf-8")
        for token in ("password =", "cookie =", "token =", "getenv", "environ"):
            assert token not in text, f"{path.name}: {token}"


def test_no_hardcoded_student_ids():
    for path in _module_files():
        text = path.read_text(encoding="utf-8")
        assert "2023010001" not in text
        assert "0b15863394cc9d1a" not in text


def test_no_network_in_timeline():
    for path in _module_files():
        text = path.read_text(encoding="utf-8")
        for token in ("urlopen", "requests.", "socket.", "client.request"):
            assert token not in text, f"{path.name}: {token}"


# ═══ I. 零写入（3）══════════════════════════════════════


def test_timeline_no_write_statements():
    """timeline/ 无 sqlite / 文件写 / 网络写。"""
    for path in _module_files():
        text = path.read_text(encoding="utf-8")
        for token in ("sqlite3", "write_text", "write_bytes", "open(", "INSERT",
                      "UPDATE", "DELETE"):
            assert token not in text, f"{path.name}: {token}"


def test_snapshot_db_byte_identical_after_queries(tmp_path):
    db = tmp_path / "snap.sqlite"
    repo = ImmutableSnapshotRepository(db)
    history = AcademicSnapshotService(repository=repo)
    history.capture(_snapshot())
    history.capture(_snapshot(status="GRADUATED"))
    before = db.read_bytes()
    service = AcademicTimelineService(repository=repo)
    service.get_timeline(_COMPLETE_HASH)
    service.get_recent_events(_COMPLETE_HASH, limit=1)
    service.get_between(_COMPLETE_HASH, 1, 2)
    assert db.read_bytes() == before


def test_governance_dbs_byte_identical_after_queries(tmp_path):
    before = {
        name: hashlib.sha256((_DATA_DIR / name).read_bytes()).hexdigest()
        for name in _GOVERNANCE_DBS if (_DATA_DIR / name).exists()
    }
    service = AcademicTimelineService(
        repository=ImmutableSnapshotRepository(tmp_path / "s.sqlite")
    )
    service.get_timeline(_COMPLETE_HASH)
    service.get_recent_events(_COMPLETE_HASH, limit=1)
    after = {
        name: hashlib.sha256((_DATA_DIR / name).read_bytes()).hexdigest()
        for name in _GOVERNANCE_DBS if (_DATA_DIR / name).exists()
    }
    assert after == before


# ═══ I. 只读语义（2）═════════════════════════════════════


def test_service_has_no_write_methods():
    from academic_copilot.timeline import AcademicTimelineService

    methods = {
        name for name in dir(AcademicTimelineService)
        if not name.startswith("_")
    }
    assert {"get_timeline", "get_recent_events", "get_between"} <= methods
    for name in ("capture", "refresh", "add", "save", "update", "delete"):
        assert name not in methods


def test_timeline_does_not_import_snapshot_write_api():
    """timeline/service.py 只 import repository 类（读），不 import
    AcademicSnapshotService（写）。"""
    text = Path(_TIMELINE_DIR / "service.py").read_text(encoding="utf-8")
    assert "AcademicSnapshotService" not in text
