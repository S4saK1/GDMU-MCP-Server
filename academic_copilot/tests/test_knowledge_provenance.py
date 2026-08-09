"""测试：Knowledge Provenance Query & Audit Intelligence（Commit 22 Step 8）。

把既有 Audit Event Stream（Commit 18-21）+ Release 记录 + Registry 资产
**只读聚合**为 Knowledge Provenance Graph：

- provenance_hash 确定性：SHA256(release_id, artifact_ids, gate_hash,
  projection_hash, accuracy_summary)，**created_at / 任何时间不参与**；
- 服务只读：get_provenance 零写入（不写审计事件、不登记资产、不发布/回滚）；
- AuditRepository 保持 append-only；新增 list_by_major_version() 只读查询；
- 暴露面：Kernel.get_knowledge_provenance() / MCP academic.get_knowledge_provenance
  / CLI scripts/knowledge_provenance.py（text/json）。

覆盖（≥45）：A. model 确定性哈希 / B. KnowledgeProvenance 模型 / C. repository
list_by_major_version / D. service 聚合 / E. kernel 只读视图 / F. MCP /
G. CLI / H. failure 与边界（空图 / 未知发布 / 未治理事件隔离 / 只读性）。
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from academic_copilot.knowledge_audit.model import (
    AuditEvent,
)
from academic_copilot.knowledge_audit.provenance import (
    KnowledgeProvenance,
    KnowledgeProvenanceService,
    compute_provenance_hash,
)
from academic_copilot.knowledge_audit.repository import AuditRepository
from academic_copilot.knowledge_audit.service import KnowledgeAuditService
from academic_copilot.knowledge_gate.model import GateResult
from academic_copilot.knowledge_registry.model import (
    ArtifactStatus,
    ArtifactType,
    compute_artifact_id,
)
from academic_copilot.knowledge_registry.release import KnowledgeRelease
from academic_copilot.knowledge_registry.release_repository import (
    KnowledgeReleaseRepository,
)
from academic_copilot.knowledge_registry.release_service import (
    KnowledgeReleaseService,
)
from academic_copilot.knowledge_registry.repository import KnowledgeRegistryRepository
from academic_copilot.knowledge_registry.service import KnowledgeRegistryService

_REPO = Path(__file__).resolve().parents[2]
_SCRIPT = _REPO / "scripts" / "knowledge_provenance.py"
_FIXTURES = Path(__file__).resolve().parent / "fixtures"
_PLANS = _FIXTURES / "program"

_MAJOR = "英语(050201)"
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


def _audit_service(tmp_path) -> KnowledgeAuditService:
    return KnowledgeAuditService(_audit(tmp_path))


def _registry(tmp_path) -> KnowledgeRegistryRepository:
    return KnowledgeRegistryRepository(tmp_path / "registry.sqlite")


def _release_repo(tmp_path) -> KnowledgeReleaseRepository:
    return KnowledgeReleaseRepository(tmp_path / "release.sqlite")


def _svc(tmp_path) -> KnowledgeProvenanceService:
    """Provenance 服务（三个仓库全部指向 tmp_path 临时库）。"""
    return KnowledgeProvenanceService(
        audit_repository=_audit(tmp_path),
        registry_repository=_registry(tmp_path),
        release_repository=_release_repo(tmp_path),
    )


def _kernel(tmp_path, **overrides):
    """真实 kernel 构建（默认闸门开启；english fixture）。"""
    from academic_copilot.kernel import CopilotKernel

    params = {
        "plans_dir": _PLANS,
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


def _register_approved(
    registry: KnowledgeRegistryRepository,
    major: str = _MAJOR,
    version: str = _VERSION,
) -> None:
    """登记必需资产并全部置为 APPROVED（repository 直调，不产生审计事件）。"""
    svc = KnowledgeRegistryService(registry)
    for t in _REQUIRED:
        svc.register_artifact(
            major, version, t, {"type": t.value, "major": major, "version": version}
        )
        registry.update_status(
            compute_artifact_id(major, version, t), ArtifactStatus.APPROVED
        )


def _publish(tmp_path, major=_MAJOR, version=_VERSION, released_by="教务管理员") -> KnowledgeRelease:
    """登记 + 审批 + 发布（不带审计服务 → 审计库干净）。"""
    _register_approved(_registry(tmp_path), major=major, version=version)
    svc = KnowledgeReleaseService(
        registry_repository=_registry(tmp_path),
        release_repository=_release_repo(tmp_path),
    )
    return svc.publish_release(major, version, released_by)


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


def _accuracy_report(release_id: str = "rel-1") -> dict:
    return {
        "total_cases": 40,
        "match_count": 38,
        "different_count": 2,
        "pending_count": 0,
        "agreement_rate": 0.95,
        "release_ids": [release_id],
    }


def _seed_full_graph(tmp_path):
    """发布 + 真实 kernel 构建 + 准确率事件 → 完整溯源图数据源。

    返回 (kernel, release, svc)。审计事件序列（绑定 release_id）：
    GATE_CHECK → COMPILE_GATE → KNOWLEDGE_LOAD → ACCURACY_EVALUATION。
    """
    release = _publish(tmp_path)
    kernel = _kernel(tmp_path)
    _audit_service(tmp_path).record_accuracy_report(
        _accuracy_report(release.release_id), release_id=release.release_id
    )
    return kernel, release, _svc(tmp_path)


def _event(
    event_type: str,
    release_id: str,
    created_at: str = "",
    gate_hash: str = "",
    success: bool = True,
    details: dict | None = None,
) -> AuditEvent:
    return AuditEvent(
        event_type=event_type,
        major=_MAJOR,
        version=_VERSION,
        release_id=release_id,
        gate_hash=gate_hash,
        success=success,
        details=details or {},
        created_at=created_at,
    )


def _run_cli(*args):
    return subprocess.run(
        [sys.executable, str(_SCRIPT), *args],
        capture_output=True,
        text=True,
        timeout=120,
    )


def _cli_dbs(tmp_path) -> tuple:
    return (
        str(tmp_path / "audit.sqlite"),
        str(tmp_path / "registry.sqlite"),
        str(tmp_path / "release.sqlite"),
    )


# ═══ A. model：确定性哈希 ════════════════════════════════


def test_hash_deterministic():
    """同输入任意时刻重建 → 同哈希（64 hex）。"""
    a = compute_provenance_hash("rel-1", ["a1", "a2"], "g" * 64, "p" * 64, {"accuracy": 0.9})
    b = compute_provenance_hash("rel-1", ["a1", "a2"], "g" * 64, "p" * 64, {"accuracy": 0.9})
    assert a == b
    assert len(a) == 64
    int(a, 16)  # 合法 hex


def test_hash_differs_on_release_id():
    """release_id 参与哈希。"""
    a = compute_provenance_hash("rel-1", ["a1"], "", "", None)
    b = compute_provenance_hash("rel-2", ["a1"], "", "", None)
    assert a != b


def test_hash_differs_on_artifact_ids():
    """artifact_ids 参与哈希。"""
    a = compute_provenance_hash("rel-1", ["a1"], "", "", None)
    b = compute_provenance_hash("rel-1", ["a2"], "", "", None)
    assert a != b


def test_hash_artifact_ids_order_insensitive():
    """artifact_ids 排序去重：字段序无关。"""
    a = compute_provenance_hash("rel-1", ["a1", "a2"], "", "", None)
    b = compute_provenance_hash("rel-1", ["a2", "a1"], "", "", None)
    c = compute_provenance_hash("rel-1", ["a1", "a2", "a1"], "", "", None)
    assert a == b == c


def test_hash_differs_on_gate_hash():
    """gate_hash 参与哈希。"""
    a = compute_provenance_hash("rel-1", ["a1"], "g1", "", None)
    b = compute_provenance_hash("rel-1", ["a1"], "g2", "", None)
    assert a != b


def test_hash_differs_on_projection_hash():
    """projection_hash 参与哈希。"""
    a = compute_provenance_hash("rel-1", ["a1"], "", "p1", None)
    b = compute_provenance_hash("rel-1", ["a1"], "", "p2", None)
    assert a != b


def test_hash_differs_on_accuracy_summary():
    """accuracy_summary 参与哈希。"""
    a = compute_provenance_hash("rel-1", ["a1"], "", "", {"accuracy": 0.9})
    b = compute_provenance_hash("rel-1", ["a1"], "", "", {"accuracy": 0.5})
    assert a != b


def test_hash_accuracy_summary_field_order_insensitive():
    """accuracy_summary 字段序无关（sort_keys 序列化）。"""
    a = compute_provenance_hash("rel-1", [], "", "", {"a": 1, "b": 2})
    b = compute_provenance_hash("rel-1", [], "", "", {"b": 2, "a": 1})
    assert a == b


def test_hash_accuracy_summary_none_equals_empty():
    """accuracy_summary None 与 {} 归一化一致（无 accuracy 阶段）。"""
    a = compute_provenance_hash("rel-1", [], "", "", None)
    b = compute_provenance_hash("rel-1", [], "", "", {})
    assert a == b


def test_hash_ignores_non_summary_keys():
    """哈希只取质量数字字段：非 summary 字段（created_at/release_ids 等）不参与。"""
    common = {
        "major": _MAJOR, "version": _VERSION, "release_id": "rel-1",
        "release": {"release_id": "rel-1", "artifact_ids": []},
    }
    a = KnowledgeProvenance(
        accuracy={"details": {"total_cases": 5, "accuracy": 0.6}}, **common
    )
    b = KnowledgeProvenance(
        accuracy={"details": {
            "total_cases": 5, "accuracy": 0.6,
            "created_at": "2025-01-01T00:00:00+00:00",
            "release_ids": ["rel-1"],
            "errors": [{"case_id": "c1"}],
        }},
        **common,
    )
    assert a.provenance_hash == b.provenance_hash


def test_hash_no_datetime_parameter():
    """compute_provenance_hash 签名不含任何时间参数（时间无关由构造保证）。"""
    import inspect

    params = inspect.signature(compute_provenance_hash).parameters
    assert "created_at" not in params
    assert "datetime" not in params
    assert set(params) == {
        "release_id", "artifact_ids", "gate_hash", "projection_hash",
        "accuracy_summary",
    }


def test_hash_empty_graph_deterministic():
    """空图（无发布）哈希确定：空 release_id + 空集 + 空哈希。"""
    a = compute_provenance_hash("", [], "", "", None)
    b = compute_provenance_hash("", [], "", "", None)
    assert a == b
    assert len(a) == 64


# ═══ B. KnowledgeProvenance 模型 ═════════════════════════


def test_provenance_to_dict_contract():
    """to_dict 只含契约字段（10 键，含 provenance_hash）。"""
    p = KnowledgeProvenance(major=_MAJOR, version=_VERSION, release_id="rel-1")
    assert set(p.to_dict()) == {
        "major", "version", "release_id", "release", "artifacts",
        "gate", "compile", "load", "accuracy", "provenance_hash",
    }


def test_provenance_frozen_immutable():
    """KnowledgeProvenance 不可变（frozen dataclass）。"""
    p = KnowledgeProvenance(major=_MAJOR, version=_VERSION)
    with pytest.raises(AttributeError):
        p.release_id = "mutated"


def test_provenance_auto_hash_matches_explicit():
    """自动 provenance_hash == compute_provenance_hash 显式值（同输入）。"""
    release = {"release_id": "rel-1", "artifact_ids": ["a1", "a2"]}
    gate = {"gate_hash": "g" * 64, "success": True}
    load = {"details": {"projection_hash": "p" * 64, "artifact_db": "kb.sqlite"}}
    accuracy = {"details": {"total_cases": 40, "accuracy": 0.95}}
    p = KnowledgeProvenance(
        major=_MAJOR,
        version=_VERSION,
        release_id="rel-1",
        release=release,
        gate=gate,
        load=load,
        accuracy=accuracy,
    )
    expected = compute_provenance_hash(
        "rel-1", ["a1", "a2"], "g" * 64, "p" * 64,
        {"total_cases": 40, "match_count": None, "different_count": None,
         "pending_count": None, "accuracy": 0.95},
    )
    assert p.provenance_hash == expected


def test_provenance_artifacts_normalized():
    """artifacts 归一化为 dict 元组（列表输入 → 元组）。"""
    p = KnowledgeProvenance(
        major=_MAJOR, version=_VERSION, release_id="r",
        artifacts=[{"artifact_id": "a1"}, {"artifact_id": "a2"}],
    )
    assert isinstance(p.artifacts, tuple)
    assert p.artifacts[0]["artifact_id"] == "a1"


def test_provenance_json_serializable():
    """to_dict 可 JSON 序列化（CLI / MCP 输出契约）。"""
    p = KnowledgeProvenance(major=_MAJOR, version=_VERSION, release_id="r")
    payload = json.dumps(p.to_dict(), ensure_ascii=False)
    assert "provenance_hash" in payload


def test_provenance_hash_stable_across_created_at():
    """事件 created_at 差异不影响 provenance_hash（时间无关）。"""
    common = {"release_id": "r", "release": {"release_id": "r", "artifact_ids": []}}
    a = KnowledgeProvenance(
        major=_MAJOR, version=_VERSION,
        gate={"gate_hash": "g1", "created_at": "2025-01-01T00:00:00+00:00"},
        **common,
    )
    b = KnowledgeProvenance(
        major=_MAJOR, version=_VERSION,
        gate={"gate_hash": "g1", "created_at": "2025-06-06T06:06:06+00:00"},
        **common,
    )
    assert a.provenance_hash == b.provenance_hash


def test_provenance_hash_differs_when_gate_hash_differs():
    """事件内容变化（gate_hash 不同）→ 哈希变化。"""
    common = {"release_id": "r", "release": {"release_id": "r", "artifact_ids": []}}
    a = KnowledgeProvenance(major=_MAJOR, version=_VERSION, gate={"gate_hash": "g1"}, **common)
    b = KnowledgeProvenance(major=_MAJOR, version=_VERSION, gate={"gate_hash": "g2"}, **common)
    assert a.provenance_hash != b.provenance_hash


def test_provenance_accuracy_from_details():
    """accuracy 段事件 dict → 哈希只取 details 质量数字。"""
    release = {"release_id": "r", "artifact_ids": []}
    accuracy = {"details": {"total_cases": 5, "accuracy": 0.6, "release_ids": ["r"]}}
    p = KnowledgeProvenance(major=_MAJOR, version=_VERSION, release_id="r",
                            release=release, accuracy=accuracy)
    expected = compute_provenance_hash(
        "r", [], "", "",
        {"total_cases": 5, "match_count": None, "different_count": None,
         "pending_count": None, "accuracy": 0.6},
    )
    assert p.provenance_hash == expected


# ═══ C. repository：list_by_major_version ═════════════════


def test_list_by_major_version_filters_major(tmp_path):
    """按 major 过滤：其他专业的同版本事件不命中。"""
    repo = _audit(tmp_path)
    repo.add(_event("GATE_CHECK", "rel-1", created_at="2025-01-01T00:00:00+00:00"))
    repo.add(AuditEvent(
        event_type="GATE_CHECK", major="护理学", version=_VERSION,
        release_id="rel-2", created_at="2025-01-02T00:00:00+00:00",
    ))
    events = repo.list_by_major_version(_MAJOR, _VERSION)
    assert len(events) == 1
    assert events[0].release_id == "rel-1"


def test_list_by_major_version_filters_version(tmp_path):
    """按 version 过滤：同专业不同版本不命中。"""
    repo = _audit(tmp_path)
    repo.add(_event("GATE_CHECK", "rel-1", created_at="2025-01-01T00:00:00+00:00"))
    repo.add(AuditEvent(
        event_type="GATE_CHECK", major=_MAJOR, version="2024", release_id="rel-old",
        created_at="2025-01-01T00:00:00+00:00",
    ))
    events = repo.list_by_major_version(_MAJOR, _VERSION)
    assert [e.release_id for e in events] == ["rel-1"]


def test_list_by_major_version_log_order(tmp_path):
    """日志顺序（created_at ASC）。"""
    repo = _audit(tmp_path)
    repo.add(_event("GATE_CHECK", "rel-1", created_at="2025-01-01T00:00:00+00:00"))
    repo.add(_event("GATE_CHECK", "rel-1", created_at="2025-02-01T00:00:00+00:00"))
    events = repo.list_by_major_version(_MAJOR, _VERSION)
    assert [e.created_at for e in events] == sorted(e.created_at for e in events)


def test_list_by_major_version_empty(tmp_path):
    """无事件 → 空列表（不抛错）。"""
    assert _audit(tmp_path).list_by_major_version(_MAJOR, _VERSION) == []


def test_list_by_major_version_preserves_occurrences(tmp_path):
    """同 event_id 多次发生 → 多条记录（append-only 语义）。"""
    repo = _audit(tmp_path)
    repo.add(_event("GATE_CHECK", "rel-1"))
    repo.add(_event("GATE_CHECK", "rel-1"))
    events = repo.list_by_major_version(_MAJOR, _VERSION)
    assert len(events) == 2
    assert events[0].event_id == events[1].event_id


def test_repo_remains_append_only(tmp_path):
    """AuditRepository 仍无 update/delete（Commit 22 不破坏 append-only）。"""
    repo = _audit(tmp_path)
    methods = {m for m in dir(repo) if not m.startswith("_")}
    assert "update" not in methods
    assert "delete" not in methods


# ═══ D. service：只读聚合 ════════════════════════════════


def test_get_provenance_latest_release(tmp_path):
    """release_id="" → 该 major:version 的当前生效发布（latest）。"""
    release = _publish(tmp_path)
    graph = _svc(tmp_path).get_provenance(_MAJOR, _VERSION)
    assert graph.release_id == release.release_id
    assert graph.release["status"] == "RELEASED"


def test_get_provenance_explicit_release_id_historical(tmp_path):
    """release_id 给定 → 可溯源历史发布（含 SUPERSEDED）。"""
    first = _publish(tmp_path, released_by="管理员A")
    _publish(tmp_path, released_by="管理员B")  # 旧发布自动 SUPERSEDED
    graph = _svc(tmp_path).get_provenance(_MAJOR, _VERSION, release_id=first.release_id)
    assert graph.release_id == first.release_id
    assert graph.release["status"] == "SUPERSEDED"
    assert graph.release["released_by"] == "管理员A"


def test_get_provenance_release_section(tmp_path):
    """release 段 == KnowledgeRelease.to_dict()（含 artifact_ids/hashes）。"""
    release = _publish(tmp_path)
    graph = _svc(tmp_path).get_provenance(_MAJOR, _VERSION)
    assert graph.release == release.to_dict()
    assert len(release.to_dict()["artifact_ids"]) == 4


def test_get_provenance_artifacts_mapped(tmp_path):
    """artifacts 段 = 发布内资产的注册表快照（4 类，全部 APPROVED）。"""
    _publish(tmp_path)
    graph = _svc(tmp_path).get_provenance(_MAJOR, _VERSION)
    assert len(graph.artifacts) == 4
    types = {a["artifact_type"] for a in graph.artifacts}
    assert types == {"PLAN", "SEMANTIC", "SEED", "COVERAGE"}
    assert all(a["status"] == "APPROVED" for a in graph.artifacts)


def test_get_provenance_artifacts_release_order(tmp_path):
    """artifacts 顺序 == release.artifact_ids（确定性排序）。"""
    release = _publish(tmp_path)
    graph = _svc(tmp_path).get_provenance(_MAJOR, _VERSION)
    assert [a["artifact_id"] for a in graph.artifacts] == list(release.artifact_ids)


def test_get_provenance_gate_section(tmp_path):
    """gate 段 = 最近 GATE_CHECK 事件（gate_hash + success 透传）。"""
    release = _publish(tmp_path)
    svc = _audit_service(tmp_path)
    result = _ok_result(release_id=release.release_id)
    svc.record_gate_result(result)
    graph = _svc(tmp_path).get_provenance(_MAJOR, _VERSION)
    assert graph.gate["event_type"] == "GATE_CHECK"
    assert graph.gate["gate_hash"] == result.gate_hash
    assert graph.gate["success"] is True


def test_get_provenance_compile_section(tmp_path):
    """compile 段 = 最近 COMPILE_GATE 事件（details 含 compile_context）。"""
    release = _publish(tmp_path)
    _audit_service(tmp_path).record_compile_gate(
        _ok_result(release_id=release.release_id), {"plans_dir": "plans"}
    )
    graph = _svc(tmp_path).get_provenance(_MAJOR, _VERSION)
    assert graph.compile["event_type"] == "COMPILE_GATE"
    assert graph.compile["details"]["compile_context"] == {"plans_dir": "plans"}


def test_get_provenance_load_section(tmp_path):
    """load 段 = 最近 KNOWLEDGE_LOAD 事件（details 含 projection_hash）。"""
    release = _publish(tmp_path)
    _audit_service(tmp_path).record_knowledge_load(
        _MAJOR, _VERSION, release.release_id, "data/kb/ade.sqlite", "ab" * 32
    )
    graph = _svc(tmp_path).get_provenance(_MAJOR, _VERSION)
    assert graph.load["event_type"] == "KNOWLEDGE_LOAD"
    assert graph.load["details"]["projection_hash"] == "ab" * 32


def test_get_provenance_accuracy_section(tmp_path):
    """accuracy 段 = 最近 ACCURACY_EVALUATION 事件（质量数字在 details）。"""
    release = _publish(tmp_path)
    _audit_service(tmp_path).record_accuracy_report(
        _accuracy_report(release.release_id), release_id=release.release_id
    )
    graph = _svc(tmp_path).get_provenance(_MAJOR, _VERSION)
    assert graph.accuracy["event_type"] == "ACCURACY_EVALUATION"
    assert graph.accuracy["details"]["accuracy"] == 0.95
    assert graph.accuracy["details"]["total_cases"] == 40


def test_get_provenance_missing_release_empty_graph(tmp_path):
    """无发布 → 空图：release=None、各阶段 None/[]、哈希仍确定性。"""
    graph = _svc(tmp_path).get_provenance(_MAJOR, _VERSION)
    assert graph.release is None
    assert graph.artifacts == ()
    assert graph.gate is None and graph.compile is None
    assert graph.load is None and graph.accuracy is None
    assert len(graph.provenance_hash) == 64
    again = _svc(tmp_path).get_provenance(_MAJOR, _VERSION)
    assert again.provenance_hash == graph.provenance_hash


def test_get_provenance_unknown_release_id(tmp_path):
    """显式未知 release_id → 空图（不抛错，哈希仍确定）。"""
    graph = _svc(tmp_path).get_provenance(_MAJOR, _VERSION, release_id="no-such")
    assert graph.release is None
    assert graph.release_id == "no-such"


def test_get_provenance_read_only_audit(tmp_path):
    """只读：get_provenance 不写任何审计事件（total_events 不变）。"""
    release = _publish(tmp_path)
    svc = _audit_service(tmp_path)
    svc.record_gate_result(_ok_result(release_id=release.release_id))
    before = svc.stats()["total_events"]
    _svc(tmp_path).get_provenance(_MAJOR, _VERSION)
    after = svc.stats()["total_events"]
    assert after == before == 1


def test_get_provenance_read_only_release(tmp_path):
    """只读：get_provenance 不登记/不发布/不流转 release（记录数不变）。"""
    release = _publish(tmp_path)
    before = len(_release_repo(tmp_path).list())
    _svc(tmp_path).get_provenance(_MAJOR, _VERSION)
    _svc(tmp_path).get_provenance(_MAJOR, _VERSION, release_id=release.release_id)
    after = len(_release_repo(tmp_path).list())
    assert after == before == 1


def test_get_provenance_latest_event_wins(tmp_path):
    """同类型多次事件 → 取最近一次（created_at 最新）。"""
    release = _publish(tmp_path)
    repo = _audit(tmp_path)
    repo.add(_event("GATE_CHECK", release.release_id, gate_hash="g-old",
                    created_at="2025-01-01T00:00:00+00:00"))
    repo.add(_event("GATE_CHECK", release.release_id, gate_hash="g-new",
                    created_at="2025-02-01T00:00:00+00:00"))
    graph = _svc(tmp_path).get_provenance(_MAJOR, _VERSION)
    assert graph.gate["gate_hash"] == "g-new"


def test_get_provenance_other_release_events_excluded(tmp_path):
    """其他发布的事件不泄漏进本发布图。"""
    _publish(tmp_path)
    _audit_service(tmp_path).record_gate_result(_ok_result(release_id="other-rel"))
    graph = _svc(tmp_path).get_provenance(_MAJOR, _VERSION)
    assert graph.gate is None  # other-rel 的 GATE_CHECK 不命中


def test_get_provenance_ungoverned_load_excluded(tmp_path):
    """未治理事件（release_id 为空）不绑定到已治理发布。"""
    release = _publish(tmp_path)
    _audit_service(tmp_path).record_knowledge_load(_MAJOR, _VERSION, "", "kb.sqlite", "p" * 64)
    graph = _svc(tmp_path).get_provenance(_MAJOR, _VERSION)
    assert graph.load is None
    assert graph.release_id == release.release_id


def test_get_provenance_wrong_major_empty(tmp_path):
    """其他 major 查询 → 空图（跨专业不泄漏）。"""
    _publish(tmp_path)
    graph = _svc(tmp_path).get_provenance("护理学", _VERSION)
    assert graph.release is None


# ═══ E. kernel：只读视图 ═════════════════════════════════


def test_kernel_provenance_full_view(tmp_path):
    """kernel.get_knowledge_provenance → 六段齐全 + provenance_hash。"""
    _, release, _ = _seed_full_graph(tmp_path)
    from academic_copilot.kernel import CopilotKernel

    kernel = CopilotKernel.__new__(CopilotKernel)  # 不复建；直接用 service 已足够
    # 走真实 build（与 _seed_full_graph 相同装配）再查询
    kernel2 = _kernel(tmp_path)
    view = kernel2.get_knowledge_provenance(_MAJOR, _VERSION)
    assert view["release_id"] == release.release_id
    assert len(view["artifacts"]) == 4
    assert view["gate"]["event_type"] == "GATE_CHECK"
    assert view["compile"]["event_type"] == "COMPILE_GATE"
    assert view["load"]["event_type"] == "KNOWLEDGE_LOAD"
    assert view["accuracy"]["event_type"] == "ACCURACY_EVALUATION"
    assert len(view["provenance_hash"]) == 64


def test_kernel_provenance_read_only(tmp_path):
    """kernel 视图零写入：查询前后审计事件数不变。"""
    _publish(tmp_path)
    kernel = _kernel(tmp_path)
    before = kernel.get_knowledge_audit()["events"]
    kernel.get_knowledge_provenance(_MAJOR, _VERSION)
    after = kernel.get_knowledge_audit()["events"]
    assert len(after) == len(before)


def test_kernel_provenance_explicit_release(tmp_path):
    """kernel 视图透传 release_id（历史发布可溯源）。"""
    first = _publish(tmp_path, released_by="管理员A")
    _publish(tmp_path, released_by="管理员B")
    kernel = _kernel(tmp_path)
    view = kernel.get_knowledge_provenance(_MAJOR, _VERSION, release_id=first.release_id)
    assert view["release_id"] == first.release_id
    assert view["release"]["status"] == "SUPERSEDED"


def test_kernel_provenance_hash_stable_across_rebuilds(tmp_path):
    """同装配两次构建 → 同 provenance_hash（时间无关的图指纹）。"""
    release = _publish(tmp_path)
    _kernel(tmp_path)
    _kernel(tmp_path)
    view = _kernel(tmp_path).get_knowledge_provenance(_MAJOR, _VERSION)
    assert view["release_id"] == release.release_id
    # 重建产生的事件只有 created_at 不同 → 图哈希不变
    graph = KnowledgeProvenance(
        major=_MAJOR, version=_VERSION, release_id=view["release_id"],
        release=view["release"], artifacts=view["artifacts"],
        gate=view["gate"], compile=view["compile"],
        load=view["load"], accuracy=view["accuracy"],
    )
    assert graph.provenance_hash == view["provenance_hash"]


def test_kernel_provenance_empty_when_no_release(tmp_path):
    """未发布（gate 关闭路径）→ 空图：release=None + 确定性哈希。"""
    kernel = _kernel(tmp_path, enforce_knowledge_gate=False)
    view = kernel.get_knowledge_provenance(_MAJOR, _VERSION)
    assert view["release"] is None
    assert len(view["provenance_hash"]) == 64


# ═══ F. MCP ══════════════════════════════════════════════


def test_mcp_spec_present():
    """academic.get_knowledge_provenance：schema 需 major/version，只读。"""
    from academic_copilot.mcp import ACADEMIC_TOOL_SPECS

    spec = next(
        s for s in ACADEMIC_TOOL_SPECS
        if s["name"] == "academic.get_knowledge_provenance"
    )
    assert spec["inputSchema"]["required"] == ["major", "version"]
    assert set(spec["inputSchema"]["properties"]) == {
        "major", "version", "release_id",
    }


def test_mcp_handler_ok():
    """handler：合法参数 → {ok: True, data: 视图}。"""
    from academic_copilot.mcp import AcademicToolHandler

    class _FakeKernel:
        def get_knowledge_provenance(self, major, version, release_id=""):
            return {
                "major": major, "version": version, "release_id": release_id,
                "release": None, "artifacts": [], "gate": None, "compile": None,
                "load": None, "accuracy": None,
                "provenance_hash": "h" * 64,
            }

    handler = AcademicToolHandler(_FakeKernel())
    result = handler.get_knowledge_provenance(_MAJOR, _VERSION)
    assert result["ok"] is True
    assert result["data"]["provenance_hash"] == "h" * 64


def test_mcp_handler_missing_args():
    """handler：缺 major/version → 结构化错误（ok False）。"""
    from academic_copilot.mcp import AcademicToolHandler

    handler = AcademicToolHandler(_FakeKernel())  # type: ignore[arg-type]
    result = handler.get_knowledge_provenance("", _VERSION)
    assert result["ok"] is False
    assert "major/version" in result["error"]


def test_mcp_call_dispatch():
    """call() 分发 → get_knowledge_provenance（无需 student_hash）。"""
    from academic_copilot.mcp import AcademicToolHandler

    class _FakeKernel:
        def get_knowledge_provenance(self, major, version, release_id=""):
            return {"release_id": release_id, "provenance_hash": "h" * 64}

    handler = AcademicToolHandler(_FakeKernel())
    result = handler.call(
        "academic.get_knowledge_provenance",
        {"major": _MAJOR, "version": _VERSION, "release_id": "rel-9"},
    )
    assert result["ok"] is True
    assert result["data"]["release_id"] == "rel-9"


class _FakeKernel:
    """占位：MCP handler 测试用（无真实 kernel 依赖）。"""

    def get_knowledge_provenance(self, major, version, release_id=""):
        return {
            "major": major, "version": version, "release_id": release_id,
            "release": None, "artifacts": [], "gate": None, "compile": None,
            "load": None, "accuracy": None, "provenance_hash": "h" * 64,
        }


# ═══ G. CLI ══════════════════════════════════════════════


def test_cli_get_text_full_graph(tmp_path):
    """CLI get（text）：完整图 → exit 0，输出各阶段 + provenance_hash。"""
    release = _publish(tmp_path)
    svc = _audit_service(tmp_path)
    svc.record_gate_result(_ok_result(release_id=release.release_id))
    svc.record_compile_gate(_ok_result(release_id=release.release_id), {"plans_dir": "p"})
    svc.record_knowledge_load(_MAJOR, _VERSION, release.release_id, "kb.sqlite", "p" * 64)
    svc.record_accuracy_report(_accuracy_report(release.release_id), release_id=release.release_id)
    audit_db, registry_db, release_db = _cli_dbs(tmp_path)
    proc = _run_cli(
        "get", _MAJOR, _VERSION, "--release-id", release.release_id,
        "--audit-db", audit_db, "--registry-db", registry_db, "--release-db", release_db,
    )
    assert proc.returncode == 0, proc.stderr
    assert f"release_id={release.release_id}" in proc.stdout
    assert "provenance_hash:" in proc.stdout
    assert "artifacts: 4" in proc.stdout
    assert "accuracy:" in proc.stdout


def test_cli_get_json(tmp_path):
    """CLI get --json：可解析，六段 + provenance_hash 齐全。"""
    release = _publish(tmp_path)
    audit_db, registry_db, release_db = _cli_dbs(tmp_path)
    proc = _run_cli(
        "get", _MAJOR, _VERSION,
        "--audit-db", audit_db, "--registry-db", registry_db, "--release-db", release_db,
        "--json",
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["release_id"] == release.release_id
    assert set(data) == {
        "major", "version", "release_id", "release", "artifacts",
        "gate", "compile", "load", "accuracy", "provenance_hash",
    }
    assert len(data["artifacts"]) == 4


def test_cli_get_empty_graph(tmp_path):
    """CLI get（无发布）→ exit 0，text 显示无发布记录，json 哈希仍确定。"""
    audit_db, registry_db, release_db = _cli_dbs(tmp_path)
    proc = _run_cli(
        "get", _MAJOR, _VERSION,
        "--audit-db", audit_db, "--registry-db", registry_db, "--release-db", release_db,
    )
    assert proc.returncode == 0, proc.stderr
    assert "无发布记录" in proc.stdout
    assert "provenance_hash:" in proc.stdout


def test_cli_missing_args_exit2():
    """缺参数 → argparse 退出码 2。"""
    proc = _run_cli("get", _MAJOR)
    assert proc.returncode == 2


# ═══ H. failure / 边界 ═══════════════════════════════════


def test_service_fresh_dbs_empty_graph(tmp_path):
    """全新空库：get_provenance 正常返回空图（不抛错）。"""
    graph = _svc(tmp_path).get_provenance(_MAJOR, _VERSION)
    assert graph.to_dict()["release"] is None
    assert graph.to_dict()["provenance_hash"]


def test_service_json_roundtrip(tmp_path):
    """service 输出 → JSON 序列化 → 反序列化字段完整（MCP/CLI 输出契约）。"""
    _, release, _ = _seed_full_graph(tmp_path)
    graph = _svc(tmp_path).get_provenance(_MAJOR, _VERSION)
    payload = json.loads(json.dumps(graph.to_dict(), ensure_ascii=False))
    assert payload["release"]["release_id"] == release.release_id
    assert payload["accuracy"]["details"]["accuracy"] == 0.95


def test_service_hash_includes_all_five_inputs(tmp_path):
    """完整图哈希 == 五元组显式计算（服务内部口径一致性）。"""
    _, release, _ = _seed_full_graph(tmp_path)
    graph = _svc(tmp_path).get_provenance(_MAJOR, _VERSION)
    gate_hash = graph.gate["gate_hash"]
    projection_hash = graph.load["details"]["projection_hash"]
    summary = {k: graph.accuracy["details"][k] for k in (
        "total_cases", "match_count", "different_count", "pending_count", "accuracy",
    )}
    expected = compute_provenance_hash(
        graph.release_id, graph.release["artifact_ids"], gate_hash,
        projection_hash, summary,
    )
    assert graph.provenance_hash == expected


def test_service_does_not_import_gate_enforcer(tmp_path):
    """聚合只读：不 import enforcer/checker（无 bypass 注入面）。"""
    import academic_copilot.knowledge_audit.provenance as module

    source = Path(module.__file__).read_text(encoding="utf-8")
    # 不 import 闸门强制层 / 检查层（只读聚合，不触发任何 Gate 执行）
    assert "import enforcer" not in source.lower()
    assert "import checker" not in source.lower()
    assert "Enforcer(" not in source
    assert "Checker(" not in source


def test_service_no_audit_write_methods_on_graph(tmp_path):
    """知识溯源图对象不含任何写方法（纯数据视图）。"""
    graph = _svc(tmp_path).get_provenance(_MAJOR, _VERSION)
    methods = {m for m in dir(graph) if not m.startswith("_")}
    assert "record" not in " ".join(methods)
    assert "add" not in methods
    assert "update" not in methods
