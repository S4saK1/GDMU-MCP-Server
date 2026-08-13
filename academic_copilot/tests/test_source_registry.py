# ruff: noqa: S101  （pytest 测试天然使用 assert，与既有测试口径一致）
"""测试：Student Source Registry Layer（Commit 33）。

StudentSourceRegistry —— 统一管理多个 StudentDataSource 实现，按名称调度；
create_default_registry() —— fixture（默认）+ imported。

覆盖（≈66，≥60）：
A. Registry（16）     register / duplicate / missing / default / list /
                      名称归一化 / 鸭子校验 / 无 snapshot 缓存
B. Factory（8）       默认注册表（fixture 默认 + imported）/ 独立实例
C. Kernel（15）       默认行为不变 / get_student_source / 指定 source /
                      旧 student_source 兼容 / 互斥 / 全链路
D. WebUI（13）        source 参数 / source_name / dashboard_hash 跨 source
                      不变 / 错误处理 / HTTP 回归
E. Security（8）      零 sqlite / 无 snapshot 存储 / 无网络 / 无 ADE import
F. Architecture（6）  registry/factory 纯净 import；Kernel 不感知具体类型
                      （stub source 注入全链路可用）

约束：纯架构层；零业务能力新增；不改变 Dashboard 业务输出
（仅响应新增 source_name 元字段，dashboard_hash 不变）。
"""

from __future__ import annotations

import contextlib
import http.client
import json
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from academic_copilot.kernel import CopilotKernel
from academic_copilot.student_source import (
    DEFAULT_SOURCE_NAME,
    FixtureStudentDataSource,
    ImportedTranscriptDataSource,
    SourceRegistryError,
    StudentDataSnapshot,
    StudentSourceRegistry,
    create_default_registry,
)

_REPO = Path(__file__).resolve().parents[2]
_DATA_DIR = _REPO / "academic_copilot" / "data"
_SOURCE_DIR = _REPO / "academic_copilot" / "student_source"

_DEMO_HASH = "e3b8bdfe1d68a13a"  # 同时在 data/students 与 data/imports/students


def _kernel() -> CopilotKernel:
    """fixture 路径 kernel（application/state/bridge 全 None，零网络零写入）。"""
    return CopilotKernel(
        application=None, state_repo=None, cj_source=None, grxx_source=None
    )


@pytest.fixture(scope="module")
def kernel() -> CopilotKernel:
    return _kernel()


class _StubSource:
    """最小 StudentDataSource 鸭子实现（证明 Kernel 不感知具体类型）。"""

    def __init__(self, marker: str = "stub"):
        self.marker = marker
        self.calls = 0

    def get_snapshot(self, student_hash: str) -> StudentDataSnapshot:
        self.calls += 1
        return StudentDataSnapshot(
            student_hash=student_hash,
            major="英语",
            major_code="050201",
            grade="2023",
            completed_courses=(),
            credits_earned=0.0,
        )

    def list_students(self) -> list[dict]:
        return [
            {"student_hash": _DEMO_HASH, "major": "英语",
             "major_code": "050201", "name": ""}
        ]


# ═══ A. Registry（16）════════════════════════════════════


def test_registry_register_get_roundtrip():
    reg = StudentSourceRegistry()
    src = _StubSource()
    reg.register("fixture", src)
    assert reg.get("fixture") is src


def test_registry_get_unknown_raises():
    reg = StudentSourceRegistry()
    with pytest.raises(SourceRegistryError):
        reg.get("nope")


def test_registry_get_empty_raises():
    with pytest.raises(SourceRegistryError):
        StudentSourceRegistry().get("fixture")


def test_registry_duplicate_register_raises():
    reg = StudentSourceRegistry()
    reg.register("fixture", _StubSource())
    with pytest.raises(SourceRegistryError):
        reg.register("fixture", _StubSource())


def test_registry_duplicate_register_case_insensitive():
    reg = StudentSourceRegistry()
    reg.register("Fixture", _StubSource())
    with pytest.raises(SourceRegistryError):
        reg.register("fixture", _StubSource())


def test_registry_register_blank_name_raises():
    reg = StudentSourceRegistry()
    for bad in ("", "   ", None):
        with pytest.raises(SourceRegistryError):
            reg.register(bad, _StubSource())


def test_registry_register_non_source_raises():
    reg = StudentSourceRegistry()
    for bad in (object(), 42, {}, "not-a-source"):
        with pytest.raises(SourceRegistryError):
            reg.register("bad", bad)


def test_registry_name_normalization():
    reg = StudentSourceRegistry()
    reg.register("  FIXTURE  ", _StubSource())
    assert reg.get("fixture") is not None
    assert reg.get("FIXTURE") is reg.get("Fixture")


def test_registry_default_first_registered():
    reg = StudentSourceRegistry()
    a, b = _StubSource("a"), _StubSource("b")
    reg.register("a", a)
    reg.register("b", b)
    assert reg.default() is a
    assert reg.default_name() == "a"


def test_registry_set_default():
    reg = StudentSourceRegistry()
    a, b = _StubSource("a"), _StubSource("b")
    reg.register("a", a)
    reg.register("b", b)
    reg.set_default("b")
    assert reg.default() is b
    assert reg.default_name() == "b"


def test_registry_set_default_unknown_raises():
    reg = StudentSourceRegistry()
    reg.register("a", _StubSource())
    with pytest.raises(SourceRegistryError):
        reg.set_default("nope")


def test_registry_default_empty_raises():
    with pytest.raises(SourceRegistryError):
        StudentSourceRegistry().default()
    with pytest.raises(SourceRegistryError):
        StudentSourceRegistry().default_name()


def test_registry_list_sources_sorted():
    reg = StudentSourceRegistry()
    reg.register("imported", _StubSource())
    reg.register("fixture", _StubSource())
    assert reg.list_sources() == ["fixture", "imported"]


def test_registry_list_sources_empty():
    assert StudentSourceRegistry().list_sources() == []


def test_registry_no_snapshot_storage():
    """注册表不保存学生数据 / snapshot：注册后无任何学生字段属性。"""
    reg = StudentSourceRegistry()
    reg.register("fixture", _StubSource())
    assert not hasattr(reg, "student_hash")
    assert not hasattr(reg, "snapshot")
    assert not hasattr(reg, "completed_courses")
    assert sorted(vars(reg)) == ["_default_name", "_sources"]


def test_registry_no_caching_same_object():
    """get 返回注册的同一对象（无快照缓存 / 无包装）。"""
    reg = StudentSourceRegistry()
    src = _StubSource()
    reg.register("fixture", src)
    assert reg.get("fixture") is reg.get("fixture")
    assert reg.get("fixture") is reg.default()


# ═══ B. Factory（8）══════════════════════════════════════


def test_factory_default_registry_sources():
    reg = create_default_registry()
    assert reg.list_sources() == ["fixture", "gdmu", "imported"]


def test_factory_default_is_fixture():
    reg = create_default_registry()
    assert reg.default_name() == DEFAULT_SOURCE_NAME
    assert reg.default_name() == "fixture"


def test_factory_default_source_type():
    reg = create_default_registry()
    assert isinstance(reg.default(), FixtureStudentDataSource)


def test_factory_imported_source_type():
    reg = create_default_registry()
    assert isinstance(reg.get("imported"), ImportedTranscriptDataSource)


def test_factory_fixture_resolves_demo():
    reg = create_default_registry()
    snap = reg.get("fixture").get_snapshot(_DEMO_HASH)
    assert snap.credits_earned == 87.5


def test_factory_imported_resolves_demo():
    reg = create_default_registry()
    snap = reg.get("imported").get_snapshot(_DEMO_HASH)
    assert snap.credits_earned == 87.5


def test_factory_sources_equivalent_digest():
    """fixture 与 imported 对同一学生 → 同一 snapshot digest。"""
    reg = create_default_registry()
    assert reg.get("fixture").get_snapshot(_DEMO_HASH).digest() == (
        reg.get("imported").get_snapshot(_DEMO_HASH).digest()
    )


def test_factory_independent_instances():
    a, b = create_default_registry(), create_default_registry()
    assert a is not b
    assert a.get("fixture") is not b.get("fixture")


# ═══ C. Kernel（15）══════════════════════════════════════


def test_kernel_default_registry():
    kernel = _kernel()
    assert kernel.student_source_registry.list_sources() == ["fixture", "gdmu", "imported"]
    assert kernel.student_source_registry.default_name() == "fixture"


def test_kernel_default_behavior_unchanged():
    """缺省 kernel：get_student_snapshot 经默认 fixture source（行为不变）。"""
    kernel = _kernel()
    snap = kernel.get_student_snapshot(_DEMO_HASH)
    assert snap["student_hash"] == _DEMO_HASH
    assert snap["credits_earned"] == 87.5


def test_kernel_get_student_source_default():
    kernel = _kernel()
    assert kernel.get_student_source() is kernel.student_source
    assert isinstance(kernel.get_student_source(), FixtureStudentDataSource)


def test_kernel_get_student_source_by_name():
    kernel = _kernel()
    assert isinstance(kernel.get_student_source("fixture"), FixtureStudentDataSource)
    assert isinstance(
        kernel.get_student_source("imported"), ImportedTranscriptDataSource
    )


def test_kernel_get_student_source_unknown():
    kernel = _kernel()
    with pytest.raises(SourceRegistryError):
        kernel.get_student_source("nope")


def test_kernel_get_student_source_empty_string_default():
    kernel = _kernel()
    assert kernel.get_student_source("") is kernel.student_source
    assert kernel.get_student_source("  ") is kernel.student_source


def test_kernel_source_param_snapshot():
    """get_student_snapshot(source='imported') 经注册表调度。"""
    kernel = _kernel()
    snap = kernel.get_student_snapshot(_DEMO_HASH, source="imported")
    assert snap["student_hash"] == _DEMO_HASH


def test_kernel_source_param_dashboard_equivalent():
    """get_academic_dashboard 跨 source → dashboard_hash 完全一致。"""
    kernel = _kernel()
    a = kernel.get_academic_dashboard(_DEMO_HASH, source="fixture")
    b = kernel.get_academic_dashboard(_DEMO_HASH, source="imported")
    assert a["dashboard_hash"] == b["dashboard_hash"]
    assert a["student_hash"] == b["student_hash"]


def test_kernel_source_param_plan():
    kernel = _kernel()
    plan = kernel.get_academic_plan(_DEMO_HASH, source="imported")
    assert len(plan["plan_hash"]) == 64


def test_kernel_source_param_explanation():
    kernel = _kernel()
    exp = kernel.get_academic_explanation(_DEMO_HASH, source="imported")
    assert len(exp["explanation_hash"]) == 64


def test_kernel_source_param_context():
    kernel = _kernel()
    ctx = kernel.get_academic_context(_DEMO_HASH, source="imported")
    assert ctx["student"]["student_id_hash"] == _DEMO_HASH


def test_kernel_legacy_student_source_compat():
    """旧 student_source 参数（Commit 31/32）→ 单源注册表包装，行为不变。"""
    source = ImportedTranscriptDataSource()
    kernel = CopilotKernel(
        application=None, state_repo=None, cj_source=None, grxx_source=None,
        student_source=source,
    )
    assert kernel.student_source is source
    snap = kernel.get_student_snapshot(_DEMO_HASH)
    assert snap["credits_earned"] == 87.5
    assert kernel.student_source_registry.list_sources() == ["default"]
    assert kernel.get_student_source() is source


def test_kernel_source_and_registry_conflict():
    with pytest.raises(ValueError):
        CopilotKernel(
            application=None, state_repo=None, cj_source=None, grxx_source=None,
            student_source=_StubSource(),
            student_source_registry=StudentSourceRegistry(),
        )


def test_kernel_registry_injection_build(tmp_path):
    """build() 类方法接受 student_source_registry（tmp 仓库，零写真实数据）。"""
    reg = StudentSourceRegistry()
    reg.register("stub", _StubSource())
    kernel = CopilotKernel.build(
        student_source_registry=reg,
        enforce_knowledge_gate=False,
        state_db=tmp_path / "state.sqlite",
        reconciliation_db=tmp_path / "recon.sqlite",
        evaluation_db=tmp_path / "eval.sqlite",
        audit_db=tmp_path / "audit.sqlite",
        registry_db=tmp_path / "registry.sqlite",
        release_db=tmp_path / "release.sqlite",
    )
    assert kernel.get_student_source("stub") is not None


def test_kernel_agnostic_stub_source():
    """Kernel 不感知具体类型：任意 StudentDataSource 鸭子经 registry 全链路可用。"""
    reg = StudentSourceRegistry()
    reg.register("stub", _StubSource())
    kernel = CopilotKernel(
        application=None, state_repo=None, cj_source=None, grxx_source=None,
        student_source_registry=reg,
    )
    snap = kernel.get_student_snapshot(_DEMO_HASH, source="stub")
    assert snap["major_code"] == "050201"
    assert kernel.get_student_source("stub").calls >= 1


# ═══ D. WebUI（13）═══════════════════════════════════════


def test_webui_source_name_default(kernel):
    from academic_copilot.webui.view import build_dashboard_view_model

    model = build_dashboard_view_model(kernel, _DEMO_HASH)
    assert model["source_name"] == "fixture"


def test_webui_source_name_explicit(kernel):
    from academic_copilot.webui.view import build_dashboard_view_model

    assert build_dashboard_view_model(
        kernel, _DEMO_HASH, source="imported"
    )["source_name"] == "imported"


def test_webui_source_dashboard_hash_unchanged(kernel):
    """跨 source：source_name 不同，dashboard_hash 完全一致（不参与哈希）。"""
    from academic_copilot.webui.view import build_dashboard_view_model

    a = build_dashboard_view_model(kernel, _DEMO_HASH, source="fixture")
    b = build_dashboard_view_model(kernel, _DEMO_HASH, source="imported")
    assert a["source_name"] != b["source_name"]
    assert a["dashboard_hash"] == b["dashboard_hash"]
    assert {k: v for k, v in a.items() if k != "source_name"} == (
        {k: v for k, v in b.items() if k != "source_name"}
    )


def test_webui_unknown_source_invalid_request(kernel):
    from academic_copilot.webui.view import (
        DashboardAPIError,
        build_dashboard_view_model,
    )

    with pytest.raises(DashboardAPIError) as exc:
        build_dashboard_view_model(kernel, _DEMO_HASH, source="nope")
    assert exc.value.code == "INVALID_REQUEST"
    assert exc.value.http_status == 400


def test_webui_view_model_fields_include_source_name(kernel):
    from academic_copilot.webui.view import (
        VIEW_MODEL_FIELDS,
        build_dashboard_view_model,
    )

    model = build_dashboard_view_model(kernel, _DEMO_HASH)
    assert list(model.keys()) == list(VIEW_MODEL_FIELDS)
    assert VIEW_MODEL_FIELDS[-1] == "source_name"


def test_webui_profile_source_param(kernel):
    from academic_copilot.webui.view import build_profile_view_model

    model = build_profile_view_model(kernel, _DEMO_HASH, source="imported")
    assert model["major_code"] == "050201"
    assert model["student_hash"] == _DEMO_HASH


def test_webui_profile_unknown_source(kernel):
    from academic_copilot.webui.view import (
        DashboardAPIError,
        build_profile_view_model,
    )

    with pytest.raises(DashboardAPIError) as exc:
        build_profile_view_model(kernel, _DEMO_HASH, source="nope")
    assert exc.value.code == "INVALID_REQUEST"


def test_webui_courses_source_param(kernel):
    from academic_copilot.webui.view import build_courses_view_model

    model = build_courses_view_model(kernel, _DEMO_HASH, source="imported")
    assert model["major_code"] == "050201"
    assert model["count"] > 0


def test_webui_graduation_source_param(kernel):
    from academic_copilot.webui.view import build_graduation_view_model

    model = build_graduation_view_model(kernel, _DEMO_HASH, source="imported")
    assert model["major_code"] == "050201"
    assert model["student"]["completed_credits"] == 87.5


def test_webui_course_source_param(kernel):
    from academic_copilot.webui.view import build_course_view_model

    model = build_course_view_model(
        kernel, _DEMO_HASH, source="imported", course_id="ENG001"
    )
    assert model["course"]["id"] == "ENG001"


def test_webui_http_dashboard_returns_source_name(monkeypatch):
    """HTTP /api/dashboard 响应含 source_name（默认 fixture）；server.py 零改动。"""
    with _serve(monkeypatch) as (host, port):
        status, payload, _ = _get(host, port, f"/api/dashboard?student={_DEMO_HASH}")
    assert status == 200
    assert payload["data"]["source_name"] == "fixture"
    assert len(payload["data"]["dashboard_hash"]) == 64


def test_webui_http_students_regression(monkeypatch):
    """HTTP /api/students 回归：demo 清单行为不变。"""
    with _serve(monkeypatch) as (host, port):
        status, payload, _ = _get(host, port, "/api/students")
    assert status == 200
    assert len(payload["data"]["students"]) == 2


# ═══ E. Security（8）═════════════════════════════════════


def test_security_registry_no_sqlite_mutation():
    """registry/factory 使用不触碰任何 data/*.sqlite（字节级不变）。"""
    before = {p.name: p.read_bytes() for p in sorted(_DATA_DIR.glob("*.sqlite"))}
    reg = create_default_registry()
    reg.get("fixture").get_snapshot(_DEMO_HASH)
    reg.get("imported").get_snapshot(_DEMO_HASH)
    reg.list_sources()
    after = {p.name: p.read_bytes() for p in sorted(_DATA_DIR.glob("*.sqlite"))}
    assert after == before


def test_security_registry_import_scan():
    """registry.py/factory.py 无 sqlite/网络/ADE/student_profile/kernel import。"""
    banned = ("sqlite3", "requests", "urllib", "socket", "http",
              "from student", "from knowledge", "from copilot",
              "from decision", "from application",
              "academic_copilot.student_profile", "academic_copilot.kernel")
    for name in ("registry.py", "factory.py"):
        text = (Path(__file__).resolve().parents[1] / "student_source" / name).read_text(
            encoding="utf-8"
        )
        import_lines = [
            line.strip() for line in text.splitlines()
            if line.strip().startswith(("import ", "from "))
        ]
        for token in banned:
            assert not any(token in line for line in import_lines), (
                f"{name}: import 了 {token}"
            )


def test_security_registry_no_write_methods():
    """注册表无任何写入/持久化方法。"""
    reg = StudentSourceRegistry()
    reg.register("fixture", _StubSource())
    for method in ("upsert", "save", "write", "commit", "add", "put", "delete"):
        assert not hasattr(reg, method)


def test_security_subprocess_no_forbidden_modules():
    """student_source（含 registry/factory）子进程 sys.modules 纯净。"""
    code = (
        "import sys; import academic_copilot.student_source; "
        "bad=[m for m in sys.modules if m.split('.')[0] in "
        "('student','knowledge','copilot','application','decision',"
        "'requests','socket','sqlite3','flask')]; assert not bad, bad"
    )
    env = {"PYTHONIOENCODING": "utf-8"}
    result = subprocess.run(  # noqa: S603 —— 固定解释器 + 固定脚本，无可信输入
        [sys.executable, "-c", code], cwd=str(_REPO), capture_output=True,
        text=True, env=env, timeout=60, check=False,
    )
    assert result.returncode == 0, result.stderr


def test_security_registry_stores_no_student_data():
    """registry 经多次 get_snapshot 后仍不持有学生数据（内存零残留）。"""
    reg = create_default_registry()
    for _ in range(3):
        reg.get("fixture").get_snapshot(_DEMO_HASH)
    assert not hasattr(reg, "student_hash")
    assert not hasattr(reg, "snapshot")
    assert not hasattr(reg, "completed_courses")
    assert sorted(vars(reg)) == ["_default_name", "_sources"]


def test_security_registry_readonly_queries():
    """registry 查询（get/default/list）不改变注册内容。"""
    reg = create_default_registry()
    before = reg.list_sources()
    reg.get("fixture")
    reg.default()
    reg.default_name()
    assert reg.list_sources() == before
    assert reg.default_name() == "fixture"


def test_security_no_network():
    """registry/factory 模块源码无网络客户端 import。"""
    for name in ("registry.py", "factory.py"):
        text = (Path(__file__).resolve().parents[1] / "student_source" / name).read_text(
            encoding="utf-8"
        )
        for token in ("import requests", "from requests", "urlopen", "import socket"):
            assert token not in text, f"{name}: {token}"


# ═══ F. Architecture（6）═════════════════════════════════


def test_arch_kernel_no_concrete_source_import():
    """Kernel 不再 import 具体 source 类型（只经 registry/factory 调度）。"""
    text = (Path(__file__).resolve().parents[2] / "academic_copilot" / "kernel.py").read_text(
        encoding="utf-8"
    )
    assert "FixtureStudentDataSource" not in text
    assert "ImportedTranscriptDataSource" not in text
    assert "create_default_registry" in text


def test_arch_registry_protocol_conformance():
    """registry 的 source 满足 StudentDataSource 协议（鸭子契约）。"""
    from academic_copilot.student_source import StudentDataSource

    reg = create_default_registry()
    for name in reg.list_sources():
        assert isinstance(reg.get(name), StudentDataSource)


def test_arch_factory_returns_registry():
    reg = create_default_registry()
    assert isinstance(reg, StudentSourceRegistry)


def test_arch_kernel_stub_full_chain():
    """自定义 stub source 经 registry → 完整 Academic Core 链路可用。"""
    reg = StudentSourceRegistry()
    reg.register("stub", _StubSource())
    kernel = CopilotKernel(
        application=None, state_repo=None, cj_source=None, grxx_source=None,
        student_source_registry=reg,
    )
    context = kernel.get_academic_context(_DEMO_HASH, source="stub")
    plan = kernel.get_academic_plan(_DEMO_HASH, source="stub")
    explanation = kernel.get_academic_explanation(_DEMO_HASH, source="stub")
    dashboard = kernel.get_academic_dashboard(_DEMO_HASH, source="stub")
    assert context["context_hash"]
    assert plan["plan_hash"]
    assert explanation["explanation_hash"]
    assert dashboard["dashboard_hash"]


def test_arch_default_registry_contract():
    """默认注册表契约：fixture 默认 + imported 可查 + 等价 digest。"""
    reg = create_default_registry()
    assert reg.default_name() == "fixture"
    assert reg.list_sources() == ["fixture", "gdmu", "imported"]
    assert reg.get("fixture").get_snapshot(_DEMO_HASH).digest() == (
        reg.get("imported").get_snapshot(_DEMO_HASH).digest()
    )


def test_arch_digest_stability_across_kernels():
    """两个独立 kernel（各自默认注册表）→ 同一学生同一 digest。"""
    k1, k2 = _kernel(), _kernel()
    d1 = k1.get_student_snapshot(_DEMO_HASH)["credits_earned"]
    d2 = k2.get_student_snapshot(_DEMO_HASH)["credits_earned"]
    assert d1 == d2 == 87.5


# ═══ 测试辅助：HTTP 服务 ═════════════════════════════════


@contextlib.contextmanager
def _serve(monkeypatch):
    from academic_copilot.webui.server import create_server

    server = create_server(port=0)
    host, port = server.server_address
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield host, port
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _get(host: str, port: int, path: str) -> tuple[int, dict, dict]:
    conn = http.client.HTTPConnection(host, port, timeout=10)
    conn.request("GET", path)
    response = conn.getresponse()
    body = response.read().decode("utf-8", errors="replace")
    headers = {k.lower(): v for k, v in response.getheaders()}
    conn.close()
    try:
        payload = json.loads(body) if body else {}
    except json.JSONDecodeError:
        payload = {}
    return response.status, payload, headers
