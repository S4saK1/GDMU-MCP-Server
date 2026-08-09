"""测试：Knowledge Gate（知识编译闸门，Commit 16 Step 8）。

覆盖（≥35）：model（GateCheck / GateResult / ok 聚合 / gate_hash 确定性 /
failed_checks / 往返）/ checker 五项检查（release 存在 / RELEASED /
必需资产齐全 / 资产 APPROVED / 哈希一致，逐项通过与拒绝路径）/
raise_on_fail 异常语义 / 确定性输出 / kernel 只读视图 / MCP schema + 调用 +
缺参 / CLI（通过 0 / 未通过 1 / json）/ 英语回归 / 护理回归。
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from academic_copilot.knowledge_gate.checker import (
    KnowledgeGateChecker,
)
from academic_copilot.knowledge_gate.exceptions import (
    KnowledgeGateError,
)
from academic_copilot.knowledge_gate.model import (
    GateCheck,
    GateResult,
    compute_gate_hash,
    result_from_dict,
)
from academic_copilot.knowledge_registry.model import (
    ArtifactStatus,
    ArtifactType,
    compute_artifact_id,
)
from academic_copilot.knowledge_registry.release import (
    KnowledgeRelease,
)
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
_NURSING = _ADE / "data" / "plans" / "gdmru" / "护理学_2023_v1.json"

_MAJOR = "英语(050201)"
_VERSION = "2023"
_NURSING_MAJOR = "护理学"

_REQUIRED = (
    ArtifactType.PLAN,
    ArtifactType.SEMANTIC,
    ArtifactType.SEED,
    ArtifactType.COVERAGE,
)
_CHECK_NAMES = (
    "release_exists",
    "release_released",
    "required_artifacts",
    "artifact_approved",
    "artifact_hash_match",
)


def _registry(tmp_path) -> KnowledgeRegistryRepository:
    return KnowledgeRegistryRepository(tmp_path / "registry.sqlite")


def _release_repo(tmp_path) -> KnowledgeReleaseRepository:
    return KnowledgeReleaseRepository(tmp_path / "release.sqlite")


def _checker(tmp_path) -> KnowledgeGateChecker:
    return KnowledgeGateChecker(
        registry_repository=_registry(tmp_path),
        release_repository=_release_repo(tmp_path),
    )


def _register_approved(
    registry: KnowledgeRegistryRepository,
    major: str = _MAJOR,
    version: str = _VERSION,
    with_accuracy: bool = False,
) -> None:
    """登记必需资产并全部置为 APPROVED（可选含 ACCURACY）。"""
    svc = KnowledgeRegistryService(registry)
    types = list(_REQUIRED)
    if with_accuracy:
        types.append(ArtifactType.ACCURACY)
    for t in types:
        svc.register_artifact(
            major, version, t, {"type": t.value, "major": major, "version": version}
        )
        registry.update_status(compute_artifact_id(major, version, t), ArtifactStatus.APPROVED)


def _publish(tmp_path, major=_MAJOR, version=_VERSION, released_by="教务管理员"):
    """登记 + 审批 + 发布（返回 service 与 release）。"""
    _register_approved(_registry(tmp_path), major=major, version=version)
    svc = KnowledgeReleaseService(
        registry_repository=_registry(tmp_path),
        release_repository=_release_repo(tmp_path),
    )
    return svc, svc.publish_release(major, version, released_by)


def _make_release(artifact_types: tuple, **overrides) -> KnowledgeRelease:
    """直接构造一条发布记录（绕过 service，供必需资产缺失场景）。"""
    hashes = {t.value: f"h-{t.value}" for t in artifact_types}
    base = {
        "major": _MAJOR,
        "version": _VERSION,
        "artifact_ids": tuple(sorted(hashes)),
        "artifact_hashes": hashes,
        "released_by": "教务管理员",
    }
    base.update(overrides)
    return KnowledgeRelease(**base)


def _run_cli(*args, cwd=None):
    return subprocess.run(
        [sys.executable, str(_SCRIPT), *args],
        capture_output=True, text=True, timeout=60, cwd=cwd or str(_REPO),
    )


# ── 1. model ─────────────────────────────────────────────


def test_gate_check_to_dict():
    check = GateCheck(major=_MAJOR, version=_VERSION)
    assert check.to_dict() == {"major": _MAJOR, "version": _VERSION, "release_id": ""}
    assert GateCheck(_MAJOR, _VERSION, "rel-1").release_id == "rel-1"


def test_gate_result_defaults():
    result = GateResult()
    assert result.ok is False
    assert result.checks == ()
    assert result.release_status == ""
    assert result.failed_checks == []
    assert result.gate_hash  # 空结果也有确定性哈希


def test_gate_result_ok_all_passed():
    checks = [{"name": "a", "passed": True}, {"name": "b", "passed": True}]
    result = GateResult(major=_MAJOR, checks=checks)
    assert result.ok is True
    assert result.failed_checks == []


def test_gate_result_ok_false_on_failure():
    checks = [{"name": "a", "passed": True}, {"name": "b", "passed": False}]
    result = GateResult(major=_MAJOR, checks=checks)
    assert result.ok is False
    assert result.failed_checks == ["b"]


def test_gate_hash_deterministic():
    checks = [{"name": "a", "passed": True, "detail": "x"}]
    h1 = compute_gate_hash(_MAJOR, _VERSION, "", checks)
    h2 = compute_gate_hash(_MAJOR, _VERSION, "", checks)
    assert h1 == h2
    assert len(h1) == 64


def test_gate_hash_changes_with_input():
    checks = [{"name": "a", "passed": True, "detail": "x"}]
    assert compute_gate_hash(_MAJOR, _VERSION, "", checks) != compute_gate_hash(
        _NURSING_MAJOR, _VERSION, "", checks
    )
    assert compute_gate_hash(_MAJOR, _VERSION, "", checks) != compute_gate_hash(
        _MAJOR, _VERSION, "", [{"name": "a", "passed": False, "detail": "x"}]
    )


def test_gate_result_to_dict_deterministic():
    checks = [
        {"name": "b", "passed": True, "detail": "2"},
        {"name": "a", "passed": False, "detail": "1"},
    ]
    result = GateResult(major=_MAJOR, version=_VERSION, checks=checks)
    d1 = result.to_dict()
    d2 = result.to_dict()
    assert d1 == d2  # 无时间戳，同输入同输出
    assert [c["name"] for c in d1["checks"]] == ["a", "b"]  # 固定顺序（按 _CHECK_ORDER 外键稳定）
    assert "gate_hash" in d1


def test_gate_result_roundtrip():
    result = GateResult(
        major=_MAJOR,
        version=_VERSION,
        release_id="rel-1",
        release_status="RELEASED",
        ok=True,
        checks=(
            {"name": "release_exists", "passed": True, "detail": "ok"},
            {"name": "release_released", "passed": True, "detail": "ok"},
        ),
    )
    restored = result_from_dict(result.to_dict())
    assert restored.to_dict() == result.to_dict()
    assert restored.gate_hash == result.gate_hash


def test_gate_result_failed_checks_order():
    result = GateResult(checks=(
        {"name": "artifact_hash_match", "passed": False, "detail": "h"},
        {"name": "release_exists", "passed": True, "detail": "e"},
        {"name": "release_released", "passed": False, "detail": "s"},
    ))
    assert result.failed_checks == ["release_released", "artifact_hash_match"]


# ── 2. checker：release 存在 ─────────────────────────────


def test_gate_no_release_fails(tmp_path):
    result = _checker(tmp_path).validate_knowledge_release(_MAJOR, _VERSION)
    assert result.ok is False
    assert result.release_status == ""
    assert result.release_id == ""
    assert "release_exists" in result.failed_checks


def test_gate_latest_used_by_default(tmp_path):
    _, release = _publish(tmp_path)
    result = _checker(tmp_path).validate_knowledge_release(_MAJOR, _VERSION)
    assert result.release_id == release.release_id  # 缺省用 latest
    assert result.release_status == "RELEASED"


def test_gate_release_id_explicit(tmp_path):
    _, release = _publish(tmp_path)
    result = _checker(tmp_path).validate_knowledge_release(
        _MAJOR, _VERSION, release_id=release.release_id
    )
    assert result.ok is True
    assert result.release_id == release.release_id


def test_gate_release_id_missing(tmp_path):
    result = _checker(tmp_path).validate_knowledge_release(
        _MAJOR, _VERSION, release_id="deadbeef00000000"
    )
    assert result.ok is False
    assert "release_exists" in result.failed_checks
    assert "不存在" in result.checks[0]["detail"]


def test_gate_latest_after_supersede(tmp_path):
    """同 major 两次发布（旧被 supersede）→ 闸门检查 latest（新版本）。"""
    registry = _registry(tmp_path)
    _register_approved(registry)
    svc = KnowledgeReleaseService(
        registry_repository=registry,
        release_repository=_release_repo(tmp_path),
    )
    first = svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    KnowledgeRegistryService(registry).register_artifact(
        _MAJOR, _VERSION, ArtifactType.SEED, {"type": "SEED", "content": "v2"}
    )
    registry.update_status(
        compute_artifact_id(_MAJOR, _VERSION, ArtifactType.SEED), ArtifactStatus.APPROVED
    )
    second = svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    assert first.release_id != second.release_id

    result = _checker(tmp_path).validate_knowledge_release(_MAJOR, _VERSION)
    assert result.release_id == second.release_id  # latest = 新版本
    assert result.ok is True
    # 指定旧 release_id → release 存在但 status=SUPERSEDED → 不可消费
    old = _checker(tmp_path).validate_knowledge_release(
        _MAJOR, _VERSION, release_id=first.release_id
    )
    assert old.ok is False
    assert "release_released" in old.failed_checks
    assert old.release_status == "SUPERSEDED"


# ── 3. checker：release 状态 ─────────────────────────────


def test_gate_released_passes(tmp_path):
    _, release = _publish(tmp_path)
    result = _checker(tmp_path).validate_knowledge_release(
        _MAJOR, _VERSION, release_id=release.release_id
    )
    assert result.release_status == "RELEASED"
    check = next(c for c in result.checks if c["name"] == "release_released")
    assert check["passed"] is True


def test_gate_superseded_release_fails(tmp_path):
    _, release = _publish(tmp_path)
    repo = _release_repo(tmp_path)
    repo.supersede(release.release_id)
    result = _checker(tmp_path).validate_knowledge_release(
        _MAJOR, _VERSION, release_id=release.release_id
    )
    assert result.release_status == "SUPERSEDED"
    check = next(c for c in result.checks if c["name"] == "release_released")
    assert check["passed"] is False
    assert "仅 RELEASED 可消费" in check["detail"]


def test_gate_rolled_back_release_fails(tmp_path):
    svc, release = _publish(tmp_path)
    svc.rollback_release(release.release_id)
    result = _checker(tmp_path).validate_knowledge_release(
        _MAJOR, _VERSION, release_id=release.release_id
    )
    assert result.release_status == "ROLLED_BACK"
    assert "release_released" in result.failed_checks


# ── 4. checker：必需资产 ─────────────────────────────────


def test_gate_missing_seed_in_release(tmp_path):
    """发布缺 SEED（直接构造 release 快照）→ required_artifacts 不通过。"""
    _register_approved(_registry(tmp_path))
    repo = _release_repo(tmp_path)
    repo.add(_make_release((ArtifactType.PLAN, ArtifactType.SEMANTIC, ArtifactType.COVERAGE)))
    result = _checker(tmp_path).validate_knowledge_release(_MAJOR, _VERSION)
    assert result.ok is False
    check = next(c for c in result.checks if c["name"] == "required_artifacts")
    assert check["passed"] is False
    assert "SEED" in check["detail"]


def test_gate_missing_coverage_in_release(tmp_path):
    _register_approved(_registry(tmp_path))
    _release_repo(tmp_path).add(
        _make_release((ArtifactType.PLAN, ArtifactType.SEMANTIC, ArtifactType.SEED))
    )
    check = next(
        c
        for c in _checker(tmp_path).validate_knowledge_release(_MAJOR, _VERSION).checks
        if c["name"] == "required_artifacts"
    )
    assert check["passed"] is False
    assert "COVERAGE" in check["detail"]


def test_gate_all_required_artifacts_present(tmp_path):
    _register_approved(_registry(tmp_path))
    _release_repo(tmp_path).add(_make_release(_REQUIRED))
    check = next(
        c
        for c in _checker(tmp_path).validate_knowledge_release(_MAJOR, _VERSION).checks
        if c["name"] == "required_artifacts"
    )
    assert check["passed"] is True


# ── 5. checker：资产 APPROVED ────────────────────────────


def test_gate_artifact_not_approved(tmp_path):
    """发布后注册表资产被重置为 DRAFT → artifact_approved 不通过。"""
    registry = _registry(tmp_path)
    _register_approved(registry)
    repo = _release_repo(tmp_path)
    svc = KnowledgeReleaseService(
        registry_repository=registry, release_repository=repo
    )
    release = svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    # 重新登记（同 artifact_id）→ 状态重置为 DRAFT
    KnowledgeRegistryService(registry).register_artifact(
        _MAJOR, _VERSION, ArtifactType.SEED, {"type": "SEED", "content": "v2"}
    )
    result = _checker(tmp_path).validate_knowledge_release(
        _MAJOR, _VERSION, release_id=release.release_id
    )
    check = next(c for c in result.checks if c["name"] == "artifact_approved")
    assert check["passed"] is False
    assert "SEED" in check["detail"]


def test_gate_artifact_reviewing_fails(tmp_path):
    registry = _registry(tmp_path)
    _register_approved(registry)
    svc = KnowledgeReleaseService(
        registry_repository=registry, release_repository=_release_repo(tmp_path)
    )
    svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    registry.update_status(
        compute_artifact_id(_MAJOR, _VERSION, ArtifactType.COVERAGE),
        ArtifactStatus.REVIEWING,
    )
    result = _checker(tmp_path).validate_knowledge_release(_MAJOR, _VERSION)
    check = next(c for c in result.checks if c["name"] == "artifact_approved")
    assert check["passed"] is False
    assert "REVIEWING" in check["detail"]


def test_gate_artifact_approved_passes(tmp_path):
    _publish(tmp_path)
    check = next(
        c
        for c in _checker(tmp_path).validate_knowledge_release(_MAJOR, _VERSION).checks
        if c["name"] == "artifact_approved"
    )
    assert check["passed"] is True
    assert "全部 APPROVED" in check["detail"]


# ── 6. checker：哈希一致 ─────────────────────────────────


def test_gate_hash_mismatch_detected(tmp_path):
    """发布后资产内容被改动（source_hash 变化）→ artifact_hash_match 不通过。"""
    registry = _registry(tmp_path)
    _register_approved(registry)
    svc = KnowledgeReleaseService(
        registry_repository=registry, release_repository=_release_repo(tmp_path)
    )
    release = svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    # 重新登记 SEED（内容变化，同 artifact_id，新 source_hash）且重新审批
    KnowledgeRegistryService(registry).register_artifact(
        _MAJOR, _VERSION, ArtifactType.SEED, {"type": "SEED", "content": "v2"}
    )
    registry.update_status(
        compute_artifact_id(_MAJOR, _VERSION, ArtifactType.SEED), ArtifactStatus.APPROVED
    )
    result = _checker(tmp_path).validate_knowledge_release(
        _MAJOR, _VERSION, release_id=release.release_id
    )
    check = next(c for c in result.checks if c["name"] == "artifact_hash_match")
    assert check["passed"] is False
    assert "SEED" in check["detail"]


def test_gate_hash_match_passes(tmp_path):
    _publish(tmp_path)
    check = next(
        c
        for c in _checker(tmp_path).validate_knowledge_release(_MAJOR, _VERSION).checks
        if c["name"] == "artifact_hash_match"
    )
    assert check["passed"] is True
    assert "哈希一致" in check["detail"]


def test_gate_accuracy_included_and_hash_checked(tmp_path):
    """发布含 ACCURACY → 闸门同样校验其哈希。"""
    registry = _registry(tmp_path)
    _register_approved(registry, with_accuracy=True)
    svc = KnowledgeReleaseService(
        registry_repository=registry, release_repository=_release_repo(tmp_path)
    )
    release = svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    assert "ACCURACY" in release.artifact_hashes
    assert _checker(tmp_path).validate_knowledge_release(_MAJOR, _VERSION).ok is True

    # ACCURACY 内容变化（重新登记 + 审批）→ 哈希不匹配
    KnowledgeRegistryService(registry).register_artifact(
        _MAJOR, _VERSION, ArtifactType.ACCURACY, {"t": "accuracy-v2"}
    )
    registry.update_status(
        compute_artifact_id(_MAJOR, _VERSION, ArtifactType.ACCURACY),
        ArtifactStatus.APPROVED,
    )
    result = _checker(tmp_path).validate_knowledge_release(_MAJOR, _VERSION)
    check = next(c for c in result.checks if c["name"] == "artifact_hash_match")
    assert check["passed"] is False
    assert "ACCURACY" in check["detail"]


# ── 7. checker：聚合 / 异常语义 ──────────────────────────


def test_gate_ok_full_report(tmp_path):
    _publish(tmp_path)
    result = _checker(tmp_path).validate_knowledge_release(_MAJOR, _VERSION)
    assert result.ok is True
    assert result.release_status == "RELEASED"
    assert [c["name"] for c in result.checks] == list(_CHECK_NAMES)  # 五项固定顺序
    assert all(c["passed"] for c in result.checks)
    assert len(result.gate_hash) == 64


def test_gate_raise_on_fail(tmp_path):
    with pytest.raises(KnowledgeGateError) as exc_info:
        _checker(tmp_path).validate_knowledge_release(
            _MAJOR, _VERSION, raise_on_fail=True
        )
    assert exc_info.value.result is not None
    assert exc_info.value.result.ok is False
    err = exc_info.value.to_dict()
    assert err["code"] == "KNOWLEDGE_GATE_FAILED"
    assert "release_exists" in err["result"]["checks"][0]["name"]


def test_gate_no_raise_default(tmp_path):
    result = _checker(tmp_path).validate_knowledge_release(_MAJOR, _VERSION)
    assert result.ok is False  # 返回值语义，不抛异常


# ── 8. 确定性 ────────────────────────────────────────────


def test_gate_deterministic_output(tmp_path):
    _publish(tmp_path)
    checker = _checker(tmp_path)
    first = checker.validate_knowledge_release(_MAJOR, _VERSION)
    second = checker.validate_knowledge_release(_MAJOR, _VERSION)
    assert first.to_dict() == second.to_dict()  # 同输入同输出
    assert first.gate_hash == second.gate_hash


def test_gate_different_input_differs(tmp_path):
    _publish(tmp_path)
    a = _checker(tmp_path).validate_knowledge_release(_MAJOR, _VERSION)
    b = _checker(tmp_path).validate_knowledge_release(_MAJOR, "2024")
    assert a.gate_hash != b.gate_hash


# ── 9. kernel 只读视图 ───────────────────────────────────


def _kernel(tmp_path):
    from academic_copilot.kernel import CopilotKernel

    return CopilotKernel.build(
        plans_dir=_FIXTURES / "program",
        knowledge_db=str(tmp_path / "kb.sqlite"),
        ontology_seed=None,
        rules_json_path=None,
        state_db=str(tmp_path / "state.sqlite"),
        registry_db=str(tmp_path / "registry.sqlite"),
        release_db=str(tmp_path / "release.sqlite"),
        cj_tool=None,
        grxx_tool=None,
        enforce_knowledge_gate=False,
    )


def test_kernel_get_knowledge_gate(tmp_path):
    _publish(tmp_path)
    view = _kernel(tmp_path).get_knowledge_gate(_MAJOR, _VERSION)
    assert view["ok"] is True
    assert view["release_status"] == "RELEASED"
    assert len(view["checks"]) == 5
    assert view["gate_hash"]
    # 只读：registry / release 未被修改
    assert KnowledgeRegistryRepository(tmp_path / "registry.sqlite").stats()["total_artifacts"] == 4


def test_kernel_gate_after_rollback(tmp_path):
    svc, release = _publish(tmp_path)
    svc.rollback_release(release.release_id)
    view = _kernel(tmp_path).get_knowledge_gate(_MAJOR, _VERSION)
    assert view["ok"] is False  # 回滚后无生效发布，latest 为空
    assert "release_exists" in [c["name"] for c in view["checks"] if not c["passed"]]


# ── 10. MCP ──────────────────────────────────────────────


def test_mcp_check_gate_schema():
    from academic_copilot.mcp import ACADEMIC_TOOL_SPECS

    spec = next(
        s for s in ACADEMIC_TOOL_SPECS if s["name"] == "academic.check_knowledge_gate"
    )
    assert spec["inputSchema"]["required"] == ["major", "version"]
    assert set(spec["inputSchema"]["properties"]) == {"major", "version", "release_id"}


def test_mcp_check_gate_call():
    from academic_copilot.mcp import AcademicToolHandler

    class _FakeKernel:
        def get_knowledge_gate(self, major, version, release_id=""):
            return {
                "major": major, "version": version, "release_id": "rel-1",
                "release_status": "RELEASED", "ok": True,
                "checks": [
                    {"name": "release_exists", "passed": True, "detail": "ok"},
                    {"name": "release_released", "passed": True, "detail": "ok"},
                    {"name": "required_artifacts", "passed": True, "detail": "ok"},
                    {"name": "artifact_approved", "passed": True, "detail": "ok"},
                    {"name": "artifact_hash_match", "passed": True, "detail": "ok"},
                ],
                "gate_hash": "h" * 64,
            }

    handler = AcademicToolHandler(_FakeKernel())
    result = handler.call("academic.check_knowledge_gate", {"major": _MAJOR, "version": _VERSION})
    assert result["ok"] is True
    assert result["data"]["ok"] is True  # 闸门通过
    assert result["data"]["release_status"] == "RELEASED"
    assert len(result["data"]["checks"]) == 5


def test_mcp_check_gate_missing_args():
    from academic_copilot.mcp import AcademicToolHandler

    handler = AcademicToolHandler(object())
    result = handler.call("academic.check_knowledge_gate", {})
    assert result["ok"] is False
    assert "major/version" in result["error"]


# ── 11. CLI ──────────────────────────────────────────────


def test_cli_gate_pass(tmp_path):
    _publish(tmp_path)
    proc = _run_cli(
        "check", _MAJOR, _VERSION,
        "--registry-db", str(tmp_path / "registry.sqlite"),
        "--release-db", str(tmp_path / "release.sqlite"),
    )
    assert proc.returncode == 0, proc.stderr
    assert "通过" in proc.stdout
    assert "gate_hash=" in proc.stdout


def test_cli_gate_fail(tmp_path):
    proc = _run_cli(
        "check", _MAJOR, _VERSION,
        "--registry-db", str(tmp_path / "registry.sqlite"),
        "--release-db", str(tmp_path / "release.sqlite"),
    )
    assert proc.returncode == 1  # 未通过 → 退出 1（闸门语义）
    assert "未通过" in proc.stdout
    assert "release_exists" in proc.stdout


def test_cli_gate_json(tmp_path):
    _publish(tmp_path)
    proc = _run_cli(
        "check", _MAJOR, _VERSION, "--json",
        "--registry-db", str(tmp_path / "registry.sqlite"),
        "--release-db", str(tmp_path / "release.sqlite"),
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["ok"] is True
    assert len(data["checks"]) == 5
    assert data["gate_hash"]


def test_cli_gate_no_release(tmp_path):
    proc = _run_cli(
        "check", _MAJOR, _VERSION,
        "--registry-db", str(tmp_path / "registry.sqlite"),
        "--release-db", str(tmp_path / "release.sqlite"),
    )
    assert proc.returncode == 1
    assert "无任何发布" in proc.stdout


# ── 12. 回归（零破坏）────────────────────────────────────


def test_english_gate_regression(tmp_path):
    """英语全流程：审批 → 发布 → 闸门通过；内容改动 → 闸门拒绝。"""
    registry = _registry(tmp_path)
    _register_approved(registry)
    svc = KnowledgeReleaseService(
        registry_repository=registry, release_repository=_release_repo(tmp_path)
    )
    svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    assert _checker(tmp_path).validate_knowledge_release(_MAJOR, _VERSION).ok is True

    # 发布后 seed 内容变化 → 闸门拒绝（哈希不匹配）
    KnowledgeRegistryService(registry).register_artifact(
        _MAJOR, _VERSION, ArtifactType.SEED, {"type": "SEED", "content": "v2"}
    )
    registry.update_status(
        compute_artifact_id(_MAJOR, _VERSION, ArtifactType.SEED), ArtifactStatus.APPROVED
    )
    result = _checker(tmp_path).validate_knowledge_release(_MAJOR, _VERSION)
    assert result.ok is False
    assert "artifact_hash_match" in result.failed_checks

    # 英语方案解析零破坏
    from academic_copilot.knowledge_pipeline.parser import parse_training_program

    curriculum = parse_training_program(_ENGLISH)
    assert curriculum.major == _MAJOR
    assert curriculum.total_credits == 124.0


def test_nursing_gate_regression(tmp_path):
    """护理回归：护理发布通过闸门；方案解析零破坏。"""
    assert _NURSING.exists()
    _register_approved(_registry(tmp_path), major=_NURSING_MAJOR)
    svc = KnowledgeReleaseService(
        registry_repository=_registry(tmp_path),
        release_repository=_release_repo(tmp_path),
    )
    release = svc.publish_release(_NURSING_MAJOR, _VERSION, "教务管理员")
    result = _checker(tmp_path).validate_knowledge_release(_NURSING_MAJOR, _VERSION)
    assert result.ok is True
    assert result.release_id == release.release_id

    from academic_copilot.knowledge_pipeline.parser import parse_training_program

    curriculum = parse_training_program(_NURSING)
    assert curriculum.major == _NURSING_MAJOR
    assert curriculum.total_credits == 185.0
