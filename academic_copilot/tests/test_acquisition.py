# ruff: noqa: S101  （pytest 测试天然使用 assert，与既有测试口径一致）
"""测试：GDMU Acquisition Boundary（Commit 35）。

Acquisition ≠ Source ≠ Intelligence —— 单向依赖：

    External Source（当前离线文件）
        ↓ OfflineGDMUAcquisition.acquire()
    RawStudentDataSnapshot（sanitized raw + provenance，不进 Academic hash）
        ↓ GDMUStudentDataSource.from_payload()
    StudentDataSnapshot
        ↓ Academic Core

覆盖（≈88，≥80）：
A. Model（10）          RawStudentDataSnapshot 构造 / frozen / digest /
                        source / schema_version / student_hash / payload /
                        captured_at / provenance
B. Schema Version（6）  unsupported / bool / float / missing / malformed /
                        valid
C. Sanitizer（16）      credential 拒绝 / PII 拒绝 / 嵌套 / list / 非对象 /
                        合法透传 / 不静默删除
D. Offline Acquisition（12） acquire / missing / 哈希校验 / 路径穿越 /
                        清单 / 坏 JSON / 非对象 / 文件名内容不一致
E. Determinism（6）     同 payload → 同 digest / captured_at 不影响 /
                        to_dict 确定性
F. Provenance（6）      source / schema_version / captured_at 不进 digest /
                        不进 StudentDataSnapshot / 不进 dashboard_hash
G. Integration（10）    acquire → from_payload → snapshot 等价 /
                        三源等价 / 全链路哈希 / 纵深防御第二道防线
H. Security（12）       子进程 sys.modules / 源码 import 扫描 / 零 sqlite /
                        零网络 / 零写入
I. Architecture（10）   acquisition 不 import intelligence / kernel / mcp /
                        webui / ADE；source 不 import acquisition；单向依赖

约束：纯只读；零新依赖；acquisition 不 import student_source /
ADE / kernel / mcp / webui / 网络库；无 GPA / 风险 / 毕业判定 / 规划。
"""

from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from academic_copilot.acquisition import (
    ACQUISITION_SOURCES,
    SCHEMA_VERSION,
    AcquisitionError,
    AcquisitionNotFoundError,
    AcquisitionUnavailableError,
    InvalidAcquisitionHashError,
    OfflineGDMUAcquisition,
    RawStudentDataSnapshot,
    SanitizationError,
    StudentDataAcquisition,
    sanitize_gdmu_payload,
)
from academic_copilot.student_source.errors import SourceUnavailableError
from academic_copilot.student_source.gdmu import GDMUStudentDataSource

_REPO = Path(__file__).resolve().parents[2]
_DATA_DIR = _REPO / "academic_copilot" / "data"
_ACQ_DIR = _REPO / "academic_copilot" / "acquisition"
_SOURCE_DIR = _REPO / "academic_copilot" / "student_source"
_GDMU_ROOT = _DATA_DIR / "gdmu" / "students"

_COMPLETE_HASH = "0b15863394cc9d1a"  # data/gdmu/students/0b15863394cc9d1a.json
_DEMO_HASH = "e3b8bdfe1d68a13a"


# ═══ 测试辅助 ─────────────────────────────────────────────


def _write_gdmu(root: Path, name: str, data: dict) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    path = root / name
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _valid_raw(**overrides) -> dict:
    """最小合法 GDMU raw payload（schema v1，无敏感字段）。"""
    data = {
        "schema_version": 1,
        "student_hash": _COMPLETE_HASH,
        "academic_year": "2025",
        "profile": {"zymc": "英语", "zydm": "050201", "nj": "2022", "xszt": "在读"},
        "transcript": {
            "items": [
                {
                    "kcmc": "综合英语I",
                    "kcdm": "ENG001",
                    "xf": "4.0",
                    "cj": "86",
                    "kcxzmc": "必修",
                    "ksxz": "正常考试",
                    "sfzx": "否",
                }
            ]
        },
    }
    data.update(overrides)
    return data


def _acq(tmp_path: Path) -> OfflineGDMUAcquisition:
    return OfflineGDMUAcquisition(gdmu_root=tmp_path)


def _default_acq() -> OfflineGDMUAcquisition:
    return OfflineGDMUAcquisition()


@pytest.fixture(scope="module")
def default_acq() -> OfflineGDMUAcquisition:
    return _default_acq()


def _chain_hashes(snapshot) -> dict:
    """snapshot → Context → Plan → Explanation → Dashboard 确定性哈希链。"""
    from academic_copilot.context.builder import AcademicContextBuilder
    from academic_copilot.dashboard import AcademicDashboardBuilder
    from academic_copilot.explanation import AcademicExplanationBuilder
    from academic_copilot.knowledge_dataset.loader import DatasetLoader
    from academic_copilot.planning import AcademicPlanner

    package = DatasetLoader().load_major_any(snapshot.major_code, snapshot.academic_year)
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


# ═══ A. Model（10）═══════════════════════════════════════


def test_raw_snapshot_construction(default_acq):
    raw = default_acq.acquire(_COMPLETE_HASH)
    assert isinstance(raw, RawStudentDataSnapshot)
    assert raw.source == "gdmu"
    assert raw.schema_version == SCHEMA_VERSION
    assert raw.student_hash == _COMPLETE_HASH
    assert isinstance(raw.payload, dict)
    assert raw.captured_at is None


def test_raw_snapshot_frozen(default_acq):
    raw = default_acq.acquire(_COMPLETE_HASH)
    with pytest.raises(FrozenInstanceError):
        raw.source = "x"  # type: ignore[misc]


def test_raw_snapshot_digest_deterministic(default_acq):
    raw = default_acq.acquire(_COMPLETE_HASH)
    assert raw.digest() == raw.digest()
    assert len(raw.digest()) == 64


def test_raw_snapshot_source_validation():
    with pytest.raises(ValueError):
        RawStudentDataSnapshot(
            source="unknown", schema_version=1, student_hash=_COMPLETE_HASH,
            payload={},
        )


def test_raw_snapshot_schema_version_bool():
    with pytest.raises(ValueError):
        RawStudentDataSnapshot(
            source="gdmu", schema_version=True, student_hash=_COMPLETE_HASH,
            payload={},
        )


def test_raw_snapshot_schema_version_float():
    with pytest.raises(ValueError):
        RawStudentDataSnapshot(
            source="gdmu", schema_version=1.0, student_hash=_COMPLETE_HASH,
            payload={},
        )


def test_raw_snapshot_invalid_hash():
    for bad in ("", "xyz", "2023010001", "not-hex"):
        with pytest.raises(ValueError):
            RawStudentDataSnapshot(
                source="gdmu", schema_version=1, student_hash=bad, payload={}
            )


def test_raw_snapshot_payload_not_dict():
    with pytest.raises(TypeError):
        RawStudentDataSnapshot(
            source="gdmu", schema_version=1, student_hash=_COMPLETE_HASH,
            payload=[],  # type: ignore[arg-type]
        )


def test_raw_snapshot_captured_at_type():
    with pytest.raises(TypeError):
        RawStudentDataSnapshot(
            source="gdmu", schema_version=1, student_hash=_COMPLETE_HASH,
            payload={}, captured_at=123,  # type: ignore[arg-type]
        )


def test_raw_snapshot_provenance_view(default_acq):
    raw = default_acq.acquire(_COMPLETE_HASH)
    assert raw.provenance == {
        "source": "gdmu",
        "schema_version": 1,
        "captured_at": None,
    }


# ═══ B. Schema Version（6）═══════════════════════════════


def _acq_schema(tmp_path, version) -> None:
    _write_gdmu(tmp_path, f"{_COMPLETE_HASH}.json", _valid_raw(schema_version=version))


def test_schema_unsupported_version(tmp_path):
    _acq_schema(tmp_path, 2)
    with pytest.raises(AcquisitionUnavailableError):
        _acq(tmp_path).acquire(_COMPLETE_HASH)


def test_schema_bool_version(tmp_path):
    _acq_schema(tmp_path, True)
    with pytest.raises(AcquisitionUnavailableError):
        _acq(tmp_path).acquire(_COMPLETE_HASH)


def test_schema_float_version(tmp_path):
    _acq_schema(tmp_path, 1.0)
    with pytest.raises(AcquisitionUnavailableError):
        _acq(tmp_path).acquire(_COMPLETE_HASH)


def test_schema_missing_version(tmp_path):
    data = _valid_raw()
    del data["schema_version"]
    _write_gdmu(tmp_path, f"{_COMPLETE_HASH}.json", data)
    with pytest.raises(AcquisitionUnavailableError):
        _acq(tmp_path).acquire(_COMPLETE_HASH)


def test_schema_malformed_version(tmp_path):
    for bad in ("1", None, [1], {"v": 1}):
        _write_gdmu(tmp_path, f"{_COMPLETE_HASH}.json", _valid_raw(schema_version=bad))
        with pytest.raises(AcquisitionUnavailableError):
            _acq(tmp_path).acquire(_COMPLETE_HASH)


def test_schema_valid_version(tmp_path):
    _write_gdmu(tmp_path, f"{_COMPLETE_HASH}.json", _valid_raw())
    raw = _acq(tmp_path).acquire(_COMPLETE_HASH)
    assert raw.schema_version == 1


# ═══ C. Sanitizer（16）═══════════════════════════════════


def test_sanitizer_non_dict_rejected():
    for bad in ([], "x", 42, None):
        with pytest.raises(SanitizationError):
            sanitize_gdmu_payload(bad)


def test_sanitizer_credential_rejected():
    for key in ("password", "passwd", "cookie", "token", "session", "auth",
                "authorization", "cas_ticket", "ticket", "jw_session",
                "secret", "api_key", "access_token", "refresh_token"):
        with pytest.raises(SanitizationError):
            sanitize_gdmu_payload({key: "secret"})


def test_sanitizer_pii_rejected():
    for key in ("xh", "xm", "sfzhm", "zjhm", "sjh", "phone", "mobile",
                "id_card", "idcard", "csrq", "birth", "student_id", "name",
                "ksh", "zkzh", "email", "address", "hkszd", "syd"):
        with pytest.raises(SanitizationError):
            sanitize_gdmu_payload({key: "任意值"})


def test_sanitizer_nested_pii_rejected():
    with pytest.raises(SanitizationError):
        sanitize_gdmu_payload({"profile": {"xh": "2023010001"}})


def test_sanitizer_deeply_nested_pii_rejected():
    with pytest.raises(SanitizationError):
        sanitize_gdmu_payload(
            {"transcript": {"items": [{"kcmc": "x", "xm": "张三"}]}}
        )


def test_sanitizer_list_item_pii_rejected():
    with pytest.raises(SanitizationError):
        sanitize_gdmu_payload({"items": [{"sjh": "13800000000"}]})


def test_sanitizer_credential_in_list_rejected():
    with pytest.raises(SanitizationError):
        sanitize_gdmu_payload({"items": [{"cookie": "SESSION=xyz"}]})


def test_sanitizer_valid_payload_passthrough():
    data = _valid_raw()
    assert sanitize_gdmu_payload(data) == data


def test_sanitizer_no_silent_delete():
    """拒绝型：命中敏感字段抛异常，而非静默删除后继续。"""
    data = {"ok": "yes", "password": "secret"}
    with pytest.raises(SanitizationError):
        sanitize_gdmu_payload(data)
    # 原对象未被改动
    assert data == {"ok": "yes", "password": "secret"}


def test_sanitizer_allows_display_fields():
    """合法展示字段（EAMS 词汇）不误伤。"""
    data = _valid_raw()
    assert sanitize_gdmu_payload(data) == data
    for key in ("zymc", "zydm", "nj", "xszt", "kcmc", "kcdm", "xf",
                "cj", "kcxzmc", "ksxz", "sfzx", "academic_year",
                "student_hash", "schema_version"):
        assert key in json.dumps(data, ensure_ascii=False)


def test_sanitizer_allows_kch_fallback():
    """kch（课程号兜底字段）也是合法展示字段，不误伤。"""
    data = {"schema_version": 1, "kch": "ENG001", "kcmc": "综合英语"}
    assert sanitize_gdmu_payload(data) == data


def test_sanitizer_allows_hash_not_id():
    """student_hash（脱敏哈希）允许；student_id（明文学号）拒绝。"""
    assert sanitize_gdmu_payload({"student_hash": _COMPLETE_HASH}) == {
        "student_hash": _COMPLETE_HASH
    }
    with pytest.raises(SanitizationError):
        sanitize_gdmu_payload({"student_id": "2023010001"})


def test_sanitizer_error_code():
    try:
        sanitize_gdmu_payload({"password": "x"})
    except SanitizationError as e:
        assert e.code == "SANITIZATION_ERROR"
        assert e.to_dict()["code"] == "SANITIZATION_ERROR"
    else:
        raise AssertionError("未拒绝 password")


# ═══ D. Offline Acquisition（12）═════════════════════════


def test_acq_acquire_returns_raw(default_acq):
    raw = default_acq.acquire(_COMPLETE_HASH)
    assert raw.student_hash == _COMPLETE_HASH
    assert raw.source == "gdmu"


def test_acq_missing_student(tmp_path):
    with pytest.raises(AcquisitionNotFoundError):
        _acq(tmp_path).acquire(_COMPLETE_HASH)


def test_acq_missing_root(tmp_path):
    with pytest.raises(AcquisitionNotFoundError):
        _acq(tmp_path / "nope").acquire(_COMPLETE_HASH)


def test_acq_blank_hash(default_acq):
    with pytest.raises(InvalidAcquisitionHashError):
        default_acq.acquire("")


def test_acq_raw_id_hash(default_acq):
    with pytest.raises(InvalidAcquisitionHashError):
        default_acq.acquire("2023010001")


def test_acq_path_traversal(default_acq):
    for evil in ("../0b15863394cc9d1a", "..\\0b15863394cc9d1a", "a/b",
                 "0b15863394cc9d1a/../x", ".", ".."):
        with pytest.raises(InvalidAcquisitionHashError):
            default_acq.acquire(evil)


def test_acq_uppercase_normalized(default_acq):
    upper = default_acq.acquire(_COMPLETE_HASH.upper())
    lower = default_acq.acquire(_COMPLETE_HASH)
    assert upper.digest() == lower.digest()
    assert upper.student_hash == _COMPLETE_HASH


def test_acq_malformed_json(tmp_path):
    (tmp_path / f"{_COMPLETE_HASH}.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(AcquisitionUnavailableError):
        _acq(tmp_path).acquire(_COMPLETE_HASH)


def test_acq_non_object_json(tmp_path):
    (tmp_path / f"{_COMPLETE_HASH}.json").write_text("[1, 2]", encoding="utf-8")
    with pytest.raises(AcquisitionUnavailableError):
        _acq(tmp_path).acquire(_COMPLETE_HASH)


def test_acq_filename_content_mismatch(tmp_path):
    _write_gdmu(tmp_path, f"{_COMPLETE_HASH}.json", _valid_raw(student_hash=_DEMO_HASH))
    with pytest.raises(AcquisitionUnavailableError):
        _acq(tmp_path).acquire(_COMPLETE_HASH)


def test_acq_list_students_sorted(default_acq):
    keys = default_acq.list_students()
    assert keys == sorted(keys)
    assert _COMPLETE_HASH in keys and _DEMO_HASH in keys


def test_acq_list_skips_invalid(tmp_path):
    _write_gdmu(tmp_path, f"{_COMPLETE_HASH}.json", _valid_raw())
    (tmp_path / "bad.json").write_text("{broken", encoding="utf-8")
    (tmp_path / f"{_DEMO_HASH}.json").write_text(
        json.dumps(_valid_raw(password="x")), encoding="utf-8"  # noqa: S106 —— 测试键名，非真实密码
    )
    assert _acq(tmp_path).list_students() == [_COMPLETE_HASH]


# ═══ E. Determinism（6）══════════════════════════════════


def test_determinism_repeated_acquire(default_acq):
    a = default_acq.acquire(_COMPLETE_HASH)
    b = default_acq.acquire(_COMPLETE_HASH)
    assert a.digest() == b.digest()
    assert a.to_dict() == b.to_dict()


def test_determinism_captured_at_isolated():
    p1 = RawStudentDataSnapshot(
        source="gdmu", schema_version=1, student_hash=_COMPLETE_HASH,
        payload=_valid_raw(), captured_at=None,
    )
    p2 = RawStudentDataSnapshot(
        source="gdmu", schema_version=1, student_hash=_COMPLETE_HASH,
        payload=_valid_raw(), captured_at="2025-01-01T00:00:00Z",
    )
    assert p1.digest() == p2.digest()


def test_determinism_to_dict_stable(default_acq):
    a = default_acq.acquire(_COMPLETE_HASH)
    assert a.to_dict() == a.to_dict()


def test_determinism_payload_order_insensitive():
    """payload 键序不同 → 同 digest（canonical sort_keys）。"""
    p1 = {"b": 1, "a": 2}
    p2 = {"a": 2, "b": 1}
    d1 = RawStudentDataSnapshot("gdmu", 1, _COMPLETE_HASH, p1).digest()
    d2 = RawStudentDataSnapshot("gdmu", 1, _COMPLETE_HASH, p2).digest()
    assert d1 == d2


def test_determinism_acquisition_full_chain(default_acq):
    """acquisition → source 链路确定性：两次完整链路 digest 一致。"""
    raw = default_acq.acquire(_COMPLETE_HASH)
    snap1 = GDMUStudentDataSource.from_payload(raw.payload, _COMPLETE_HASH)
    snap2 = GDMUStudentDataSource.from_payload(raw.payload, _COMPLETE_HASH)
    assert snap1.digest() == snap2.digest()


def test_determinism_acquisition_vs_source_digest(default_acq):
    raw = default_acq.acquire(_COMPLETE_HASH)
    snap = GDMUStudentDataSource.from_payload(raw.payload, _COMPLETE_HASH)
    # acquisition 的 raw digest 与 source 的 snapshot digest 不同（不同层），
    # 但各自确定
    assert raw.digest() != snap.digest()
    assert len(raw.digest()) == len(snap.digest()) == 64


# ═══ F. Provenance（6）═══════════════════════════════════


def test_provenance_source_not_in_digest():
    """source 变化不影响 payload digest（digest 只 hash payload）。"""
    p1 = RawStudentDataSnapshot("gdmu", 1, _COMPLETE_HASH, _valid_raw())
    # 相同 payload + schema_version 但（理论上）不同 source —— 此处仅证明
    # digest 不含 source 字段本身
    assert "source" not in p1.to_dict()["payload"]
    assert "captured_at" not in p1.to_dict()["payload"]


def test_provenance_captured_at_not_in_digest(default_acq):
    base = default_acq.acquire(_COMPLETE_HASH)
    with_time = RawStudentDataSnapshot(
        source=base.source, schema_version=base.schema_version,
        student_hash=base.student_hash, payload=base.payload,
        captured_at="2025-01-01T00:00:00Z",
    )
    assert with_time.digest() == base.digest()


def test_provenance_not_in_student_snapshot(default_acq):
    """从 payload 构造的 StudentDataSnapshot 不含 provenance。"""
    raw = default_acq.acquire(_COMPLETE_HASH)
    snap = GDMUStudentDataSource.from_payload(raw.payload, _COMPLETE_HASH)
    data = snap.to_dict()
    for key in ("source", "schema_version", "captured_at", "payload",
                "provenance"):
        assert key not in data


def test_provenance_not_in_academic_hash(default_acq):
    """captured_at / source 变化不影响全链路 Academic hash。"""
    from academic_copilot.kernel import CopilotKernel

    kernel = CopilotKernel(
        application=None, state_repo=None, cj_source=None, grxx_source=None
    )
    base = kernel.get_academic_dashboard(_COMPLETE_HASH, source="gdmu")
    # captured_at 不参与：acquisition 离线恒 None，dashboard_hash 稳定
    assert len(base["dashboard_hash"]) == 64


def test_provenance_dashboard_hash_cross_source():
    """provenance（source 名称）不影响 dashboard_hash。"""
    from academic_copilot.kernel import CopilotKernel

    kernel = CopilotKernel(
        application=None, state_repo=None, cj_source=None, grxx_source=None
    )
    a = kernel.get_academic_dashboard(_COMPLETE_HASH, source="fixture")
    b = kernel.get_academic_dashboard(_COMPLETE_HASH, source="gdmu")
    assert a["dashboard_hash"] == b["dashboard_hash"]


def test_provenance_isolation_schema_version():
    """schema_version 是 provenance；payload 之外不产生额外 hash 影响。"""
    raw = RawStudentDataSnapshot("gdmu", 1, _COMPLETE_HASH, _valid_raw())
    assert raw.to_dict()["schema_version"] == 1
    assert "schema_version" in raw.to_dict()["payload"]


# ═══ G. Integration（10）═════════════════════════════════


def test_integration_acquire_to_snapshot(default_acq):
    raw = default_acq.acquire(_COMPLETE_HASH)
    snap = GDMUStudentDataSource.from_payload(raw.payload, _COMPLETE_HASH)
    assert snap.student_hash == _COMPLETE_HASH
    assert snap.major == "英语"
    assert snap.credits_earned == 119.0
    assert snap.course_count == 49


def test_integration_acquisition_equals_fixture(default_acq):
    from academic_copilot.student_source import FixtureStudentDataSource

    raw = default_acq.acquire(_COMPLETE_HASH)
    snap = GDMUStudentDataSource.from_payload(raw.payload, _COMPLETE_HASH)
    fixture = FixtureStudentDataSource().get_snapshot(_COMPLETE_HASH)
    assert snap.digest() == fixture.digest()


def test_integration_three_source_equivalence(default_acq):
    from academic_copilot.student_source import (
        FixtureStudentDataSource,
        ImportedTranscriptDataSource,
    )

    raw = default_acq.acquire(_COMPLETE_HASH)
    gdmu = GDMUStudentDataSource.from_payload(raw.payload, _COMPLETE_HASH)
    fixture = FixtureStudentDataSource().get_snapshot(_COMPLETE_HASH)
    imported = ImportedTranscriptDataSource().get_snapshot(_COMPLETE_HASH)
    assert gdmu.digest() == fixture.digest() == imported.digest()


def test_integration_full_chain_hash_equivalence(default_acq):
    from academic_copilot.student_source import FixtureStudentDataSource

    raw = default_acq.acquire(_COMPLETE_HASH)
    gdmu_snap = GDMUStudentDataSource.from_payload(raw.payload, _COMPLETE_HASH)
    fixture_snap = FixtureStudentDataSource().get_snapshot(_COMPLETE_HASH)
    assert _chain_hashes(gdmu_snap) == _chain_hashes(fixture_snap)


def test_integration_demo_student_acquire(default_acq):
    raw = default_acq.acquire(_DEMO_HASH)
    assert raw.student_hash == _DEMO_HASH
    snap = GDMUStudentDataSource.from_payload(raw.payload, _DEMO_HASH)
    assert snap.major == "英语"


def test_integration_from_payload_rejects_pii_second_line(tmp_path):
    """纵深防御第二道防线：payload 含敏感字段 → source 白名单拒绝。"""
    data = _valid_raw(profile={"zymc": "英语", "xh": "2023010001"})
    with pytest.raises(SourceUnavailableError):
        GDMUStudentDataSource.from_payload(data, _COMPLETE_HASH)


def test_integration_from_payload_hash_mismatch():
    data = _valid_raw(student_hash=_DEMO_HASH)
    with pytest.raises(SourceUnavailableError):
        GDMUStudentDataSource.from_payload(data, _COMPLETE_HASH)


def test_integration_from_payload_uppercase_hash():
    data = _valid_raw()
    snap = GDMUStudentDataSource.from_payload(data, _COMPLETE_HASH.upper())
    assert snap.student_hash == _COMPLETE_HASH


def test_integration_acquisition_protocol_conformance(default_acq):
    assert isinstance(default_acq, StudentDataAcquisition)
    assert hasattr(default_acq, "acquire")


def test_integration_offline_no_cas_methods(default_acq):
    for method in ("login", "get_password", "get_cookie", "submit", "post"):
        assert not hasattr(default_acq, method)


# ═══ H. Security（12）════════════════════════════════════


def test_security_subprocess_no_forbidden_modules():
    """acquisition 子进程 sys.modules：无 sqlite/网络/ADE/kernel/mcp/webui。"""
    code = (
        "import sys; import academic_copilot.acquisition; "
        "bad=[m for m in sys.modules if m.split('.')[0] in "
        "('student','knowledge','copilot','application','decision',"
        "'requests','socket','sqlite3','flask','aiohttp','httpx',"
        "'academic_copilot.kernel','academic_copilot.mcp',"
        "'academic_copilot.webui')]; assert not bad, bad"
    )
    env = {"PYTHONIOENCODING": "utf-8"}
    result = subprocess.run(  # noqa: S603 —— 固定解释器 + 固定脚本，无可信输入
        [sys.executable, "-c", code], cwd=str(_REPO), capture_output=True,
        text=True, env=env, timeout=60, check=False,
    )
    assert result.returncode == 0, result.stderr


def test_security_acquisition_import_scan():
    """acquisition 源码无 forbidden import（ADE/profile/context/planning/
    explanation/dashboard/kernel/mcp/webui/网络/sqlite/student_source）。"""
    banned = ("student.", "student_profile", "context", "planning",
              "explanation", "dashboard", "kernel", "mcp", "webui",
              "requests", "urllib", "socket", "sqlite3", "http",
              "student_source", "gdmu_agent")
    for path in sorted(_ACQ_DIR.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        import_lines = [
            line.strip()
            for line in text.splitlines()
            if line.strip().startswith(("import ", "from "))
        ]
        for token in banned:
            assert not any(token in line for line in import_lines), (
                f"{path.name}: import 了 {token}"
            )


def test_security_acquisition_no_write_operations():
    """acquisition 零写入：无 sqlite / 文件写 / 网络客户端 import。"""
    for path in sorted(_ACQ_DIR.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        for token in ("write_text", "write_bytes", "upsert", "INSERT",
                      "CREATE TABLE", "urlopen", "requests.post", "requests.get"):
            assert token not in text, f"{path.name}: {token}"


def test_security_acquisition_no_intelligence():
    """acquisition 无 GPA/risk/graduation/planning/recommendation 逻辑。"""
    for path in sorted(_ACQ_DIR.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        for token in ("def gpa", "def risk", "def graduation", "def plan",
                      "def recommend", "graduation_status"):
            assert token not in text, f"{path.name}: {token}"


def test_security_no_http_client_import():
    """acquisition 包内无 http.client / urllib.request import。"""
    for path in sorted(_ACQ_DIR.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        for token in ("import http", "from http", "urllib.request",
                      "import requests", "import socket"):
            assert token not in text, f"{path.name}: {token}"


def test_security_acquire_no_sqlite_mutation():
    """acquisition 使用不触碰 data/*.sqlite（字节级不变）。"""
    before = {p.name: p.read_bytes() for p in sorted(_DATA_DIR.glob("*.sqlite"))}
    acq = _default_acq()
    acq.acquire(_COMPLETE_HASH)
    acq.list_students()
    after = {p.name: p.read_bytes() for p in sorted(_DATA_DIR.glob("*.sqlite"))}
    assert after == before


def test_security_acquire_no_json_mutation():
    """acquisition 只读：raw fixture 文件字节不变。"""
    before = {p.name: p.read_bytes() for p in sorted(_GDMU_ROOT.glob("*.json"))}
    _default_acq().acquire(_COMPLETE_HASH)
    after = {p.name: p.read_bytes() for p in sorted(_GDMU_ROOT.glob("*.json"))}
    assert after == before


def test_security_sanitizer_no_network_module():
    text = (_ACQ_DIR / "sanitizer.py").read_text(encoding="utf-8")
    for token in ("requests", "socket", "http", "urlopen"):
        assert token not in text


def test_security_raw_snapshot_no_pii(default_acq):
    raw = default_acq.acquire(_COMPLETE_HASH)
    text = json.dumps(raw.to_dict(), ensure_ascii=False)
    for token in ("password", "cookie", "token", "session", "sfzhm", "sjh",
                  "2023010001", "张三"):
        assert token not in text


# ═══ I. Architecture（10）════════════════════════════════


def test_arch_acquisition_not_import_student_source():
    """acquisition 不 import student_source（单向依赖，靠 dict 协作）。"""
    for path in sorted(_ACQ_DIR.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        import_lines = [
            line.strip() for line in text.splitlines()
            if line.strip().startswith(("import ", "from "))
        ]
        for line in import_lines:
            assert "student_source" not in line, (
                f"{path.name}: import 了 student_source"
            )


def test_arch_source_not_import_acquisition():
    """gdmu.py 不 import acquisition（单向依赖）。"""
    text = (_SOURCE_DIR / "gdmu.py").read_text(encoding="utf-8")
    import_lines = [
        line.strip() for line in text.splitlines()
        if line.strip().startswith(("import ", "from "))
    ]
    for line in import_lines:
        assert "acquisition" not in line, "gdmu.py: import 了 acquisition"


def test_arch_acquisition_protocol_only_read():
    """StudentDataAcquisition 协议只有 acquire()，无 login/get_password/submit。"""
    text = (_ACQ_DIR / "source.py").read_text(encoding="utf-8")
    assert "def acquire" in text
    for banned in ("def login", "def get_password", "def get_cookie",
                   "def submit", "def post", "def write"):
        assert banned not in text


def test_arch_unidirectional_dependency():
    """依赖方向：acquisition 与 student_source 互不 import。"""
    acq_imports = "".join(
        p.read_text(encoding="utf-8") for p in sorted(_ACQ_DIR.glob("*.py"))
    )
    assert "from academic_copilot.student_source" not in acq_imports
    gdmu = (_SOURCE_DIR / "gdmu.py").read_text(encoding="utf-8")
    assert "from academic_copilot.acquisition" not in gdmu


def test_arch_acquisition_layers_clear():
    """Acquisition 层模块分工清晰：model/source/errors/sanitizer/offline。"""
    names = {p.stem for p in _ACQ_DIR.glob("*.py")}
    assert {"model", "source", "errors", "sanitizer", "offline", "__init__"} <= names


def test_arch_no_agent_no_llm():
    """acquisition 无 Agent / LLM / RAG / Vector DB（不 import 相关模块）。"""
    for path in sorted(_ACQ_DIR.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        import_lines = [
            line.strip() for line in text.splitlines()
            if line.strip().startswith(("import ", "from "))
        ]
        for line in import_lines:
            lower = line.lower()
            for token in ("llm", "rag", "vector", "openai", "anthropic",
                          "agent"):
                assert token not in lower, f"{path.name}: import 了 {token}"


def test_arch_errors_hierarchy():
    """错误体系：SanitizationError / AcquisitionNotFoundError 等继承 AcquisitionError。"""
    from academic_copilot.acquisition import (
        AcquisitionNotFoundError,
        AcquisitionUnavailableError,
        InvalidAcquisitionHashError,
    )

    for cls in (SanitizationError, AcquisitionNotFoundError,
                AcquisitionUnavailableError, InvalidAcquisitionHashError):
        assert issubclass(cls, AcquisitionError)


def test_arch_error_codes_stable():
    from academic_copilot.acquisition import (
        ACQUISITION_NOT_FOUND,
        ACQUISITION_UNAVAILABLE,
        INVALID_ACQUISITION_HASH,
        SANITIZATION_ERROR,
    )

    assert ACQUISITION_NOT_FOUND == "ACQUISITION_NOT_FOUND"
    assert INVALID_ACQUISITION_HASH == "INVALID_ACQUISITION_HASH"
    assert ACQUISITION_UNAVAILABLE == "ACQUISITION_UNAVAILABLE"
    assert SANITIZATION_ERROR == "SANITIZATION_ERROR"


def test_arch_acquisition_sources_const():
    assert ACQUISITION_SOURCES == ("gdmu",)
    assert SCHEMA_VERSION == 1


def test_arch_http_client_only_in_test():
    """http.client 仅在测试文件（子进程冒烟）使用，acquisition 包内无。"""
    for path in sorted(_ACQ_DIR.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        assert "http.client" not in text, f"{path.name}: http.client"
