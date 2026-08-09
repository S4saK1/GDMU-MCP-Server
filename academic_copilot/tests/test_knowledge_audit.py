"""测试：Knowledge Audit & Accuracy Governance（Commit 18 Step 11）。

覆盖（≥40）：Model（确定性 event_id / 哈希稳定 / 枚举 / success 归一化）/
Repository（追加 / 查询 / 发布过滤 / 不可变）/
Service（gate 记录 / accuracy 记录 / release 记录 / 历史查询）/
Gate 接入（成功落账 / 失败落账 / 审计失败不影响 Gate）/
Accuracy 接入（评估自动登记 / 审计失败不影响评估）/
Release 接入（发布自动登记 / 审计失败不影响发布）/
Kernel 视图（只读 / 过滤）/ MCP（schema / 成功 / 参数透传）/
CLI（list / history / stats / json）/ 回归（英语 / 护理 fixture）。
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from academic_copilot.knowledge_audit.model import (
    AuditEvent,
    AuditEventType,
    compute_event_id,
    event_from_dict,
)
from academic_copilot.knowledge_audit.repository import AuditRepository
from academic_copilot.knowledge_audit.service import KnowledgeAuditService
from academic_copilot.knowledge_gate.enforcer import KnowledgeGateEnforcer
from academic_copilot.knowledge_gate.exceptions import KnowledgeGateError
from academic_copilot.knowledge_gate.model import GateResult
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


# ── 工具 ─────────────────────────────────────────────────


def _audit(tmp_path) -> AuditRepository:
    return AuditRepository(tmp_path / "audit.sqlite")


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


def _publish(tmp_path, major=_MAJOR, version=_VERSION):
    """登记 + 审批 + 发布（不带审计）→ (service, release)。"""
    _register_approved(_registry(tmp_path), major=major, version=version)
    svc = KnowledgeReleaseService(
        registry_repository=_registry(tmp_path),
        release_repository=_release_repo(tmp_path),
    )
    return svc, svc.publish_release(major, version, "教务管理员")


def _enforcer(tmp_path, audit_db=None) -> KnowledgeGateEnforcer:
    return KnowledgeGateEnforcer(
        registry_repository=_registry(tmp_path),
        release_repository=_release_repo(tmp_path),
        audit_service=(
            KnowledgeAuditService(AuditRepository(audit_db))
            if audit_db is not None
            else None
        ),
    )


def _ok_result(major=_MAJOR, version=_VERSION, release_id="rel-1") -> GateResult:
    return GateResult(
        major=major,
        version=version,
        release_id=release_id,
        release_status="RELEASED",
        ok=True,
        checks=(
            {"name": "release_exists", "passed": True, "detail": "ok"},
            {"name": "release_released", "passed": True, "detail": "ok"},
        ),
    )


def _fail_result(major=_MAJOR, version=_VERSION) -> GateResult:
    return GateResult(
        major=major,
        version=version,
        ok=False,
        checks=(
            {"name": "release_exists", "passed": False, "detail": "无发布"},
            {"name": "release_released", "passed": False, "detail": "无发布"},
        ),
    )


class _BrokenAuditService:
    """审计服务故障桩：任何记录都抛异常（验证观察者不影响主体）。"""

    def record_gate_result(self, result):
        raise RuntimeError("audit db down")

    def record_accuracy_report(self, report, release_id=""):
        raise RuntimeError("audit db down")

    def record_release_event(self, release):
        raise RuntimeError("audit db down")


class _BrokenAuditRepository(AuditRepository):
    """审计仓库故障桩：add 抛异常。"""

    def add(self, event):
        raise RuntimeError("audit db down")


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


def _run_cli(*args, cwd=None):
    return subprocess.run(
        [sys.executable, str(_SCRIPT), *args],
        capture_output=True, text=True, timeout=60, cwd=cwd or str(_REPO),
    )


def _seed_events(tmp_path, count: int = 3) -> list[AuditEvent]:
    """预置 N 条 GATE_CHECK 成功事件（确定性 created_at 递增）。"""
    repo = _audit(tmp_path)
    svc = KnowledgeAuditService(repo)
    events = []
    for i in range(count):
        event = AuditEvent(
            event_type=AuditEventType.GATE_CHECK,
            major=_MAJOR,
            version=_VERSION,
            release_id=f"rel-{i + 1}",
            gate_hash="g" * 64,
            success=True,
            details={"release_status": "RELEASED", "failed_checks": []},
            created_at=f"2025-01-{i + 1:02d}T00:00:00+00:00",
        )
        repo.add(event)
        events.append(event)
    return events


# ── 1. Model：确定性 id / 哈希稳定 / 枚举 ────────────────


def test_event_id_deterministic():
    a = compute_event_id(AuditEventType.GATE_CHECK, _MAJOR, _VERSION, "rel-1", "g" * 64, True)
    b = compute_event_id(AuditEventType.GATE_CHECK, _MAJOR, _VERSION, "rel-1", "g" * 64, True)
    assert a == b


def test_event_id_stable_across_runs():
    """同一六元组任意时刻重建 → 同一 id（可回归）。"""
    first = AuditEvent(
        event_type="GATE_CHECK", major=_MAJOR, version=_VERSION,
        release_id="rel-1", gate_hash="g" * 64, success=True,
        created_at="2025-01-01T00:00:00+00:00",
    )
    second = AuditEvent(
        event_type="GATE_CHECK", major=_MAJOR, version=_VERSION,
        release_id="rel-1", gate_hash="g" * 64, success=True,
        created_at="2026-06-06T06:06:06+00:00",  # 不同时刻
    )
    assert first.event_id == second.event_id  # created_at 不参与


def test_event_id_length_16_hex():
    event_id = compute_event_id(AuditEventType.GATE_CHECK, _MAJOR, _VERSION, "", "", False)
    assert len(event_id) == 16
    int(event_id, 16)  # 合法 hex


def test_event_id_differs_on_success():
    a = compute_event_id(AuditEventType.GATE_CHECK, _MAJOR, _VERSION, "", "", True)
    b = compute_event_id(AuditEventType.GATE_CHECK, _MAJOR, _VERSION, "", "", False)
    assert a != b


def test_event_id_differs_on_gate_hash():
    a = compute_event_id(AuditEventType.GATE_CHECK, _MAJOR, _VERSION, "", "a" * 64, True)
    b = compute_event_id(AuditEventType.GATE_CHECK, _MAJOR, _VERSION, "", "b" * 64, True)
    assert a != b


def test_event_id_differs_on_release_id():
    a = compute_event_id(AuditEventType.GATE_CHECK, _MAJOR, _VERSION, "rel-1", "", True)
    b = compute_event_id(AuditEventType.GATE_CHECK, _MAJOR, _VERSION, "rel-2", "", True)
    assert a != b


def test_event_id_differs_on_event_type():
    a = compute_event_id(AuditEventType.GATE_CHECK, _MAJOR, _VERSION, "", "", True)
    b = compute_event_id(AuditEventType.ACCURACY_EVALUATION, _MAJOR, _VERSION, "", "", True)
    assert a != b


def test_event_id_differs_on_major_version():
    a = compute_event_id(AuditEventType.GATE_CHECK, _MAJOR, "2022", "", "", True)
    b = compute_event_id(AuditEventType.GATE_CHECK, _MAJOR, "2023", "", "", True)
    assert a != b


def test_enum_values():
    assert [t.value for t in AuditEventType] == [
        "GATE_CHECK",
        "KNOWLEDGE_LOAD",
        "ACCURACY_EVALUATION",
        "RELEASE_PUBLISH",
        "COMPILE_GATE",
        "ARTIFACT_STATUS",
        "RELEASE_SUPERSEDE",
        "RELEASE_ROLLBACK",
    ]


def test_enum_from_string():
    assert AuditEventType("ACCURACY_EVALUATION") == AuditEventType.ACCURACY_EVALUATION


def test_success_normalization():
    assert AuditEvent(success="true").success is True
    assert AuditEvent(success="false").success is False
    assert AuditEvent(success="1").success is True
    assert AuditEvent(success="0").success is False
    assert AuditEvent(success=1).success is True
    assert AuditEvent(success=0).success is False
    assert AuditEvent(success="TRUE").success is True


def test_event_type_string_normalization():
    event = AuditEvent(event_type="RELEASE_PUBLISH")
    assert event.event_type == AuditEventType.RELEASE_PUBLISH
    assert event.to_dict()["event_type"] == "RELEASE_PUBLISH"


def test_default_created_at_set():
    event = AuditEvent(event_type="GATE_CHECK")
    assert event.created_at  # 非空
    assert "+00:00" in event.created_at  # UTC ISO-8601


def test_to_dict_from_dict_roundtrip():
    event = AuditEvent(
        event_type=AuditEventType.GATE_CHECK,
        major=_MAJOR,
        version=_VERSION,
        release_id="rel-1",
        gate_hash="g" * 64,
        success=True,
        details={"release_status": "RELEASED", "failed_checks": []},
        created_at="2025-01-01T00:00:00+00:00",
    )
    restored = event_from_dict(event.to_dict())
    assert restored == event
    assert restored.to_dict() == event.to_dict()


def test_details_preserved_in_dict():
    event = AuditEvent(
        event_type=AuditEventType.ACCURACY_EVALUATION,
        success=True,
        details={"accuracy": 0.5, "release_ids": ["rel-1", "rel-2"]},
    )
    data = event.to_dict()
    assert data["details"]["accuracy"] == 0.5
    assert data["details"]["release_ids"] == ["rel-1", "rel-2"]


# ── 2. Repository：追加 / 查询 / 发布过滤 / 不可变 ───────


def test_repo_add_and_get(tmp_path):
    repo = _audit(tmp_path)
    event = AuditEvent(
        event_type=AuditEventType.GATE_CHECK, major=_MAJOR, version=_VERSION,
        release_id="rel-1", gate_hash="g" * 64, success=True,
    )
    repo.add(event)
    got = repo.get(event.event_id)
    assert got is not None
    assert got.event_type == AuditEventType.GATE_CHECK
    assert got.major == _MAJOR
    assert got.release_id == "rel-1"
    assert got.success is True


def test_repo_get_missing_returns_none(tmp_path):
    assert _audit(tmp_path).get("deadbeef00000000") is None


def test_repo_get_returns_latest_of_duplicates(tmp_path):
    """同 event_id 多条记录（不可变日志）→ get 返回最近一条。"""
    repo = _audit(tmp_path)
    repo.add(AuditEvent(
        event_type="GATE_CHECK", major=_MAJOR, version=_VERSION,
        release_id="rel-1", success=True, created_at="2025-01-01T00:00:00+00:00",
    ))
    repo.add(AuditEvent(
        event_type="GATE_CHECK", major=_MAJOR, version=_VERSION,
        release_id="rel-1", success=True, created_at="2025-02-01T00:00:00+00:00",
    ))
    latest = repo.get(
        compute_event_id(AuditEventType.GATE_CHECK, _MAJOR, _VERSION, "rel-1", "", True)
    )
    assert latest.created_at == "2025-02-01T00:00:00+00:00"


def test_repo_list_empty(tmp_path):
    assert _audit(tmp_path).list() == []


def test_repo_list_chronological(tmp_path):
    """日志顺序：created_at ASC（发生顺序回放）。"""
    repo = _audit(tmp_path)
    for day in (3, 1, 2):
        repo.add(AuditEvent(
            event_type="GATE_CHECK", major=_MAJOR, version=_VERSION,
            success=True, created_at=f"2025-01-{day:02d}T00:00:00+00:00",
        ))
    dates = [e.created_at for e in repo.list()]
    assert dates == sorted(dates)


def test_repo_list_by_release(tmp_path):
    _seed_events(tmp_path, count=3)
    repo = _audit(tmp_path)
    rel1 = repo.list_by_release("rel-2")
    assert len(rel1) == 1
    assert rel1[0].release_id == "rel-2"
    assert repo.list_by_release("rel-99") == []


def test_repo_list_by_type(tmp_path):
    _seed_events(tmp_path, count=2)
    repo = _audit(tmp_path)
    repo.add(AuditEvent(
        event_type="ACCURACY_EVALUATION", success=True,
        created_at="2025-02-01T00:00:00+00:00",
    ))
    assert len(repo.list_by_type(AuditEventType.GATE_CHECK)) == 2
    assert len(repo.list_by_type("ACCURACY_EVALUATION")) == 1
    assert len(repo.list_by_type(AuditEventType.RELEASE_PUBLISH)) == 0


def test_repo_list_filter_major_version(tmp_path):
    repo = _audit(tmp_path)
    repo.add(AuditEvent(
        event_type="GATE_CHECK", major=_MAJOR, version=_VERSION, success=True,
        created_at="2025-01-01T00:00:00+00:00",
    ))
    repo.add(AuditEvent(
        event_type="GATE_CHECK", major=_NURSING_MAJOR, version=_VERSION, success=True,
        created_at="2025-01-02T00:00:00+00:00",
    ))
    assert len(repo.list(major=_MAJOR)) == 1
    assert len(repo.list(major=_MAJOR, version=_VERSION)) == 1
    assert len(repo.list(major=_MAJOR, version="2022")) == 0


def test_repo_list_limit_recent(tmp_path):
    _seed_events(tmp_path, count=5)
    recent = _audit(tmp_path).list(limit=2)
    assert [e.release_id for e in recent] == ["rel-4", "rel-5"]  # 最近两条（日志顺序）


def test_repo_append_only_duplicates_both_recorded(tmp_path):
    """同 event_id 重复追加 → 两条记录都保留（不可变日志）。"""
    repo = _audit(tmp_path)
    event = AuditEvent(
        event_type="GATE_CHECK", major=_MAJOR, version=_VERSION, success=True,
    )
    repo.add(event)
    repo.add(event)
    assert len(repo.list()) == 2
    assert len(repo.list_by_type("GATE_CHECK")) == 2


def test_repo_no_update_method(tmp_path):
    assert not hasattr(_audit(tmp_path), "update")


def test_repo_no_delete_method(tmp_path):
    assert not hasattr(_audit(tmp_path), "delete")


def test_repo_stats(tmp_path):
    _seed_events(tmp_path, count=2)  # 2× GATE_CHECK success
    repo = _audit(tmp_path)
    repo.add(AuditEvent(
        event_type="GATE_CHECK", major=_MAJOR, version=_VERSION, success=False,
        created_at="2025-02-01T00:00:00+00:00",
    ))
    repo.add(AuditEvent(
        event_type="ACCURACY_EVALUATION", major=_NURSING_MAJOR, success=True,
        created_at="2025-02-02T00:00:00+00:00",
    ))
    stats = repo.stats()
    assert stats["total_events"] == 4
    assert stats["by_type"] == {
        "GATE_CHECK": 3,
        "ACCURACY_EVALUATION": 1,
    }
    assert stats["by_success"] == {"success": 3, "failure": 1}
    assert stats["by_major"][_MAJOR] == 3


def test_repo_stats_empty(tmp_path):
    stats = _audit(tmp_path).stats()
    assert stats["total_events"] == 0
    assert stats["by_type"] == {}
    assert stats["by_success"] == {"success": 0, "failure": 0}
    assert stats["by_major"] == {}


def test_repo_persists_across_connections(tmp_path):
    """日志持久化：重开仓库（新连接）事件仍在。"""
    repo1 = _audit(tmp_path)
    repo1.add(AuditEvent(
        event_type="GATE_CHECK", major=_MAJOR, success=True,
        created_at="2025-01-01T00:00:00+00:00",
    ))
    repo2 = _audit(tmp_path)  # 同路径重开
    events = repo2.list()
    assert len(events) == 1
    assert events[0].major == _MAJOR


def test_repo_success_column_roundtrip(tmp_path):
    """success 列（INTEGER）与 event_json 一致：布尔往返不丢。"""
    repo = _audit(tmp_path)
    repo.add(AuditEvent(event_type="GATE_CHECK", major=_MAJOR, success=True))
    repo.add(AuditEvent(event_type="GATE_CHECK", major=_MAJOR, success=False))
    events = repo.list()
    assert [e.success for e in events] == [True, False]


# ── 3. Service：gate / accuracy / release 记录 ───────────


def test_service_record_gate_result_success(tmp_path):
    svc = KnowledgeAuditService(_audit(tmp_path))
    event = svc.record_gate_result(_ok_result(release_id="rel-1"))
    assert event.event_type == AuditEventType.GATE_CHECK
    assert event.major == _MAJOR
    assert event.version == _VERSION
    assert event.release_id == "rel-1"
    assert event.gate_hash == _ok_result(release_id="rel-1").gate_hash
    assert event.success is True
    assert event.details["release_status"] == "RELEASED"
    assert event.details["failed_checks"] == []


def test_service_record_gate_result_failure(tmp_path):
    svc = KnowledgeAuditService(_audit(tmp_path))
    event = svc.record_gate_result(_fail_result())
    assert event.success is False
    assert event.details["failed_checks"] == ["release_exists", "release_released"]


def test_service_record_accuracy_report(tmp_path):
    svc = KnowledgeAuditService(_audit(tmp_path))
    report = {
        "total_cases": 10, "match_count": 8, "different_count": 2,
        "pending_count": 0, "agreement_rate": 0.8,
        "difference_distribution": {}, "errors": [], "release_ids": ["rel-1"],
    }
    event = svc.record_accuracy_report(report, release_id="rel-1")
    assert event.event_type == AuditEventType.ACCURACY_EVALUATION
    assert event.release_id == "rel-1"
    assert event.success is True
    assert event.details["total_cases"] == 10
    assert event.details["accuracy"] == 0.8
    assert event.details["release_ids"] == ["rel-1"]


def test_service_record_accuracy_report_empty(tmp_path):
    """无定案样本：accuracy=None（不伪造数字）也要如实登记。"""
    svc = KnowledgeAuditService(_audit(tmp_path))
    report = {
        "total_cases": 0, "match_count": 0, "different_count": 0,
        "pending_count": 0, "agreement_rate": None,
        "difference_distribution": {}, "errors": [], "release_ids": [],
    }
    event = svc.record_accuracy_report(report)
    assert event.details["total_cases"] == 0
    assert event.details["accuracy"] is None


def test_service_record_release_event(tmp_path):
    svc = KnowledgeAuditService(_audit(tmp_path))
    release = KnowledgeRelease(
        major=_MAJOR, version=_VERSION,
        artifact_ids=("a1",), artifact_hashes={"PLAN": "h1"},
        released_by="教务管理员",
    )
    event = svc.record_release_event(release)
    assert event.event_type == AuditEventType.RELEASE_PUBLISH
    assert event.major == _MAJOR
    assert event.release_id == release.release_id
    assert event.success is True
    assert event.details["released_by"] == "教务管理员"
    assert event.details["release_hash"] == release.release_hash


def test_service_get_history_filters(tmp_path):
    _seed_events(tmp_path, count=3)
    svc = KnowledgeAuditService(_audit(tmp_path))
    assert len(svc.get_history(major=_MAJOR)) == 3
    assert len(svc.get_history(release_id="rel-1")) == 1
    assert len(svc.get_history(event_type=AuditEventType.GATE_CHECK)) == 3
    assert len(svc.get_history(event_type="RELEASE_PUBLISH")) == 0
    assert len(svc.get_history(release_id="rel-99")) == 0


def test_service_stats(tmp_path):
    svc = KnowledgeAuditService(_audit(tmp_path))
    svc.record_gate_result(_ok_result())
    stats = svc.stats()
    assert stats["total_events"] == 1
    assert stats["by_type"]["GATE_CHECK"] == 1


def test_service_record_returns_event(tmp_path):
    """record_* 返回完整事件（含确定性 event_id）。"""
    svc = KnowledgeAuditService(_audit(tmp_path))
    event = svc.record_gate_result(_ok_result())
    assert event.event_id == compute_event_id(
        AuditEventType.GATE_CHECK, _MAJOR, _VERSION, "rel-1", event.gate_hash, True
    )


# ── 4. Gate 接入：成功落账 / 失败落账 / 审计失败不影响 ───


def test_enforcer_gate_success_creates_audit(tmp_path):
    _, release = _publish(tmp_path)
    audit_db = tmp_path / "audit.sqlite"
    result = _enforcer(tmp_path, audit_db=audit_db).enforce(_MAJOR, _VERSION)
    events = KnowledgeAuditService(AuditRepository(audit_db)).get_history()
    assert len(events) == 1
    event = events[0]
    assert event.event_type == AuditEventType.GATE_CHECK
    assert event.success is True
    assert event.release_id == release.release_id
    assert event.gate_hash == result.gate_hash
    assert event.major == _MAJOR


def test_enforcer_gate_fail_creates_audit(tmp_path):
    audit_db = tmp_path / "audit.sqlite"
    with pytest.raises(KnowledgeGateError):
        _enforcer(tmp_path, audit_db=audit_db).enforce(_MAJOR, _VERSION)
    events = KnowledgeAuditService(AuditRepository(audit_db)).get_history()
    assert len(events) == 1
    event = events[0]
    assert event.success is False
    assert "release_exists" in event.details["failed_checks"]


def test_enforcer_without_audit_records_nothing(tmp_path):
    """未注入审计观察者 → 不落任何审计事件（保持既有语义）。"""
    audit_db = tmp_path / "audit.sqlite"
    _publish(tmp_path)
    _enforcer(tmp_path).enforce(_MAJOR, _VERSION)  # 无 audit_service
    assert KnowledgeAuditService(AuditRepository(audit_db)).stats()["total_events"] == 0


def test_audit_failure_does_not_break_gate_pass(tmp_path):
    """审计失败（DB down）不影响 Gate 通过：Gate is source of truth。"""
    _, release = _publish(tmp_path)
    enforcer = KnowledgeGateEnforcer(
        registry_repository=_registry(tmp_path),
        release_repository=_release_repo(tmp_path),
        audit_service=_BrokenAuditService(),
    )
    result = enforcer.enforce(_MAJOR, _VERSION)
    assert result.ok is True
    assert result.release_id == release.release_id


def test_audit_failure_does_not_break_gate_fail(tmp_path):
    """审计失败不影响 Gate 拒绝：未通过仍抛 KnowledgeGateError。"""
    enforcer = KnowledgeGateEnforcer(
        registry_repository=_registry(tmp_path),
        release_repository=_release_repo(tmp_path),
        audit_service=_BrokenAuditService(),
    )
    with pytest.raises(KnowledgeGateError) as exc_info:
        enforcer.enforce(_MAJOR, _VERSION)
    assert "knowledge release cannot be loaded" in str(exc_info.value)


def test_enforcer_repeated_checks_append_log(tmp_path):
    """同输入重复 enforce → 同 event_id 的两条记录（日志保留每次发生）。"""
    _, _ = _publish(tmp_path)
    audit_db = tmp_path / "audit.sqlite"
    enforcer = _enforcer(tmp_path, audit_db=audit_db)
    first = enforcer.enforce(_MAJOR, _VERSION)
    second = enforcer.enforce(_MAJOR, _VERSION)
    assert first.gate_hash == second.gate_hash
    events = KnowledgeAuditService(AuditRepository(audit_db)).get_history()
    assert len(events) == 2
    assert events[0].event_id == events[1].event_id  # 确定性：同事件同 id
    assert events[0].created_at <= events[1].created_at


def test_kernel_build_gate_records_audit(tmp_path):
    """Kernel build（默认闸门开启）→ 落 GATE_CHECK + COMPILE_GATE + KNOWLEDGE_LOAD。

    Commit 19：全新构建走 canonical compile 边界，额外落 COMPILE_GATE；
    Commit 21：知识加载成功后再落 KNOWLEDGE_LOAD。
    """
    _publish(tmp_path)
    kernel = _kernel(tmp_path)
    view = kernel.get_knowledge_audit()
    types = [e["event_type"] for e in view["events"]]
    assert types == ["GATE_CHECK", "COMPILE_GATE", "KNOWLEDGE_LOAD"]
    event = next(e for e in view["events"] if e["event_type"] == "GATE_CHECK")
    assert event["success"] is True
    assert event["major"] == _MAJOR
    assert event["gate_hash"] == kernel.get_knowledge_gate_status()["gate_hash"]
    compile_event = next(e for e in view["events"] if e["event_type"] == "COMPILE_GATE")
    assert compile_event["success"] is True
    assert compile_event["details"]["compile_context"]["db_path"] == str(
        tmp_path / "kb.sqlite"
    )
    load_event = next(e for e in view["events"] if e["event_type"] == "KNOWLEDGE_LOAD")
    assert load_event["success"] is True
    assert load_event["major"] == _MAJOR
    assert load_event["release_id"] == kernel.get_knowledge_gate_status()["release_id"]


def test_kernel_runtime_enforce_records_audit(tmp_path):
    """Kernel 运行期 enforce → 落 GATE_CHECK（失败也落账）。

    Commit 21：gate 关闭构建仍记录 KNOWLEDGE_LOAD（未治理加载如实留痕）。
    """
    kernel = _kernel(tmp_path, enforce_knowledge_gate=False)
    with pytest.raises(KnowledgeGateError):
        kernel.enforce_knowledge_gate(_MAJOR, _VERSION)
    view = kernel.get_knowledge_audit()
    assert len(view["events"]) == 2
    assert view["events"][0]["event_type"] == "KNOWLEDGE_LOAD"
    gate = next(e for e in view["events"] if e["event_type"] == "GATE_CHECK")
    assert gate["success"] is False


def test_gate_audit_no_write_to_release_registry(tmp_path):
    """审计落账只写 audit 库：release / registry 库零改动。"""
    _publish(tmp_path)
    audit_db = tmp_path / "audit.sqlite"
    _enforcer(tmp_path, audit_db=audit_db).enforce(_MAJOR, _VERSION)
    assert _release_repo(tmp_path).stats()["total_releases"] == 1  # 只有发布本身
    assert _registry(tmp_path).stats()["total_artifacts"] == 4
    events = KnowledgeAuditService(AuditRepository(audit_db)).get_history()
    assert len(events) == 1


# ── 5. Accuracy 接入：评估自动登记 ───────────────────────


def _golden_repo(tmp_path) -> object:
    from academic_copilot.evaluation.model import GoldenStudentCase
    from academic_copilot.evaluation.repository import EvaluationRepository
    from academic_copilot.reconciliation.model import ComparisonStatus

    repo = EvaluationRepository(tmp_path / "golden.sqlite")
    repo.add(GoldenStudentCase(
        case_id="s1", student_hash="s1", major=_MAJOR, release_id="rel-1",
        comparison_status=ComparisonStatus.MATCH,
    ))
    repo.add(GoldenStudentCase(
        case_id="s2", student_hash="s2", major=_MAJOR, release_id="rel-1",
        comparison_status=ComparisonStatus.DIFFERENT,
        difference_types=("CREDIT_RULE",),
    ))
    return repo


def test_evaluate_records_audit(tmp_path):
    """evaluate() 完成后自动登记 ACCURACY_EVALUATION（quality 数字入账）。"""
    from academic_copilot.evaluation.service import AccuracyService

    audit_db = tmp_path / "audit.sqlite"
    report = AccuracyService(
        _golden_repo(tmp_path), audit_repository=AuditRepository(audit_db)
    ).evaluate()
    assert report["agreement_rate"] == 0.5
    events = KnowledgeAuditService(AuditRepository(audit_db)).get_history()
    assert len(events) == 1
    event = events[0]
    assert event.event_type == AuditEventType.ACCURACY_EVALUATION
    assert event.success is True
    assert event.details["accuracy"] == 0.5
    assert event.details["total_cases"] == 2


def test_evaluate_records_release_filter(tmp_path):
    """evaluate(release_id=X) → 事件绑定 release_id=X。"""
    from academic_copilot.evaluation.service import AccuracyService

    audit_db = tmp_path / "audit.sqlite"
    AccuracyService(
        _golden_repo(tmp_path), audit_repository=AuditRepository(audit_db)
    ).evaluate(release_id="rel-1")
    events = KnowledgeAuditService(AuditRepository(audit_db)).get_history()
    assert events[0].release_id == "rel-1"


def test_evaluate_without_audit_records_nothing(tmp_path):
    from academic_copilot.evaluation.service import AccuracyService

    audit_db = tmp_path / "audit.sqlite"
    AccuracyService(_golden_repo(tmp_path)).evaluate()  # 未注入审计
    assert KnowledgeAuditService(AuditRepository(audit_db)).stats()["total_events"] == 0


def test_evaluate_audit_failure_does_not_break(tmp_path):
    """审计失败不影响评估结果（evaluate 保持纯只读）。"""
    from academic_copilot.evaluation.service import AccuracyService

    report = AccuracyService(
        _golden_repo(tmp_path), audit_repository=_BrokenAuditRepository(tmp_path / "x.sqlite")
    ).evaluate()
    assert report["total_cases"] == 2
    assert report["agreement_rate"] == 0.5


def test_kernel_get_accuracy_report_records_audit(tmp_path):
    """Kernel 准确率报告（Commit 14 只读接口）→ 自动落 ACCURACY_EVALUATION。"""
    kernel = _kernel(tmp_path, enforce_knowledge_gate=False)
    kernel.get_accuracy_report()
    view = kernel.get_knowledge_audit()
    assert len(view["events"]) == 2  # KNOWLEDGE_LOAD（Commit 21）+ ACCURACY_EVALUATION
    accuracy = next(e for e in view["events"] if e["event_type"] == "ACCURACY_EVALUATION")
    assert accuracy["details"]["total_cases"] == 0


# ── 6. Release 接入：发布自动登记 ────────────────────────


def test_publish_records_release_event(tmp_path):
    """publish_release 成功 → RELEASE_PUBLISH 审计事件。"""
    _register_approved(_registry(tmp_path))
    audit_db = tmp_path / "audit.sqlite"
    svc = KnowledgeReleaseService(
        registry_repository=_registry(tmp_path),
        release_repository=_release_repo(tmp_path),
        audit_service=KnowledgeAuditService(AuditRepository(audit_db)),
    )
    release = svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    events = KnowledgeAuditService(AuditRepository(audit_db)).get_history()
    assert len(events) == 1
    event = events[0]
    assert event.event_type == AuditEventType.RELEASE_PUBLISH
    assert event.release_id == release.release_id
    assert event.major == _MAJOR
    assert event.details["released_by"] == "教务管理员"


def test_publish_without_audit_records_nothing(tmp_path):
    _register_approved(_registry(tmp_path))
    audit_db = tmp_path / "audit.sqlite"
    svc = KnowledgeReleaseService(
        registry_repository=_registry(tmp_path),
        release_repository=_release_repo(tmp_path),
    )
    svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    assert KnowledgeAuditService(AuditRepository(audit_db)).stats()["total_events"] == 0


def test_publish_audit_failure_does_not_break(tmp_path):
    """审计失败不影响发布：release 仍成功落库。"""
    _register_approved(_registry(tmp_path))
    svc = KnowledgeReleaseService(
        registry_repository=_registry(tmp_path),
        release_repository=_release_repo(tmp_path),
        audit_service=_BrokenAuditService(),
    )
    release = svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    assert _release_repo(tmp_path).get(release.release_id).status == ReleaseStatus.RELEASED


# ── 7. Kernel 视图：只读 / 过滤 ──────────────────────────


def test_kernel_get_audit_empty(tmp_path):
    """Kernel build（gate 关闭）→ 只落 KNOWLEDGE_LOAD（Commit 21），无其他事件。"""
    kernel = _kernel(tmp_path, enforce_knowledge_gate=False)
    view = kernel.get_knowledge_audit()
    assert view["release_id"] == ""
    assert [e["event_type"] for e in view["events"]] == ["KNOWLEDGE_LOAD"]


def test_kernel_get_audit_by_release(tmp_path):
    from academic_copilot.evaluation.service import AccuracyService

    kernel = _kernel(tmp_path, enforce_knowledge_gate=False)
    AccuracyService(kernel._evaluation_repo, audit_repository=kernel._audit_repo).evaluate()
    view = kernel.get_knowledge_audit(release_id="rel-1")
    assert view["release_id"] == "rel-1"
    assert view["events"] == []  # 未绑定发布的评估不计入该过滤


def test_kernel_get_audit_by_major_version(tmp_path):
    """混合事件后按 major/version 过滤（含 Commit 21 KNOWLEDGE_LOAD）。"""
    repo = _audit(tmp_path)
    repo.add(AuditEvent(event_type="GATE_CHECK", major=_MAJOR, version=_VERSION, success=True))
    repo.add(AuditEvent(
        event_type="GATE_CHECK", major=_NURSING_MAJOR, version=_VERSION, success=False,
    ))
    kernel = _kernel(tmp_path, enforce_knowledge_gate=False)
    kernel._audit_repo = repo
    view = kernel.get_knowledge_audit(major=_MAJOR, version=_VERSION)
    # KNOWLEDGE_LOAD（英语:2023，gate 关闭构建时落账）也匹配该过滤
    assert len(view["events"]) == 2
    assert view["events"][0]["major"] == _MAJOR
    assert any(e["event_type"] == "KNOWLEDGE_LOAD" for e in view["events"])
    gate = next(e for e in view["events"] if e["event_type"] == "GATE_CHECK")
    assert gate["success"] is True


def test_kernel_get_audit_read_only(tmp_path):
    """查询不产生新事件：连续两次调用结果一致。"""
    _publish(tmp_path)
    kernel = _kernel(tmp_path)
    first = kernel.get_knowledge_audit()
    second = kernel.get_knowledge_audit()
    assert first == second
    # 全新构建落 3 条（GATE_CHECK + COMPILE_GATE + KNOWLEDGE_LOAD），查询 0 条新增
    assert len(second["events"]) == 3


def test_kernel_get_audit_event_shape(tmp_path):
    """事件字典包含全部契约字段。"""
    _publish(tmp_path)
    kernel = _kernel(tmp_path)
    event = kernel.get_knowledge_audit()["events"][0]
    assert set(event) == {
        "event_id", "event_type", "major", "version", "release_id",
        "gate_hash", "success", "details", "created_at",
    }


# ── 8. MCP：schema / 成功 / 参数透传 / 无需 student_hash ─


def test_mcp_audit_schema():
    from academic_copilot.mcp import ACADEMIC_TOOL_SPECS

    spec = next(
        s for s in ACADEMIC_TOOL_SPECS if s["name"] == "academic.get_knowledge_audit"
    )
    assert "required" not in spec["inputSchema"]  # 全可选
    assert set(spec["inputSchema"]["properties"]) == {"major", "version", "release_id"}


def test_mcp_audit_success():
    from academic_copilot.mcp import AcademicToolHandler

    class _FakeKernel:
        def get_knowledge_audit(self, release_id="", major="", version=""):
            return {
                "release_id": release_id,
                "events": [{
                    "event_id": "e1", "event_type": "GATE_CHECK",
                    "major": major, "version": version, "release_id": release_id,
                    "gate_hash": "", "success": True,
                    "details": {}, "created_at": "2025-01-01T00:00:00+00:00",
                }],
            }

    handler = AcademicToolHandler(_FakeKernel())
    result = handler.call(
        "academic.get_knowledge_audit",
        {"major": _MAJOR, "version": _VERSION, "release_id": "rel-1"},
    )
    assert result["ok"] is True
    assert result["data"]["release_id"] == "rel-1"
    assert result["data"]["events"][0]["event_type"] == "GATE_CHECK"


def test_mcp_audit_passes_args():
    from academic_copilot.mcp import AcademicToolHandler

    captured = {}

    class _FakeKernel:
        def get_knowledge_audit(self, release_id="", major="", version=""):
            captured["release_id"] = release_id
            captured["major"] = major
            captured["version"] = version
            return {"release_id": release_id, "events": []}

    handler = AcademicToolHandler(_FakeKernel())
    handler.call(
        "academic.get_knowledge_audit",
        {"major": _MAJOR, "version": "2023", "release_id": "rel-9"},
    )
    assert captured == {"release_id": "rel-9", "major": _MAJOR, "version": "2023"}


def test_mcp_audit_no_student_hash_required():
    """数据集级只读工具：无 student_hash 也能调用。"""
    from academic_copilot.mcp import AcademicToolHandler

    class _FakeKernel:
        def get_knowledge_audit(self, release_id="", major="", version=""):
            return {"release_id": release_id, "events": []}

    handler = AcademicToolHandler(_FakeKernel())
    result = handler.call("academic.get_knowledge_audit", {})
    assert result["ok"] is True
    assert result["data"]["events"] == []


def test_mcp_audit_tool_spec_present():
    from academic_copilot.mcp import ACADEMIC_TOOL_SPECS

    names = {s["name"] for s in ACADEMIC_TOOL_SPECS}
    assert "academic.get_knowledge_audit" in names


# ── 9. CLI：list / history / stats ───────────────────────


def test_cli_list_empty(tmp_path):
    proc = _run_cli("list", "--db", str(tmp_path / "audit.sqlite"))
    assert proc.returncode == 0, proc.stderr
    assert "audit_events: 0 条" in proc.stdout


def test_cli_list_events(tmp_path):
    _seed_events(tmp_path, count=2)
    proc = _run_cli("list", "--db", str(tmp_path / "audit.sqlite"))
    assert proc.returncode == 0, proc.stderr
    assert "audit_events: 2 条" in proc.stdout
    assert "GATE_CHECK" in proc.stdout


def test_cli_history_major_version(tmp_path):
    _seed_events(tmp_path, count=3)
    proc = _run_cli("history", _MAJOR, _VERSION, "--db", str(tmp_path / "audit.sqlite"))
    assert proc.returncode == 0, proc.stderr
    assert f"major: {_MAJOR}  共 3 条审计事件" in proc.stdout
    assert "GATE_CHECK" in proc.stdout


def test_cli_history_filter_type(tmp_path):
    _seed_events(tmp_path, count=2)
    repo = _audit(tmp_path)
    repo.add(AuditEvent(
        event_type="ACCURACY_EVALUATION", major=_MAJOR, version=_VERSION,
        success=True,
        details={"total_cases": 5, "accuracy": 0.5},
        created_at="2025-02-01T00:00:00+00:00",
    ))
    proc = _run_cli(
        "history", _MAJOR, _VERSION, "--type", "ACCURACY_EVALUATION",
        "--db", str(tmp_path / "audit.sqlite"),
    )
    assert proc.returncode == 0, proc.stderr
    assert "ACCURACY_EVALUATION" in proc.stdout
    assert "accuracy=0.5 cases=5" in proc.stdout


def test_cli_stats(tmp_path):
    _seed_events(tmp_path, count=2)
    repo = _audit(tmp_path)
    repo.add(AuditEvent(
        event_type="GATE_CHECK", major=_MAJOR, version=_VERSION, success=False,
        created_at="2025-02-01T00:00:00+00:00",
    ))
    proc = _run_cli("stats", "--db", str(tmp_path / "audit.sqlite"))
    assert proc.returncode == 0, proc.stderr
    assert "total_events: 3" in proc.stdout
    assert "GATE_CHECK" in proc.stdout


def test_cli_list_json(tmp_path):
    _seed_events(tmp_path, count=1)
    proc = _run_cli("list", "--json", "--db", str(tmp_path / "audit.sqlite"))
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert len(data["events"]) == 1
    assert data["events"][0]["event_type"] == "GATE_CHECK"


def test_cli_stats_json(tmp_path):
    _seed_events(tmp_path, count=1)
    proc = _run_cli("stats", "--json", "--db", str(tmp_path / "audit.sqlite"))
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["total_events"] == 1


def test_cli_unknown_type_exits_nonzero(tmp_path):
    proc = _run_cli(
        "list", "--type", "BOGUS", "--db", str(tmp_path / "audit.sqlite")
    )
    assert proc.returncode != 0
    assert "未知事件类型" in proc.stderr


# ── 10. 回归：英语 / 护理 fixture ─────────────────────────


def test_regression_english_fixture_gate_audit(tmp_path):
    """英语 fixture：无发布 → 拒载且落 failure 审计；发布后 → success 审计。"""
    with pytest.raises(KnowledgeGateError):
        _kernel(tmp_path)  # 无发布 → build 拒载（期间落 failure 事件）
    audit_view = _kernel.__wrapped__ if hasattr(_kernel, "__wrapped__") else None
    del audit_view
    repo = _audit(tmp_path)
    failures = repo.list_by_type("GATE_CHECK")
    assert failures and all(e.success is False for e in failures)

    _publish(tmp_path)  # 英语(050201):2023 发布
    kernel = _kernel(tmp_path)
    view = kernel.get_knowledge_audit()
    successes = [e for e in view["events"] if e["success"]]
    assert successes and successes[0]["gate_hash"]
    assert kernel.get_knowledge_gate_status()["gate_ok"] is True


def test_regression_nursing_fixture_gate_audit(tmp_path):
    """护理 fixture：发布后 build → GATE_CHECK + 评估 → ACCURACY_EVALUATION。"""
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
    view = kernel.get_knowledge_audit()
    assert any(
        e["event_type"] == "GATE_CHECK" and e["success"] and e["major"] == _NURSING_MAJOR
        for e in view["events"]
    )
    kernel.get_accuracy_report()  # 评估自动登记
    view2 = kernel.get_knowledge_audit()
    assert any(e["event_type"] == "ACCURACY_EVALUATION" for e in view2["events"])


def test_regression_existing_views_untouched(tmp_path):
    """审计记录后，既有治理视图零影响。"""
    _publish(tmp_path)
    kernel = _kernel(tmp_path)
    # 全新构建落 3 条（GATE_CHECK + COMPILE_GATE + KNOWLEDGE_LOAD）
    assert len(kernel.get_knowledge_audit()["events"]) == 3
    assert kernel.get_knowledge_gate(_MAJOR, _VERSION)["ok"] is True
    assert kernel.get_knowledge_release()["stats"]["total_releases"] == 1
    assert kernel.get_knowledge_registry()["stats"]["total_artifacts"] == 4
    assert kernel.get_accuracy_report()["total_cases"] == 0  # 评估也落账
    assert len(kernel.get_knowledge_audit()["events"]) == 4  # + accuracy


def test_regression_deterministic_replay(tmp_path):
    """同输入同输出：两次相同评估 → 同 event_id（可回归基线）。"""
    from academic_copilot.evaluation.service import AccuracyService

    audit_db = tmp_path / "audit.sqlite"
    AccuracyService(
        _golden_repo(tmp_path), audit_repository=AuditRepository(audit_db)
    ).evaluate()
    AccuracyService(
        _golden_repo(tmp_path), audit_repository=AuditRepository(audit_db)
    ).evaluate()
    events = KnowledgeAuditService(AuditRepository(audit_db)).get_history()
    assert len(events) == 2
    assert events[0].event_id == events[1].event_id
    # 除 created_at 外完全一致（事件内容指纹稳定）
    a, b = events[0].to_dict(), events[1].to_dict()
    a.pop("created_at"), b.pop("created_at")
    assert a == b
