"""测试：ADE Compile Gate Enforcement（Commit 19 Step 11）。

覆盖（≥35）：Gate 矩阵（valid/missing/rolledback/superseded/缺各资产/
unapproved/hash drift → PASS/FAIL）/ Compiler 调用与产物安全（FAIL 不调用、
不生成、不覆盖、hash 不变；PASS 正常调用、正常生成）/ 上下文解析
（explicit release_id / latest / 多 major 隔离 / version 隔离）/ Audit
（COMPILE_GATE success/failure；审计失败不阻塞 compile 不改 gate 结果）/
入口（kernel compile 路径 / canonical 路径 / 无 bypass 参数）/
错误契约（KnowledgeGateError 保留完整 GateResult / gate_hash 稳定 /
同输入同结果）/ 零副作用（不 approve / publish / rollback / 不改 registry /
release status）/ 扩展（deterministic / audit history / historical release_id /
invalid release_id）。
"""

import inspect
from pathlib import Path

import pytest

from academic_copilot.kernel import CopilotKernel  # 触发 paths.install()（ADE 路径入 sys.path）
from academic_copilot.knowledge_audit.model import AuditEventType
from academic_copilot.knowledge_audit.repository import AuditRepository
from academic_copilot.knowledge_audit.service import KnowledgeAuditService
from academic_copilot.knowledge_gate.exceptions import KnowledgeGateError
from academic_copilot.knowledge_gate.model import GateResult
from academic_copilot.knowledge_pipeline.compile import (
    CompileContext,
    compile_knowledge,
    resolve_compile_context,
)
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

_FIXTURES = Path(__file__).resolve().parent / "fixtures"
_PLANS = _FIXTURES / "program"

_MAJOR = "英语(050201)"
_NURSING_MAJOR = "护理学"
_VERSION = "2023"

_REQUIRED = (
    ArtifactType.PLAN,
    ArtifactType.SEMANTIC,
    ArtifactType.SEED,
    ArtifactType.COVERAGE,
)


# ── 工具 ─────────────────────────────────────────────────


def _registry(tmp_path) -> KnowledgeRegistryRepository:
    return KnowledgeRegistryRepository(tmp_path / "registry.sqlite")


def _release_repo(tmp_path) -> KnowledgeReleaseRepository:
    return KnowledgeReleaseRepository(tmp_path / "release.sqlite")


def _audit(tmp_path) -> AuditRepository:
    return AuditRepository(tmp_path / "audit.sqlite")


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
        registry.update_status(
            compute_artifact_id(major, version, t), ArtifactStatus.APPROVED
        )


def _publish(tmp_path, major=_MAJOR, version=_VERSION):
    """登记 + 审批 + 发布 → (service, release)。"""
    _register_approved(_registry(tmp_path), major=major, version=version)
    svc = KnowledgeReleaseService(
        registry_repository=_registry(tmp_path),
        release_repository=_release_repo(tmp_path),
    )
    return svc, svc.publish_release(major, version, "教务管理员")


def _compile(
    tmp_path,
    db_path=None,
    *,
    major="",
    version="",
    release_id="",
    registry=None,
    release=None,
    audit=None,
    plans_dir=None,
):
    """compile_knowledge 快捷调用（默认 tmp 空仓库 + 英语 fixture）。"""
    return compile_knowledge(
        plans_dir=plans_dir or _PLANS,
        db_path=db_path or tmp_path / "kb.sqlite",
        major=major,
        version=version,
        release_id=release_id,
        registry_repository=registry or _registry(tmp_path),
        release_repository=release or _release_repo(tmp_path),
        audit_repository=audit,
    )


def _kernel(tmp_path, **overrides):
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


# ── 1. Gate 矩阵：compile + 各发布状态 ──────────────────


def test_compile_valid_release_passes(tmp_path):
    _publish(tmp_path)
    out = _compile(tmp_path, audit=_audit(tmp_path))
    assert out["gate"]["ok"] is True
    assert out["gate"]["release_status"] == "RELEASED"
    assert out["compiled"]["programs"] == 1  # 英语 fixture 编译成功


def test_compile_missing_release_fails(tmp_path):
    with pytest.raises(KnowledgeGateError) as exc_info:
        _compile(tmp_path)
    assert "release_exists" in exc_info.value.result.failed_checks


def test_compile_rolled_back_release_fails(tmp_path):
    svc, release = _publish(tmp_path)
    svc.rollback_release(release.release_id)
    with pytest.raises(KnowledgeGateError) as exc_info:
        _compile(tmp_path, release_id=release.release_id)
    assert "release_released" in exc_info.value.result.failed_checks


def test_compile_superseded_release_fails(tmp_path):
    svc, first = _publish(tmp_path)
    _register_approved(_registry(tmp_path))
    KnowledgeRegistryService(_registry(tmp_path)).register_artifact(
        _MAJOR, _VERSION, ArtifactType.SEED, {"type": "SEED", "content": "v2"}
    )
    _registry(tmp_path).update_status(
        compute_artifact_id(_MAJOR, _VERSION, ArtifactType.SEED),
        ArtifactStatus.APPROVED,
    )
    svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    assert _release_repo(tmp_path).get(first.release_id).status == ReleaseStatus.SUPERSEDED
    with pytest.raises(KnowledgeGateError) as exc_info:
        _compile(tmp_path, release_id=first.release_id)  # 显式指定已 superseded
    assert "release_released" in exc_info.value.result.failed_checks
    # latest（新 RELEASED）→ 编译通过
    assert _compile(tmp_path)["gate"]["ok"] is True


def test_compile_missing_plan_artifact_fails(tmp_path):
    """发布缺 PLAN → required_artifacts FAIL。"""
    _register_approved(_registry(tmp_path))
    repo = _release_repo(tmp_path)
    release = _make_release_without_type(tmp_path, ArtifactType.PLAN)
    repo.add(release)
    with pytest.raises(KnowledgeGateError) as exc_info:
        _compile(tmp_path, release_id=release.release_id)
    assert "required_artifacts" in exc_info.value.result.failed_checks


def test_compile_missing_semantic_artifact_fails(tmp_path):
    _register_approved(_registry(tmp_path))
    repo = _release_repo(tmp_path)
    release = _make_release_without_type(tmp_path, ArtifactType.SEMANTIC)
    repo.add(release)
    with pytest.raises(KnowledgeGateError) as exc_info:
        _compile(tmp_path, release_id=release.release_id)
    assert "required_artifacts" in exc_info.value.result.failed_checks


def test_compile_missing_seed_artifact_fails(tmp_path):
    _register_approved(_registry(tmp_path))
    repo = _release_repo(tmp_path)
    release = _make_release_without_type(tmp_path, ArtifactType.SEED)
    repo.add(release)
    with pytest.raises(KnowledgeGateError) as exc_info:
        _compile(tmp_path, release_id=release.release_id)
    assert "required_artifacts" in exc_info.value.result.failed_checks


def test_compile_missing_coverage_artifact_fails(tmp_path):
    _register_approved(_registry(tmp_path))
    repo = _release_repo(tmp_path)
    release = _make_release_without_type(tmp_path, ArtifactType.COVERAGE)
    repo.add(release)
    with pytest.raises(KnowledgeGateError) as exc_info:
        _compile(tmp_path, release_id=release.release_id)
    assert "required_artifacts" in exc_info.value.result.failed_checks


def _make_release_without_type(tmp_path, skipped: ArtifactType):
    """构造缺指定类型的发布（绕过 service 直接落库）。"""
    from academic_copilot.knowledge_registry.release import KnowledgeRelease

    registry = _registry(tmp_path)
    by_type = {a.artifact_type.value: a for a in registry.list_by_major(_MAJOR, _VERSION)}
    types = [t for t in _REQUIRED if t != skipped]
    return KnowledgeRelease(
        major=_MAJOR,
        version=_VERSION,
        artifact_ids=tuple(by_type[t.value].artifact_id for t in types),
        artifact_hashes={t.value: by_type[t.value].source_hash for t in types},
        released_by="教务管理员",
    )


def test_compile_unapproved_artifact_fails(tmp_path):
    registry = _registry(tmp_path)
    _register_approved(registry)
    svc = KnowledgeReleaseService(
        registry_repository=registry, release_repository=_release_repo(tmp_path)
    )
    svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    # 发布后 SEED 被改回 DRAFT → artifact_approved FAIL
    registry.update_status(
        compute_artifact_id(_MAJOR, _VERSION, ArtifactType.SEED), ArtifactStatus.DRAFT
    )
    with pytest.raises(KnowledgeGateError) as exc_info:
        _compile(tmp_path)
    assert "artifact_approved" in exc_info.value.result.failed_checks


def test_compile_artifact_hash_drift_fails(tmp_path):
    registry = _registry(tmp_path)
    _register_approved(registry)
    svc = KnowledgeReleaseService(
        registry_repository=registry, release_repository=_release_repo(tmp_path)
    )
    svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    # 发布后 SEED 内容变化 → hash drift
    KnowledgeRegistryService(registry).register_artifact(
        _MAJOR, _VERSION, ArtifactType.SEED, {"type": "SEED", "content": "drift"}
    )
    registry.update_status(
        compute_artifact_id(_MAJOR, _VERSION, ArtifactType.SEED), ArtifactStatus.APPROVED
    )
    with pytest.raises(KnowledgeGateError) as exc_info:
        _compile(tmp_path)
    assert "artifact_hash_match" in exc_info.value.result.failed_checks


# ── 2. Compiler 调用与产物安全 ──────────────────────────


def test_fail_compiler_not_called(tmp_path, monkeypatch):
    """Gate FAIL → build_projection 未被调用。"""
    import academic_copilot.knowledge_pipeline.compile as compile_mod

    calls = {"n": 0}

    def _spy(*args, **kwargs):
        calls["n"] += 1
        return {"programs": 0, "identities": 0, "artifacts": 0, "hash": ""}

    monkeypatch.setattr(compile_mod, "build_projection", _spy)
    with pytest.raises(KnowledgeGateError):
        _compile(tmp_path)
    assert calls["n"] == 0


def test_fail_artifact_not_generated(tmp_path):
    """Gate FAIL → db 产物不生成。"""
    db = tmp_path / "kb.sqlite"
    with pytest.raises(KnowledgeGateError):
        _compile(tmp_path, db)
    assert not db.exists()


def test_fail_existing_artifact_not_overwritten(tmp_path):
    """Gate FAIL → 已有产物不被覆盖（字节原样保留）。"""
    db = tmp_path / "kb.sqlite"
    db.write_bytes(b"PRE-EXISTING-KNOWLEDGE-DB")
    with pytest.raises(KnowledgeGateError):
        _compile(tmp_path, db)
    assert db.read_bytes() == b"PRE-EXISTING-KNOWLEDGE-DB"


def test_fail_existing_artifact_hash_unchanged(tmp_path):
    """Gate FAIL → 已有产物内容哈希不变（真实 sqlite 产物场景）。"""
    from knowledge.hash import projection_hash

    _publish(tmp_path)
    db = tmp_path / "kb.sqlite"
    out = _compile(tmp_path, db)
    assert out["gate"]["ok"] is True
    before = projection_hash(db)
    # 回滚 → 后续 compile FAIL → 产物保持不变
    svc = KnowledgeReleaseService(
        registry_repository=_registry(tmp_path),
        release_repository=_release_repo(tmp_path),
    )
    svc.rollback_release(out["gate"]["release_id"])
    with pytest.raises(KnowledgeGateError):
        _compile(tmp_path, db)
    assert projection_hash(db) == before


def test_pass_compiler_called(tmp_path, monkeypatch):
    """Gate PASS → build_projection 正常调用。"""
    _publish(tmp_path)
    import academic_copilot.knowledge_pipeline.compile as compile_mod

    calls = {"n": 0}

    def _spy(*args, **kwargs):
        calls["n"] += 1
        return {"programs": 1, "identities": 1, "artifacts": 1, "hash": "h" * 64}

    monkeypatch.setattr(compile_mod, "build_projection", _spy)
    out = _compile(tmp_path, audit=_audit(tmp_path))
    assert calls["n"] == 1
    assert out["compiled"]["programs"] == 1


def test_pass_artifact_generated(tmp_path):
    """Gate PASS → 产物正常生成（真实 ADE compile）。"""
    _publish(tmp_path)
    db = tmp_path / "kb.sqlite"
    out = _compile(tmp_path, db)
    assert db.exists()
    assert out["compiled"]["programs"] == 1
    assert len(out["compiled"]["hash"]) == 64


# ── 3. 上下文：release_id / latest / 隔离 ───────────────


def test_compile_explicit_release_id(tmp_path):
    _, release = _publish(tmp_path)
    out = _compile(tmp_path, release_id=release.release_id)
    assert out["gate"]["ok"] is True
    assert out["gate"]["release_id"] == release.release_id


def test_compile_invalid_release_id_fails(tmp_path):
    _publish(tmp_path)
    with pytest.raises(KnowledgeGateError) as exc_info:
        _compile(tmp_path, release_id="deadbeef00000000")
    assert "release_exists" in exc_info.value.result.failed_checks


def test_compile_uses_latest_when_no_release_id(tmp_path):
    """release_id 未传 → 校验 latest（多发布时最新 RELEASED）。"""
    svc, first = _publish(tmp_path)
    _register_approved(_registry(tmp_path))
    KnowledgeRegistryService(_registry(tmp_path)).register_artifact(
        _MAJOR, _VERSION, ArtifactType.SEED, {"type": "SEED", "content": "v2"}
    )
    _registry(tmp_path).update_status(
        compute_artifact_id(_MAJOR, _VERSION, ArtifactType.SEED),
        ArtifactStatus.APPROVED,
    )
    second = svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    out = _compile(tmp_path)
    assert out["gate"]["release_id"] == second.release_id
    assert out["gate"]["release_id"] != first.release_id


def test_compile_multiple_major_isolated(tmp_path):
    """多 major 隔离：护理已发布、英语未发布 → 各自独立。"""
    _publish(tmp_path, major=_NURSING_MAJOR, version=_VERSION)
    with pytest.raises(KnowledgeGateError):
        _compile(tmp_path)  # 英语未发布 → FAIL
    out = _compile(
        tmp_path, major=_NURSING_MAJOR, version=_VERSION
    )  # 护理已发布 → PASS
    assert out["gate"]["ok"] is True
    assert out["gate"]["major"] == _NURSING_MAJOR


def test_compile_version_isolated(tmp_path):
    """version 隔离：2023 已发布、2024 无发布 → FAIL。"""
    _publish(tmp_path, major=_MAJOR, version="2023")
    with pytest.raises(KnowledgeGateError) as exc_info:
        _compile(tmp_path, version="2024")
    assert "release_exists" in exc_info.value.result.failed_checks
    assert _compile(tmp_path, version="2023")["gate"]["ok"] is True


def test_compile_context_resolution_from_plan(tmp_path):
    """major/version 未传 → 从 plan JSON 解析。"""
    ctx = resolve_compile_context(_PLANS, tmp_path / "kb.sqlite")
    assert ctx.major == _MAJOR
    assert ctx.version == _VERSION
    assert ctx.release_id == ""


def test_compile_context_explicit_major_version(tmp_path):
    """显式 major/version → 覆盖 plan 解析。"""
    ctx = resolve_compile_context(_PLANS, tmp_path / "kb.sqlite", major="护理学", version="2024")
    assert ctx.major == "护理学"
    assert ctx.version == "2024"


def test_compile_context_requires_db_path(tmp_path):
    with pytest.raises(ValueError):
        resolve_compile_context(_PLANS, "")


def test_compile_context_missing_plans_dir_fails(tmp_path):
    with pytest.raises(KnowledgeGateError):
        resolve_compile_context(tmp_path / "no_such_dir", tmp_path / "kb.sqlite")


def test_compile_context_to_dict(tmp_path):
    ctx = resolve_compile_context(_PLANS, tmp_path / "kb.sqlite")
    d = ctx.to_dict()
    assert d["plans_dir"] == str(_PLANS)
    assert d["db_path"] == str(tmp_path / "kb.sqlite")
    assert d["major"] == _MAJOR
    assert d["version"] == _VERSION
    assert CompileContext(**d).major == _MAJOR


# ── 4. Audit：COMPILE_GATE ──────────────────────────────


def test_compile_gate_audit_success(tmp_path):
    _publish(tmp_path)
    audit = _audit(tmp_path)
    _compile(tmp_path, audit=audit)
    events = audit.list_by_type(AuditEventType.COMPILE_GATE)
    assert len(events) == 1
    event = events[0]
    assert event.success is True
    assert event.major == _MAJOR
    assert event.version == _VERSION
    assert len(event.gate_hash) == 64
    assert event.details["compile_context"]["plans_dir"] == str(_PLANS)


def test_compile_gate_audit_failure(tmp_path):
    audit = _audit(tmp_path)
    with pytest.raises(KnowledgeGateError):
        _compile(tmp_path, audit=audit)
    events = audit.list_by_type(AuditEventType.COMPILE_GATE)
    assert len(events) == 1
    event = events[0]
    assert event.success is False
    assert "release_exists" in event.details["failed_checks"]


def test_audit_failure_does_not_block_compile(tmp_path):
    """审计写入失败 → compile 照常执行（observer）。"""
    _publish(tmp_path)

    class _BrokenAudit(AuditRepository):
        def add(self, event):
            raise RuntimeError("audit db down")

    out = _compile(tmp_path, audit=_BrokenAudit(tmp_path / "audit.sqlite"))
    assert out["gate"]["ok"] is True
    assert out["compiled"]["programs"] == 1


def test_audit_failure_does_not_change_gate_result(tmp_path):
    """审计写入失败 → gate 结果不变（FAIL 仍 FAIL，错误契约不变）。"""
    class _BrokenAudit(AuditRepository):
        def add(self, event):
            raise RuntimeError("audit db down")

    with pytest.raises(KnowledgeGateError) as exc_info:
        _compile(tmp_path, audit=_BrokenAudit(tmp_path / "audit.sqlite"))
    assert exc_info.value.result.ok is False
    assert "release_exists" in exc_info.value.result.failed_checks


def test_compile_gate_audit_history(tmp_path):
    """kernel 审计视图可见 COMPILE_GATE 事件（成功 + 失败）。"""
    _publish(tmp_path)
    kernel = _kernel(tmp_path)
    db = tmp_path / "kb2.sqlite"
    kernel.compile_knowledge(db_path=str(db))  # PASS
    # 无 release 的独立仓库 compile → FAIL（kernel 构建关闭 build gate，
    # 但 compile 公开入口恒强制 Compile Gate → 仍失败）
    empty_kernel = _kernel(
        tmp_path,
        enforce_knowledge_gate=False,
        registry_db=str(tmp_path / "r_empty.sqlite"),
        release_db=str(tmp_path / "rel_empty.sqlite"),
        audit_db=str(tmp_path / "audit2.sqlite"),
    )
    with pytest.raises(KnowledgeGateError):
        empty_kernel.compile_knowledge(db_path=str(tmp_path / "kb3.sqlite"))
    view = empty_kernel.get_knowledge_audit()
    types = [e["event_type"] for e in view["events"]]
    assert "COMPILE_GATE" in types
    assert any(
        e["event_type"] == "COMPILE_GATE" and e["success"] is False
        for e in view["events"]
    )


# ── 5. 入口：kernel / canonical / 无 bypass ─────────────


def test_kernel_compile_path_pass(tmp_path):
    _publish(tmp_path)
    kernel = _kernel(tmp_path)
    out = kernel.compile_knowledge(db_path=str(tmp_path / "kb2.sqlite"))
    assert out["gate"]["ok"] is True
    assert (tmp_path / "kb2.sqlite").exists()


def test_kernel_compile_path_fail(tmp_path):
    """kernel 公开 compile 入口恒强制 Gate（无 release → FAIL）。"""
    kernel = _kernel(tmp_path, enforce_knowledge_gate=False)
    with pytest.raises(KnowledgeGateError):
        kernel.compile_knowledge(db_path=str(tmp_path / "kb2.sqlite"))
    assert not (tmp_path / "kb2.sqlite").exists()


def test_kernel_build_default_gated_compile(tmp_path):
    """kernel.build 默认路径：无 release → 编译被 gate 阻断（kb 不生成）。"""
    kb = tmp_path / "kb.sqlite"
    with pytest.raises(KnowledgeGateError):
        _kernel(tmp_path, knowledge_db=str(kb))
    assert not kb.exists()


def test_compile_boundary_has_no_bypass_param(tmp_path):
    """canonical 边界无 bypass / enforce 参数（禁止绕过）。"""
    sig = inspect.signature(compile_knowledge)
    assert "bypass" not in sig.parameters
    assert "enforce" not in sig.parameters
    assert "release_id" in sig.parameters


# ── 6. 错误契约 ─────────────────────────────────────────


def test_error_carries_full_gate_result(tmp_path):
    with pytest.raises(KnowledgeGateError) as exc_info:
        _compile(tmp_path)
    result = exc_info.value.result
    assert isinstance(result, GateResult)
    d = result.to_dict()
    for key in ("release_id", "release_status", "checks", "gate_hash", "ok"):
        assert key in d
    assert len(d["gate_hash"]) == 64
    assert d["checks"][0]["name"] == "release_exists"
    assert exc_info.value.to_dict()["code"] == "KNOWLEDGE_GATE_FAILED"


def test_gate_hash_stable_across_compiles(tmp_path):
    """同输入同 gate_hash（可回归基线）。"""
    with pytest.raises(KnowledgeGateError) as e1:
        _compile(tmp_path)
    with pytest.raises(KnowledgeGateError) as e2:
        _compile(tmp_path)
    assert e1.value.result.gate_hash == e2.value.result.gate_hash


def test_same_input_same_gate_result(tmp_path):
    """同输入 → 相同 gate result（checks / release_id 一致）。"""
    _publish(tmp_path)
    out1 = _compile(tmp_path)
    out2 = _compile(tmp_path)
    assert out1["gate"] == out2["gate"]


# ── 7. 零副作用：不自动修复 / 不自动流转 ────────────────


def test_compile_fail_no_auto_register(tmp_path):
    with pytest.raises(KnowledgeGateError):
        _compile(tmp_path)
    assert _registry(tmp_path).stats()["total_artifacts"] == 0


def test_compile_fail_no_auto_publish(tmp_path):
    with pytest.raises(KnowledgeGateError):
        _compile(tmp_path)
    assert _release_repo(tmp_path).stats()["total_releases"] == 0


def test_compile_no_auto_approve(tmp_path):
    """PASS 编译后 registry 状态不变（不自动审批新资产）。"""
    _publish(tmp_path)
    _compile(tmp_path)
    registry = _registry(tmp_path)
    artifacts = registry.list()
    assert all(a.status == ArtifactStatus.APPROVED for a in artifacts)  # 原状态保持
    assert registry.stats()["total_artifacts"] == 4  # 无新增


def test_compile_no_auto_publish_or_rollback(tmp_path):
    """PASS 编译后 release 状态不变（不自动发布/回滚）。"""
    _, release = _publish(tmp_path)
    _compile(tmp_path)
    got = _release_repo(tmp_path).get(release.release_id)
    assert got.status == ReleaseStatus.RELEASED
    assert _release_repo(tmp_path).stats()["total_releases"] == 1


def test_compile_fail_release_status_unchanged(tmp_path):
    svc, release = _publish(tmp_path)
    svc.rollback_release(release.release_id)  # ROLLED_BACK
    with pytest.raises(KnowledgeGateError):
        _compile(tmp_path, release_id=release.release_id)
    assert _release_repo(tmp_path).get(release.release_id).status == ReleaseStatus.ROLLED_BACK


# ── 8. 扩展：确定性 / 历史 / 边界 ───────────────────────


def test_compile_output_deterministic(tmp_path):
    """同输入两次编译 → 相同投影哈希（L3 deterministic）。"""
    from knowledge.hash import projection_hash

    _publish(tmp_path)
    db = tmp_path / "kb.sqlite"
    _compile(tmp_path, db)
    h1 = projection_hash(db)
    _compile(tmp_path, db)
    h2 = projection_hash(db)
    assert h1 == h2
    assert len(h1) == 64


def test_compile_historical_release_id_fails(tmp_path):
    """历史 release_id（已 SUPERSEDED）→ FAIL；当前 → PASS。"""
    svc, first = _publish(tmp_path)
    _register_approved(_registry(tmp_path))
    KnowledgeRegistryService(_registry(tmp_path)).register_artifact(
        _MAJOR, _VERSION, ArtifactType.SEED, {"type": "SEED", "content": "v2"}
    )
    _registry(tmp_path).update_status(
        compute_artifact_id(_MAJOR, _VERSION, ArtifactType.SEED),
        ArtifactStatus.APPROVED,
    )
    second = svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    with pytest.raises(KnowledgeGateError) as exc_info:
        _compile(tmp_path, release_id=first.release_id)
    assert "release_released" in exc_info.value.result.failed_checks
    assert _compile(tmp_path, release_id=second.release_id)["gate"]["ok"] is True


def test_compile_invalid_release_id_audited(tmp_path):
    """无效 release_id → COMPILE_GATE(success=False) 留痕。"""
    _publish(tmp_path)
    audit = _audit(tmp_path)
    with pytest.raises(KnowledgeGateError):
        _compile(tmp_path, release_id="cafebabe00000000", audit=audit)
    event = audit.list_by_type(AuditEventType.COMPILE_GATE)[0]
    assert event.success is False
    assert event.release_id == "cafebabe00000000"


def test_compile_audit_records_compile_context(tmp_path):
    _publish(tmp_path)
    audit = _audit(tmp_path)
    _compile(tmp_path, audit=audit, release_id="")
    event = audit.list_by_type(AuditEventType.COMPILE_GATE)[0]
    ctx = event.details["compile_context"]
    assert ctx["major"] == _MAJOR
    assert ctx["version"] == _VERSION
    assert ctx["db_path"] == str(tmp_path / "kb.sqlite")


def test_compile_audit_service_method(tmp_path):
    """record_compile_gate 直接可用（service 层）。"""
    audit = _audit(tmp_path)
    svc = KnowledgeAuditService(audit)
    result = GateResult(
        major=_MAJOR, version=_VERSION, ok=True,
        checks=({"name": "release_exists", "passed": True},),
    )
    event = svc.record_compile_gate(result, {"plans_dir": "plans"})
    assert event.event_type == AuditEventType.COMPILE_GATE
    assert event.success is True
    assert event.details["compile_context"] == {"plans_dir": "plans"}
    assert len(event.event_id) == 16
