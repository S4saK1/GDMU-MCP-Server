# ruff: noqa: S101  （pytest 断言 + 测试占位键名，非真实凭据）
"""测试：Student Identity + Academic Session 层（Commit 37）。

Identity ≠ Session ≠ Acquisition ≠ Source ≠ Snapshot ≠ Intelligence。

    StudentIdentity（student_hash + source_name）
        ↓
    AcademicSession（identity + snapshot_digest + session_id）
        ↓
    StudentDataSnapshot
        ↓
    Academic Core（profile/context/plan/explanation/dashboard hash）

覆盖（section 十七 A–P + 架构/安全）：
A. StudentIdentity model / B. Identity validation / C. Identity digest
D. Identity PII rejection / E. AcademicSession model / F. Session deterministic ID
G. Snapshot consistency / H. Source consistency / I. Kernel integration
J. Registry integration / K. Academic hash regression / L. Security
M. Read-only / N. Serialization / O. created_at isolation / P. Cross-source

约束：纯只读；identity 不 import student_source / acquisition / kernel /
Academic Core / 网络库 / sqlite；session 不持可变 snapshot、不计算 GPA/risk/
graduation/planning；无 PII / 凭据 / 明文学号。
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from academic_copilot.identity import (
    INVALID_SESSION,
    INVALID_STUDENT_IDENTITY,
    SESSION_SNAPSHOT_MISMATCH,
    SESSION_SOURCE_MISMATCH,
    AcademicSession,
    IdentityError,
    InvalidSessionError,
    InvalidStudentIdentityError,
    SessionSnapshotMismatchError,
    SessionSourceMismatchError,
    StudentIdentity,
    compute_session_id,
)
from academic_copilot.student_source.errors import StudentNotFoundError
from academic_copilot.student_source.model import StudentDataSnapshot
from academic_copilot.student_source.registry import SourceRegistryError

_REPO = Path(__file__).resolve().parents[2]
_IDENTITY_DIR = _REPO / "academic_copilot" / "identity"
_DATA_DIR = _REPO / "academic_copilot" / "data"

_COMPLETE_HASH = "0b15863394cc9d1a"
_DEMO_HASH = "e3b8bdfe1d68a13a"


# ═══ 测试辅助 ─────────────────────────────────────────────


def _identity(student_hash=_COMPLETE_HASH, source_name="fixture") -> StudentIdentity:
    return StudentIdentity(student_hash=student_hash, source_name=source_name)


def _snapshot(student_hash=_COMPLETE_HASH, major="英语") -> StudentDataSnapshot:
    return StudentDataSnapshot(student_hash=student_hash, major=major)


def _session(**overrides) -> AcademicSession:
    identity = overrides.pop("identity", _identity())
    snapshot = overrides.pop("snapshot", _snapshot())
    session_id = overrides.pop("session_id", None)
    snapshot_digest = overrides.pop("snapshot_digest", snapshot.digest())
    created_at = overrides.pop("created_at", None)
    assert not overrides, f"未知 overrides: {overrides}"
    if session_id is None:
        session_id = compute_session_id(identity.digest(), snapshot_digest)
    return AcademicSession(
        session_id=session_id,
        identity=identity,
        snapshot_digest=snapshot_digest,
        created_at=created_at,
    )


@pytest.fixture(scope="module")
def kernel():
    from academic_copilot.kernel import CopilotKernel

    return CopilotKernel(
        application=None, state_repo=None, cj_source=None, grxx_source=None
    )


def _chain_hashes(snapshot) -> dict:
    """snapshot → Context → Plan → Explanation → Dashboard 确定性哈希链。"""
    from academic_copilot.context.builder import AcademicContextBuilder
    from academic_copilot.dashboard import AcademicDashboardBuilder
    from academic_copilot.explanation import AcademicExplanationBuilder
    from academic_copilot.knowledge_dataset.loader import DatasetLoader
    from academic_copilot.planning import AcademicPlanner

    package = DatasetLoader().load_major_any(
        snapshot.major_code, snapshot.academic_year
    )
    context = AcademicContextBuilder().build(snapshot, package)
    plan = AcademicPlanner().plan(context)
    explanation = AcademicExplanationBuilder().build(plan, context)
    dashboard = AcademicDashboardBuilder().build(
        context.student, context, plan, explanation
    )
    return {
        "profile_hash": context.student.profile_hash,
        "context_hash": context.context_hash,
        "plan_hash": plan.plan_hash,
        "explanation_hash": explanation.explanation_hash,
        "dashboard_hash": dashboard.dashboard_hash,
    }


# ═══ A. StudentIdentity model（8）══════════════════════════


def test_identity_construction():
    i = _identity()
    assert i.student_hash == _COMPLETE_HASH
    assert i.source_name == "fixture"


def test_identity_frozen():
    i = _identity()
    from dataclasses import FrozenInstanceError

    with pytest.raises(FrozenInstanceError):
        i.student_hash = "x"  # type: ignore[misc]


def test_identity_to_dict():
    i = _identity()
    assert i.to_dict() == {
        "student_hash": _COMPLETE_HASH,
        "source_name": "fixture",
    }


def test_identity_to_dict_no_extra_fields():
    assert set(_identity().to_dict()) == {"student_hash", "source_name"}


def test_identity_digest_64_hex():
    assert len(_identity().digest()) == 64
    int(_identity().digest(), 16)  # 合法 hex


def test_identity_hashable():
    a, b = _identity(), _identity()
    assert hash(a) == hash(b)
    assert a == b


def test_identity_equality_semantic():
    assert _identity() == StudentIdentity(_COMPLETE_HASH, "fixture")


def test_identity_source_name_stored_lowercase():
    assert StudentIdentity(_COMPLETE_HASH, "GDMU").source_name == "gdmu"


# ═══ B. Identity validation（9）════════════════════════════


def test_identity_empty_hash_rejected():
    for bad in ("", "   ", None):
        with pytest.raises(InvalidStudentIdentityError):
            StudentIdentity(bad, "fixture")


def test_identity_non_hex_hash_rejected():
    for bad in ("xyz", "not-hex", "2023010001", "0b15863394cc9d1"):
        with pytest.raises(InvalidStudentIdentityError):
            StudentIdentity(bad, "fixture")


def test_identity_too_short_hash_rejected():
    with pytest.raises(InvalidStudentIdentityError):
        StudentIdentity("abc123", "fixture")  # 6 hex


def test_identity_too_long_hash_rejected():
    with pytest.raises(InvalidStudentIdentityError):
        StudentIdentity("a" * 65, "fixture")


def test_identity_16_hex_accepted():
    assert StudentIdentity(_COMPLETE_HASH, "fixture").student_hash == _COMPLETE_HASH


def test_identity_64_hex_accepted():
    h64 = "a" * 64
    assert StudentIdentity(h64, "fixture").student_hash == h64


def test_identity_uppercase_hash_normalized():
    i = StudentIdentity(_COMPLETE_HASH.upper(), "fixture")
    assert i.student_hash == _COMPLETE_HASH


def test_identity_empty_source_rejected():
    for bad in ("", "   ", None):
        with pytest.raises(InvalidStudentIdentityError):
            StudentIdentity(_COMPLETE_HASH, bad)


def test_identity_source_normalized():
    assert StudentIdentity(_COMPLETE_HASH, "  GDMU  ").source_name == "gdmu"


# ═══ C. Identity digest（7）════════════════════════════════


def test_identity_digest_deterministic():
    assert _identity().digest() == _identity().digest()


def test_identity_digest_uppercase_same():
    a = StudentIdentity(_COMPLETE_HASH, "fixture").digest()
    b = StudentIdentity(_COMPLETE_HASH.upper(), "FIXTURE").digest()
    assert a == b


def test_identity_digest_different_student():
    assert _identity(_COMPLETE_HASH).digest() != _identity(_DEMO_HASH).digest()


def test_identity_digest_different_source():
    assert _identity(source_name="fixture").digest() != _identity(
        source_name="gdmu"
    ).digest()


def test_identity_digest_order_insensitive_fields():
    """digest 只依赖 (student_hash, source_name)，与构造无关。"""
    assert _identity().digest() == StudentIdentity(
        _COMPLETE_HASH, "fixture"
    ).digest()


def test_identity_digest_not_equal_hash():
    assert _identity().digest() != _COMPLETE_HASH


def test_identity_digest_stable_across_process():
    """identity digest 跨进程一致（与 canonical JSON 同口径）。"""
    code = (
        "from academic_copilot.identity import StudentIdentity; "
        f"print(StudentIdentity('{_COMPLETE_HASH}', 'fixture').digest())"
    )
    env = {"PYTHONIOENCODING": "utf-8"}
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-c", code], cwd=str(_REPO), capture_output=True,
        text=True, env=env, timeout=60, check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == _identity().digest()


# ═══ D. Identity PII rejection（6）═════════════════════════


def test_identity_rejects_raw_student_id():
    with pytest.raises(InvalidStudentIdentityError):
        StudentIdentity("2023010001", "fixture")


def test_identity_rejects_name():
    with pytest.raises(InvalidStudentIdentityError):
        StudentIdentity("张三", "fixture")


def test_identity_rejects_id_card():
    # 15 位数字（<16 hex）→ 拒绝。18 位纯数字身份证与 hex 不可区分，
    # 由 acquisition 层先行 sha256 哈希，Identity 只回声哈希。
    with pytest.raises(InvalidStudentIdentityError):
        StudentIdentity("440000200001010", "fixture")


def test_identity_rejects_phone():
    with pytest.raises(InvalidStudentIdentityError):
        StudentIdentity("13800000000", "fixture")


def test_identity_no_pii_keys_in_serialization():
    text = json.dumps(_identity().to_dict(), ensure_ascii=False)
    for token in ("xm", "sfzhm", "sjh", "phone", "id_card", "password",
                  "cookie", "token", "student_id", "2023010001", "张三"):
        assert token not in text


def test_identity_no_credential_keys():
    for key in ("password", "cookie", "token", "session"):
        assert key not in _identity().to_dict()


# ═══ E. AcademicSession model（7）══════════════════════════


def test_session_construction():
    s = _session()
    assert s.session_id == compute_session_id(
        _identity().digest(), _snapshot().digest()
    )
    assert s.identity == _identity()
    assert s.snapshot_digest == _snapshot().digest()
    assert s.created_at is None


def test_session_frozen():
    s = _session()
    from dataclasses import FrozenInstanceError

    with pytest.raises(FrozenInstanceError):
        s.created_at = "x"  # type: ignore[misc]


def test_session_digest_equals_session_id():
    s = _session()
    assert s.digest() == s.session_id


def test_session_digest_64_hex():
    assert len(_session().digest()) == 64


def test_session_to_dict_shape():
    d = _session().to_dict()
    assert set(d) == {"session_id", "identity", "snapshot_digest", "created_at"}
    assert d["identity"] == _identity().to_dict()


def test_session_invalid_session_id_rejected():
    with pytest.raises(InvalidSessionError):
        AcademicSession("not-hex", _identity(), _snapshot().digest())


def test_session_invalid_snapshot_digest_rejected():
    with pytest.raises(InvalidSessionError):
        AcademicSession(
            compute_session_id(_identity().digest(), "a" * 64),
            _identity(),
            "not-hex",
        )


# ═══ F. Session deterministic ID（8）═══════════════════════


def test_session_id_deterministic():
    a = AcademicSession.create(_identity(), _snapshot())
    b = AcademicSession.create(_identity(), _snapshot())
    assert a.digest() == b.digest()
    assert a.session_id == b.session_id


def test_session_id_different_student():
    a = AcademicSession.create(_identity(_COMPLETE_HASH), _snapshot(_COMPLETE_HASH))
    b = AcademicSession.create(_identity(_DEMO_HASH), _snapshot(_DEMO_HASH))
    assert a.digest() != b.digest()


def test_session_id_different_source():
    a = AcademicSession.create(_identity(source_name="fixture"), _snapshot())
    b = AcademicSession.create(_identity(source_name="gdmu"), _snapshot())
    assert a.digest() != b.digest()


def test_session_id_different_snapshot():
    a = AcademicSession.create(_identity(), _snapshot(major="英语"))
    b = AcademicSession.create(_identity(), _snapshot(major="临床医学"))
    assert a.digest() != b.digest()


def test_session_id_changes_with_snapshot_digest():
    s1 = _snapshot(major="英语").digest()
    s2 = _snapshot(major="护理学").digest()
    assert s1 != s2
    assert compute_session_id(_identity().digest(), s1) != compute_session_id(
        _identity().digest(), s2
    )


def test_session_id_depends_on_identity_and_snapshot():
    i = _identity().digest()
    d = _snapshot().digest()
    assert compute_session_id(i, d) == compute_session_id(i, d)


def test_compute_session_id_stable():
    assert compute_session_id("a" * 64, "b" * 64) == compute_session_id(
        "a" * 64, "b" * 64
    )


def test_session_create_returns_created_at_none():
    assert AcademicSession.create(_identity(), _snapshot()).created_at is None


# ═══ G. Snapshot consistency（6）═══════════════════════════


def test_create_validates_identity_snapshot_match():
    s = AcademicSession.create(_identity(_COMPLETE_HASH), _snapshot(_COMPLETE_HASH))
    assert s.identity.student_hash == _COMPLETE_HASH


def test_create_rejects_student_hash_mismatch():
    with pytest.raises(SessionSnapshotMismatchError):
        AcademicSession.create(_identity(_COMPLETE_HASH), _snapshot(_DEMO_HASH))


def test_create_mismatch_is_fail_fast_not_silent():
    """不一致必须抛错，不静默修正（不依赖调用者自己保证）。"""
    with pytest.raises(SessionSnapshotMismatchError):
        AcademicSession.create(_identity(_COMPLETE_HASH), _snapshot(_DEMO_HASH))


def test_create_snapshot_hash_uppercase_normalized():
    """snapshot.student_hash 大写 → 与 identity 小写仍一致。"""
    snap = StudentDataSnapshot(student_hash=_COMPLETE_HASH.upper(), major="英语")
    s = AcademicSession.create(_identity(_COMPLETE_HASH), snap)
    assert s.identity.student_hash == _COMPLETE_HASH


def test_create_rejects_snapshot_without_student_hash():
    class Bad:
        def digest(self):
            return "a" * 64

    with pytest.raises(InvalidSessionError):
        AcademicSession.create(_identity(), Bad())


def test_create_rejects_snapshot_without_digest():
    class Bad:
        student_hash = _COMPLETE_HASH

    with pytest.raises(InvalidSessionError):
        AcademicSession.create(_identity(), Bad())


# ═══ H. Source consistency（5）═════════════════════════════


def test_create_accepts_matching_source_name():
    s = AcademicSession.create(
        _identity(source_name="gdmu"), _snapshot(), source_name="gdmu"
    )
    assert s.identity.source_name == "gdmu"


def test_create_rejects_source_mismatch():
    with pytest.raises(SessionSourceMismatchError):
        AcademicSession.create(
            _identity(source_name="gdmu"), _snapshot(), source_name="imported"
        )


def test_create_source_name_normalized():
    s = AcademicSession.create(
        _identity(source_name="gdmu"), _snapshot(), source_name="GDMU"
    )
    assert s.identity.source_name == "gdmu"


def test_create_without_source_name_skips_check():
    """不提供 source_name 时不校验 source（仅校验 student_hash）。"""
    s = AcademicSession.create(_identity(source_name="gdmu"), _snapshot())
    assert s.identity.source_name == "gdmu"


def test_create_empty_source_name_rejected():
    with pytest.raises(SessionSourceMismatchError):
        AcademicSession.create(_identity(), _snapshot(), source_name="")


# ═══ I. Kernel integration（9）═════════════════════════════


def test_kernel_create_session_default_fixture(kernel):
    s = kernel.create_academic_session(_COMPLETE_HASH)
    assert isinstance(s, AcademicSession)
    assert s.identity.source_name == "fixture"
    assert s.identity.student_hash == _COMPLETE_HASH


def test_kernel_create_session_gdmu(kernel):
    s = kernel.create_academic_session(_COMPLETE_HASH, source="gdmu")
    assert s.identity.source_name == "gdmu"


def test_kernel_create_session_imported(kernel):
    s = kernel.create_academic_session(_COMPLETE_HASH, source="imported")
    assert s.identity.source_name == "imported"


def test_kernel_create_session_snapshot_consistent(kernel):
    from academic_copilot.student_source.gdmu import GDMUStudentDataSource

    s = kernel.create_academic_session(_COMPLETE_HASH, source="gdmu")
    snap = GDMUStudentDataSource().get_snapshot(_COMPLETE_HASH)
    assert s.snapshot_digest == snap.digest()


def test_kernel_create_session_unknown_source(kernel):
    with pytest.raises(SourceRegistryError):
        kernel.create_academic_session(_COMPLETE_HASH, source="nope")


def test_kernel_create_session_missing_student(kernel):
    with pytest.raises(StudentNotFoundError):
        kernel.create_academic_session("f" * 16, source="gdmu")


def test_kernel_no_mutable_global_session(kernel):
    kernel.create_academic_session(_COMPLETE_HASH)
    assert not hasattr(kernel, "_current_session")
    assert not hasattr(kernel, "_session")


def test_kernel_returns_fresh_session_each_call(kernel):
    a = kernel.create_academic_session(_COMPLETE_HASH)
    b = kernel.create_academic_session(_COMPLETE_HASH)
    assert a is not b
    assert a.digest() == b.digest()


def test_kernel_source_name_uppercase_normalized(kernel):
    s = kernel.create_academic_session(_COMPLETE_HASH, source="GDMU")
    assert s.identity.source_name == "gdmu"


# ═══ J. Registry integration（5）═══════════════════════════


def test_registry_has_three_sources(kernel):
    names = kernel.student_source_registry.list_sources()
    assert set(names) == {"fixture", "gdmu", "imported"}


def test_registry_default_is_fixture(kernel):
    assert kernel.student_source_registry.default_name() == "fixture"


def test_identity_source_names_match_registry(kernel):
    for name in ("fixture", "gdmu", "imported"):
        s = kernel.create_academic_session(_COMPLETE_HASH, source=name)
        assert s.identity.source_name == name


def test_identity_does_not_hold_registry_or_source():
    """Identity 只记录 source_name，不持有 Registry / Source 对象。"""
    i = _identity()
    for attr in ("registry", "source", "data_source", "_source"):
        assert not hasattr(i, attr)


def test_cross_source_identity_differs(kernel):
    a = kernel.create_academic_session(_COMPLETE_HASH, source="fixture")
    b = kernel.create_academic_session(_COMPLETE_HASH, source="gdmu")
    assert a.identity.digest() != b.identity.digest()


# ═══ K. Academic hash regression（7）═══════════════════════


def test_academic_hashes_stable_with_session_creation(kernel):
    before = kernel.get_academic_dashboard(_COMPLETE_HASH, source="gdmu")[
        "dashboard_hash"
    ]
    kernel.create_academic_session(_COMPLETE_HASH, source="gdmu")
    after = kernel.get_academic_dashboard(_COMPLETE_HASH, source="gdmu")[
        "dashboard_hash"
    ]
    assert before == after


def test_academic_hashes_stable_deterministic(kernel):
    a = kernel.get_academic_dashboard(_COMPLETE_HASH, source="gdmu")
    b = kernel.get_academic_dashboard(_COMPLETE_HASH, source="gdmu")
    assert a["dashboard_hash"] == b["dashboard_hash"]


def test_session_digest_not_in_dashboard_hash(kernel):
    dash = kernel.get_academic_dashboard(_COMPLETE_HASH, source="gdmu")
    s = kernel.create_academic_session(_COMPLETE_HASH, source="gdmu")
    assert s.digest() not in dash["dashboard_hash"]
    assert s.digest() != dash["dashboard_hash"]


def test_full_chain_hashes_unchanged_by_identity_layer():
    """identity/session 层不改变 profile/context/plan/explanation/dashboard hash。"""
    from academic_copilot.student_source.gdmu import GDMUStudentDataSource

    snap = GDMUStudentDataSource().get_snapshot(_COMPLETE_HASH)
    before = _chain_hashes(snap)
    # 创建 session 后重算，应完全一致（identity 不参与 Academic hash）
    AcademicSession.create(_identity(_COMPLETE_HASH, "gdmu"), snap)
    after = _chain_hashes(snap)
    assert before == after


def test_chain_hashes_all_64_hex():
    from academic_copilot.student_source.gdmu import GDMUStudentDataSource

    snap = GDMUStudentDataSource().get_snapshot(_COMPLETE_HASH)
    hashes = _chain_hashes(snap)
    assert set(hashes) == {
        "profile_hash", "context_hash", "plan_hash",
        "explanation_hash", "dashboard_hash",
    }
    for v in hashes.values():
        assert len(v) == 64


def test_session_hash_is_distinct_layer():
    """session digest 与 Academic hash 分属不同层，绝不相同。"""
    from academic_copilot.student_source.gdmu import GDMUStudentDataSource

    snap = GDMUStudentDataSource().get_snapshot(_COMPLETE_HASH)
    session_digest = AcademicSession.create(
        _identity(_COMPLETE_HASH, "gdmu"), snap
    ).digest()
    for v in _chain_hashes(snap).values():
        assert v != session_digest


def test_identity_digest_distinct_from_academic_hash():
    from academic_copilot.student_source.gdmu import GDMUStudentDataSource

    snap = GDMUStudentDataSource().get_snapshot(_COMPLETE_HASH)
    for v in _chain_hashes(snap).values():
        assert v != _identity(_COMPLETE_HASH, "gdmu").digest()


# ═══ L. Security（7）═══════════════════════════════════════


def test_identity_module_no_forbidden_imports():
    banned = ("sqlite3", "requests", "urllib", "socket", "http", "subprocess",
              "aiohttp", "httpx", "kernel", "mcp", "webui", "llm", "agent",
              "rag", "student_source", "acquisition", "context", "planning",
              "explanation", "dashboard", "intelligence", "student_profile")
    # ADE 扁平包（不经 academic_copilot 前缀，直接 `from student/...`）
    ade_top = ("student", "knowledge", "copilot", "application", "decision",
               "matcher", "planner", "risk", "audit", "rule")
    for path in sorted(_IDENTITY_DIR.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        import_lines = [
            line.strip() for line in text.splitlines()
            if line.strip().startswith(("import ", "from "))
        ]
        for token in banned:
            assert not any(token in line for line in import_lines), (
                f"{path.name}: import 了 {token}"
            )
        for pkg in ade_top:
            assert not any(
                line.startswith((f"from {pkg} ", f"from {pkg}."))
                for line in import_lines
            ), f"{path.name}: import 了 ADE {pkg}"


def test_identity_subprocess_no_network_modules():
    code = (
        "import sys; import academic_copilot.identity; "
        "bad=[m for m in sys.modules if m.split('.')[0] in "
        "('sqlite3','requests','socket','http','aiohttp','httpx',"
        "'academic_copilot.kernel','academic_copilot.mcp',"
        "'academic_copilot.webui')]; assert not bad, bad"
    )
    env = {"PYTHONIOENCODING": "utf-8"}
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-c", code], cwd=str(_REPO), capture_output=True,
        text=True, env=env, timeout=60, check=False,
    )
    assert result.returncode == 0, result.stderr


def test_identity_no_write_operations():
    for path in sorted(_IDENTITY_DIR.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        for token in ("write_text", "write_bytes", "open(", "sqlite3",
                      "CREATE TABLE", "INSERT", "urlopen", "requests."):
            assert token not in text, f"{path.name}: {token}"


def test_identity_no_credential_literals():
    for path in sorted(_IDENTITY_DIR.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        for token in ("password =", "cookie =", "token =", "getenv", "environ"):
            assert token not in text, f"{path.name}: {token}"


def test_session_no_intelligence_logic():
    for path in sorted(_IDENTITY_DIR.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        for token in ("def gpa", "def risk", "def graduation", "def plan",
                      "def recommend", "gpa =", "risk_level"):
            assert token not in text, f"{path.name}: {token}"


def test_identity_no_hardcoded_student_id():
    for path in sorted(_IDENTITY_DIR.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        assert "2023010001" not in text
        assert "0b15863394cc9d1a" not in text


def test_error_detail_no_pii():
    try:
        StudentIdentity("2023010001", "fixture")
    except InvalidStudentIdentityError as e:
        assert "2023010001" not in e.detail
        assert e.code == INVALID_STUDENT_IDENTITY
    else:
        raise AssertionError("未拒绝明文学号")


# ═══ M. Read-only（5）══════════════════════════════════════


def test_identity_no_sqlite_writes():
    before = {p.name: p.read_bytes() for p in sorted(_DATA_DIR.glob("*.sqlite"))}
    _identity()
    _session()
    after = {p.name: p.read_bytes() for p in sorted(_DATA_DIR.glob("*.sqlite"))}
    assert after == before


def test_identity_no_file_writes(tmp_path):
    sentinel = tmp_path / "sentinel.txt"
    sentinel.write_text("x", encoding="utf-8")
    before = sentinel.read_bytes()
    _identity()
    _session()
    assert sentinel.read_bytes() == before


def test_session_does_not_hold_snapshot_object():
    """session 只存 snapshot_digest，不持有可变 snapshot 对象。"""
    s = _session()
    for attr in ("snapshot", "data", "student", "payload"):
        assert not hasattr(s, attr)
    assert isinstance(s.snapshot_digest, str)


def test_identity_session_no_network_methods():
    for obj in (_identity(), _session()):
        for method in ("login", "get_password", "get_cookie", "post",
                       "fetch", "refresh"):
            assert not hasattr(obj, method)


def test_session_no_auto_refresh():
    s = _session()
    assert not hasattr(s, "refresh")
    assert not hasattr(s, "reload")


# ═══ N. Serialization（4）═════════════════════════════════


def test_identity_to_dict_deterministic():
    assert _identity().to_dict() == _identity().to_dict()


def test_session_to_dict_deterministic():
    assert _session().to_dict() == _session().to_dict()


def test_session_to_dict_roundtrip_stable():
    d = _session().to_dict()
    assert d["identity"]["student_hash"] == _COMPLETE_HASH
    assert d["identity"]["source_name"] == "fixture"
    assert len(d["snapshot_digest"]) == 64
    assert len(d["session_id"]) == 64


def test_identity_session_json_serializable():
    json.dumps(_identity().to_dict(), ensure_ascii=False)
    json.dumps(_session().to_dict(), ensure_ascii=False)


# ═══ O. created_at isolation（5）═══════════════════════════


def test_created_at_does_not_affect_digest():
    a = _session(created_at="2025-01-01T00:00:00Z")
    b = _session(created_at="2026-06-06T12:00:00Z")
    assert a.digest() == b.digest()


def test_created_at_none_and_set_same_digest():
    a = _session(created_at=None)
    b = _session(created_at="2025-01-01T00:00:00Z")
    assert a.digest() == b.digest()


def test_created_at_preserved_in_to_dict():
    s = _session(created_at="2025-01-01T00:00:00Z")
    assert s.to_dict()["created_at"] == "2025-01-01T00:00:00Z"


def test_created_at_is_lifecycle_metadata():
    """created_at 属于 provenance，session_id 由 identity+snapshot 唯一决定。"""
    i = _identity().digest()
    d = _snapshot().digest()
    assert compute_session_id(i, d) == AcademicSession(
        compute_session_id(i, d), _identity(), d, created_at="X"
    ).digest()


def test_created_at_invalid_type_rejected():
    with pytest.raises(InvalidSessionError):
        AcademicSession(
            compute_session_id(_identity().digest(), _snapshot().digest()),
            _identity(),
            _snapshot().digest(),
            created_at=123,  # type: ignore[arg-type]
        )


# ═══ P. Cross-source behavior（6）══════════════════════════


def test_fixture_imported_gdmu_snapshot_equivalence():
    """三源对 complete 学生产出等价 snapshot（既有 Commit 31-34 契约）。"""
    from academic_copilot.student_source import (
        FixtureStudentDataSource,
        GDMUStudentDataSource,
        ImportedTranscriptDataSource,
    )

    a = FixtureStudentDataSource().get_snapshot(_COMPLETE_HASH)
    b = GDMUStudentDataSource().get_snapshot(_COMPLETE_HASH)
    c = ImportedTranscriptDataSource().get_snapshot(_COMPLETE_HASH)
    assert a.digest() == b.digest() == c.digest()


def test_cross_source_same_student_same_snapshot_digest(kernel):
    s_f = kernel.create_academic_session(_COMPLETE_HASH, source="fixture")
    s_g = kernel.create_academic_session(_COMPLETE_HASH, source="gdmu")
    s_i = kernel.create_academic_session(_COMPLETE_HASH, source="imported")
    assert s_f.snapshot_digest == s_g.snapshot_digest == s_i.snapshot_digest


def test_cross_source_identity_differs_by_source(kernel):
    a = kernel.create_academic_session(_COMPLETE_HASH, source="fixture")
    b = kernel.create_academic_session(_COMPLETE_HASH, source="gdmu")
    assert a.identity.source_name != b.identity.source_name
    assert a.identity.digest() != b.identity.digest()


def test_cross_source_session_differs_by_source(kernel):
    a = kernel.create_academic_session(_COMPLETE_HASH, source="fixture")
    b = kernel.create_academic_session(_COMPLETE_HASH, source="gdmu")
    # 相同 snapshot digest，但 identity 不同 → session 不同
    assert a.snapshot_digest == b.snapshot_digest
    assert a.digest() != b.digest()


def test_demo_student_session_created(kernel):
    s = kernel.create_academic_session(_DEMO_HASH, source="gdmu")
    assert s.identity.student_hash == _DEMO_HASH


def test_session_digest_deterministic_across_source(kernel):
    a = kernel.create_academic_session(_COMPLETE_HASH, source="gdmu")
    b = kernel.create_academic_session(_COMPLETE_HASH, source="gdmu")
    assert a.digest() == b.digest()


# ═══ 架构 / 错误契约 ───────────────────────────────────────


def test_arch_identity_does_not_import_kernel():
    for path in sorted(_IDENTITY_DIR.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        import_lines = [
            line.strip() for line in text.splitlines()
            if line.strip().startswith(("import ", "from "))
        ]
        for line in import_lines:
            assert "kernel" not in line and "student_source" not in line, (
                f"{path.name}: {line}"
            )


def test_arch_student_source_does_not_import_identity():
    source_dir = _REPO / "academic_copilot" / "student_source"
    for path in sorted(source_dir.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        import_lines = [
            line.strip() for line in text.splitlines()
            if line.strip().startswith(("import ", "from "))
        ]
        for line in import_lines:
            assert "identity" not in line, f"{path.name}: {line}"


def test_arch_identity_does_not_import_academic_core():
    banned = ("context", "planning", "explanation", "dashboard",
              "intelligence", "student_profile", "acquisition")
    for path in sorted(_IDENTITY_DIR.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        import_lines = [
            line.strip() for line in text.splitlines()
            if line.strip().startswith(("import ", "from "))
        ]
        for token in banned:
            assert not any(token in line for line in import_lines), (
                f"{path.name}: {token}"
            )


def test_arch_error_hierarchy():
    for cls in (InvalidStudentIdentityError, InvalidSessionError,
                SessionSnapshotMismatchError, SessionSourceMismatchError):
        assert issubclass(cls, IdentityError)
        assert issubclass(cls, ValueError)


def test_arch_error_codes_stable():
    assert INVALID_STUDENT_IDENTITY == "INVALID_STUDENT_IDENTITY"
    assert SESSION_SNAPSHOT_MISMATCH == "SESSION_SNAPSHOT_MISMATCH"
    assert SESSION_SOURCE_MISMATCH == "SESSION_SOURCE_MISMATCH"
    assert INVALID_SESSION == "INVALID_SESSION"


def test_arch_session_no_snapshot_refresh_or_diff():
    """Commit 37 不实现 Snapshot Refresh / Diff / Historical Store。"""
    for path in sorted(_IDENTITY_DIR.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        for token in ("refresh", "diff", "history", "timeline", "change"):
            assert token not in text, f"{path.name}: {token}"
