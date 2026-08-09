"""测试：Registry Lifecycle Audit（Commit 20 Step 12）。

在 Commit 18/19 的 immutable knowledge audit 基础上，补齐 Registry Artifact
生命周期与 Release 生命周期的审计闭环：

- ARTIFACT_STATUS    每次**实际发生**的资产状态流转（DRAFT → REVIEWING →
                      APPROVED → DEPRECATED）落审计；details 回答
                      「哪个 Artifact 从什么状态变成了什么状态」；
- RELEASE_SUPERSEDE  每次真实 supersede（旧 RELEASED → SUPERSEDED）落审计，
                      一次 supersede = 一条事件；details 含 old/new release_id；
- RELEASE_ROLLBACK   每次真实 rollback（RELEASED → ROLLED_BACK）落审计，
                      rollback 不产生 supersede 事件。

覆盖（≥35）：A. Artifact 流转审计（状态事件 / details / source_hash /
同状态契约 / 审计失败隔离）/ B. Release supersede 审计（publish v1→v2 /
SUPERSEDED / details / 无重复事件）/ C. Release rollback 审计（ROLLED_BACK /
details / 不产生 supersede）/ D. 审计失败隔离（mock audit add 抛异常，业务
不受影响）/ E. 审计不可变（get/list / append-only / event_id 确定性 /
created_at 不参与 hash）/ F. 集成（全治理链顺序 + release_id 关联 /
rollback 分支 / kernel 只读视图 / CLI）。

本测试只读写 tmp_path 下的独立 SQLite；不触碰 ADE schema、不改变任何业务
状态机语义（审计是 observer）。
"""

import json
import subprocess
import sys
from pathlib import Path

from academic_copilot.evaluation.repository import EvaluationRepository
from academic_copilot.evaluation.service import AccuracyService
from academic_copilot.kernel import CopilotKernel  # 触发 paths.install()（ADE 路径入 sys.path）
from academic_copilot.knowledge_audit.model import (
    AuditEvent,
    AuditEventType,
    compute_event_id,
)
from academic_copilot.knowledge_audit.repository import AuditRepository
from academic_copilot.knowledge_audit.service import KnowledgeAuditService
from academic_copilot.knowledge_gate.enforcer import KnowledgeGateEnforcer
from academic_copilot.knowledge_pipeline.compile import compile_knowledge
from academic_copilot.knowledge_registry.model import (
    ArtifactStatus,
    ArtifactType,
    compute_artifact_id,
)
from academic_copilot.knowledge_registry.release import (
    KnowledgeRelease,
    ReleaseStatus,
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
_SCRIPT = _REPO / "scripts" / "knowledge_audit.py"
_FIXTURES = Path(__file__).resolve().parent / "fixtures"
_PLANS = _FIXTURES / "program"

_MAJOR = "英语(050201)"
_VERSION = "2023"
_RELEASER = "教务管理员"

_REQUIRED = (
    ArtifactType.PLAN,
    ArtifactType.SEMANTIC,
    ArtifactType.SEED,
    ArtifactType.COVERAGE,
)


class _BrokenAuditRepository(AuditRepository):
    """add() 恒抛异常——模拟审计库故障（observer 隔离测试）。"""

    def add(self, event) -> None:  # 有意覆盖为故障
        raise RuntimeError("audit db unavailable")


# ── 工具 ─────────────────────────────────────────────────


def _audit(tmp_path) -> AuditRepository:
    return AuditRepository(tmp_path / "audit.sqlite")


def _audit_svc(audit: AuditRepository | None) -> KnowledgeAuditService | None:
    """AuditRepository → KnowledgeAuditService（None 保持 None = 不记录）。"""
    return KnowledgeAuditService(audit) if audit is not None else None


def _audit_service(tmp_path) -> KnowledgeAuditService:
    """tmp 目录共享审计库（tmp_path/audit.sqlite）的只读查询服务。"""
    return KnowledgeAuditService(_audit(tmp_path))


def _registry(tmp_path) -> KnowledgeRegistryRepository:
    return KnowledgeRegistryRepository(tmp_path / "registry.sqlite")


def _release_repo(tmp_path) -> KnowledgeReleaseRepository:
    return KnowledgeReleaseRepository(tmp_path / "release.sqlite")


def _registry_service(tmp_path, audit=None) -> KnowledgeRegistryService:
    """带审计观察者的 registry service（Commit 20：ARTIFACT_STATUS 接入点）。"""
    return KnowledgeRegistryService(
        repository=_registry(tmp_path),
        audit_service=_audit_svc(audit),
    )


def _release_service(tmp_path, audit=None) -> KnowledgeReleaseService:
    """带审计观察者的 release service（RELEASE_PUBLISH / SUPERSEDE / ROLLBACK）。"""
    return KnowledgeReleaseService(
        registry_repository=_registry(tmp_path),
        release_repository=_release_repo(tmp_path),
        audit_service=_audit_svc(audit),
    )


def _enforcer(tmp_path, audit=None) -> KnowledgeGateEnforcer:
    return KnowledgeGateEnforcer(
        registry_repository=_registry(tmp_path),
        release_repository=_release_repo(tmp_path),
        audit_service=_audit_svc(audit),
    )


def _register_one(
    svc: KnowledgeRegistryService,
    t: ArtifactType,
    major: str = _MAJOR,
    version: str = _VERSION,
    content: dict | None = None,
):
    """登记一条 DRAFT 资产（默认内容确定性构造）。"""
    return svc.register_artifact(
        major,
        version,
        t,
        content
        or {"type": t.value, "major": major, "version": version},
    )


def _approve_all(svc: KnowledgeRegistryService, major=_MAJOR, version=_VERSION) -> None:
    """必需资产全部置 APPROVED（走 service 层 → ARTIFACT_STATUS 审计）。"""
    for t in _REQUIRED:
        svc.update_status(compute_artifact_id(major, version, t), ArtifactStatus.APPROVED)


def _register_approved_all(tmp_path, audit=None) -> None:
    """登记 + 审批全部必需资产（产生 4 条 ARTIFACT_STATUS：DRAFT → APPROVED）。"""
    svc = _registry_service(tmp_path, audit)
    for t in _REQUIRED:
        _register_one(svc, t)
    _approve_all(svc)


def _publish_v1(tmp_path, audit=None) -> KnowledgeRelease:
    """首个发布：登记审批 + publish → RELEASE_PUBLISH（无 supersede）。"""
    _register_approved_all(tmp_path, audit)
    return _release_service(tmp_path, audit).publish_release(
        _MAJOR, _VERSION, _RELEASER
    )


def _publish_v2(tmp_path, audit=None) -> KnowledgeRelease:
    """内容变化的第二版发布：SEED 内容变化 → 新 release_id，supersede v1。

    产生：1× ARTIFACT_STATUS（SEED DRAFT → APPROVED）+ 1× RELEASE_PUBLISH（v2）
    + 1× RELEASE_SUPERSEDE（v1 被 v2 替代）。
    """
    svc = _registry_service(tmp_path, audit)
    _register_one(
        svc,
        ArtifactType.SEED,
        content={"type": "SEED", "major": _MAJOR, "version": _VERSION, "content": "v2"},
    )
    svc.update_status(
        compute_artifact_id(_MAJOR, _VERSION, ArtifactType.SEED), ArtifactStatus.APPROVED
    )
    return _release_service(tmp_path, audit).publish_release(_MAJOR, _VERSION, _RELEASER)


def _types(events) -> list[str]:
    return [e.event_type.value for e in events]


def _run_cli(*args):
    return subprocess.run(
        [sys.executable, str(_SCRIPT), *args],
        capture_output=True,
        text=True,
        timeout=120,
    )


# ═══ A. Artifact 流转审计 ═══════════════════════════════


def test_artifact_draft_to_reviewing_produces_event(tmp_path):
    """DRAFT → REVIEWING 产生一条 ARTIFACT_STATUS（success=True）。"""
    audit = _audit(tmp_path)
    svc = _registry_service(tmp_path, audit)
    artifact = _register_one(svc, ArtifactType.SEED)
    assert svc.update_status(artifact.artifact_id, ArtifactStatus.REVIEWING) is True
    events = audit.list_by_type(AuditEventType.ARTIFACT_STATUS)
    assert len(events) == 1
    event = events[0]
    assert event.success is True
    assert event.major == _MAJOR
    assert event.version == _VERSION
    assert event.details["old_status"] == "DRAFT"
    assert event.details["new_status"] == "REVIEWING"


def test_artifact_reviewing_to_approved_produces_event(tmp_path):
    """REVIEWING → APPROVED 产生 ARTIFACT_STATUS，且前序 DRAFT → REVIEWING 也在。"""
    audit = _audit(tmp_path)
    svc = _registry_service(tmp_path, audit)
    artifact = _register_one(svc, ArtifactType.PLAN)
    svc.update_status(artifact.artifact_id, ArtifactStatus.REVIEWING)
    svc.update_status(artifact.artifact_id, ArtifactStatus.APPROVED)
    events = audit.list_by_type(AuditEventType.ARTIFACT_STATUS)
    assert len(events) == 2
    assert events[-1].details["old_status"] == "REVIEWING"
    assert events[-1].details["new_status"] == "APPROVED"


def test_artifact_approved_to_deprecated_produces_event(tmp_path):
    """APPROVED → DEPRECATED 产生 ARTIFACT_STATUS（全链 DRAFT→…→DEPRECATED）。"""
    audit = _audit(tmp_path)
    svc = _registry_service(tmp_path, audit)
    artifact = _register_one(svc, ArtifactType.COVERAGE)
    svc.update_status(artifact.artifact_id, ArtifactStatus.REVIEWING)
    svc.update_status(artifact.artifact_id, ArtifactStatus.APPROVED)
    svc.update_status(artifact.artifact_id, ArtifactStatus.DEPRECATED)
    events = audit.list_by_type(AuditEventType.ARTIFACT_STATUS)
    assert _types(events) == ["ARTIFACT_STATUS"] * 3
    assert events[-1].details["old_status"] == "APPROVED"
    assert events[-1].details["new_status"] == "DEPRECATED"
    assert svc._repository.get(artifact.artifact_id).status == ArtifactStatus.DEPRECATED


def test_artifact_details_old_new_status(tmp_path):
    """details 回答「哪个 Artifact 从什么状态变成了什么状态」。"""
    audit = _audit(tmp_path)
    svc = _registry_service(tmp_path, audit)
    artifact = _register_one(svc, ArtifactType.SEED)
    svc.update_status(artifact.artifact_id, ArtifactStatus.APPROVED)
    event = audit.list_by_type(AuditEventType.ARTIFACT_STATUS)[0]
    assert event.details["old_status"] == "DRAFT"
    assert event.details["new_status"] == "APPROVED"


def test_artifact_details_artifact_id(tmp_path):
    """details 包含完整 artifact_id（16 hex 确定性标识）。"""
    audit = _audit(tmp_path)
    svc = _registry_service(tmp_path, audit)
    artifact = _register_one(svc, ArtifactType.SEED)
    svc.update_status(artifact.artifact_id, ArtifactStatus.APPROVED)
    event = audit.list_by_type(AuditEventType.ARTIFACT_STATUS)[0]
    assert event.details["artifact_id"] == artifact.artifact_id
    assert len(artifact.artifact_id) == 16


def test_artifact_details_artifact_type(tmp_path):
    """details 包含 artifact_type（PLAN / SEMANTIC / SEED / COVERAGE / ACCURACY）。"""
    audit = _audit(tmp_path)
    svc = _registry_service(tmp_path, audit)
    for t in (ArtifactType.PLAN, ArtifactType.ACCURACY):
        artifact = _register_one(svc, t)
        svc.update_status(artifact.artifact_id, ArtifactStatus.APPROVED)
    types = {e.details["artifact_type"] for e in audit.list_by_type(AuditEventType.ARTIFACT_STATUS)}
    assert types == {"PLAN", "ACCURACY"}


def test_artifact_details_source_hash(tmp_path):
    """details.source_hash 与登记的产物内容哈希一致。"""
    audit = _audit(tmp_path)
    svc = _registry_service(tmp_path, audit)
    artifact = _register_one(
        svc, ArtifactType.SEED, content={"type": "SEED", "major": _MAJOR, "version": _VERSION}
    )
    svc.update_status(artifact.artifact_id, ArtifactStatus.APPROVED)
    event = audit.list_by_type(AuditEventType.ARTIFACT_STATUS)[0]
    assert event.details["source_hash"] == artifact.source_hash
    assert len(artifact.source_hash) == 64  # sha256 hex


def test_artifact_same_status_idempotent_no_event(tmp_path):
    """重复相同状态：状态机契约不变（幂等返回 True），不产生重复审计事件。"""
    audit = _audit(tmp_path)
    svc = _registry_service(tmp_path, audit)
    artifact = _register_one(svc, ArtifactType.SEED)
    assert svc.update_status(artifact.artifact_id, ArtifactStatus.APPROVED) is True
    # 同状态重复调用 → 契约保持（返回 True，状态不变）
    assert svc.update_status(artifact.artifact_id, ArtifactStatus.APPROVED) is True
    assert svc._repository.get(artifact.artifact_id).status == ArtifactStatus.APPROVED
    # 非状态变化 → 无新审计事件
    assert len(audit.list_by_type(AuditEventType.ARTIFACT_STATUS)) == 1


def test_artifact_update_nonexistent_no_event(tmp_path):
    """不存在资产：update_status 返回 False（契约），无审计事件。"""
    audit = _audit(tmp_path)
    svc = _registry_service(tmp_path, audit)
    assert svc.update_status("deadbeef00000000", ArtifactStatus.APPROVED) is False
    assert len(audit.list_by_type(AuditEventType.ARTIFACT_STATUS)) == 0


def test_artifact_audit_failure_does_not_block_status(tmp_path):
    """审计写入失败（mock add 抛异常）→ 状态变更仍成功（observer 隔离）。"""
    audit = _BrokenAuditRepository(tmp_path / "audit.sqlite")
    svc = _registry_service(tmp_path, audit)
    artifact = _register_one(svc, ArtifactType.SEED)
    # 不抛异常，返回契约不变
    assert svc.update_status(artifact.artifact_id, ArtifactStatus.APPROVED) is True
    assert svc._repository.get(artifact.artifact_id).status == ArtifactStatus.APPROVED


# ═══ B. Release supersede 审计 ══════════════════════════


def test_publish_v1_records_release_publish(tmp_path):
    """首次发布产生 RELEASE_PUBLISH；无 supersede（无旧版本）。"""
    audit = _audit(tmp_path)
    v1 = _publish_v1(tmp_path, audit)
    events = _audit_service(tmp_path).get_history(major=_MAJOR)
    assert v1.status == ReleaseStatus.RELEASED
    assert events[-1].event_type == AuditEventType.RELEASE_PUBLISH
    assert events[-1].release_id == v1.release_id
    assert len([e for e in events if e.event_type == AuditEventType.RELEASE_SUPERSEDE]) == 0


def test_publish_v2_records_second_publish(tmp_path):
    """第二版发布再产生一条 RELEASE_PUBLISH（新 release_id）。"""
    audit = _audit(tmp_path)
    v1 = _publish_v1(tmp_path, audit)
    v2 = _publish_v2(tmp_path, audit)
    assert v1.release_id != v2.release_id
    publishes = [
        e for e in _audit_service(tmp_path).get_history(major=_MAJOR)
        if e.event_type == AuditEventType.RELEASE_PUBLISH
    ]
    assert len(publishes) == 2
    assert {e.release_id for e in publishes} == {v1.release_id, v2.release_id}


def test_publish_v2_supersedes_v1_status(tmp_path):
    """v2 发布后 v1 状态变为 SUPERSEDED（状态机语义未变）。"""
    audit = _audit(tmp_path)
    v1 = _publish_v1(tmp_path, audit)
    _publish_v2(tmp_path, audit)
    assert _release_repo(tmp_path).get(v1.release_id).status == ReleaseStatus.SUPERSEDED


def test_supersede_event_recorded(tmp_path):
    """supersede 产生 RELEASE_SUPERSEDE 审计事件（success=True）。"""
    audit = _audit(tmp_path)
    _publish_v1(tmp_path, audit)
    _publish_v2(tmp_path, audit)
    events = [
        e for e in _audit_service(tmp_path).get_history(major=_MAJOR)
        if e.event_type == AuditEventType.RELEASE_SUPERSEDE
    ]
    assert len(events) == 1
    assert events[0].success is True
    assert events[0].major == _MAJOR


def test_supersede_details_old_release_id(tmp_path):
    """details.old_release_id = 被替代的旧发布完整 ID（非截断）。"""
    audit = _audit(tmp_path)
    v1 = _publish_v1(tmp_path, audit)
    _publish_v2(tmp_path, audit)
    event = next(
        e for e in _audit_service(tmp_path).get_history(major=_MAJOR)
        if e.event_type == AuditEventType.RELEASE_SUPERSEDE
    )
    assert event.details["old_release_id"] == v1.release_id
    assert len(v1.release_id) == 16  # 真实完整 ID


def test_supersede_details_new_release_id(tmp_path):
    """details.new_release_id = 新发布的完整 ID。"""
    audit = _audit(tmp_path)
    _publish_v1(tmp_path, audit)
    v2 = _publish_v2(tmp_path, audit)
    event = next(
        e for e in _audit_service(tmp_path).get_history(major=_MAJOR)
        if e.event_type == AuditEventType.RELEASE_SUPERSEDE
    )
    assert event.details["new_release_id"] == v2.release_id


def test_supersede_details_statuses_correct(tmp_path):
    """details 与主字段：old=RELEASED / new=SUPERSEDED；主字段 release_id=旧发布。"""
    audit = _audit(tmp_path)
    v1 = _publish_v1(tmp_path, audit)
    _publish_v2(tmp_path, audit)
    event = next(
        e for e in _audit_service(tmp_path).get_history(major=_MAJOR)
        if e.event_type == AuditEventType.RELEASE_SUPERSEDE
    )
    assert event.details["old_status"] == "RELEASED"
    assert event.details["new_status"] == "SUPERSEDED"
    assert event.details["major"] == _MAJOR
    assert event.details["version"] == _VERSION
    # 主字段 release_id = 状态发生者（旧发布）
    assert event.release_id == v1.release_id


def test_supersede_single_event_no_duplicate(tmp_path):
    """一次真实 supersede = 恰好一条 RELEASE_SUPERSEDE（service 与 repository 不重复接线）。"""
    audit = _audit(tmp_path)
    _publish_v1(tmp_path, audit)
    _publish_v2(tmp_path, audit)
    supersede = [
        e for e in _audit_service(tmp_path).get_history(major=_MAJOR)
        if e.event_type == AuditEventType.RELEASE_SUPERSEDE
    ]
    assert len(supersede) == 1
    # 且只替换了 v1（v2 保持 RELEASED）
    assert len([e for e in _release_repo(tmp_path).list_by_major(_MAJOR)
                if e.status == ReleaseStatus.SUPERSEDED]) == 1


# ═══ C. Release rollback 审计 ═══════════════════════════


def test_rollback_publish_release_first(tmp_path):
    """前置：发布一条 release（RELEASED）。"""
    audit = _audit(tmp_path)
    rel = _publish_v1(tmp_path, audit)
    assert _release_repo(tmp_path).get(rel.release_id).status == ReleaseStatus.RELEASED


def test_rollback_executes(tmp_path):
    """回滚执行：service 返回 ROLLED_BACK 记录。"""
    audit = _audit(tmp_path)
    rel = _publish_v1(tmp_path, audit)
    svc = _release_service(tmp_path, audit)
    rolled = svc.rollback_release(rel.release_id)
    assert rolled is not None
    assert rolled.release_id == rel.release_id


def test_rollback_status_rolled_back(tmp_path):
    """回滚后状态变为 ROLLED_BACK（状态机语义未变）。"""
    audit = _audit(tmp_path)
    rel = _publish_v1(tmp_path, audit)
    svc = _release_service(tmp_path, audit)
    rolled = svc.rollback_release(rel.release_id)
    assert rolled.status == ReleaseStatus.ROLLED_BACK
    assert svc.latest(major=_MAJOR) is None  # 已回滚不生效


def test_rollback_event_recorded(tmp_path):
    """回滚产生 RELEASE_ROLLBACK 审计事件（success=True）。"""
    audit = _audit(tmp_path)
    rel = _publish_v1(tmp_path, audit)
    _release_service(tmp_path, audit).rollback_release(rel.release_id)
    events = [
        e for e in _audit_service(tmp_path).get_history(major=_MAJOR)
        if e.event_type == AuditEventType.RELEASE_ROLLBACK
    ]
    assert len(events) == 1
    assert events[0].success is True


def test_rollback_details_release_id(tmp_path):
    """details.release_id = 被回滚发布完整 ID（主字段亦关联）。"""
    audit = _audit(tmp_path)
    rel = _publish_v1(tmp_path, audit)
    _release_service(tmp_path, audit).rollback_release(rel.release_id)
    event = next(
        e for e in _audit_service(tmp_path).get_history(major=_MAJOR)
        if e.event_type == AuditEventType.RELEASE_ROLLBACK
    )
    assert event.details["release_id"] == rel.release_id
    assert event.release_id == rel.release_id


def test_rollback_details_statuses_correct(tmp_path):
    """details：old=RELEASED / new=ROLLED_BACK。"""
    audit = _audit(tmp_path)
    rel = _publish_v1(tmp_path, audit)
    _release_service(tmp_path, audit).rollback_release(rel.release_id)
    event = next(
        e for e in _audit_service(tmp_path).get_history(major=_MAJOR)
        if e.event_type == AuditEventType.RELEASE_ROLLBACK
    )
    assert event.details["old_status"] == "RELEASED"
    assert event.details["new_status"] == "ROLLED_BACK"


def test_rollback_no_supersede_event(tmp_path):
    """回滚不触发 supersede：无 RELEASE_SUPERSEDE 事件。"""
    audit = _audit(tmp_path)
    rel = _publish_v1(tmp_path, audit)
    _release_service(tmp_path, audit).rollback_release(rel.release_id)
    types = set(_types(_audit_service(tmp_path).get_history(major=_MAJOR)))
    assert AuditEventType.RELEASE_SUPERSEDE.value not in types
    assert AuditEventType.RELEASE_ROLLBACK.value in types
    # 重复回滚幂等：不再产生新 ROLLBACK 事件
    _release_service(tmp_path, audit).rollback_release(rel.release_id)
    rollbacks = [
        e for e in _audit_service(tmp_path).get_history(major=_MAJOR)
        if e.event_type == AuditEventType.RELEASE_ROLLBACK
    ]
    assert len(rollbacks) == 1


# ═══ D. 审计失败隔离 ════════════════════════════════════


def test_audit_failure_artifact_status_still_changes(tmp_path):
    """mock audit.add 抛异常：artifact 状态变更仍成功。"""
    audit = _BrokenAuditRepository(tmp_path / "audit.sqlite")
    svc = _registry_service(tmp_path, audit)
    artifact = _register_one(svc, ArtifactType.PLAN)
    assert svc.update_status(artifact.artifact_id, ArtifactStatus.APPROVED) is True
    assert svc._repository.get(artifact.artifact_id).status == ArtifactStatus.APPROVED


def test_audit_failure_release_publish_still_succeeds(tmp_path):
    """mock audit.add 抛异常：release publish 仍成功（RELEASE_PUBLISH 落账失败被吞）。"""
    audit = _BrokenAuditRepository(tmp_path / "audit.sqlite")
    _register_approved_all(tmp_path, audit)
    rel = _release_service(tmp_path, audit).publish_release(_MAJOR, _VERSION, _RELEASER)
    assert rel.status == ReleaseStatus.RELEASED
    assert _release_repo(tmp_path).get(rel.release_id).status == ReleaseStatus.RELEASED


def test_audit_failure_release_rollback_still_succeeds(tmp_path):
    """mock audit.add 抛异常：release rollback 仍成功（ROLLBACK 落账失败被吞）。"""
    audit = _BrokenAuditRepository(tmp_path / "audit.sqlite")
    rel = _publish_v1(tmp_path, audit)
    rolled = _release_service(tmp_path, audit).rollback_release(rel.release_id)
    assert rolled.status == ReleaseStatus.ROLLED_BACK


def test_audit_failure_release_supersede_still_succeeds(tmp_path):
    """mock audit.add 抛异常：publish v2 仍成功且 v1 仍被 SUPERSEDED（落账失败被吞）。"""
    audit = _BrokenAuditRepository(tmp_path / "audit.sqlite")
    v1 = _publish_v1(tmp_path, audit)
    v2 = _publish_v2(tmp_path, audit)
    assert v2.status == ReleaseStatus.RELEASED
    assert _release_repo(tmp_path).get(v1.release_id).status == ReleaseStatus.SUPERSEDED


# ═══ E. 审计不可变 ═══════════════════════════════════════


def test_new_events_gettable_and_listable(tmp_path):
    """新事件类型可 get（event_id）与 list（按类型过滤）。"""
    audit = _audit(tmp_path)
    _publish_v1(tmp_path, audit)
    _publish_v2(tmp_path, audit)
    svc = _audit_service(tmp_path)
    supersede = svc.get_history(event_type=AuditEventType.RELEASE_SUPERSEDE)
    assert len(supersede) == 1
    by_id = audit.get(supersede[0].event_id)
    assert by_id is not None
    assert by_id.event_type == AuditEventType.RELEASE_SUPERSEDE
    assert audit.list_by_type(AuditEventType.ARTIFACT_STATUS)
    assert audit.list_by_release(supersede[0].release_id)


def test_append_only_contract_unchanged(tmp_path):
    """AuditRepository 仍只有 add（无 update / delete）——append-only 契约不变。"""
    repo = _audit(tmp_path)
    public = {m for m in dir(repo) if not m.startswith("_")}
    assert "update" not in public
    assert "delete" not in public
    assert "add" in public
    # add 恒 INSERT：同 event_id 重复 → 多条记录（不可变日志）
    event = AuditEvent(
        event_type=AuditEventType.ARTIFACT_STATUS, major=_MAJOR, version=_VERSION,
        success=True,
    )
    repo.add(event)
    repo.add(event)
    assert len(repo.list(event_type=AuditEventType.ARTIFACT_STATUS)) == 2


def test_event_id_deterministic_for_new_types(tmp_path):
    """新事件类型 event_id 确定性：同输入同标识；类型不同 → 标识不同。"""
    a = compute_event_id(AuditEventType.ARTIFACT_STATUS, _MAJOR, _VERSION, "", "", True)
    b = compute_event_id(AuditEventType.ARTIFACT_STATUS, _MAJOR, _VERSION, "", "", True)
    assert a == b
    c = compute_event_id(
        AuditEventType.RELEASE_SUPERSEDE, _MAJOR, _VERSION, "rel-old", "", True
    )
    d = compute_event_id(
        AuditEventType.RELEASE_SUPERSEDE, _MAJOR, _VERSION, "rel-old", "", True
    )
    assert c == d
    e = compute_event_id(
        AuditEventType.RELEASE_ROLLBACK, _MAJOR, _VERSION, "rel-old", "", True
    )
    assert len({a, c, e}) == 3  # 三种事件互不相同
    # 既有规则未变：GATE_CHECK 仍按原六元组哈希
    g = compute_event_id(AuditEventType.GATE_CHECK, _MAJOR, _VERSION, "", "g" * 64, True)
    assert len(g) == 16


def test_created_at_not_in_event_id(tmp_path):
    """created_at 不参与 event_id：同字段不同时间 → 同一标识。"""
    a = AuditEvent(
        event_type=AuditEventType.ARTIFACT_STATUS, major=_MAJOR, version=_VERSION,
        success=True, created_at="2025-01-01T00:00:00+00:00",
    )
    b = AuditEvent(
        event_type=AuditEventType.ARTIFACT_STATUS, major=_MAJOR, version=_VERSION,
        success=True, created_at="2025-06-06T06:06:06+00:00",
    )
    assert a.event_id == b.event_id
    # details JSON 可序列化（审计落库约束：无时间字段参与 hash、无敏感数据）
    payload = json.dumps(
        AuditEvent(
            event_type=AuditEventType.RELEASE_SUPERSEDE,
            major=_MAJOR,
            version=_VERSION,
            release_id="rel-old",
            success=True,
            details={"old_release_id": "rel-old", "new_release_id": "rel-new"},
        ).to_dict(),
        ensure_ascii=False,
    )
    assert "rel-old" in payload


# ═══ F. 集成 ═════════════════════════════════════════════


def test_integration_full_governance_chain(tmp_path):
    """全治理链：ARTIFACT_STATUS → RELEASE_PUBLISH → RELEASE_SUPERSEDE →
    GATE_CHECK → COMPILE_GATE → ACCURACY_EVALUATION（事件顺序 + release_id 关联）。"""
    audit = _audit(tmp_path)
    svc = _audit_service(tmp_path)

    _register_approved_all(tmp_path, audit)          # 4× ARTIFACT_STATUS
    v1 = _publish_v1(tmp_path, audit)                 # RELEASE_PUBLISH v1
    v2 = _publish_v2(tmp_path, audit)                 # ARTIFACT_STATUS + RELEASE_PUBLISH v2 + RELEASE_SUPERSEDE v1
    _enforcer(tmp_path, audit).enforce(_MAJOR, _VERSION, release_id=v2.release_id)
    compile_knowledge(
        plans_dir=str(_PLANS),
        db_path=str(tmp_path / "kb.sqlite"),
        major=_MAJOR,
        version=_VERSION,
        release_id=v2.release_id,
        registry_repository=_registry(tmp_path),
        release_repository=_release_repo(tmp_path),
        audit_repository=audit,
    )
    AccuracyService(
        EvaluationRepository(tmp_path / "eval.sqlite"),
        audit_repository=audit,
    ).evaluate(release_id=v2.release_id)

    events = svc.get_history(major=_MAJOR, version=_VERSION)
    seq = _types(events)
    # 事件顺序（occurrence order = 治理生命周期；ACCURACY 按既有设计无 major，
    # 顺序在全量 history 中单独验证）
    assert seq.index("ARTIFACT_STATUS") < seq.index("RELEASE_PUBLISH")
    assert seq.index("RELEASE_PUBLISH") < seq.index("RELEASE_SUPERSEDE")
    assert seq.index("RELEASE_SUPERSEDE") < seq.index("GATE_CHECK")
    assert seq.index("GATE_CHECK") < seq.index("COMPILE_GATE")
    # release_id 关联：supersede 主字段 = v1（被替代者），details 含 v2
    supersede = next(e for e in events if e.event_type == AuditEventType.RELEASE_SUPERSEDE)
    assert supersede.release_id == v1.release_id
    assert supersede.details["new_release_id"] == v2.release_id
    # gate / compile 关联 v2
    gate = [e for e in events if e.event_type == AuditEventType.GATE_CHECK][-1]
    assert gate.release_id == v2.release_id
    compile_event = [e for e in events if e.event_type == AuditEventType.COMPILE_GATE][-1]
    assert compile_event.release_id == v2.release_id
    # ACCURACY_EVALUATION（无 major/version，既有设计）——全量顺序 + release_id 关联
    all_seq = _types(svc.get_history())
    assert all_seq.index("COMPILE_GATE") < all_seq.index("ACCURACY_EVALUATION")
    accuracy = audit.list_by_type(AuditEventType.ACCURACY_EVALUATION)[-1]
    assert accuracy.release_id == v2.release_id


def test_integration_rollback_branch(tmp_path):
    """rollback 分支：RELEASE_PUBLISH → RELEASE_ROLLBACK；无 supersede。"""
    audit = _audit(tmp_path)
    svc = _audit_service(tmp_path)
    _register_approved_all(tmp_path, audit)
    rel = _release_service(tmp_path, audit).publish_release(_MAJOR, _VERSION, _RELEASER)
    rolled = _release_service(tmp_path, audit).rollback_release(rel.release_id)
    assert rolled.status == ReleaseStatus.ROLLED_BACK

    events = svc.get_history(major=_MAJOR, version=_VERSION)
    seq = _types(events)
    assert seq.count("RELEASE_PUBLISH") == 1
    assert seq.count("RELEASE_ROLLBACK") == 1
    assert seq.index("RELEASE_PUBLISH") < seq.index("RELEASE_ROLLBACK")
    assert "RELEASE_SUPERSEDE" not in seq
    rollback_event = next(e for e in events if e.event_type == AuditEventType.RELEASE_ROLLBACK)
    assert rollback_event.release_id == rel.release_id


def test_integration_kernel_view_sees_new_event_types(tmp_path):
    """kernel.get_knowledge_audit（只读视图）自然展示新事件类型，无需 kernel 改动。"""
    audit = _audit(tmp_path)
    _publish_v1(tmp_path, audit)
    _publish_v2(tmp_path, audit)
    kernel = CopilotKernel(
        application=None,
        state_repo=None,
        cj_source=None,
        grxx_source=None,
        audit_repo=audit,
    )
    view = kernel.get_knowledge_audit(major=_MAJOR, version=_VERSION)
    types = {e["event_type"] for e in view["events"]}
    assert "ARTIFACT_STATUS" in types
    assert "RELEASE_PUBLISH" in types
    assert "RELEASE_SUPERSEDE" in types


def test_integration_cli_sees_new_event_types(tmp_path):
    """CLI list/stats 自然看到新事件类型（--type 过滤 + by_type 统计）。"""
    audit = _audit(tmp_path)
    _publish_v1(tmp_path, audit)
    _publish_v2(tmp_path, audit)
    db = str(tmp_path / "audit.sqlite")

    proc = _run_cli("list", "--type", "ARTIFACT_STATUS", "--db", db, "--json")
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["events"]
    assert all(e["event_type"] == "ARTIFACT_STATUS" for e in data["events"])

    proc2 = _run_cli("list", "--type", "RELEASE_SUPERSEDE", "--db", db, "--json")
    assert proc2.returncode == 0, proc2.stderr
    data2 = json.loads(proc2.stdout)
    assert len(data2["events"]) == 1

    proc3 = _run_cli("stats", "--db", db, "--json")
    assert proc3.returncode == 0, proc3.stderr
    data3 = json.loads(proc3.stdout)
    assert data3["by_type"]["ARTIFACT_STATUS"] >= 4
    assert data3["by_type"]["RELEASE_SUPERSEDE"] == 1


def test_integration_release_id_correlation_events(tmp_path):
    """按 release 过滤能回溯完整发布生命周期（publish + supersede 同 release_id）。"""
    audit = _audit(tmp_path)
    v1 = _publish_v1(tmp_path, audit)
    v2 = _publish_v2(tmp_path, audit)
    svc = _audit_service(tmp_path)
    # v1 的历史：RELEASE_PUBLISH(v1) + RELEASE_SUPERSEDE(v1 被替代)
    v1_events = svc.get_history(release_id=v1.release_id)
    assert {e.event_type for e in v1_events} == {
        AuditEventType.RELEASE_PUBLISH,
        AuditEventType.RELEASE_SUPERSEDE,
    }
    # v2 的历史：RELEASE_PUBLISH(v2)（supersede 事件挂 old_release_id）
    v2_events = svc.get_history(release_id=v2.release_id)
    assert [e.event_type for e in v2_events] == [AuditEventType.RELEASE_PUBLISH]
