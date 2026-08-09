"""测试：Knowledge Release Management（Commit 14）。

覆盖（≥40）：release model（status 枚举 / id 确定性 / to_dict 往返 / 排序 /
默认状态）/ hash（released_at 不参与 / 内容变化 / 发布人变化）/ repository
（add/get/幂等/list 排序/list_by_major/latest 排除回滚/rollback/stats/
独立库名）/ validation（完整 / 缺失 / 未 APPROVED / ACCURACY 可选 /
ids 与注册表一致）/ publish（成功 / 未批准拒绝 / 缺类型拒绝 / 缺发布人 /
幂等 / 内容变化新发布）/ rollback（成功 / 不存在 / 幂等）/ CLI（list /
publish / 拒绝退出非 0）/ kernel 只读视图 / MCP schema + 调用 /
accuracy 绑定（release_id 哈希参与 / 导入绑定 / 按发布过滤 / release_ids）/
英语回归 / 护理回归。
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from academic_copilot.evaluation.importer import (
    import_from_reconciliation,
    to_golden_case,
)
from academic_copilot.evaluation.model import (
    GoldenStudentCase,
    case_from_dict,
)
from academic_copilot.evaluation.repository import (
    EvaluationRepository,
)
from academic_copilot.evaluation.service import (
    AccuracyService,
)
from academic_copilot.knowledge_registry.model import (
    ArtifactStatus,
    ArtifactType,
    compute_artifact_id,
)
from academic_copilot.knowledge_registry.release import (
    KnowledgeRelease,
    ReleaseStatus,
    compute_release_hash,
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
from academic_copilot.reconciliation.model import (
    ComparisonStatus,
    GraduationAuditRecord,
)

_REPO = Path(__file__).resolve().parents[2]
_SCRIPT = _REPO / "scripts" / "knowledge_release.py"
_FIXTURES = Path(__file__).resolve().parent / "fixtures"
_ENGLISH = _FIXTURES / "program" / "english_2023.json"
_ADE = _REPO / "academic-copilot-framework" / "packages" / "ade"
_NURSING = _ADE / "data" / "plans" / "gdmru" / "护理学_2023_v1.json"

_MAJOR = "英语(050201)"
_VERSION = "2023"

_REQUIRED = (ArtifactType.PLAN, ArtifactType.SEMANTIC, ArtifactType.SEED, ArtifactType.COVERAGE)


def _registry(tmp_path) -> KnowledgeRegistryRepository:
    return KnowledgeRegistryRepository(tmp_path / "registry.sqlite")


def _release_repo(tmp_path) -> KnowledgeReleaseRepository:
    return KnowledgeReleaseRepository(tmp_path / "release.sqlite")


def _service(tmp_path) -> KnowledgeReleaseService:
    return KnowledgeReleaseService(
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


def _record(**overrides) -> GraduationAuditRecord:
    base = {
        "student_hash": "h1",
        "major": _MAJOR,
        "grade": _VERSION,
        "copilot_status": "FAIL",
        "copilot_missing_credits": 14.5,
        "copilot_evidence_hash": "e" * 64,
        "official_status": "FAIL",
        "official_missing_items": ("中医翻译",),
        "official_source": "教务毕业审核",
        "comparison_status": ComparisonStatus.MATCH,
    }
    base.update(overrides)
    return GraduationAuditRecord(**base)


# ── 1. release model ─────────────────────────────────────


def test_release_status_enum():
    # Commit 15：新增 SUPERSEDED；RELEASED / ROLLED_BACK 保持兼容
    assert {s.value for s in ReleaseStatus} == {
        "RELEASED", "SUPERSEDED", "ROLLED_BACK",
    }
    assert ReleaseStatus("RELEASED").value == "RELEASED"
    assert ReleaseStatus("ROLLED_BACK").value == "ROLLED_BACK"


def test_release_id_deterministic():
    a = _release()
    b = _release()
    assert a.release_id == b.release_id  # 同输入同标识
    assert len(a.release_id) == 16  # sha256[:16]
    assert a.release_id == a.release_hash[:16]


def test_release_hash_deterministic():
    a = _release()
    b = _release()
    assert a.release_hash == b.release_hash
    assert len(a.release_hash) == 64  # sha256 hex
    assert compute_release_hash(a.major, a.version, a.artifact_ids, a.artifact_hashes, a.released_by) == a.release_hash


def test_release_to_dict_roundtrip():
    release = _release(
        artifact_ids=("b", "a"),
        artifact_hashes={"SEED": "h2", "PLAN": "h1"},
        released_by="管理员甲",
    )
    restored = release_from_dict(release.to_dict())
    assert restored == release


def test_release_artifact_ids_sorted():
    release = _release(artifact_ids=("b", "a", "c"))
    assert release.artifact_ids == ("a", "b", "c")  # 确定性排序


def test_release_default_status_released():
    release = _release()
    assert release.status == ReleaseStatus.RELEASED  # 发布记录默认生效（仅 publish 创建）


# ── 2. hash 确定性 ───────────────────────────────────────


def test_hash_excludes_released_at():
    a = _release(released_at="2026-08-01T00:00:00+00:00")
    b = _release(released_at="2026-08-02T12:30:00+00:00")
    assert a.release_hash == b.release_hash  # 时间不参与 → 同内容同哈希
    assert a.release_id == b.release_id


def test_hash_changes_on_artifact_content():
    a = _release(artifact_hashes={"PLAN": "h1", "SEED": "h2"})
    b = _release(artifact_hashes={"PLAN": "h1", "SEED": "h3"})  # seed 内容变化
    assert a.release_hash != b.release_hash
    assert a.release_id != b.release_id


def test_hash_changes_on_released_by():
    a = _release(released_by="管理员甲")
    b = _release(released_by="管理员乙")
    assert a.release_hash != b.release_hash  # 发布人参与身份（审计可区分）


def test_hash_includes_artifact_ids():
    a = _release(artifact_ids=("a1", "a2"))
    b = _release(artifact_ids=("a1", "a3"))
    assert a.release_hash != b.release_hash


# ── 3. repository ────────────────────────────────────────


def test_repo_add_get(tmp_path):
    repo = _release_repo(tmp_path)
    release = _release()
    repo.add(release)
    assert repo.get(release.release_id) == release
    assert repo.get("nonexistent") is None


def test_repo_add_idempotent(tmp_path):
    repo = _release_repo(tmp_path)
    release = _release()
    repo.add(release)
    repo.add(release)
    assert len(repo.list()) == 1  # 同 release_id 幂等覆盖


def test_repo_list_order_newest_first(tmp_path):
    repo = _release_repo(tmp_path)
    old = _release(released_at="2026-08-01T00:00:00+00:00")
    new = _release(
        artifact_ids=("a1", "a9"), released_at="2026-08-02T00:00:00+00:00"
    )
    repo.add(old)
    repo.add(new)
    assert [r.release_id for r in repo.list()] == [new.release_id, old.release_id]


def test_repo_list_by_major(tmp_path):
    repo = _release_repo(tmp_path)
    repo.add(_release(major=_MAJOR, released_at="2026-08-01T00:00:00+00:00"))
    repo.add(_release(major="护理学", released_at="2026-08-02T00:00:00+00:00"))
    assert len(repo.list_by_major(_MAJOR)) == 1
    assert len(repo.list_by_major(_MAJOR, _VERSION)) == 1
    assert len(repo.list_by_major(_MAJOR, "2024")) == 0


def test_repo_latest(tmp_path):
    repo = _release_repo(tmp_path)
    repo.add(_release(released_at="2026-08-01T00:00:00+00:00"))
    new = _release(artifact_ids=("a1", "a9"), released_at="2026-08-02T00:00:00+00:00")
    repo.add(new)
    assert repo.latest().release_id == new.release_id  # 最新生效
    repo.rollback(new.release_id)
    rolled = repo.latest()
    assert rolled is not None
    assert rolled.release_id != new.release_id  # 回滚后 latest 落到更早的发布


def test_repo_rollback_status(tmp_path):
    repo = _release_repo(tmp_path)
    release = _release()
    repo.add(release)
    assert repo.rollback(release.release_id) is True
    assert repo.get(release.release_id).status == ReleaseStatus.ROLLED_BACK
    assert repo.rollback(release.release_id) is False  # 已回滚 → 无更新
    assert repo.rollback("nonexistent") is False


def test_repo_stats(tmp_path):
    repo = _release_repo(tmp_path)
    repo.add(_release(major=_MAJOR))
    repo.add(_release(major="护理学"))
    rolled = _release(artifact_ids=("a1", "a9"), major="护理学")
    repo.add(rolled)
    repo.rollback(rolled.release_id)
    stats = repo.stats()
    assert stats["total_releases"] == 3
    assert stats["by_status"]["RELEASED"] == 2
    assert stats["by_status"]["ROLLED_BACK"] == 1
    assert stats["by_major"]["护理学"] == 2


def test_release_database_name(tmp_path):
    """发布使用独立 SQLite：knowledge_release.sqlite。"""
    KnowledgeReleaseRepository(tmp_path / "knowledge_release.sqlite")
    assert (tmp_path / "knowledge_release.sqlite").exists()


# ── 4. validation ────────────────────────────────────────


def test_validate_complete(tmp_path):
    registry = _registry(tmp_path)
    _register_approved(registry)
    report = _service(tmp_path).validate_release(_MAJOR, _VERSION)
    assert report["valid"] is True
    assert report["missing"] == []
    assert report["not_approved"] == []
    assert sorted(report["artifact_hashes"]) == ["COVERAGE", "PLAN", "SEED", "SEMANTIC"]


def test_validate_missing_type(tmp_path):
    registry = _registry(tmp_path)
    svc = KnowledgeRegistryService(registry)
    for t in (ArtifactType.PLAN, ArtifactType.SEMANTIC, ArtifactType.COVERAGE):
        svc.register_artifact(_MAJOR, _VERSION, t, {"t": t.value})
        registry.update_status(compute_artifact_id(_MAJOR, _VERSION, t), ArtifactStatus.APPROVED)
    report = _service(tmp_path).validate_release(_MAJOR, _VERSION)
    assert report["valid"] is False
    assert "SEED" in report["missing"]


def test_validate_not_approved(tmp_path):
    registry = _registry(tmp_path)
    svc = KnowledgeRegistryService(registry)
    for t in _REQUIRED:
        svc.register_artifact(_MAJOR, _VERSION, t, {"t": t.value})  # 全部 DRAFT
    report = _service(tmp_path).validate_release(_MAJOR, _VERSION)
    assert report["valid"] is False
    assert sorted(report["not_approved"]) == ["COVERAGE", "PLAN", "SEED", "SEMANTIC"]


def test_validate_accuracy_optional(tmp_path):
    # 无 ACCURACY 不影响发布
    registry = _registry(tmp_path)
    _register_approved(registry)
    svc = _service(tmp_path)
    assert svc.validate_release(_MAJOR, _VERSION)["valid"] is True

    # ACCURACY APPROVED → 纳入发布
    registry2 = _registry(tmp_path)
    _register_approved(registry2, with_accuracy=True)
    report = _service(tmp_path).validate_release(_MAJOR, _VERSION)
    assert report["valid"] is True
    assert "ACCURACY" in report["artifact_hashes"]

    # ACCURACY 已登记但 DRAFT → 不纳入，也不阻断
    registry3 = _registry(tmp_path)
    _register_approved(registry3)
    KnowledgeRegistryService(registry3).register_artifact(
        _MAJOR, _VERSION, ArtifactType.ACCURACY, {"t": "accuracy"}
    )
    report3 = _service(tmp_path).validate_release(_MAJOR, _VERSION)
    assert report3["valid"] is True
    assert "ACCURACY" not in report3["artifact_hashes"]


def test_validate_artifact_ids_match_registry(tmp_path):
    registry = _registry(tmp_path)
    _register_approved(registry)
    report = _service(tmp_path).validate_release(_MAJOR, _VERSION)
    expected = sorted(
        compute_artifact_id(_MAJOR, _VERSION, t) for t in _REQUIRED
    )
    assert sorted(report["artifact_ids"]) == expected
    for t in _REQUIRED:
        artifact = registry.get(compute_artifact_id(_MAJOR, _VERSION, t))
        assert report["artifact_hashes"][t.value] == artifact.source_hash


# ── 5. publish ───────────────────────────────────────────


def test_publish_happy_path(tmp_path):
    _register_approved(_registry(tmp_path))
    svc = _service(tmp_path)
    release = svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    assert release.status == ReleaseStatus.RELEASED
    assert release.major == _MAJOR
    assert release.version == _VERSION
    assert release.released_by == "教务管理员"
    assert len(release.artifact_ids) == 4
    assert release.release_id
    assert release.release_hash
    # 已持久化
    assert svc.stats()["total_releases"] == 1
    assert svc.latest(major=_MAJOR, version=_VERSION).release_id == release.release_id


def test_publish_rejected_when_not_approved(tmp_path):
    registry = _registry(tmp_path)
    svc = KnowledgeRegistryService(registry)
    for t in _REQUIRED:
        svc.register_artifact(_MAJOR, _VERSION, t, {"t": t.value})  # 全部 DRAFT
    with pytest.raises(ValueError, match="发布被拒绝"):
        _service(tmp_path).publish_release(_MAJOR, _VERSION, "教务管理员")
    assert _release_repo(tmp_path).stats()["total_releases"] == 0  # 未落任何发布


def test_publish_rejected_when_missing_type(tmp_path):
    registry = _registry(tmp_path)
    svc = KnowledgeRegistryService(registry)
    for t in (ArtifactType.PLAN, ArtifactType.SEMANTIC, ArtifactType.COVERAGE):
        svc.register_artifact(_MAJOR, _VERSION, t, {"t": t.value})
        registry.update_status(compute_artifact_id(_MAJOR, _VERSION, t), ArtifactStatus.APPROVED)
    with pytest.raises(ValueError, match="missing"):
        _service(tmp_path).publish_release(_MAJOR, _VERSION, "教务管理员")


def test_publish_requires_released_by(tmp_path):
    _register_approved(_registry(tmp_path))
    svc = _service(tmp_path)
    with pytest.raises(ValueError, match="禁止自动发布"):
        svc.publish_release(_MAJOR, _VERSION, "")
    with pytest.raises(ValueError, match="禁止自动发布"):
        svc.publish_release(_MAJOR, _VERSION, "   ")
    assert svc.stats()["total_releases"] == 0


def test_publish_idempotent_same_content(tmp_path):
    _register_approved(_registry(tmp_path))
    svc = _service(tmp_path)
    first = svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    second = svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    assert first.release_id == second.release_id  # 同内容同发布人 → 幂等
    assert svc.stats()["total_releases"] == 1


def test_publish_content_change_new_release(tmp_path):
    registry = _registry(tmp_path)
    _register_approved(registry)
    svc = _service(tmp_path)
    first = svc.publish_release(_MAJOR, _VERSION, "教务管理员")

    # seed 内容变化（artifact_id 不变，source_hash 变化）→ 新发布（历史保留）
    KnowledgeRegistryService(registry).register_artifact(
        _MAJOR, _VERSION, ArtifactType.SEED, {"type": "SEED", "content": "v2"}
    )
    registry.update_status(
        compute_artifact_id(_MAJOR, _VERSION, ArtifactType.SEED), ArtifactStatus.APPROVED
    )
    second = svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    assert second.release_id != first.release_id
    assert svc.stats()["total_releases"] == 2  # 历史记录保留
    assert svc.latest(major=_MAJOR, version=_VERSION).release_id == second.release_id


# ── 6. rollback ──────────────────────────────────────────


def test_rollback_happy_path(tmp_path):
    _register_approved(_registry(tmp_path))
    svc = _service(tmp_path)
    release = svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    rolled = svc.rollback_release(release.release_id)
    assert rolled.status == ReleaseStatus.ROLLED_BACK
    assert svc.latest(major=_MAJOR, version=_VERSION) is None  # 已回滚不生效
    assert svc.stats()["by_status"]["ROLLED_BACK"] == 1  # 记录保留（可审计）


def test_rollback_nonexistent(tmp_path):
    svc = _service(tmp_path)
    assert svc.rollback_release("nonexistent") is None


def test_rollback_idempotent(tmp_path):
    _register_approved(_registry(tmp_path))
    svc = _service(tmp_path)
    release = svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    svc.rollback_release(release.release_id)
    again = svc.rollback_release(release.release_id)
    assert again.status == ReleaseStatus.ROLLED_BACK  # 重复回滚幂等
    assert svc.stats()["total_releases"] == 1


# ── 7. CLI ───────────────────────────────────────────────


def _run_cli(*args, cwd=None):
    return subprocess.run(
        [sys.executable, str(_SCRIPT), *args],
        capture_output=True, text=True, timeout=60, cwd=cwd or str(_REPO),
    )


def test_cli_list_empty(tmp_path):
    proc = _run_cli("list", "--db", str(tmp_path / "release.sqlite"))
    assert proc.returncode == 0, proc.stderr
    assert "total_releases: 0" in proc.stdout
    proc_json = _run_cli("list", "--db", str(tmp_path / "release.sqlite"), "--json")
    data = json.loads(proc_json.stdout)
    assert data == {"stats": {"total_releases": 0, "by_status": {}, "by_major": {}},
                    "releases": [], "latest": None}


def test_cli_publish_and_rollback(tmp_path):
    registry_db = tmp_path / "registry.sqlite"
    release_db = tmp_path / "release.sqlite"
    _register_approved(KnowledgeRegistryRepository(registry_db))

    proc = _run_cli(
        "publish", _MAJOR, _VERSION, "--by", "教务管理员",
        "--registry-db", str(registry_db), "--db", str(release_db),
    )
    assert proc.returncode == 0, proc.stderr
    assert "已发布" in proc.stdout
    release_id = json.loads(_run_cli(
        "list", "--db", str(release_db), "--json"
    ).stdout)["releases"][0]["release_id"]

    proc_roll = _run_cli("rollback", release_id, "--db", str(release_db))
    assert proc_roll.returncode == 0, proc_roll.stderr
    assert "已回滚" in proc_roll.stdout
    data = json.loads(_run_cli("list", "--db", str(release_db), "--json").stdout)
    assert data["releases"][0]["status"] == "ROLLED_BACK"
    assert data["latest"] is None


def test_cli_publish_rejected(tmp_path):
    registry_db = tmp_path / "registry.sqlite"
    release_db = tmp_path / "release.sqlite"
    # 资产全部 DRAFT（未批准）→ publish 拒绝，退出非 0
    svc = KnowledgeRegistryService(KnowledgeRegistryRepository(registry_db))
    for t in _REQUIRED:
        svc.register_artifact(_MAJOR, _VERSION, t, {"t": t.value})
    proc = _run_cli(
        "publish", _MAJOR, _VERSION, "--by", "教务管理员",
        "--registry-db", str(registry_db), "--db", str(release_db),
    )
    assert proc.returncode != 0
    assert "发布被拒绝" in proc.stderr
    assert KnowledgeReleaseRepository(release_db).stats()["total_releases"] == 0


def test_cli_rollback_by_prefix(tmp_path):
    """rollback 支持 list 展示的截断 id（唯一前缀匹配）。"""
    registry_db = tmp_path / "registry.sqlite"
    release_db = tmp_path / "release.sqlite"
    _register_approved(KnowledgeRegistryRepository(registry_db))
    proc = _run_cli(
        "publish", _MAJOR, _VERSION, "--by", "教务管理员",
        "--registry-db", str(registry_db), "--db", str(release_db),
    )
    assert proc.returncode == 0, proc.stderr
    prefix = json.loads(_run_cli(
        "list", "--db", str(release_db), "--json"
    ).stdout)["releases"][0]["release_id"][:8]

    proc_roll = _run_cli("rollback", prefix, "--db", str(release_db))
    assert proc_roll.returncode == 0, proc_roll.stderr
    data = json.loads(_run_cli("list", "--db", str(release_db), "--json").stdout)
    assert data["releases"][0]["status"] == "ROLLED_BACK"

    # 不存在的 id → 退出非 0
    proc_miss = _run_cli("rollback", "deadbeef", "--db", str(release_db))
    assert proc_miss.returncode != 0
    assert "发布不存在" in proc_miss.stderr


# ── 8. kernel 只读视图 ───────────────────────────────────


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


def test_kernel_get_knowledge_release_view(tmp_path):
    kernel = _kernel(tmp_path)
    # 发布库为空 → 空视图
    view = kernel.get_knowledge_release()
    assert view["stats"]["total_releases"] == 0
    assert view["releases"] == []
    assert view["latest"] is None

    # 发布一条 → 视图可见
    _register_approved(KnowledgeRegistryRepository(tmp_path / "registry.sqlite"))
    svc = KnowledgeReleaseService(
        registry_repository=KnowledgeRegistryRepository(tmp_path / "registry.sqlite"),
        release_repository=KnowledgeReleaseRepository(tmp_path / "release.sqlite"),
    )
    release = svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    view = kernel.get_knowledge_release()
    assert view["stats"]["total_releases"] == 1
    assert view["latest"]["release_id"] == release.release_id
    assert view["releases"][0]["status"] == "RELEASED"


def test_kernel_get_knowledge_release_single(tmp_path):
    kernel = _kernel(tmp_path)
    _register_approved(KnowledgeRegistryRepository(tmp_path / "registry.sqlite"))
    svc = KnowledgeReleaseService(
        registry_repository=KnowledgeRegistryRepository(tmp_path / "registry.sqlite"),
        release_repository=KnowledgeReleaseRepository(tmp_path / "release.sqlite"),
    )
    release = svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    single = kernel.get_knowledge_release(release_id=release.release_id)
    assert single["release"]["release_id"] == release.release_id
    filtered = kernel.get_knowledge_release(major=_MAJOR, version=_VERSION)
    assert len(filtered["releases"]) == 1
    assert kernel.get_knowledge_release(major="护理学")["releases"] == []


# ── 9. MCP ───────────────────────────────────────────────


def test_mcp_get_knowledge_release_schema():
    from academic_copilot.mcp import ACADEMIC_TOOL_SPECS

    spec = next(
        s for s in ACADEMIC_TOOL_SPECS if s["name"] == "academic.get_knowledge_release"
    )
    assert "required" not in spec["inputSchema"]  # 数据集级只读，无需 student_hash
    assert "release_id" in spec["inputSchema"]["properties"]


def test_mcp_get_knowledge_release_call():
    from academic_copilot.mcp import AcademicToolHandler

    class _FakeKernel:
        def get_knowledge_release(self, release_id="", major="", version=""):
            assert (release_id, major, version) == ("", "", "")
            return {
                "releases": [],
                "latest": None,
                "stats": {"total_releases": 0, "by_status": {}, "by_major": {}},
            }

    handler = AcademicToolHandler(_FakeKernel())
    result = handler.call("academic.get_knowledge_release", {})
    assert result["ok"] is True
    assert result["data"]["stats"]["total_releases"] == 0
    assert result["data"]["latest"] is None


# ── 10. accuracy 绑定（Commit 14 Step 8）────────────────


def test_golden_case_release_id_roundtrip():
    case = GoldenStudentCase(
        case_id="h1", student_hash="h1", release_id="rel1234567890abcd"
    )
    restored = case_from_dict(case.to_dict())
    assert restored.release_id == "rel1234567890abcd"
    assert restored == case
    assert case_from_dict({"student_hash": "h2"}).release_id == ""  # 缺省不绑定


def test_case_hash_includes_release_id():
    base = {"case_id": "h1", "student_hash": "h1"}
    a = GoldenStudentCase(**base, release_id="rel-1")
    b = GoldenStudentCase(**base, release_id="rel-2")
    assert a.case_hash != b.case_hash  # release_id 参与哈希
    c = GoldenStudentCase(**base, release_id="rel-1")
    assert c.case_hash == a.case_hash  # 确定性


def test_import_binds_release_id(tmp_path):
    case = to_golden_case(_record(), release_id="rel1234567890abcd")
    assert case.release_id == "rel1234567890abcd"
    assert to_golden_case(_record()).release_id == ""  # 缺省不绑定

    golden = EvaluationRepository(tmp_path / "golden.sqlite")
    import_from_reconciliation([_record()], golden, release_id="rel1234567890abcd")
    assert golden.get("h1").release_id == "rel1234567890abcd"


def test_evaluate_filter_by_release(tmp_path):
    repo = EvaluationRepository(tmp_path / "golden.sqlite")
    repo.add(GoldenStudentCase(case_id="a", student_hash="a",
                               comparison_status=ComparisonStatus.MATCH,
                               release_id="rel-1"))
    repo.add(GoldenStudentCase(case_id="b", student_hash="b",
                               comparison_status=ComparisonStatus.MATCH,
                               release_id="rel-2"))
    repo.add(GoldenStudentCase(case_id="c", student_hash="c",
                               comparison_status=ComparisonStatus.DIFFERENT,
                               difference_types=("CREDIT_RULE",),
                               release_id="rel-1"))
    report = AccuracyService(repo).evaluate(release_id="rel-1")
    assert report["total_cases"] == 2
    assert report["match_count"] == 1
    assert report["different_count"] == 1
    assert report["agreement_rate"] == 0.5
    assert report["release_ids"] == ["rel-1"]


def test_report_release_ids(tmp_path):
    repo = EvaluationRepository(tmp_path / "release_ids.sqlite")
    repo.add(GoldenStudentCase(case_id="a", student_hash="a",
                               comparison_status=ComparisonStatus.MATCH,
                               release_id="rel-b"))
    repo.add(GoldenStudentCase(case_id="c", student_hash="c",
                               comparison_status=ComparisonStatus.PENDING,
                               release_id="rel-a"))
    repo.add(GoldenStudentCase(case_id="d", student_hash="d",
                               comparison_status=ComparisonStatus.MATCH))
    report = AccuracyService(repo).evaluate()
    assert report["release_ids"] == ["rel-a", "rel-b"]  # 确定性排序，未绑定不进
    assert report["total_cases"] == 3
    empty = AccuracyService(
        EvaluationRepository(tmp_path / "release_ids_empty.sqlite")
    ).evaluate()
    assert empty["release_ids"] == []


# ── 11. 回归（零破坏）────────────────────────────────────


def test_english_release_regression(tmp_path):
    """英语回归：英语方案产物登记 + 批准 + 发布全链路。"""
    registry = _registry(tmp_path)
    svc = KnowledgeRegistryService(registry)
    plan = json.loads(_ENGLISH.read_text(encoding="utf-8"))
    for t, payload in (
        (ArtifactType.PLAN, plan),
        (ArtifactType.SEMANTIC, plan.get("metadata", {})),
        (ArtifactType.SEED, {"schema_version": "1.0", "aliases": []}),
        (ArtifactType.COVERAGE, {"major": "英语(050201)", "coverage_rate": 0.9}),
    ):
        svc.register_artifact("英语(050201)", "2023", t, payload)
        registry.update_status(
            compute_artifact_id("英语(050201)", "2023", t), ArtifactStatus.APPROVED
        )
    release_svc = _service(tmp_path)
    release = release_svc.publish_release("英语(050201)", "2023", "教务管理员")
    assert release.major == "英语(050201)"
    assert release.version == "2023"
    assert len(release.artifact_ids) == 4
    # 确定性：同输入再次发布 → 同 release_id
    again = release_svc.publish_release("英语(050201)", "2023", "教务管理员")
    assert again.release_id == release.release_id


def test_nursing_release_regression(tmp_path):
    """护理回归：ADE 护理方案产物登记 + 发布；不触碰 ADE 判定。"""
    assert _NURSING.exists()
    registry = _registry(tmp_path)
    svc = KnowledgeRegistryService(registry)
    plan = json.loads(_NURSING.read_text(encoding="utf-8"))
    for t, payload in (
        (ArtifactType.PLAN, plan),
        (ArtifactType.SEMANTIC, plan.get("metadata", {})),
        (ArtifactType.SEED, {"schema_version": "1.0", "aliases": []}),
        (ArtifactType.COVERAGE, {"major": "护理学", "coverage_rate": 0.85}),
    ):
        svc.register_artifact("护理学", "2023", t, payload)
        registry.update_status(
            compute_artifact_id("护理学", "2023", t), ArtifactStatus.APPROVED
        )
    release = _service(tmp_path).publish_release("护理学", "2023", "教务管理员")
    assert release.major == "护理学"
    assert release.release_hash


# ── 12. 发布生命周期集成 ─────────────────────────────────


def test_rollback_then_republish_new_release(tmp_path):
    """回滚后内容修正再发布 → 新 release_id；旧记录保持 ROLLED_BACK（审计轨迹）。"""
    registry = _registry(tmp_path)
    _register_approved(registry)
    svc = _service(tmp_path)
    first = svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    svc.rollback_release(first.release_id)

    # 修正 seed 内容后重新发布
    KnowledgeRegistryService(registry).register_artifact(
        _MAJOR, _VERSION, ArtifactType.SEED, {"type": "SEED", "content": "fixed"}
    )
    registry.update_status(
        compute_artifact_id(_MAJOR, _VERSION, ArtifactType.SEED), ArtifactStatus.APPROVED
    )
    second = svc.publish_release(_MAJOR, _VERSION, "教务管理员")
    assert second.release_id != first.release_id

    history = svc.list(major=_MAJOR, version=_VERSION)
    statuses = {r.status.value for r in history}
    assert statuses == {"RELEASED", "ROLLED_BACK"}  # 回滚记录保留
    assert svc.latest(major=_MAJOR, version=_VERSION).release_id == second.release_id


def test_release_accuracy_end_to_end(tmp_path):
    """发布 → 黄金样本绑定 release_id → 按发布过滤准确率报告。"""
    _register_approved(_registry(tmp_path), with_accuracy=True)
    release = _service(tmp_path).publish_release(_MAJOR, _VERSION, "教务管理员")

    golden = EvaluationRepository(tmp_path / "golden.sqlite")
    import_from_reconciliation(
        [_record(), _record(student_hash="h2",
                            comparison_status=ComparisonStatus.DIFFERENT,
                            official_missing_items=("总学分",))],
        golden,
        release_id=release.release_id,
    )
    report = AccuracyService(golden).evaluate(release_id=release.release_id)
    assert report["total_cases"] == 2
    assert report["agreement_rate"] == 0.5
    assert report["release_ids"] == [release.release_id]

    # 全量报告也带 release_ids
    assert AccuracyService(golden).evaluate()["release_ids"] == [release.release_id]
