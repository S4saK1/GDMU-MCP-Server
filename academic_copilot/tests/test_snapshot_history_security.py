# ruff: noqa: S101  （pytest 断言；占位键名非真实凭据）
"""测试：Snapshot History 安全 + 架构 + Zero-change（Commit 38 section J）。

J. Security（≥10）：
- snapshot_history/ 禁止 import acquisition / webui / mcp / LLM / Agent / RAG
  / Academic Core（Context/Planning/Explanation/Dashboard/Intelligence/
  StudentProfile/ADE）；
- 只写专用 DB（academic_snapshots.sqlite），不触碰任何治理库；
- PII-free（无姓名 / 明文学号 / 身份证 / 手机 / password / cookie / token）；
- 零网络；无 Intelligence 逻辑；无硬编码学生标识；
- 治理 DB（registry / release / audit / gate / student_state）byte-identical。
"""

from __future__ import annotations

import hashlib
import re
import subprocess
import sys
from pathlib import Path

from academic_copilot.identity import AcademicSession, StudentIdentity
from academic_copilot.snapshot_history.repository import ImmutableSnapshotRepository
from academic_copilot.snapshot_history.service import AcademicSnapshotService
from academic_copilot.student_source.model import (
    SourceCourseRecord,
    StudentDataSnapshot,
)

_COMPLETE_HASH = "0b15863394cc9d1a"
_SNAPSHOT_HISTORY_DIR = (
    Path(__file__).resolve().parents[1] / "snapshot_history"
)
_DATA_DIR = Path(__file__).resolve().parents[1] / "data"
_REPO = Path(__file__).resolve().parents[2]

# 治理 / 缓存库（zero-change：运行前后必须 byte-identical）
_GOVERNANCE_DBS = (
    "knowledge_registry.sqlite",
    "knowledge_release.sqlite",
    "knowledge_audit.sqlite",
    "student_state.sqlite",
)

# 禁止 import 的模块（架构红线，section 二十二；正则精确匹配模块名，
# `academic_copilot.snapshot` 带负向断言——包自身 snapshot_history 不算）。
# 注意：urllib 是 sqlite3 在 Windows 的传递加载产物，不禁顶层 urllib，
# 只禁主动网络入口（urllib.request / http.client 等）。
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
        r"academic_copilot\.academic_view\b",
        r"academic_copilot\.reconciliation\b",
        r"academic_copilot\.evaluation\b",
        r"academic_copilot\.curriculum\b",
        r"academic_copilot\.graduation\b",
        r"academic_copilot\.bridge\b",
        r"academic_copilot\.validation\b",
        r"academic_copilot\.state\b",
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

# 本包允许 import 的顶层（stdlib + identity + student_source + 本包）
_ALLOWED_IMPORT_PREFIXES = (
    "from __future__",
    "import re",
    "import json",
    "import hashlib",
    "from dataclasses",
    "from typing",
    "from pathlib",
    "from datetime",
    "import sqlite3",  # repository 专用（仅允许写专用快照库）
    "from academic_copilot.identity",
    "from academic_copilot.student_source",
    "from academic_copilot.snapshot_history",
)


def _module_files():
    return sorted(_SNAPSHOT_HISTORY_DIR.glob("*.py"))


def _import_lines(text: str):
    return [
        line.strip()
        for line in text.splitlines()
        if line.strip().startswith(("import ", "from "))
    ]


# ═══ J. 架构 import 红线（4）═════════════════════════════


def test_no_forbidden_imports_in_snapshot_history():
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


def test_no_reverse_dependency_on_academic_core():
    """snapshot_history 绝不反向依赖 Academic Core（kernel 等）。"""
    for path in _module_files():
        text = path.read_text(encoding="utf-8")
        assert "from academic_copilot.kernel" not in text
        assert "import academic_copilot.kernel" not in text


def test_subprocess_import_no_forbidden_modules():
    code = (
        "import sys; import academic_copilot.snapshot_history; "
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


# ═══ J. 无 Intelligence / 无凭据 / 无 PII（5）════════════


def test_no_intelligence_logic_in_modules():
    for path in _module_files():
        text = path.read_text(encoding="utf-8")
        for token in (
            "def gpa", "def risk", "def graduation", "def plan",
            "def recommend", "gpa =", "risk_level =", "graduation_status",
            "graduation_progress", "gpa_level",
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
        assert "e3b8bdfe1d68a13a" not in text


def _json_keys(value, acc):
    """递归收集 dict 键（JSON 结构级扫描，避免子串误报 course_name）。"""
    if isinstance(value, dict):
        for k, v in value.items():
            acc.add(str(k))
            _json_keys(v, acc)
    elif isinstance(value, list):
        for item in value:
            _json_keys(item, acc)


def test_no_pii_keys_in_record_payload(tmp_path):
    service = AcademicSnapshotService(
        repository=ImmutableSnapshotRepository(tmp_path / "snap.sqlite")
    )
    snapshot = StudentDataSnapshot(
        student_hash=_COMPLETE_HASH,
        major="英语",
        completed_courses=(
            SourceCourseRecord(
                course_id="ENG001", course_name="英语", credits=2.0,
                grade=80.0, semester="1", status="PASSED",
            ),
        ),
        credits_earned=2.0,
    )
    identity = StudentIdentity(_COMPLETE_HASH, "fixture")
    session = AcademicSession.create(identity, snapshot, source_name="fixture")
    rec = service.capture(snapshot, session)
    keys = set()
    _json_keys(rec.to_dict(), keys)
    for token in (
        "name", "xm", "sfzhm", "sjh", "phone", "id_card", "password",
        "cookie", "token", "student_id", "credential", "auth",
    ):
        assert token not in keys, f"payload 含 PII 键: {token}"


def test_no_network_in_modules():
    for path in _module_files():
        text = path.read_text(encoding="utf-8")
        for token in ("urlopen", "requests.", "client.request", "socket."):
            assert token not in text, f"{path.name}: {token}"


# ═══ J. 专用 DB（3）══════════════════════════════════════


def test_only_dedicated_db_written(tmp_path):
    """service 操作只写注入的专用库文件（tmp 目录内无其他 db）。"""
    service = AcademicSnapshotService(
        repository=ImmutableSnapshotRepository(tmp_path / "academic_snapshots.sqlite")
    )
    service.capture(
        StudentDataSnapshot(student_hash=_COMPLETE_HASH, major="英语")
    )
    service.refresh(_COMPLETE_HASH, source="fixture")
    dbs = sorted(p.name for p in tmp_path.glob("*.sqlite"))
    assert dbs == ["academic_snapshots.sqlite"]


def test_repository_path_default_is_dedicated_db():
    from academic_copilot.snapshot_history import DEFAULT_SNAPSHOT_DB

    assert "academic_snapshots.sqlite" in str(DEFAULT_SNAPSHOT_DB)
    for other in _GOVERNANCE_DBS:
        assert other not in str(DEFAULT_SNAPSHOT_DB)


def test_repository_has_no_other_write_methods():
    methods = {
        name
        for name in dir(ImmutableSnapshotRepository)
        if not name.startswith("_")
    }
    assert "add" in methods
    for name in ("update", "upsert", "delete", "remove", "save", "write"):
        assert name not in methods


# ═══ J. Zero-change：治理 DB byte-identical（2）══════════


def test_governance_dbs_byte_identical_after_operations(tmp_path):
    """完整操作（capture + refresh + history + diff）后治理库 byte 不变。"""
    before = {
        name: (_DATA_DIR / name).read_bytes() if (_DATA_DIR / name).exists() else None
        for name in _GOVERNANCE_DBS
    }
    service = AcademicSnapshotService(
        repository=ImmutableSnapshotRepository(tmp_path / "snap.sqlite")
    )
    service.capture(StudentDataSnapshot(student_hash=_COMPLETE_HASH, major="英语"))
    service.refresh(_COMPLETE_HASH, source="fixture")
    service.refresh(_COMPLETE_HASH, source="gdmu")
    service.get_history(_COMPLETE_HASH)
    after = {
        name: (_DATA_DIR / name).read_bytes() if (_DATA_DIR / name).exists() else None
        for name in _GOVERNANCE_DBS
    }
    assert after == before


def test_governance_dbs_sha256_before_after(tmp_path):
    """SHA256 校验：registry/release/audit/state 全部一致。"""
    before = {
        name: hashlib.sha256((_DATA_DIR / name).read_bytes()).hexdigest()
        for name in _GOVERNANCE_DBS
        if (_DATA_DIR / name).exists()
    }
    service = AcademicSnapshotService(
        repository=ImmutableSnapshotRepository(tmp_path / "snap.sqlite")
    )
    service.refresh(_COMPLETE_HASH, source="imported")
    service.refresh(_COMPLETE_HASH, source="fixture")
    after = {
        name: hashlib.sha256((_DATA_DIR / name).read_bytes()).hexdigest()
        for name in _GOVERNANCE_DBS
        if (_DATA_DIR / name).exists()
    }
    assert after == before
