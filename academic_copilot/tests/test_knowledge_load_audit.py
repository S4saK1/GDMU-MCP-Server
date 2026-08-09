"""测试：Knowledge Load Audit Boundary（Commit 21 Step 5）。

在 Commit 18/19/20 的 immutable knowledge audit 基础上，补齐 **Runtime 知识
加载阶段**的不可变审计：

- KNOWLEDGE_LOAD  知识加载成功（KnowledgeRepository 构造）后记录；details
                  仅含 {artifact_db, projection_hash}——禁止敏感信息；
- 失败不记录：加载失败（compile / build_projection / gate 抛错）时无事件；
- 审计是观察者：审计写入失败（含 projection_hash 计算异常）绝不影响加载；
- 接线点：kernel.build() 的 KnowledgeRepository 构造之后（唯一加载边界）。

覆盖（≥36）：A. model 确定性哈希 / B. service record / C. kernel 加载集成 /
D. 审计失败隔离 / E. 无敏感数据 / F. 事件顺序 / G. 回归（append-only / 视图 /
CLI / MCP 只读）。
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from academic_copilot.evaluation.repository import EvaluationRepository
from academic_copilot.evaluation.service import AccuracyService
from academic_copilot.knowledge_audit.model import (
    AuditEvent,
    AuditEventType,
    compute_event_id,
)
from academic_copilot.knowledge_audit.repository import AuditRepository
from academic_copilot.knowledge_audit.service import KnowledgeAuditService
from academic_copilot.knowledge_gate.exceptions import KnowledgeGateError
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
_SCRIPT = _REPO / "scripts" / "knowledge_audit.py"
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


def _kernel(tmp_path, **overrides):
    """真实 kernel 构建（默认闸门开启；english fixture 无需发布校验时传空仓库）。"""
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


def _publish(tmp_path, major=_MAJOR, version=_VERSION) -> KnowledgeRelease:
    """登记 + 审批 + 发布（不带审计服务 → kernel 构建前审计库干净）。"""
    _register_approved(_registry(tmp_path), major=major, version=version)
    svc = KnowledgeReleaseService(
        registry_repository=_registry(tmp_path),
        release_repository=_release_repo(tmp_path),
    )
    return svc.publish_release(major, version, "教务管理员")


def _record_load(
    tmp_path,
    major=_MAJOR,
    version=_VERSION,
    release_id="rel-1",
    artifact_db="data/kb/ade.sqlite",
    projection_hash="a" * 64,
) -> AuditEvent:
    return _audit_service(tmp_path).record_knowledge_load(
        major=major,
        version=version,
        release_id=release_id,
        artifact_db=artifact_db,
        projection_hash=projection_hash,
    )


def _types(events) -> list[str]:
    """事件类型序列（AuditEvent 或 kernel 视图 dict 均可）。"""
    return [
        e["event_type"] if isinstance(e, dict) else e.event_type.value
        for e in events
    ]


def _run_cli(*args):
    return subprocess.run(
        [sys.executable, str(_SCRIPT), *args],
        capture_output=True,
        text=True,
        timeout=120,
    )


# ═══ A. model：确定性哈希 ════════════════════════════════


def test_event_id_deterministic():
    """KNOWLEDGE_LOAD event_id 确定性：同字段任意时刻重建 → 同标识。"""
    a = compute_event_id(AuditEventType.KNOWLEDGE_LOAD, _MAJOR, _VERSION, "rel-1", "", True)
    b = compute_event_id(AuditEventType.KNOWLEDGE_LOAD, _MAJOR, _VERSION, "rel-1", "", True)
    assert a == b
    assert len(a) == 16  # sha256[:16] hex


def test_event_id_matches_compute_event_id():
    """AuditEvent 自动生成的 event_id == compute_event_id 显式值。"""
    event = AuditEvent(
        event_type=AuditEventType.KNOWLEDGE_LOAD,
        major=_MAJOR,
        version=_VERSION,
        release_id="rel-1",
        success=True,
        details={"artifact_db": "kb.sqlite", "projection_hash": "a" * 64},
    )
    assert event.event_id == compute_event_id(
        AuditEventType.KNOWLEDGE_LOAD, _MAJOR, _VERSION, "rel-1", "", True
    )


def test_created_at_not_in_event_id():
    """created_at 不参与 event_id：同字段不同时间 → 同一标识。"""
    a = AuditEvent(
        event_type=AuditEventType.KNOWLEDGE_LOAD,
        major=_MAJOR,
        version=_VERSION,
        success=True,
        created_at="2025-01-01T00:00:00+00:00",
    )
    b = AuditEvent(
        event_type=AuditEventType.KNOWLEDGE_LOAD,
        major=_MAJOR,
        version=_VERSION,
        success=True,
        created_at="2025-06-06T06:06:06+00:00",
    )
    assert a.event_id == b.event_id


def test_event_id_differs_from_gate_check():
    """不同事件类型 → 不同 event_id（KNOWLEDGE_LOAD 独立于 GATE_CHECK）。"""
    a = compute_event_id(AuditEventType.KNOWLEDGE_LOAD, _MAJOR, _VERSION, "rel-1", "", True)
    b = compute_event_id(AuditEventType.GATE_CHECK, _MAJOR, _VERSION, "rel-1", "g" * 64, True)
    assert a != b


def test_event_id_differs_on_release_id():
    """release_id 参与 event_id：不同发布加载 → 不同标识。"""
    a = compute_event_id(AuditEventType.KNOWLEDGE_LOAD, _MAJOR, _VERSION, "rel-1", "", True)
    b = compute_event_id(AuditEventType.KNOWLEDGE_LOAD, _MAJOR, _VERSION, "rel-2", "", True)
    assert a != b


def test_enum_member_knowledge_load():
    """KNOWLEDGE_LOAD 枚举成员存在（Commit 18 保留类型，Commit 21 启用）。"""
    assert AuditEventType.KNOWLEDGE_LOAD.value == "KNOWLEDGE_LOAD"
    assert AuditEventType("KNOWLEDGE_LOAD") is AuditEventType.KNOWLEDGE_LOAD
    assert AuditEventType.KNOWLEDGE_LOAD in AuditEventType


# ═══ B. service record ═══════════════════════════════════


def test_service_record_fields(tmp_path):
    """record_knowledge_load 主字段：major / version / release_id / success。"""
    event = _record_load(tmp_path, release_id="rel-9")
    assert event.event_type == AuditEventType.KNOWLEDGE_LOAD
    assert event.major == _MAJOR
    assert event.version == _VERSION
    assert event.release_id == "rel-9"
    assert event.success is True


def test_service_record_details(tmp_path):
    """details 仅含 artifact_db + projection_hash（契约字段）。"""
    event = _record_load(
        tmp_path, artifact_db="data/kb/ade.sqlite", projection_hash="ab" * 32
    )
    assert event.details == {
        "artifact_db": "data/kb/ade.sqlite",
        "projection_hash": "ab" * 32,
    }


def test_service_record_persists(tmp_path):
    """记录落库：get 可读、内容往返一致。"""
    event = _record_load(tmp_path)
    got = _audit(tmp_path).get(event.event_id)
    assert got is not None
    assert got.event_type == AuditEventType.KNOWLEDGE_LOAD
    assert got.details["artifact_db"] == "data/kb/ade.sqlite"


def test_service_record_list_by_type(tmp_path):
    """list_by_type / get_history(event_type=KNOWLEDGE_LOAD) 可查。"""
    _record_load(tmp_path)
    events = _audit_service(tmp_path).get_history(event_type=AuditEventType.KNOWLEDGE_LOAD)
    assert len(events) == 1
    assert events[0].event_type == AuditEventType.KNOWLEDGE_LOAD


def test_service_record_release_id_filter(tmp_path):
    """按 release_id 过滤（发布关联查询）。"""
    _record_load(tmp_path, release_id="rel-1")
    _record_load(tmp_path, release_id="rel-2")
    svc = _audit_service(tmp_path)
    assert len(svc.get_history(release_id="rel-1")) == 1
    assert len(svc.get_history(release_id="rel-9")) == 0


def test_service_record_major_version_filter(tmp_path):
    """按 major/version 过滤。"""
    _record_load(tmp_path, major=_MAJOR, version=_VERSION)
    _record_load(tmp_path, major="护理学", version=_VERSION)
    svc = _audit_service(tmp_path)
    assert len(svc.get_history(major=_MAJOR, version=_VERSION)) == 1
    assert len(svc.get_history(major="护理学", version=_VERSION)) == 1


def test_service_record_returns_event(tmp_path):
    """返回 AuditEvent，to_dict 往返一致（JSON 可序列化）。"""
    event = _record_load(tmp_path)
    data = event.to_dict()
    assert data["event_type"] == "KNOWLEDGE_LOAD"
    assert data["success"] is True
    restored = AuditEvent(**data)
    assert restored.event_id == event.event_id
    json.dumps(data, ensure_ascii=False)  # 可序列化


# ═══ C. kernel 加载集成 ══════════════════════════════════


def test_kernel_build_records_knowledge_load(tmp_path):
    """kernel build（闸门开启）→ 知识加载成功后落 KNOWLEDGE_LOAD。"""
    _publish(tmp_path)
    kernel = _kernel(tmp_path)
    events = _audit_service(tmp_path).get_history(event_type=AuditEventType.KNOWLEDGE_LOAD)
    assert len(events) == 1
    event = events[0]
    assert event.success is True
    assert event.major == _MAJOR
    assert event.version == _VERSION
    assert event.release_id == kernel.get_knowledge_gate_status()["release_id"]


def test_kernel_load_details_artifact_db(tmp_path):
    """details.artifact_db = 加载的 ADE 知识库路径（真实加载目标）。"""
    _publish(tmp_path)
    _kernel(tmp_path)
    event = _audit_service(tmp_path).get_history(event_type=AuditEventType.KNOWLEDGE_LOAD)[0]
    assert event.details["artifact_db"] == str(tmp_path / "kb.sqlite")


def test_kernel_load_details_projection_hash_hex(tmp_path):
    """details.projection_hash = 64 hex（ADE L3 确定性投影哈希）。"""
    _publish(tmp_path)
    _kernel(tmp_path)
    event = _audit_service(tmp_path).get_history(event_type=AuditEventType.KNOWLEDGE_LOAD)[0]
    projection_hash = event.details["projection_hash"]
    assert len(projection_hash) == 64
    int(projection_hash, 16)  # 合法 hex


def test_kernel_build_event_order_gate_compile_load(tmp_path):
    """全新构建事件顺序：GATE_CHECK → COMPILE_GATE → KNOWLEDGE_LOAD。"""
    _publish(tmp_path)
    kernel = _kernel(tmp_path)
    types = _types(kernel.get_knowledge_audit()["events"])
    assert types == ["GATE_CHECK", "COMPILE_GATE", "KNOWLEDGE_LOAD"]


def test_kernel_load_failure_no_event(tmp_path):
    """加载失败（无发布 → gate fail-fast）→ 不记录 KNOWLEDGE_LOAD。"""
    with pytest.raises(KnowledgeGateError):
        _kernel(tmp_path)  # 空 registry/release → gate 拒绝加载
    events = _audit_service(tmp_path).get_history(event_type=AuditEventType.KNOWLEDGE_LOAD)
    assert events == []
    # 失败只留 GATE_CHECK failure（既有语义不受影响）
    gates = _audit_service(tmp_path).get_history(event_type=AuditEventType.GATE_CHECK)
    assert gates and all(e.success is False for e in gates)


def test_kernel_gate_disabled_load_recorded(tmp_path):
    """闸门显式关闭（单元测试路径）→ 加载仍记录；release_id 为空（未治理加载）。"""
    kernel = _kernel(tmp_path, enforce_knowledge_gate=False)
    events = _audit_service(tmp_path).get_history(event_type=AuditEventType.KNOWLEDGE_LOAD)
    assert len(events) == 1
    event = events[0]
    assert event.major == _MAJOR  # 从培养方案解析
    assert event.version == _VERSION
    assert event.release_id == ""
    assert kernel.get_knowledge_gate_status()["enforced"] is False


def test_kernel_reload_existing_db_records_load(tmp_path):
    """db 已存在（跳过编译）→ 加载仍记录（加载边界独立于编译）。"""
    _publish(tmp_path)
    _kernel(tmp_path)  # 首次：GATE_CHECK + COMPILE_GATE + KNOWLEDGE_LOAD
    _kernel(tmp_path, audit_db=str(tmp_path / "audit2.sqlite"))  # 复用 kb，新审计库
    types = _types(KnowledgeAuditService(AuditRepository(tmp_path / "audit2.sqlite")).get_history())
    assert types == ["GATE_CHECK", "KNOWLEDGE_LOAD"]  # 无 COMPILE_GATE


def test_kernel_rebuild_append_only(tmp_path):
    """同 db 重复构建 → 两条 KNOWLEDGE_LOAD（同 event_id，append-only 保留每次发生）。"""
    _publish(tmp_path)
    _kernel(tmp_path)
    _kernel(tmp_path)
    events = _audit_service(tmp_path).get_history(event_type=AuditEventType.KNOWLEDGE_LOAD)
    assert len(events) == 2
    assert events[0].event_id == events[1].event_id  # 内容指纹相同
    assert events[0].created_at <= events[1].created_at


def test_kernel_load_release_id_links_gate(tmp_path):
    """加载事件的 release_id 与闸门上下文一致（同一发布进入 Runtime）。"""
    release = _publish(tmp_path)
    kernel = _kernel(tmp_path)
    load = _audit_service(tmp_path).get_history(event_type=AuditEventType.KNOWLEDGE_LOAD)[0]
    assert load.release_id == release.release_id
    assert kernel.get_knowledge_gate_status()["release_id"] == release.release_id


# ═══ D. 审计失败隔离 ═════════════════════════════════════


def test_kernel_audit_failure_does_not_block_build(tmp_path, monkeypatch):
    """审计写入失败（AuditRepository.add 抛异常）→ kernel build 仍成功。"""
    def _boom(self, event):
        raise RuntimeError("audit db down")

    monkeypatch.setattr("academic_copilot.kernel.AuditRepository.add", _boom)
    _publish(tmp_path)
    kernel = _kernel(tmp_path)  # gate / compile / load 审计全部吞异常
    assert kernel.get_knowledge_gate_status()["gate_ok"] is True


def test_helper_audit_failure_swallowed(tmp_path):
    """_record_knowledge_load_audit 对故障审计服务吞异常（观察者）。"""
    from academic_copilot.kernel import _record_knowledge_load_audit

    class _Broken:
        def record_knowledge_load(self, **kwargs):
            raise RuntimeError("audit db down")

    # 有 record 方法但抛异常 → 吞掉
    _record_knowledge_load_audit(
        _Broken(), Path(tmp_path / "kb.sqlite"), {"major": _MAJOR, "version": _VERSION}, _PLANS
    )
    # 无 record 方法（AttributeError）→ 吞掉
    _record_knowledge_load_audit(
        object(), Path(tmp_path / "kb.sqlite"), {"major": _MAJOR, "version": _VERSION}, _PLANS
    )


def test_projection_hash_failure_swallowed(tmp_path, monkeypatch):
    """projection_hash 计算失败 → 吞掉；加载不受影响；无事件。"""
    def _boom(db):
        raise RuntimeError("hash unavailable")

    monkeypatch.setattr("academic_copilot.kernel.projection_hash", _boom)
    _publish(tmp_path)
    kernel = _kernel(tmp_path)  # build 成功
    assert kernel.get_knowledge_gate_status()["gate_ok"] is True
    events = _audit_service(tmp_path).get_history(event_type=AuditEventType.KNOWLEDGE_LOAD)
    assert events == []  # hash 失败 → 该次未落账（观察者不阻断，也不伪造）


def test_kernel_no_extra_events_on_audit_failure(tmp_path, monkeypatch):
    """审计失败路径不产生半截事件（gate/compile/load 全静默）。"""
    def _boom(self, event):
        raise RuntimeError("audit db down")

    monkeypatch.setattr("academic_copilot.kernel.AuditRepository.add", _boom)
    _publish(tmp_path)
    _kernel(tmp_path)
    # 审计库为空文件（无任何事件写入）
    assert _audit_service(tmp_path).stats()["total_events"] == 0


# ═══ E. 无敏感数据 ═══════════════════════════════════════


def test_details_only_allowed_keys(tmp_path):
    """details 只有 {artifact_db, projection_hash} 两个键。"""
    event = _record_load(tmp_path)
    assert set(event.details) == {"artifact_db", "projection_hash"}


def test_details_json_serializable(tmp_path):
    """details 可 JSON 序列化（落库约束）。"""
    event = _record_load(tmp_path)
    payload = json.dumps(event.to_dict(), ensure_ascii=False)
    assert "KNOWLEDGE_LOAD" in payload


def test_no_raw_content_in_details(tmp_path):
    """details 不含原始知识内容 / 课程 / 学生数据。"""
    event = _record_load(tmp_path)
    serialized = json.dumps(event.details, ensure_ascii=False)
    for forbidden in ("课程", "major", "学分", "student", "token", "password"):
        assert forbidden not in serialized.lower()


def test_event_dict_contract_fields_only(tmp_path):
    """事件字典只含契约字段（无 student/token/password 等顶层扩展）。"""
    event = _record_load(tmp_path)
    assert set(event.to_dict()) == {
        "event_id", "event_type", "major", "version", "release_id",
        "gate_hash", "success", "details", "created_at",
    }
    assert event.gate_hash == ""  # 非闸门事件


# ═══ F. 事件顺序 ═════════════════════════════════════════


def test_order_load_before_accuracy(tmp_path):
    """加载在前、评估在后：KNOWLEDGE_LOAD → ACCURACY_EVALUATION。"""
    _publish(tmp_path)
    kernel = _kernel(tmp_path)
    AccuracyService(
        EvaluationRepository(tmp_path / "eval.sqlite"),
        audit_repository=_audit(tmp_path),
    ).evaluate()
    types = _types(kernel.get_knowledge_audit()["events"])
    assert types.index("KNOWLEDGE_LOAD") < types.index("ACCURACY_EVALUATION")


def test_order_runtime_enforce_after_load(tmp_path):
    """运行期 enforce 在加载之后：KNOWLEDGE_LOAD → GATE_CHECK(failure)。"""
    kernel = _kernel(tmp_path, enforce_knowledge_gate=False)
    with pytest.raises(KnowledgeGateError):
        kernel.enforce_knowledge_gate(_MAJOR, _VERSION)
    types = _types(kernel.get_knowledge_audit()["events"])
    assert types == ["KNOWLEDGE_LOAD", "GATE_CHECK"]


def test_order_service_append_sequence(tmp_path):
    """service 层追加顺序 = 日志顺序（occurrence order 可回放）。"""
    svc = _audit_service(tmp_path)
    svc.record_gate_result(_ok_result())
    _record_load(tmp_path, release_id="rel-1")
    svc.record_accuracy_report({"agreement_rate": 0.5}, release_id="rel-1")
    types = _types(svc.get_history(release_id="rel-1"))
    assert types == ["GATE_CHECK", "KNOWLEDGE_LOAD", "ACCURACY_EVALUATION"]


# ═══ G. 回归 ═════════════════════════════════════════════


def test_regression_all_event_types_recordable(tmp_path):
    """8 种事件类型均可经 service 落账（含既有语义零改动）。"""
    svc = _audit_service(tmp_path)
    svc.record_gate_result(_ok_result())  # GATE_CHECK
    svc.record_accuracy_report({"agreement_rate": 1.0})  # ACCURACY_EVALUATION
    svc.record_release_event(_release())  # RELEASE_PUBLISH
    svc.record_compile_gate(_ok_result(), {"plans_dir": "plans"})  # COMPILE_GATE
    svc.record_knowledge_load(_MAJOR, _VERSION, "rel-1", "kb.sqlite", "a" * 64)  # KNOWLEDGE_LOAD
    svc.record_artifact_status(_MAJOR, _VERSION, "art-1", "SEED", "DRAFT", "APPROVED", "h")  # ARTIFACT_STATUS
    svc.record_release_supersede(_release(release_id="old-rel"), "new-rel")  # RELEASE_SUPERSEDE
    svc.record_release_rollback(_release(release_id="rb-rel"))  # RELEASE_ROLLBACK
    by_type = svc.stats()["by_type"]
    assert set(by_type) == {
        "GATE_CHECK", "ACCURACY_EVALUATION", "RELEASE_PUBLISH", "COMPILE_GATE",
        "KNOWLEDGE_LOAD", "ARTIFACT_STATUS", "RELEASE_SUPERSEDE", "RELEASE_ROLLBACK",
    }


def test_regression_append_only_contract(tmp_path):
    """append-only：无 update/delete；add 恒 INSERT。"""
    repo = _audit(tmp_path)
    methods = {m for m in dir(repo) if not m.startswith("_")}
    assert "update" not in methods
    assert "delete" not in methods
    _record_load(tmp_path)
    _record_load(tmp_path)
    assert len(repo.list()) == 2  # 同 event_id 两条记录，各自保留


def test_regression_kernel_view_shows_load(tmp_path):
    """kernel.get_knowledge_audit 只读视图自然展示 KNOWLEDGE_LOAD。"""
    _publish(tmp_path)
    kernel = _kernel(tmp_path)
    types = {e["event_type"] for e in kernel.get_knowledge_audit()["events"]}
    assert "KNOWLEDGE_LOAD" in types


def test_regression_release_filter_excludes_ungoverned_load(tmp_path):
    """未治理加载（release_id 为空）不被 release_id 过滤命中。"""
    _kernel(tmp_path, enforce_knowledge_gate=False)  # KNOWLEDGE_LOAD release_id=""
    view = _kernel(tmp_path, enforce_knowledge_gate=False).get_knowledge_audit(
        release_id="rel-x"
    )
    assert view["events"] == []


def test_cli_list_knowledge_load(tmp_path):
    """CLI list --type KNOWLEDGE_LOAD 自然可见（无新 CLI）。"""
    _record_load(tmp_path)
    proc = _run_cli(
        "list", "--type", "KNOWLEDGE_LOAD", "--db", str(tmp_path / "audit.sqlite"), "--json"
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert len(data["events"]) == 1
    assert data["events"][0]["event_type"] == "KNOWLEDGE_LOAD"


def test_cli_stats_include_knowledge_load(tmp_path):
    """CLI stats 的 by_type 含 KNOWLEDGE_LOAD。"""
    _record_load(tmp_path)
    proc = _run_cli("stats", "--db", str(tmp_path / "audit.sqlite"), "--json")
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["by_type"].get("KNOWLEDGE_LOAD") == 1


def test_mcp_read_only_no_new_tool(tmp_path):
    """MCP 只读：无新增工具；get_knowledge_audit schema 不变（无 event_type 枚举限制）。"""
    from academic_copilot.mcp import ACADEMIC_TOOL_SPECS

    names = {s["name"] for s in ACADEMIC_TOOL_SPECS}
    assert "academic.get_knowledge_audit" in names
    assert not any("load" in n for n in names)  # 未新增 load 工具
    assert not any("audit" in n and "knowledge" not in n for n in names)  # 未新增 mutation 工具
    spec = next(s for s in ACADEMIC_TOOL_SPECS if s["name"] == "academic.get_knowledge_audit")
    assert set(spec["inputSchema"]["properties"]) == {"major", "version", "release_id"}
    assert "required" not in spec["inputSchema"]


def test_mcp_handler_passes_load_events(tmp_path):
    """MCP handler 透传 KNOWLEDGE_LOAD 事件（查询视图零改动）。"""
    from academic_copilot.mcp import AcademicToolHandler

    class _FakeKernel:
        def get_knowledge_audit(self, release_id="", major="", version=""):
            return {
                "release_id": release_id,
                "events": [{
                    "event_id": "e1", "event_type": "KNOWLEDGE_LOAD",
                    "major": major, "version": version, "release_id": release_id,
                    "gate_hash": "", "success": True,
                    "details": {"artifact_db": "kb.sqlite", "projection_hash": "a" * 64},
                    "created_at": "2025-01-01T00:00:00+00:00",
                }],
            }

    handler = AcademicToolHandler(_FakeKernel())
    result = handler.call(
        "academic.get_knowledge_audit", {"major": _MAJOR, "version": _VERSION}
    )
    assert result["ok"] is True
    assert result["data"]["events"][0]["event_type"] == "KNOWLEDGE_LOAD"
    assert result["data"]["events"][0]["details"]["artifact_db"] == "kb.sqlite"


# ── 辅助（gate/release 回归用）─────────────────────────────


def _ok_result(major=_MAJOR, version=_VERSION, release_id="rel-1"):
    from academic_copilot.knowledge_gate.model import GateResult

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


def _release(**overrides) -> KnowledgeRelease:
    base = {
        "major": _MAJOR,
        "version": _VERSION,
        "artifact_ids": ("a1", "a2"),
        "artifact_hashes": {"PLAN": "h1", "SEED": "h2"},
        "released_by": "教务管理员",
    }
    base.update(overrides)
    return KnowledgeRelease(**base)
