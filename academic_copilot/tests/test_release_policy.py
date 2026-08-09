"""测试：Knowledge Release Version Policy（Commit 15 Step 6）。

覆盖（≥15）：status 扩展（SUPERSEDED 兼容）/ VersionPolicy.check（single /
none / multiple 检测）/ supersede_old（自动收敛 / 空）/ repository.supersede
（状态流转 / 只对 RELEASED 生效）/ publish 集成（首发布 / 新版本替代旧版本 /
同内容幂等 / 多 major 隔离 / 审批闸门不绕过）/ rollback 不触发 supersede /
hash 稳定（状态不参与哈希）/ CLI history / kernel 视图 / MCP 透传 /
英语回归 / 护理回归。
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from academic_copilot.knowledge_registry.model import (
    ArtifactStatus,
    ArtifactType,
    compute_artifact_id,
)
from academic_copilot.knowledge_registry.release import (
    KnowledgeRelease,
    ReleaseStatus,
    release_from_dict,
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
from academic_copilot.knowledge_registry.version_policy import (
    VersionPolicy,
)

_REPO = Path(__file__).resolve().parents[2]
_SCRIPT = _REPO / "scripts" / "knowledge_release.py"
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


def _registry(tmp_path) -> KnowledgeRegistryRepository:
    return KnowledgeRegistryRepository(tmp_path / "registry.sqlite")


def _release_repo(tmp_path) -> KnowledgeReleaseRepository:
    return KnowledgeReleaseRepository(tmp_path / "release.sqlite")


def _service(tmp_path) -> KnowledgeReleaseService:
    return KnowledgeReleaseService(
        registry_repository=_registry(tmp_path),
        release_repository=_release_repo(tmp_path),
    )


def _policy(tmp_path) -> VersionPolicy:
    return VersionPolicy(_release_repo(tmp_path))


def _register_approved(
    registry: KnowledgeRegistryRepository,
    major: str = _MAJOR,
    version: str = _VERSION,
) -> None:
    """登记必需资产并全部置为 APPROVED。"""
    svc = KnowledgeRegistryService(registry)
    for t in _REQUIRED:
        svc.register_artifact(
            major, version, t, {"type": t.value, "major": major, "version": version}
        )
        registry.update_status(compute_artifact_id(major, version, t), ArtifactStatus.APPROVED)


def _make_release(**overrides) -> KnowledgeRelease:
    """直接构造一条发布记录（绕过 service，供 repo/policy 层测试）。"""
    base = {
        "major": _MAJOR,
        "version": _VERSION,
        "artifact_ids": ("a1", "a2"),
        "artifact_hashes": {"PLAN": "h1", "SEED": "h2"},
        "released_by": "教务管理员",
    }
    base.update(overrides)
    return KnowledgeRelease(**base)


def _run_cli(*args, cwd=None):
    return subprocess.run(
        [sys.executable, str(_SCRIPT), *args],
        capture_output=True, text=True, timeout=60, cwd=cwd or str(_REPO),
    )


# ── 1. status 扩展（Commit 15 Step 3：SUPERSEDED，向后兼容）──


def test_status_enum_includes_superseded():
    assert ReleaseStatus.SUPERSEDED.value == "SUPERSEDED"
    assert {s.value for s in ReleaseStatus} == {
        "RELEASED", "SUPERSEDED", "ROLLED_BACK",
    }
    # 兼容：旧状态字符串仍可解析
    assert ReleaseStatus("RELEASED") is ReleaseStatus.RELEASED
    assert ReleaseStatus("ROLLED_BACK") is ReleaseStatus.ROLLED_BACK


def test_release_from_dict_superseded():
    data = _make_release().to_dict()
    data["status"] = "SUPERSEDED"
    restored = release_from_dict(data)
    assert restored.status == ReleaseStatus.SUPERSEDED
    assert restored.release_id  # 状态不影响 id


# ── 2. VersionPolicy.check ───────────────────────────────


def test_policy_check_single_released(tmp_path):
    repo = _release_repo(tmp_path)
    repo.add(_make_release())
    status = _policy(tmp_path).check(_MAJOR)
    assert status["major"] == _MAJOR
    assert status["released_count"] == 1
    assert status["multiple"] is False
    assert status["released_releases"][0]["release_id"]


def test_policy_check_no_released(tmp_path):
    status = _policy(tmp_path).check(_MAJOR)
    assert status["released_count"] == 0
    assert status["multiple"] is False
    assert status["released_releases"] == []


def test_policy_check_detects_multiple_released(tmp_path):
    """检测能力：同 major 存在多条 RELEASED（Commit 14 遗留/并发发布）→ multiple。"""
    repo = _release_repo(tmp_path)
    repo.add(_make_release(artifact_hashes={"PLAN": "h1", "SEED": "h2"}))
    repo.add(_make_release(
        artifact_hashes={"PLAN": "h1", "SEED": "h2-v2"}, released_at="2026-08-02T00:00:00+00:00"
    ))
    status = _policy(tmp_path).check(_MAJOR)
    assert status["released_count"] == 2
    assert status["multiple"] is True


# ── 3. VersionPolicy.supersede_old ───────────────────────


def test_policy_supersede_old_converges(tmp_path):
    """异常态多条 RELEASED → supersede_old 全部收敛为 SUPERSEDED。"""
    repo = _release_repo(tmp_path)
    a = _make_release(artifact_hashes={"PLAN": "h1", "SEED": "h2"})
    b = _make_release(
        artifact_hashes={"PLAN": "h1", "SEED": "h2-v2"},
        released_at="2026-08-02T00:00:00+00:00",
    )
    repo.add(a)
    repo.add(b)
    superseded = _policy(tmp_path).supersede_old(_MAJOR)
    assert sorted(superseded) == sorted([a.release_id, b.release_id])
    assert repo.get(a.release_id).status == ReleaseStatus.SUPERSEDED
    assert repo.get(b.release_id).status == ReleaseStatus.SUPERSEDED
    assert _policy(tmp_path).check(_MAJOR)["released_count"] == 0


def test_policy_supersede_old_empty(tmp_path):
    """无生效发布 → supersede_old 返回空列表，无副作用。"""
    repo = _release_repo(tmp_path)
    repo.add(_make_release(status=ReleaseStatus.ROLLED_BACK))
    assert _policy(tmp_path).supersede_old(_MAJOR) == []
    assert repo.get(_make_release().release_id).status == ReleaseStatus.ROLLED_BACK


# ── 4. repository.supersede ──────────────────────────────


def test_repo_supersede_flow(tmp_path):
    repo = _release_repo(tmp_path)
    release = _make_release()
    repo.add(release)
    assert repo.supersede(release.release_id) is True  # RELEASED → SUPERSEDED
    assert repo.get(release.release_id).status == ReleaseStatus.SUPERSEDED
    assert repo.supersede(release.release_id) is False  # 已 SUPERSEDED，不再流转
    assert repo.latest(major=_MAJOR) is None  # SUPERSEDED 不生效


def test_repo_supersede_only_released(tmp_path):
    """supersede 只对 RELEASED 生效；ROLLED_BACK 记录不受影响。"""
    repo = _release_repo(tmp_path)
    release = _make_release()
    repo.add(release)
    repo.rollback(release.release_id)
    assert repo.supersede(release.release_id) is False
    assert repo.get(release.release_id).status == ReleaseStatus.ROLLED_BACK


# ── 5. publish 集成（validate → policy check → supersede → publish）──


def test_publish_first_release_stays_released(tmp_path):
    _register_approved(_registry(tmp_path))
    svc = _service(tmp_path)
    release = svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    assert release.status == ReleaseStatus.RELEASED
    assert svc.stats()["by_status"] == {"RELEASED": 1}  # 无 supersede 副作用


def test_publish_new_supersedes_old(tmp_path):
    """内容变化二次发布 → 旧 RELEASED 自动 SUPERSEDED，新 RELEASED 生效。"""
    registry = _registry(tmp_path)
    _register_approved(registry)
    svc = _service(tmp_path)
    first = svc.publish_release(_MAJOR, _VERSION, "教务管理员")

    # seed 内容变化 → 新发布
    KnowledgeRegistryService(registry).register_artifact(
        _MAJOR, _VERSION, ArtifactType.SEED, {"type": "SEED", "content": "v2"}
    )
    registry.update_status(
        compute_artifact_id(_MAJOR, _VERSION, ArtifactType.SEED), ArtifactStatus.APPROVED
    )
    second = svc.publish_release(_MAJOR, _VERSION, "教务管理员")

    assert first.release_id != second.release_id
    # 旧 → SUPERSEDED（自动），新 → RELEASED（生效）
    assert _release_repo(tmp_path).get(first.release_id).status == ReleaseStatus.SUPERSEDED
    assert _release_repo(tmp_path).get(second.release_id).status == ReleaseStatus.RELEASED
    assert svc.latest(major=_MAJOR, version=_VERSION).release_id == second.release_id
    # 单一生效版本不变量：同 major 只有一个 RELEASED
    assert _policy(tmp_path).check(_MAJOR)["released_count"] == 1


def test_publish_duplicate_idempotent(tmp_path):
    """同内容同发布人重复发布 → 幂等覆盖为 RELEASED（supersede 不破坏幂等）。"""
    _register_approved(_registry(tmp_path))
    svc = _service(tmp_path)
    first = svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    second = svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    assert first.release_id == second.release_id
    assert svc.stats()["total_releases"] == 1
    assert svc.latest(major=_MAJOR, version=_VERSION).release_id == first.release_id
    assert _policy(tmp_path).check(_MAJOR)["released_count"] == 1


def test_publish_multiple_major_isolated(tmp_path):
    """不同 major 互不影响：各自保留 RELEASED（版本互斥按 major 粒度）。"""
    registry = _registry(tmp_path)
    _register_approved(registry)  # 英语
    _register_approved(registry, major=_NURSING_MAJOR, version=_VERSION)  # 护理
    svc = _service(tmp_path)
    english = svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    nursing = svc.publish_release(_NURSING_MAJOR, _VERSION, "教务管理员")

    assert english.status == ReleaseStatus.RELEASED
    assert nursing.status == ReleaseStatus.RELEASED  # 护理发布不影响英语
    assert _policy(tmp_path).check(_MAJOR)["released_count"] == 1
    assert _policy(tmp_path).check(_NURSING_MAJOR)["released_count"] == 1
    # 再发布英语新版本 → 只 supersede 英语，护理不受影响
    KnowledgeRegistryService(registry).register_artifact(
        _MAJOR, _VERSION, ArtifactType.SEED, {"type": "SEED", "content": "v2"}
    )
    registry.update_status(
        compute_artifact_id(_MAJOR, _VERSION, ArtifactType.SEED), ArtifactStatus.APPROVED
    )
    svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    assert _release_repo(tmp_path).get(english.release_id).status == ReleaseStatus.SUPERSEDED
    assert _release_repo(tmp_path).get(nursing.release_id).status == ReleaseStatus.RELEASED


def test_publish_policy_does_not_bypass_approval(tmp_path):
    """审批闸门优先：资产 DRAFT → 拒绝；policy 不绕过 validate。"""
    registry = _registry(tmp_path)
    svc = KnowledgeRegistryService(registry)
    for t in _REQUIRED:
        svc.register_artifact(_MAJOR, _VERSION, t, {"t": t.value})  # 全部 DRAFT
    with pytest.raises(ValueError, match="发布被拒绝"):
        _service(tmp_path).publish_release(_MAJOR, _VERSION, "教务管理员")
    assert _release_repo(tmp_path).stats()["total_releases"] == 0


# ── 6. rollback 不触发 supersede ─────────────────────────


def test_rollback_does_not_supersede(tmp_path):
    """回滚当前生效发布 → 只标记 ROLLED_BACK，不替代其他发布、不复活旧版本。"""
    registry = _registry(tmp_path)
    _register_approved(registry)
    svc = _service(tmp_path)
    first = svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    KnowledgeRegistryService(registry).register_artifact(
        _MAJOR, _VERSION, ArtifactType.SEED, {"type": "SEED", "content": "v2"}
    )
    registry.update_status(
        compute_artifact_id(_MAJOR, _VERSION, ArtifactType.SEED), ArtifactStatus.APPROVED
    )
    second = svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    assert _release_repo(tmp_path).get(first.release_id).status == ReleaseStatus.SUPERSEDED

    rolled = svc.rollback_release(second.release_id)
    assert rolled.status == ReleaseStatus.ROLLED_BACK
    # rollback 不触发 supersede：first 保持 SUPERSEDED（不会被改动）
    assert _release_repo(tmp_path).get(first.release_id).status == ReleaseStatus.SUPERSEDED
    # 也不复活 first：该 major 当前 0 个生效
    assert svc.latest(major=_MAJOR, version=_VERSION) is None
    assert _policy(tmp_path).check(_MAJOR)["released_count"] == 0


def test_rollback_superseded_noop(tmp_path):
    """回滚一条已 SUPERSEDED 的记录 → 状态不变（幂等无操作）。"""
    repo = _release_repo(tmp_path)
    release = _make_release()
    repo.add(release)
    repo.supersede(release.release_id)
    svc = _service(tmp_path)
    result = svc.rollback_release(release.release_id)
    assert result.status == ReleaseStatus.SUPERSEDED  # 不被回滚成 ROLLED_BACK


def test_rollback_alone_never_supersedes(tmp_path):
    """单发布 → 直接回滚：无任何 SUPERSEDED 出现（rollback 不触发 supersede）。"""
    _register_approved(_registry(tmp_path))
    svc = _service(tmp_path)
    release = svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    rolled = svc.rollback_release(release.release_id)
    assert rolled.status == ReleaseStatus.ROLLED_BACK
    assert "SUPERSEDED" not in svc.stats()["by_status"]


# ── 7. hash 稳定（状态不参与 release_hash）───────────────


def test_hash_stable_after_supersede(tmp_path):
    """SUPERSEDED 后 release_hash / release_id 不变（可追溯原内容）。"""
    repo = _release_repo(tmp_path)
    release = _make_release()
    repo.add(release)
    repo.supersede(release.release_id)
    stored = repo.get(release.release_id)
    assert stored.status == ReleaseStatus.SUPERSEDED
    assert stored.release_hash == release.release_hash
    assert stored.release_id == release.release_id
    # 往返（status 序列化后仍可解析）
    assert release_from_dict(stored.to_dict()).release_hash == release.release_hash


def test_hash_unaffected_by_status_value():
    """同内容不同 status 构造 → 相同 release_hash / release_id。"""
    a = _make_release(status=ReleaseStatus.RELEASED)
    b = _make_release(status=ReleaseStatus.SUPERSEDED)
    assert a.release_hash == b.release_hash
    assert a.release_id == b.release_id


# ── 8. CLI history（Commit 15 Step 5）────────────────────


def test_cli_history_columns(tmp_path):
    """history 显示 major / version / status / release_time。"""
    repo = _release_repo(tmp_path)
    repo.add(_make_release(artifact_hashes={"PLAN": "h1", "SEED": "h2"}))
    repo.add(_make_release(
        artifact_hashes={"PLAN": "h1", "SEED": "h2-v2"},
        released_at="2026-08-02T00:00:00+00:00",
        status=ReleaseStatus.SUPERSEDED,
    ))
    proc = _run_cli("history", _MAJOR, "--db", str(tmp_path / "release.sqlite"))
    assert proc.returncode == 0, proc.stderr
    assert f"major: {_MAJOR}" in proc.stdout
    assert "version=2023" in proc.stdout
    assert "status=SUPERSEDED" in proc.stdout
    assert "release_time=" in proc.stdout

    proc_json = _run_cli(
        "history", _MAJOR, "--db", str(tmp_path / "release.sqlite"), "--json"
    )
    data = json.loads(proc_json.stdout)
    assert data["major"] == _MAJOR
    assert len(data["releases"]) == 2
    row = data["releases"][0]
    assert set(row) == {
        "major", "version", "status", "release_time", "release_id", "released_by",
    }


def test_cli_history_empty(tmp_path):
    proc = _run_cli("history", _MAJOR, "--db", str(tmp_path / "release.sqlite"))
    assert proc.returncode == 0, proc.stderr
    assert "共 0 条发布" in proc.stdout


# ── 9. kernel / MCP ──────────────────────────────────────


def _kernel(tmp_path, release_db=None):
    from academic_copilot.kernel import CopilotKernel

    return CopilotKernel.build(
        plans_dir=_FIXTURES / "program",
        knowledge_db=str(tmp_path / "kb.sqlite"),
        ontology_seed=None,
        rules_json_path=None,
        state_db=str(tmp_path / "state.sqlite"),
        registry_db=str(tmp_path / "registry.sqlite"),
        release_db=release_db or str(tmp_path / "release.sqlite"),
        cj_tool=None,
        grxx_tool=None,
        enforce_knowledge_gate=False,
    )


def test_kernel_view_contains_superseded(tmp_path):
    """kernel 只读视图：releases 含 SUPERSEDED，latest 只指向 RELEASED。"""
    registry = _registry(tmp_path)
    _register_approved(registry)
    svc = _service(tmp_path)
    svc.publish_release(_MAJOR, _VERSION, "教务管理员")  # v1（随后被 supersede）
    KnowledgeRegistryService(registry).register_artifact(
        _MAJOR, _VERSION, ArtifactType.SEED, {"type": "SEED", "content": "v2"}
    )
    registry.update_status(
        compute_artifact_id(_MAJOR, _VERSION, ArtifactType.SEED), ArtifactStatus.APPROVED
    )
    second = svc.publish_release(_MAJOR, _VERSION, "教务管理员")

    kernel = _kernel(tmp_path)
    view = kernel.get_knowledge_release(major=_MAJOR)
    statuses = {r["status"] for r in view["releases"]}
    assert statuses == {"RELEASED", "SUPERSEDED"}
    assert view["latest"]["release_id"] == second.release_id
    assert view["stats"]["by_status"]["SUPERSEDED"] == 1


def test_kernel_latest_none_after_rollback(tmp_path):
    _register_approved(_registry(tmp_path))
    svc = _service(tmp_path)
    release = svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    svc.rollback_release(release.release_id)
    view = _kernel(tmp_path).get_knowledge_release(major=_MAJOR)
    assert view["latest"] is None  # 回滚后无生效版本


def test_mcp_get_knowledge_release_passthrough(tmp_path):
    from academic_copilot.mcp import ACADEMIC_TOOL_SPECS, AcademicToolHandler

    spec = next(
        s for s in ACADEMIC_TOOL_SPECS if s["name"] == "academic.get_knowledge_release"
    )
    assert "required" not in spec["inputSchema"]
    assert set(spec["inputSchema"]["properties"]) == {"release_id", "major", "version"}

    class _FakeKernel:
        def get_knowledge_release(self, release_id="", major="", version=""):
            return {
                "releases": [
                    {"release_id": "aaa", "major": major or _MAJOR, "version": _VERSION,
                     "status": "SUPERSEDED", "release_time": "t1"},
                    {"release_id": "bbb", "major": major or _MAJOR, "version": _VERSION,
                     "status": "RELEASED", "release_time": "t2"},
                ],
                "latest": {"release_id": "bbb", "status": "RELEASED"},
                "stats": {"total_releases": 2, "by_status": {"RELEASED": 1, "SUPERSEDED": 1}},
            }

    handler = AcademicToolHandler(_FakeKernel())
    result = handler.call("academic.get_knowledge_release", {"major": _MAJOR})
    assert result["ok"] is True
    assert result["data"]["latest"]["status"] == "RELEASED"
    assert result["data"]["stats"]["by_status"]["SUPERSEDED"] == 1
    assert [r["status"] for r in result["data"]["releases"]] == ["SUPERSEDED", "RELEASED"]


# ── 10. 回归（零破坏）────────────────────────────────────


def test_english_policy_regression(tmp_path):
    """英语回归：两次发布 → supersede 生效；english 方案解析零破坏。"""
    registry = _registry(tmp_path)
    _register_approved(registry)
    svc = _service(tmp_path)
    first = svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    KnowledgeRegistryService(registry).register_artifact(
        _MAJOR, _VERSION, ArtifactType.SEED, {"type": "SEED", "content": "v2"}
    )
    registry.update_status(
        compute_artifact_id(_MAJOR, _VERSION, ArtifactType.SEED), ArtifactStatus.APPROVED
    )
    second = svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    assert _release_repo(tmp_path).get(first.release_id).status == ReleaseStatus.SUPERSEDED
    assert second.status == ReleaseStatus.RELEASED

    # 英语方案解析不受版本策略影响
    from academic_copilot.knowledge_pipeline.parser import parse_training_program

    curriculum = parse_training_program(_ENGLISH)
    assert curriculum.major == _MAJOR
    assert curriculum.total_credits == 124.0


def test_nursing_policy_regression(tmp_path):
    """护理回归：护理方案发布 → RELEASED；护理方案解析零破坏。"""
    assert _NURSING.exists()
    registry = _registry(tmp_path)
    _register_approved(registry, major=_NURSING_MAJOR)
    release = _service(tmp_path).publish_release(_NURSING_MAJOR, _VERSION, "教务管理员")
    assert release.major == _NURSING_MAJOR
    assert release.status == ReleaseStatus.RELEASED
    assert _policy(tmp_path).check(_NURSING_MAJOR)["released_count"] == 1

    from academic_copilot.knowledge_pipeline.parser import parse_training_program

    curriculum = parse_training_program(_NURSING)
    assert curriculum.major == _NURSING_MAJOR
    assert curriculum.total_credits == 185.0
