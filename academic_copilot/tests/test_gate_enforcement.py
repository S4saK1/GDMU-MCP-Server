"""测试：Knowledge Gate Enforcement（Commit 17 Step 7）。

覆盖（≥35）：Enforcer（valid pass / missing release / rollback / superseded /
artifact missing / hash drift / 异常携带 result / 无自动修复）/
Kernel（默认开启 / 失败阻断加载 / 加载前于 knowledge db / 成功加载 /
gate status 视图 / 运行时 enforce）/ MCP（schema / 成功 / 失败结构化错误 /
缺参 / 不吞异常）/ CLI（enforce 成功 exit 0 / 失败 exit 1 / json / 逐项清单 /
hash drift）/ 回归（英语 / 护理 / supersede 后状态 / 既有工具零影响）。
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from academic_copilot.knowledge_gate.enforcer import KnowledgeGateEnforcer
from academic_copilot.knowledge_gate.exceptions import KnowledgeGateError
from academic_copilot.knowledge_gate.model import GateResult
from academic_copilot.knowledge_registry.model import (
    ArtifactStatus,
    ArtifactType,
    compute_artifact_id,
)
from academic_copilot.knowledge_registry.release import ReleaseStatus
from academic_copilot.knowledge_registry.release_repository import (
    KnowledgeReleaseRepository,
)
from academic_copilot.knowledge_registry.release_service import (
    KnowledgeReleaseService,
)
from academic_copilot.knowledge_registry.repository import (
    KnowledgeRegistryRepository,
)
from academic_copilot.knowledge_registry.service import (
    KnowledgeRegistryService,
)

_REPO = Path(__file__).resolve().parents[2]
_SCRIPT = _REPO / "scripts" / "knowledge_gate.py"
_FIXTURES = Path(__file__).resolve().parent / "fixtures"
_ENGLISH = _FIXTURES / "program" / "english_2023.json"
_ADE = _REPO / "academic-copilot-framework" / "packages" / "ade"
_ACF = _REPO / "academic-copilot-framework"
_NURSING_PLANS = _ADE / "data" / "plans" / "gdmru"
_NURSING_SEED = _ADE / "knowledge" / "ontology" / "data" / "nursing_seed.json"
_NURSING_RULES = _ACF / "validation" / "benchmarks" / "product_v1" / "rules.json"

_MAJOR = "英语(050201)"
_NURSING_MAJOR = "护理学"
_VERSION = "2023"

_REQUIRED = (
    ArtifactType.PLAN,
    ArtifactType.SEMANTIC,
    ArtifactType.SEED,
    ArtifactType.COVERAGE,
)


def _registry(tmp_path) -> KnowledgeRegistryRepository:
    return KnowledgeRegistryRepository(tmp_path / "registry.sqlite")


def _release_repo(tmp_path) -> KnowledgeReleaseRepository:
    return KnowledgeReleaseRepository(tmp_path / "release.sqlite")


def _register_approved(
    registry: KnowledgeRegistryRepository,
    major: str = _MAJOR,
    version: str = _VERSION,
) -> None:
    svc = KnowledgeRegistryService(registry)
    for t in _REQUIRED:
        svc.register_artifact(
            major, version, t, {"type": t.value, "major": major, "version": version}
        )
        registry.update_status(compute_artifact_id(major, version, t), ArtifactStatus.APPROVED)


def _enforcer(tmp_path) -> KnowledgeGateEnforcer:
    return KnowledgeGateEnforcer(
        registry_repository=_registry(tmp_path),
        release_repository=_release_repo(tmp_path),
    )


def _publish(tmp_path, major=_MAJOR, version=_VERSION):
    """登记 + 审批 + 发布 → (service, release)。"""
    _register_approved(_registry(tmp_path), major=major, version=version)
    svc = KnowledgeReleaseService(
        registry_repository=_registry(tmp_path),
        release_repository=_release_repo(tmp_path),
    )
    return svc, svc.publish_release(major, version, "教务管理员")


def _run_cli(*args, cwd=None):
    return subprocess.run(
        [sys.executable, str(_SCRIPT), *args],
        capture_output=True, text=True, timeout=60, cwd=cwd or str(_REPO),
    )


# ── 1. Enforcer：通过 / 失败 ─────────────────────────────


def test_enforcer_valid_release_passes(tmp_path):
    _, release = _publish(tmp_path)
    result = _enforcer(tmp_path).enforce(_MAJOR, _VERSION)
    assert isinstance(result, GateResult)
    assert result.ok is True
    assert result.release_id == release.release_id
    assert result.release_status == "RELEASED"
    assert len(result.gate_hash) == 64


def test_enforcer_missing_release_fails(tmp_path):
    with pytest.raises(KnowledgeGateError) as exc_info:
        _enforcer(tmp_path).enforce(_MAJOR, _VERSION)
    assert "knowledge release cannot be loaded" in str(exc_info.value)
    assert exc_info.value.result.ok is False
    assert "release_exists" in exc_info.value.result.failed_checks


def test_enforcer_rollback_fails(tmp_path):
    svc, release = _publish(tmp_path)
    svc.rollback_release(release.release_id)
    with pytest.raises(KnowledgeGateError):
        _enforcer(tmp_path).enforce(_MAJOR, _VERSION)
    # 显式指定已回滚的 release_id 也一样拒绝
    with pytest.raises(KnowledgeGateError) as exc_info:
        _enforcer(tmp_path).enforce(_MAJOR, _VERSION, release_id=release.release_id)
    assert "release_released" in exc_info.value.result.failed_checks


def test_enforcer_superseded_fails(tmp_path):
    registry = _registry(tmp_path)
    _register_approved(registry)
    svc = KnowledgeReleaseService(
        registry_repository=registry, release_repository=_release_repo(tmp_path)
    )
    first = svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    KnowledgeRegistryService(registry).register_artifact(
        _MAJOR, _VERSION, ArtifactType.SEED, {"type": "SEED", "content": "v2"}
    )
    registry.update_status(
        compute_artifact_id(_MAJOR, _VERSION, ArtifactType.SEED), ArtifactStatus.APPROVED
    )
    svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    assert _release_repo(tmp_path).get(first.release_id).status == ReleaseStatus.SUPERSEDED
    with pytest.raises(KnowledgeGateError) as exc_info:
        _enforcer(tmp_path).enforce(_MAJOR, _VERSION, release_id=first.release_id)
    assert "release_released" in exc_info.value.result.failed_checks
    # latest 是 RELEASED → 缺省 enforce 通过（SUPERSEDED 的旧版不可消费，新版可）
    assert _enforcer(tmp_path).enforce(_MAJOR, _VERSION).ok is True


def test_enforcer_artifact_missing_fails(tmp_path):
    """发布缺必需资产（如 SEED）→ required_artifacts 失败。"""
    _register_approved(_registry(tmp_path))
    repo = _release_repo(tmp_path)
    release = _make_release_without_seed(tmp_path)
    repo.add(release)
    with pytest.raises(KnowledgeGateError) as exc_info:
        _enforcer(tmp_path).enforce(_MAJOR, _VERSION, release_id=release.release_id)
    assert "required_artifacts" in exc_info.value.result.failed_checks


def _make_release_without_seed(tmp_path) -> object:
    """构造缺 SEED 的发布（绕过 service，直接落库）。"""
    from academic_copilot.knowledge_registry.release import KnowledgeRelease

    registry = _registry(tmp_path)
    by_type = {a.artifact_type.value: a for a in registry.list_by_major(_MAJOR, _VERSION)}
    return KnowledgeRelease(
        major=_MAJOR,
        version=_VERSION,
        artifact_ids=tuple(
            by_type[t.value].artifact_id
            for t in (ArtifactType.PLAN, ArtifactType.SEMANTIC, ArtifactType.COVERAGE)
        ),
        artifact_hashes={
            t.value: by_type[t.value].source_hash
            for t in (ArtifactType.PLAN, ArtifactType.SEMANTIC, ArtifactType.COVERAGE)
        },
        released_by="教务管理员",
    )


def test_enforcer_hash_drift_fails(tmp_path):
    registry = _registry(tmp_path)
    _register_approved(registry)
    svc = KnowledgeReleaseService(
        registry_repository=registry, release_repository=_release_repo(tmp_path)
    )
    svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    # 发布后 seed 内容变化（重新登记 + 审批）→ 内容漂移
    KnowledgeRegistryService(registry).register_artifact(
        _MAJOR, _VERSION, ArtifactType.SEED, {"type": "SEED", "content": "drift"}
    )
    registry.update_status(
        compute_artifact_id(_MAJOR, _VERSION, ArtifactType.SEED), ArtifactStatus.APPROVED
    )
    with pytest.raises(KnowledgeGateError) as exc_info:
        _enforcer(tmp_path).enforce(_MAJOR, _VERSION)
    assert "artifact_hash_match" in exc_info.value.result.failed_checks


def test_enforcer_error_carries_result(tmp_path):
    with pytest.raises(KnowledgeGateError) as exc_info:
        _enforcer(tmp_path).enforce(_MAJOR, _VERSION)
    err = exc_info.value
    assert isinstance(err.result, GateResult)
    assert err.result.ok is False
    assert err.to_dict()["code"] == "KNOWLEDGE_GATE_FAILED"
    assert err.to_dict()["result"]["ok"] is False
    assert "knowledge release cannot be loaded" in err.to_dict()["detail"]


def test_enforcer_no_auto_fix(tmp_path):
    """失败不自动修复：无发布 → enforce 后 release/registry 仍为空。"""
    try:
        _enforcer(tmp_path).enforce(_MAJOR, _VERSION)
    except KnowledgeGateError:
        pass
    assert _release_repo(tmp_path).stats()["total_releases"] == 0  # 无自动发布
    assert _registry(tmp_path).stats()["total_artifacts"] == 0  # 无自动登记


# ── 2. Kernel：默认开启 / 阻断 / 状态视图 ────────────────


def _kernel(tmp_path, **overrides):
    from academic_copilot.kernel import CopilotKernel

    params = {
        "plans_dir": _FIXTURES / "program",
        "knowledge_db": str(tmp_path / "kb.sqlite"),
        "ontology_seed": None,
        "rules_json_path": None,
        "state_db": str(tmp_path / "state.sqlite"),
        "registry_db": str(tmp_path / "registry.sqlite"),
        "release_db": str(tmp_path / "release.sqlite"),
        "audit_db": str(tmp_path / "audit.sqlite"),
        "cj_tool": None,
        "grxx_tool": None,
    }
    params.update(overrides)
    return CopilotKernel.build(**params)


def test_kernel_gate_enabled_by_default(tmp_path):
    """默认 enforce_knowledge_gate=True：无发布 → build 抛 KnowledgeGateError。"""
    from academic_copilot.kernel import CopilotKernel

    with pytest.raises(KnowledgeGateError):
        CopilotKernel.build(
            plans_dir=_FIXTURES / "program",
            knowledge_db=str(tmp_path / "kb.sqlite"),
            state_db=str(tmp_path / "state.sqlite"),
            registry_db=str(tmp_path / "registry.sqlite"),
            release_db=str(tmp_path / "release.sqlite"),
            audit_db=str(tmp_path / "audit.sqlite"),
        )


def test_kernel_gate_failure_blocks_loading(tmp_path):
    with pytest.raises(KnowledgeGateError) as exc_info:
        _kernel(tmp_path)
    assert "knowledge release cannot be loaded" in str(exc_info.value)
    assert exc_info.value.result.ok is False


def test_kernel_gate_runs_before_knowledge_db(tmp_path):
    """fail-fast 于知识加载前：闸门失败 → ADE 知识库文件未被创建。"""
    kb = tmp_path / "kb.sqlite"
    with pytest.raises(KnowledgeGateError):
        _kernel(tmp_path, knowledge_db=str(kb))
    assert not kb.exists()  # 证明闸门先于 build_projection / KnowledgeRepository


def test_kernel_gate_successful_loading(tmp_path):
    """发布后 build 成功：kernel 可装配，闸门状态 ok。"""
    _publish(tmp_path)
    kernel = _kernel(tmp_path)
    assert kernel.get_knowledge_gate_status()["gate_ok"] is True
    # 知识已加载（本体/应用可用）
    assert kernel._application is not None


def test_kernel_gate_disabled_loads(tmp_path):
    """显式关闭闸门（聚焦其他层的单元测试路径）→ 可加载，状态标记 enforced=False。"""
    kernel = _kernel(tmp_path, enforce_knowledge_gate=False)
    status = kernel.get_knowledge_gate_status()
    assert status["enforced"] is False
    assert status["gate_ok"] is True
    assert status["gate_hash"] == ""


def test_kernel_gate_status_view(tmp_path):
    _publish(tmp_path)
    kernel = _kernel(tmp_path)
    status = kernel.get_knowledge_gate_status()
    assert status["major"] == _MAJOR
    assert status["version"] == _VERSION
    assert status["release_id"]
    assert status["gate_ok"] is True
    assert len(status["gate_hash"]) == 64
    assert status["enforced"] is True
    # 只读：连续调用结果一致，不触发状态流转
    assert kernel.get_knowledge_gate_status() == status


def test_kernel_enforce_runtime_pass(tmp_path):
    _, release = _publish(tmp_path)
    kernel = _kernel(tmp_path, enforce_knowledge_gate=False)
    result = kernel.enforce_knowledge_gate(_MAJOR, _VERSION)
    assert result["ok"] is True
    assert result["release_id"] == release.release_id


def test_kernel_enforce_runtime_fail(tmp_path):
    kernel = _kernel(tmp_path, enforce_knowledge_gate=False)
    with pytest.raises(KnowledgeGateError) as exc_info:
        kernel.enforce_knowledge_gate(_MAJOR, _VERSION)
    assert "knowledge release cannot be loaded" in str(exc_info.value)


def test_kernel_status_after_rollback(tmp_path):
    svc, release = _publish(tmp_path)
    svc.rollback_release(release.release_id)
    with pytest.raises(KnowledgeGateError):
        _kernel(tmp_path)  # 回滚后无生效版本 → 闸门拒绝加载


# ── 3. MCP：schema / 成功 / 失败结构化 / 不吞异常 ─────────


def test_mcp_enforce_schema():
    from academic_copilot.mcp import ACADEMIC_TOOL_SPECS

    spec = next(
        s for s in ACADEMIC_TOOL_SPECS if s["name"] == "academic.enforce_knowledge_gate"
    )
    assert spec["inputSchema"]["required"] == ["major", "version"]
    assert set(spec["inputSchema"]["properties"]) == {"major", "version", "release_id"}


def test_mcp_enforce_success(tmp_path):
    from academic_copilot.mcp import AcademicToolHandler

    class _FakeKernel:
        def enforce_knowledge_gate(self, major, version, release_id=""):
            return {
                "major": major, "version": version, "release_id": "rel-1",
                "release_status": "RELEASED", "ok": True,
                "checks": [{"name": "release_exists", "passed": True, "detail": "ok"}],
                "gate_hash": "g" * 64,
            }

    handler = AcademicToolHandler(_FakeKernel())
    result = handler.call(
        "academic.enforce_knowledge_gate",
        {"major": _MAJOR, "version": _VERSION},
    )
    assert result["ok"] is True
    assert result["data"]["ok"] is True
    assert result["data"]["release_status"] == "RELEASED"


def test_mcp_enforce_failed_structured_error(tmp_path):
    from academic_copilot.mcp import AcademicToolHandler

    class _FakeKernel:
        def enforce_knowledge_gate(self, major, version, release_id=""):
            result = GateResult(
                major=major, version=version, ok=False,
                checks=[{"name": "release_exists", "passed": False, "detail": "无发布"}],
            )
            raise KnowledgeGateError(
                f"knowledge release cannot be loaded: {major}:{version}",
                result=result,
            )

    handler = AcademicToolHandler(_FakeKernel())
    result = handler.call(
        "academic.enforce_knowledge_gate",
        {"major": _MAJOR, "version": _VERSION},
    )
    assert result["ok"] is False  # 调用失败（结构化错误，不吞）
    assert result["error"]["code"] == "KNOWLEDGE_GATE_FAILED"
    assert "cannot be loaded" in result["error"]["detail"]
    assert result["error"]["result"]["ok"] is False  # 完整 GateResult 透传


def test_mcp_enforce_missing_args():
    from academic_copilot.mcp import AcademicToolHandler

    handler = AcademicToolHandler(object())
    result = handler.call("academic.enforce_knowledge_gate", {"major": _MAJOR})
    assert result["ok"] is False
    assert "major/version" in result["error"]


def test_mcp_enforce_does_not_swallow_other_errors():
    """非闸门异常原样抛出（不吞）。"""
    from academic_copilot.mcp import AcademicToolHandler

    class _FakeKernel:
        def enforce_knowledge_gate(self, major, version, release_id=""):
            raise ValueError("boom")

    handler = AcademicToolHandler(_FakeKernel())
    with pytest.raises(ValueError, match="boom"):
        handler.call(
            "academic.enforce_knowledge_gate",
            {"major": _MAJOR, "version": _VERSION},
        )


# ── 4. CLI：enforce 成功 / 失败 ──────────────────────────


def test_cli_enforce_pass_exit0(tmp_path):
    _publish(tmp_path)
    proc = _run_cli(
        "enforce", _MAJOR, _VERSION,
        "--registry-db", str(tmp_path / "registry.sqlite"),
        "--release-db", str(tmp_path / "release.sqlite"),
    )
    assert proc.returncode == 0, proc.stderr
    assert "Knowledge Gate PASSED" in proc.stdout
    assert "[✓] release_exists" in proc.stdout
    assert "[✓] artifact_hash_match" in proc.stdout


def test_cli_enforce_fail_exit1(tmp_path):
    proc = _run_cli(
        "enforce", _MAJOR, _VERSION,
        "--registry-db", str(tmp_path / "registry.sqlite"),
        "--release-db", str(tmp_path / "release.sqlite"),
    )
    assert proc.returncode == 1
    assert "Knowledge Gate FAILED" in proc.stdout
    assert "[x] release_exists" in proc.stdout
    assert "[✓]" not in proc.stdout  # 全部失败时无通过项


def test_cli_enforce_fail_json(tmp_path):
    proc = _run_cli(
        "enforce", _MAJOR, _VERSION, "--json",
        "--registry-db", str(tmp_path / "registry.sqlite"),
        "--release-db", str(tmp_path / "release.sqlite"),
    )
    assert proc.returncode == 1
    text = proc.stdout
    data = json.loads(text[text.index("{"):])  # 多行 JSON：从头 { 解析
    assert data["ok"] is False
    assert data["checks"][0]["name"] == "release_exists"


def test_cli_enforce_hash_drift_exit1(tmp_path):
    registry = _registry(tmp_path)
    _register_approved(registry)
    svc = KnowledgeReleaseService(
        registry_repository=registry, release_repository=_release_repo(tmp_path)
    )
    svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    KnowledgeRegistryService(registry).register_artifact(
        _MAJOR, _VERSION, ArtifactType.SEED, {"type": "SEED", "content": "drift"}
    )
    registry.update_status(
        compute_artifact_id(_MAJOR, _VERSION, ArtifactType.SEED), ArtifactStatus.APPROVED
    )
    proc = _run_cli(
        "enforce", _MAJOR, _VERSION,
        "--registry-db", str(tmp_path / "registry.sqlite"),
        "--release-db", str(tmp_path / "release.sqlite"),
    )
    assert proc.returncode == 1
    assert "[x] artifact_hash_match" in proc.stdout
    assert "[✓] release_exists" in proc.stdout  # 部分通过也逐项列出


def test_cli_check_still_works(tmp_path):
    """Commit 16 的 check 命令零回归。"""
    _publish(tmp_path)
    proc = _run_cli(
        "check", _MAJOR, _VERSION,
        "--registry-db", str(tmp_path / "registry.sqlite"),
        "--release-db", str(tmp_path / "release.sqlite"),
    )
    assert proc.returncode == 0, proc.stderr
    assert "通过" in proc.stdout


# ── 5. 回归：英语 / 护理 ─────────────────────────────────


def test_regression_english_fixture_gate(tmp_path):
    """英语 fixture：无发布 → 拒载；发布后 → 加载成功且 pipeline 视图正常。"""
    with pytest.raises(KnowledgeGateError):
        _kernel(tmp_path)
    _publish(tmp_path)  # 英语(050201):2023
    kernel = _kernel(tmp_path)
    status = kernel.get_knowledge_gate_status()
    assert status["gate_ok"] is True
    assert status["major"] == _MAJOR
    # 知识加载成功，既有只读视图正常
    assert kernel.get_pipeline_status()["program_count"] == 1
    assert kernel.get_knowledge_registry()["stats"]["total_artifacts"] == 4


def test_regression_nursing_fixture_gate(tmp_path):
    """护理 fixture：发布护理 release → 加载成功；get_status 全链路可用。"""
    from academic_copilot.kernel import CopilotKernel
    from academic_copilot.tests.test_real_fixture import (
        FixtureCjTool,
        FixtureGrxxTool,
    )

    _publish(tmp_path, major=_NURSING_MAJOR, version=_VERSION)
    kernel = CopilotKernel.build(
        plans_dir=_NURSING_PLANS,
        knowledge_db=str(tmp_path / "kb.sqlite"),
        ontology_seed=_NURSING_SEED,
        rules_json_path=str(_NURSING_RULES),
        state_db=str(tmp_path / "state.sqlite"),
        registry_db=str(tmp_path / "registry.sqlite"),
        release_db=str(tmp_path / "release.sqlite"),
        audit_db=str(tmp_path / "audit.sqlite"),
        cj_tool=FixtureCjTool(),
        grxx_tool=FixtureGrxxTool(),
    )
    status = kernel.get_knowledge_gate_status()
    assert status["gate_ok"] is True
    assert status["major"] == _NURSING_MAJOR
    from student.profile import hash_student_id

    response = kernel.get_status(hash_student_id("2023010001"))
    assert response.decision.get("status") in ("PASS", "FAIL")


def test_regression_gate_status_after_supersede(tmp_path):
    """新版本发布后 status 指向最新 RELEASED（supersede 联动）。"""
    registry = _registry(tmp_path)
    _register_approved(registry)
    svc = KnowledgeReleaseService(
        registry_repository=registry, release_repository=_release_repo(tmp_path)
    )
    first = svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    KnowledgeRegistryService(registry).register_artifact(
        _MAJOR, _VERSION, ArtifactType.SEED, {"type": "SEED", "content": "v2"}
    )
    registry.update_status(
        compute_artifact_id(_MAJOR, _VERSION, ArtifactType.SEED), ArtifactStatus.APPROVED
    )
    second = svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    kernel = _kernel(tmp_path)
    status = kernel.get_knowledge_gate_status()
    assert status["release_id"] == second.release_id
    assert status["release_id"] != first.release_id


def test_regression_existing_tools_after_enforced_build(tmp_path):
    """强制加载后，既有 kernel 只读接口零影响。"""
    _publish(tmp_path)
    kernel = _kernel(tmp_path)
    # 闸门 / 发布 / 注册表 / 评估 视图全部可用
    assert kernel.get_knowledge_gate_status()["gate_ok"] is True
    assert kernel.get_knowledge_gate(_MAJOR, _VERSION)["ok"] is True
    assert kernel.get_knowledge_release()["stats"]["total_releases"] == 1
    assert kernel.get_knowledge_registry()["stats"]["total_artifacts"] == 4
    assert kernel.get_accuracy_report()["total_cases"] == 0


# ── 6. 生命周期 / 确定性 / 边界 ──────────────────────────


def test_enforcer_artifact_not_approved_fails(tmp_path):
    """发布内资产被改回 DRAFT → artifact_approved 失败（审批回退检测）。"""
    registry = _registry(tmp_path)
    _register_approved(registry)
    svc = KnowledgeReleaseService(
        registry_repository=registry, release_repository=_release_repo(tmp_path)
    )
    svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    registry.update_status(
        compute_artifact_id(_MAJOR, _VERSION, ArtifactType.SEED), ArtifactStatus.DRAFT
    )
    with pytest.raises(KnowledgeGateError) as exc_info:
        _enforcer(tmp_path).enforce(_MAJOR, _VERSION)
    assert "artifact_approved" in exc_info.value.result.failed_checks
    assert "DRAFT" in exc_info.value.result.to_dict()["checks"][3]["detail"]


def test_enforcer_error_detail_lists_failed_checks(tmp_path):
    with pytest.raises(KnowledgeGateError) as exc_info:
        _enforcer(tmp_path).enforce(_MAJOR, _VERSION)
    detail = str(exc_info.value)
    assert "release_exists" in detail
    assert "release_released" in detail


def test_enforcer_deterministic_gate_hash(tmp_path):
    _publish(tmp_path)
    enforcer = _enforcer(tmp_path)
    first = enforcer.enforce(_MAJOR, _VERSION)
    second = enforcer.enforce(_MAJOR, _VERSION)
    assert first.gate_hash == second.gate_hash  # 同输入同输出（可回归）


def test_enforcer_multiple_major_isolated(tmp_path):
    """多 major：护理已发布、英语未发布 → 各自独立判定，互不影响。"""
    _publish(tmp_path, major=_NURSING_MAJOR, version=_VERSION)
    with pytest.raises(KnowledgeGateError):
        _enforcer(tmp_path).enforce(_MAJOR, _VERSION)  # 英语未发布 → 拒绝
    assert _enforcer(tmp_path).enforce(_NURSING_MAJOR, _VERSION).ok is True  # 护理通过


def test_enforcer_rollback_then_republish_passes(tmp_path):
    """回滚 → 修正内容重新发布 → 闸门重新通过（生命周期闭环）。"""
    registry = _registry(tmp_path)
    _register_approved(registry)
    svc = KnowledgeReleaseService(
        registry_repository=registry, release_repository=_release_repo(tmp_path)
    )
    first = svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    svc.rollback_release(first.release_id)
    with pytest.raises(KnowledgeGateError):
        _enforcer(tmp_path).enforce(_MAJOR, _VERSION)  # 回滚后不可消费

    KnowledgeRegistryService(registry).register_artifact(
        _MAJOR, _VERSION, ArtifactType.SEED, {"type": "SEED", "content": "fixed"}
    )
    registry.update_status(
        compute_artifact_id(_MAJOR, _VERSION, ArtifactType.SEED), ArtifactStatus.APPROVED
    )
    svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    assert _enforcer(tmp_path).enforce(_MAJOR, _VERSION).ok is True


def test_enforcer_release_id_explicit(tmp_path):
    _, release = _publish(tmp_path)
    result = _enforcer(tmp_path).enforce(_MAJOR, _VERSION, release_id=release.release_id)
    assert result.ok is True
    assert result.release_id == release.release_id


def test_kernel_gate_failure_message_has_context(tmp_path):
    with pytest.raises(KnowledgeGateError) as exc_info:
        _kernel(tmp_path)
    assert f"{_MAJOR}:{_VERSION}" in str(exc_info.value)


def test_mcp_enforce_release_id_passthrough():
    from academic_copilot.mcp import AcademicToolHandler

    captured = {}

    class _FakeKernel:
        def enforce_knowledge_gate(self, major, version, release_id=""):
            captured["release_id"] = release_id
            return {
                "major": major, "version": version, "release_id": release_id,
                "release_status": "RELEASED", "ok": True,
                "checks": [], "gate_hash": "g" * 64,
            }

    handler = AcademicToolHandler(_FakeKernel())
    handler.call(
        "academic.enforce_knowledge_gate",
        {"major": _MAJOR, "version": _VERSION, "release_id": "rel-9"},
    )
    assert captured["release_id"] == "rel-9"


def test_mcp_check_gate_still_works():
    """Commit 16 的 check_knowledge_gate 工具零回归。"""
    from academic_copilot.mcp import AcademicToolHandler

    class _FakeKernel:
        def get_knowledge_gate(self, major, version, release_id=""):
            return {
                "major": major, "version": version, "ok": True,
                "release_id": "", "release_status": "", "checks": [],
                "gate_hash": "h" * 64,
            }

    handler = AcademicToolHandler(_FakeKernel())
    result = handler.call(
        "academic.check_knowledge_gate", {"major": _MAJOR, "version": _VERSION}
    )
    assert result["ok"] is True
    assert result["data"]["ok"] is True


def test_cli_enforce_pass_json(tmp_path):
    _publish(tmp_path)
    proc = _run_cli(
        "enforce", _MAJOR, _VERSION, "--json",
        "--registry-db", str(tmp_path / "registry.sqlite"),
        "--release-db", str(tmp_path / "release.sqlite"),
    )
    assert proc.returncode == 0, proc.stderr
    text = proc.stdout
    data = json.loads(text[text.index("{"):])  # 多行 JSON：从头 { 解析
    assert data["ok"] is True
    assert data["release_status"] == "RELEASED"


def test_cli_enforce_nonexistent_release_id_exit1(tmp_path):
    _publish(tmp_path)
    proc = _run_cli(
        "enforce", _MAJOR, _VERSION, "--release-id", "deadbeef00000000",
        "--registry-db", str(tmp_path / "registry.sqlite"),
        "--release-db", str(tmp_path / "release.sqlite"),
    )
    assert proc.returncode == 1
    assert "[x] release_exists" in proc.stdout


def test_cli_check_fail_exit1(tmp_path):
    """Commit 16 check 命令失败语义：无发布 → exit 1（与 enforce 一致）。"""
    proc = _run_cli(
        "check", _MAJOR, _VERSION,
        "--registry-db", str(tmp_path / "registry.sqlite"),
        "--release-db", str(tmp_path / "release.sqlite"),
    )
    assert proc.returncode == 1
    assert "未通过" in proc.stdout
