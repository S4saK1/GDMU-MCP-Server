"""测试：Knowledge Governance Layer（Commit 13）。

覆盖（≥25）：artifact model（id 确定性 / hash 确定性 / 枚举）/
repository（add/get/list/list_by_major/list_by_status/update_status/stats）/
service（register / manifest / validate_version）/ review 脚本（approve/reject/
禁止自动 approve）/ seed merge（approved 优先 / rejected 排除）/ pipeline 集成
（manifest 文件 / --use-approved-seed）/ kernel get_knowledge_registry /
MCP academic.get_knowledge_registry / 英语回归 / 护理回归。
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from academic_copilot.knowledge_registry.model import (  # noqa: E402
    ArtifactStatus,
    ArtifactType,
    KnowledgeArtifact,
    artifact_from_dict,
    compute_artifact_id,
    compute_source_hash,
)
from academic_copilot.knowledge_registry.repository import (  # noqa: E402
    KnowledgeRegistryRepository,
)
from academic_copilot.knowledge_registry.service import (  # noqa: E402
    KnowledgeRegistryService,
)

_REPO = Path(__file__).resolve().parents[2]
_SCRIPT_PIPELINE = _REPO / "scripts" / "knowledge_pipeline.py"
_SCRIPT_REVIEW = _REPO / "scripts" / "knowledge_review.py"
_FIXTURES = Path(__file__).resolve().parent / "fixtures"
_ENGLISH = _FIXTURES / "program" / "english_2023.json"
_CJ_REAL = _FIXTURES / "real" / "cj_real.json"
_ADE = _REPO / "academic-copilot-framework" / "packages" / "ade"
_NURSING = _ADE / "data" / "plans" / "gdmru" / "护理学_2023_v1.json"

_PLAN = {"major": "英语(050201)", "total_credits": 124.0, "module_groups": []}
_SEED = {"schema_version": "1.0", "major": "英语(050201)", "aliases": [], "candidates": []}
_COVERAGE = {"major": "英语(050201)", "matched_courses": 38}


def _registry(tmp_path):
    return KnowledgeRegistryRepository(tmp_path / "registry.sqlite")


def _service(tmp_path):
    return KnowledgeRegistryService(_registry(tmp_path))


# ── 1. artifact model ────────────────────────────────────


def test_artifact_id_deterministic():
    a = KnowledgeArtifact(
        major="英语(050201)", version="2023",
        artifact_type=ArtifactType.PLAN, source_hash="h1",
    )
    b = KnowledgeArtifact(
        major="英语(050201)", version="2023",
        artifact_type=ArtifactType.PLAN, source_hash="h1",
    )
    assert a.artifact_id == b.artifact_id  # 同输入同标识
    assert len(a.artifact_id) == 16  # sha256[:16]
    assert compute_artifact_id("英语(050201)", "2023", ArtifactType.PLAN) == a.artifact_id


def test_artifact_id_differs_by_type():
    a = KnowledgeArtifact(major="英语(050201)", version="2023", artifact_type=ArtifactType.PLAN)
    b = KnowledgeArtifact(major="英语(050201)", version="2023", artifact_type=ArtifactType.SEED)
    assert a.artifact_id != b.artifact_id


def test_artifact_id_differs_by_major_version():
    a = KnowledgeArtifact(major="英语(050201)", version="2023", artifact_type=ArtifactType.PLAN)
    b = KnowledgeArtifact(major="护理学", version="2023", artifact_type=ArtifactType.PLAN)
    c = KnowledgeArtifact(major="英语(050201)", version="2024", artifact_type=ArtifactType.PLAN)
    assert a.artifact_id != b.artifact_id != c.artifact_id


def test_source_hash_deterministic():
    assert compute_source_hash(_PLAN) == compute_source_hash(_PLAN)  # 同内容同哈希
    assert compute_source_hash({"a": 1}) != compute_source_hash({"a": 2})  # 内容变化哈希变化
    assert len(compute_source_hash(_PLAN)) == 64  # sha256 hex


def test_artifact_enum_values():
    assert {t.value for t in ArtifactType} == {"PLAN", "SEMANTIC", "SEED", "COVERAGE", "ACCURACY"}
    assert {s.value for s in ArtifactStatus} == {"DRAFT", "REVIEWING", "APPROVED", "DEPRECATED"}


def test_artifact_to_dict_roundtrip():
    a = KnowledgeArtifact(
        major="英语(050201)", version="2023", artifact_type=ArtifactType.SEED,
        path="s.json", source_hash="abc", status=ArtifactStatus.REVIEWING,
    )
    restored = artifact_from_dict(a.to_dict())
    assert restored == a


def test_artifact_default_status_draft():
    a = KnowledgeArtifact(major="m", version="v", artifact_type=ArtifactType.PLAN)
    assert a.status == ArtifactStatus.DRAFT  # 初始状态恒为 DRAFT，绝不自动 APPROVED


# ── 2. repository ────────────────────────────────────────


def test_repo_add_get(tmp_path):
    repo = _registry(tmp_path)
    artifact = KnowledgeArtifact(
        major="英语(050201)", version="2023", artifact_type=ArtifactType.PLAN, source_hash="h"
    )
    repo.add(artifact)
    got = repo.get(artifact.artifact_id)
    assert got == artifact
    assert repo.get("nonexistent") is None


def test_repo_add_idempotent(tmp_path):
    repo = _registry(tmp_path)
    artifact = KnowledgeArtifact(
        major="英语(050201)", version="2023", artifact_type=ArtifactType.PLAN, source_hash="h"
    )
    repo.add(artifact)
    repo.add(artifact)
    assert len(repo.list()) == 1  # 同 artifact_id 幂等覆盖


def test_repo_list_by_major(tmp_path):
    repo = _registry(tmp_path)
    for major in ("英语(050201)", "护理学"):
        repo.add(KnowledgeArtifact(major=major, version="2023", artifact_type=ArtifactType.PLAN))
        repo.add(KnowledgeArtifact(major=major, version="2023", artifact_type=ArtifactType.SEED))
    assert len(repo.list_by_major("英语(050201)")) == 2
    assert len(repo.list_by_major("英语(050201)", "2023")) == 2
    assert len(repo.list_by_major("英语(050201)", "2024")) == 0


def test_repo_list_by_status(tmp_path):
    repo = _registry(tmp_path)
    a = KnowledgeArtifact(major="m", version="v", artifact_type=ArtifactType.PLAN)
    repo.add(a)
    repo.update_status(a.artifact_id, ArtifactStatus.APPROVED)
    assert len(repo.list_by_status(ArtifactStatus.APPROVED)) == 1
    assert len(repo.list_by_status("DRAFT")) == 0
    assert repo.update_status("nonexistent", "APPROVED") is False


def test_repo_stats(tmp_path):
    repo = _registry(tmp_path)
    for t in (ArtifactType.PLAN, ArtifactType.SEED, ArtifactType.COVERAGE):
        repo.add(KnowledgeArtifact(major="英语(050201)", version="2023", artifact_type=t))
    stats = repo.stats()
    assert stats["total_artifacts"] == 3
    assert stats["by_type"]["PLAN"] == 1
    assert stats["by_status"]["DRAFT"] == 3


# ── 3. service ───────────────────────────────────────────


def test_service_register_artifact(tmp_path):
    svc = _service(tmp_path)
    artifact = svc.register_artifact("英语(050201)", "2023", ArtifactType.PLAN, _PLAN)
    assert artifact.artifact_id
    assert artifact.source_hash == compute_source_hash(_PLAN)
    assert artifact.status == ArtifactStatus.DRAFT


def test_service_register_from_file(tmp_path):
    svc = _service(tmp_path)
    f = tmp_path / "plan.json"
    f.write_text(json.dumps(_PLAN, ensure_ascii=False), encoding="utf-8")
    artifact = svc.register_artifact(
        "英语(050201)", "2023", ArtifactType.PLAN, payload=f, path=str(f)
    )
    assert artifact.path == str(f)
    assert artifact.source_hash == compute_source_hash(_PLAN)


def test_service_register_requires_payload(tmp_path):
    svc = _service(tmp_path)
    with pytest.raises(ValueError):
        svc.register_artifact("m", "v", ArtifactType.PLAN)


def test_service_create_manifest(tmp_path):
    svc = _service(tmp_path)
    svc.register_artifact("英语(050201)", "2023", ArtifactType.PLAN, _PLAN)
    svc.register_artifact("英语(050201)", "2023", ArtifactType.SEED, _SEED)
    manifest = svc.create_manifest("英语(050201)", "2023")
    assert manifest["major"] == "英语(050201)"
    assert manifest["version"] == "2023"
    assert manifest["pipeline_version"]
    assert len(manifest["artifacts"]) == 2
    assert manifest["artifact_hashes"]["PLAN"] == compute_source_hash(_PLAN)
    assert manifest["manifest_hash"]


def test_service_manifest_deterministic(tmp_path):
    svc = _service(tmp_path)
    svc.register_artifact("英语(050201)", "2023", ArtifactType.PLAN, _PLAN)
    m1 = svc.create_manifest("英语(050201)", "2023")
    m2 = svc.create_manifest("英语(050201)", "2023")
    assert m1["manifest_hash"] == m2["manifest_hash"]  # 同输入同清单哈希


def test_service_manifest_write(tmp_path):
    svc = _service(tmp_path)
    svc.register_artifact("英语(050201)", "2023", ArtifactType.PLAN, _PLAN)
    out = tmp_path / "knowledge_manifest.json"
    svc.create_manifest("英语(050201)", "2023", output_path=out)
    assert out.exists()
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["major"] == "英语(050201)"
    assert data["manifest_hash"]


def test_service_validate_version_complete(tmp_path):
    svc = _service(tmp_path)
    for t in (ArtifactType.PLAN, ArtifactType.SEMANTIC, ArtifactType.SEED, ArtifactType.COVERAGE):
        svc.register_artifact("英语(050201)", "2023", t, {"x": t.value})
    report = svc.validate_version("英语(050201)", "2023")
    assert report["complete"] is True
    assert report["missing"] == []


def test_service_validate_version_missing(tmp_path):
    svc = _service(tmp_path)
    svc.register_artifact("英语(050201)", "2023", ArtifactType.PLAN, _PLAN)
    report = svc.validate_version("英语(050201)", "2023")
    assert report["complete"] is False
    assert "SEMANTIC" in report["missing"]
    assert "SEED" in report["missing"]


def test_service_validate_version_hash_mismatch(tmp_path):
    svc = _service(tmp_path)
    f = tmp_path / "plan.json"
    f.write_text(json.dumps(_PLAN, ensure_ascii=False), encoding="utf-8")
    svc.register_artifact("英语(050201)", "2023", ArtifactType.PLAN, payload=f, path=str(f))
    # 内容变化 → 哈希不匹配
    f.write_text(json.dumps({"major": "changed"}, ensure_ascii=False), encoding="utf-8")
    report = svc.validate_version("英语(050201)", "2023")
    assert report["complete"] is False
    assert report["hash_mismatch"][0]["artifact_type"] == "PLAN"


def test_service_validate_version_requires_approved(tmp_path):
    svc = _service(tmp_path)
    for t in (ArtifactType.PLAN, ArtifactType.SEMANTIC, ArtifactType.SEED, ArtifactType.COVERAGE):
        svc.register_artifact("英语(050201)", "2023", t, {"x": t.value})
    report = svc.validate_version("英语(050201)", "2023", require_approved=True)
    assert report["complete"] is False
    assert report["not_approved"]


# ── 4. review 脚本 ───────────────────────────────────────


def _write_candidate_seed(tmp_path, aliases=None, candidates=None):
    seed_file = tmp_path / "english_seed.json"
    data = {
        "major": "英语(050201)",
        "grade": "2023",
        "aliases": aliases or [],
        "candidates": candidates
        or [
            {"alias": "体育(一)", "canonical_course": "体育", "confidence": 0.85,
             "source": "ordinal_variant"},
            {"alias": "体育(二)", "canonical_course": "体育", "confidence": 0.85,
             "source": "ordinal_variant"},
        ],
    }
    seed_file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return seed_file


def _run_review(*args, cwd=None):
    return subprocess.run(
        [sys.executable, str(_SCRIPT_REVIEW), *args],
        capture_output=True, text=True, timeout=60, cwd=cwd or str(_REPO),
    )


def test_review_list(tmp_path):
    seed_file = _write_candidate_seed(tmp_path)
    proc = _run_review("list", str(seed_file))
    assert proc.returncode == 0, proc.stderr
    assert "体育(一)" in proc.stdout
    assert "待审核" in proc.stdout


def test_review_approve(tmp_path):
    seed_file = _write_candidate_seed(tmp_path)
    proc = _run_review("approve", str(seed_file), "体育(一)", "--reason", "人工确认序号变体")
    assert proc.returncode == 0, proc.stderr
    out = tmp_path / "english_approved_seed.json"
    assert out.exists()
    data = json.loads(out.read_text(encoding="utf-8"))
    approved = data["approved"]
    assert len(approved) == 1
    assert approved[0]["alias"] == "体育(一)"
    assert approved[0]["canonical_course"] == "体育"
    assert approved[0]["reason"] == "人工确认序号变体"
    assert "reviewed_at" in approved[0]


def test_review_approve_idempotent(tmp_path):
    seed_file = _write_candidate_seed(tmp_path)
    _run_review("approve", str(seed_file), "体育(一)")
    proc = _run_review("approve", str(seed_file), "体育(一)")
    assert proc.returncode == 0
    data = json.loads((tmp_path / "english_approved_seed.json").read_text(encoding="utf-8"))
    assert len(data["approved"]) == 1  # 重复批准不产生重复记录


def test_review_approve_rejects_non_candidate(tmp_path):
    seed_file = _write_candidate_seed(tmp_path)
    proc = _run_review("approve", str(seed_file), "不存在的候选")
    assert proc.returncode != 0  # 只能批准 candidates，不能批准任意名字
    assert "候选不存在" in proc.stderr


def test_review_reject(tmp_path):
    seed_file = _write_candidate_seed(tmp_path)
    proc = _run_review("reject", str(seed_file), "体育(二)", "--reason", "误判")
    assert proc.returncode == 0, proc.stderr
    data = json.loads((tmp_path / "english_approved_seed.json").read_text(encoding="utf-8"))
    assert len(data["rejected"]) == 1
    assert data["rejected"][0]["alias"] == "体育(二)"
    assert data["rejected"][0]["reason"] == "误判"


def test_review_no_auto_approve(tmp_path):
    """禁止自动 approve：只跑 list / 生成 seed，不产生 approved_seed.json。"""
    seed_file = _write_candidate_seed(tmp_path)
    proc = _run_review("list", str(seed_file))
    assert proc.returncode == 0
    assert not (tmp_path / "english_approved_seed.json").exists()


# ── 5. seed merge（Commit 13 Step 5）─────────────────────


def _merge_helpers():
    from scripts.knowledge_pipeline import merge_seed_with_approved

    return merge_seed_with_approved


def test_merge_approved_wins():
    merge = _merge_helpers()
    generated = {
        "major": "英语(050201)",
        "aliases": [
            {"alias": "综合英语(Ⅰ)", "canonical_course": "综合英语（Ⅰ）", "confidence": 0.9},
        ],
        "candidates": [{"alias": "体育(一)", "canonical_course": "体育", "confidence": 0.85}],
    }
    approved = {
        "major": "英语(050201)",
        "approved": [{"alias": "体育(一)", "canonical_course": "体育",
                      "confidence": 0.85, "source": "ordinal_variant"}],
        "rejected": [],
    }
    final = merge(generated, approved)
    aliases = {a["alias"]: a for a in final["aliases"]}
    assert "体育(一)" in aliases  # 人工批准并入 final
    assert "综合英语(Ⅰ)" in aliases  # 生成别名保留
    assert len(final["aliases"]) == 2


def test_merge_rejected_excluded():
    merge = _merge_helpers()
    generated = {
        "major": "英语(050201)",
        "aliases": [{"alias": "综合英语(Ⅰ)", "canonical_course": "综合英语（Ⅰ）"}],
        "candidates": [{"alias": "体育(一)", "canonical_course": "体育"}],
    }
    approved = {
        "approved": [],
        "rejected": [{"alias": "体育(一)", "canonical_course": "体育", "reason": "误判"}],
    }
    final = merge(generated, approved)
    aliases = {a["alias"] for a in final["aliases"]}
    assert "体育(一)" not in aliases  # rejected 不进 final_seed
    assert "综合英语(Ⅰ)" in aliases


def test_merge_approved_overrides_generated():
    merge = _merge_helpers()
    generated = {
        "major": "英语(050201)",
        "aliases": [{"alias": "体育(一)", "canonical_course": "体育（一）", "confidence": 0.9}],
        "candidates": [],
    }
    approved = {
        "approved": [{"alias": "体育(一)", "canonical_course": "体育", "confidence": 0.85}],
        "rejected": [],
    }
    final = merge(generated, approved)
    alias = next(a for a in final["aliases"] if a["alias"] == "体育(一)")
    assert alias["canonical_course"] == "体育"  # 人工批准覆盖生成别名


def test_merge_empty_approved():
    merge = _merge_helpers()
    generated = {
        "major": "英语(050201)",
        "aliases": [{"alias": "综合英语(Ⅰ)", "canonical_course": "综合英语（Ⅰ）"}],
        "candidates": [],
    }
    final = merge(generated, {"approved": [], "rejected": []})
    assert len(final["aliases"]) == 1  # 无批准时生成别名原样保留


# ── 6. pipeline 集成（manifest + --use-approved-seed）─────


def test_pipeline_build_writes_manifest(tmp_path):
    out_dir = tmp_path / "out"
    proc = subprocess.run(
        [
            sys.executable, str(_SCRIPT_PIPELINE), "build", str(_ENGLISH),
            "--out-dir", str(out_dir), "--transcript", str(_CJ_REAL),
        ],
        capture_output=True, text=True, timeout=120, cwd=str(_REPO),
    )
    assert proc.returncode == 0, proc.stderr
    manifests = list(out_dir.glob("*_manifest.json"))
    assert len(manifests) == 1
    manifest = json.loads(manifests[0].read_text(encoding="utf-8"))
    assert manifest["major"] == "英语(050201)"
    assert manifest["version"] == "2023"
    assert manifest["pipeline_version"]
    assert "PLAN" in manifest["artifact_hashes"]
    assert "SEED" in manifest["artifact_hashes"]
    assert manifest["manifest_hash"]


def test_pipeline_build_with_approved_seed(tmp_path):
    out_dir = tmp_path / "out"
    # 先 build 生成 seed，再用 review 批准一条候选，最后 build --use-approved-seed
    proc1 = subprocess.run(
        [
            sys.executable, str(_SCRIPT_PIPELINE), "build", str(_ENGLISH),
            "--out-dir", str(out_dir), "--transcript", str(_CJ_REAL),
        ],
        capture_output=True, text=True, timeout=120, cwd=str(_REPO),
    )
    assert proc1.returncode == 0, proc1.stderr
    seed_files = list(out_dir.glob("*_seed.json"))
    assert len(seed_files) == 1
    seed_file = seed_files[0]

    # 批准一条候选（体育(一) → 体育）
    proc_app = _run_review("approve", str(seed_file), "体育(一)")
    assert proc_app.returncode == 0, proc_app.stderr
    approved_file = out_dir / "英语_2023_approved_seed.json"
    assert approved_file.exists()

    # 再次 build 合并
    proc2 = subprocess.run(
        [
            sys.executable, str(_SCRIPT_PIPELINE), "build", str(_ENGLISH),
            "--out-dir", str(out_dir), "--transcript", str(_CJ_REAL),
            "--use-approved-seed", str(approved_file),
        ],
        capture_output=True, text=True, timeout=120, cwd=str(_REPO),
    )
    assert proc2.returncode == 0, proc2.stderr
    assert "final_seed" in proc2.stdout
    finals = list(out_dir.glob("*_final_seed.json"))
    assert len(finals) == 1
    final = json.loads(finals[0].read_text(encoding="utf-8"))
    aliases = {a["alias"] for a in final["aliases"]}
    assert "体育(一)" in aliases  # 人工批准并入 final_seed


# ── 7. kernel / MCP ──────────────────────────────────────


def test_kernel_get_knowledge_registry(tmp_path):
    from academic_copilot.kernel import CopilotKernel

    kernel = CopilotKernel.build(
        plans_dir=_FIXTURES / "program",
        knowledge_db=str(tmp_path / "kb.sqlite"),
        ontology_seed=None,
        rules_json_path=None,
        state_db=str(tmp_path / "state.sqlite"),
        registry_db=str(tmp_path / "registry.sqlite"),
        cj_tool=None,
        grxx_tool=None,
        enforce_knowledge_gate=False,
    )
    # 先登记一条资产
    svc = KnowledgeRegistryService(KnowledgeRegistryRepository(tmp_path / "registry.sqlite"))
    svc.register_artifact("英语(050201)", "2023", ArtifactType.PLAN, _PLAN)

    registry = kernel.get_knowledge_registry()
    assert registry["stats"]["total_artifacts"] == 1
    assert registry["artifacts"][0]["major"] == "英语(050201)"
    assert registry["by_major"]["英语(050201)"]
    assert registry["by_status"]["DRAFT"]


def test_mcp_get_knowledge_registry(tmp_path):
    from academic_copilot.mcp import ACADEMIC_TOOL_SPECS, AcademicToolHandler

    spec = next(
        s for s in ACADEMIC_TOOL_SPECS if s["name"] == "academic.get_knowledge_registry"
    )
    assert "required" not in spec["inputSchema"]

    class _FakeKernel:
        def get_knowledge_registry(self):
            return {
                "stats": {"total_artifacts": 1, "by_status": {"APPROVED": 1}, "by_type": {"SEED": 1}},
                "artifacts": [
                    {"artifact_id": "abc", "major": "英语(050201)", "version": "2023",
                     "artifact_type": "SEED", "path": "", "source_hash": "h",
                     "generated_at": "", "status": "APPROVED"}
                ],
                "by_major": {"英语(050201)": [{"artifact_type": "SEED"}]},
                "by_status": {"APPROVED": [{"artifact_type": "SEED"}]},
            }

    handler = AcademicToolHandler(_FakeKernel())
    result = handler.call("academic.get_knowledge_registry", {})
    assert result["ok"] is True
    assert result["data"]["stats"]["total_artifacts"] == 1
    assert result["data"]["artifacts"][0]["status"] == "APPROVED"


# ── 8. 回归（零破坏）─────────────────────────────────────


def test_english_regression_governance():
    """英语回归：registry 集成不影响 pipeline 产物。"""
    from academic_copilot.knowledge_pipeline.generator import generate_plan
    from academic_copilot.knowledge_pipeline.parser import parse_training_program

    plan, artifacts = generate_plan(parse_training_program(_ENGLISH))
    assert plan["major"]["name"] == "英语(050201)"
    assert plan["total_credits"] == 124.0
    assert artifacts.artifact_hash  # 确定性哈希不受 registry 影响


def test_nursing_regression_governance():
    """护理回归：registry 模块导入不改变护理方案解析。"""
    from academic_copilot.knowledge_pipeline.parser import parse_training_program

    curriculum = parse_training_program(_NURSING)
    assert curriculum.major == "护理学"
    assert curriculum.total_credits == 185.0


def test_registry_database_name(tmp_path):
    """registry 使用独立 SQLite：knowledge_registry.sqlite。"""
    repo = KnowledgeRegistryRepository(tmp_path / "knowledge_registry.sqlite")
    assert (tmp_path / "knowledge_registry.sqlite").exists()
