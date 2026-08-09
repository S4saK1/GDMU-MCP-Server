"""知识包 → Registry 接线（Commit 23 Step 5）。

把 MajorKnowledgePackage 构造为四个 registry artifact 载荷并登记：

    PLAN      = to_plan_dict()（ADE plan JSON，含 metadata.modules）
    SEMANTIC  = plan["metadata"]（语义元数据，与 knowledge_pipeline CLI 同口径）
    SEED      = seed_dict()（确定性骨架 seed，不臆造 alias）
    COVERAGE  = coverage_dict()（复用 pipeline build_coverage_report）

只组合既有组件（KnowledgeRegistryService）；不修改 registry 逻辑、
不自动审批、不自动发布。登记幂等（artifact_id 确定性，同内容覆盖）。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from academic_copilot.knowledge_registry.model import ArtifactType

if TYPE_CHECKING:
    from academic_copilot.knowledge_dataset.model import MajorKnowledgePackage
    from academic_copilot.knowledge_registry.service import KnowledgeRegistryService

# 一个完整知识版本应登记的资产（与 registry validate_version 同口径）
REQUIRED_ARTIFACT_TYPES: tuple[ArtifactType, ...] = (
    ArtifactType.PLAN,
    ArtifactType.SEMANTIC,
    ArtifactType.SEED,
    ArtifactType.COVERAGE,
)

__all__ = ["REQUIRED_ARTIFACT_TYPES", "build_artifact_payloads", "register_package"]


def build_artifact_payloads(package: MajorKnowledgePackage) -> dict[ArtifactType, dict]:
    """知识包 → {ArtifactType: payload}（确定性；同包 → 同载荷）。"""
    plan = package.to_plan_dict()
    return {
        ArtifactType.PLAN: plan,
        ArtifactType.SEMANTIC: plan["metadata"],
        ArtifactType.SEED: package.seed_dict(),
        ArtifactType.COVERAGE: package.coverage_dict(),
    }


def register_package(
    service: KnowledgeRegistryService,
    package: MajorKnowledgePackage,
    path_map: dict[ArtifactType, str] | None = None,
) -> dict[ArtifactType, dict]:
    """登记四个 artifact（幂等，DRAFT）→ {ArtifactType: artifact.to_dict()}。

    path_map：{type: 产物落盘路径}（可选；未写盘时 path=""）。
    只登记，不审批、不发布（人工审批流程不变）。

    注意：登记会**覆盖**该 artifact_id 的既有行（含 status 重置为 DRAFT）——
    对已人工审批的资产重复登记会丢失 APPROVED（既有 registry 语义）。
    需要保留审批状态的调用方请用 register_missing_package。
    """
    payloads = build_artifact_payloads(package)
    path_map = path_map or {}
    registered: dict[ArtifactType, dict] = {}
    for atype in REQUIRED_ARTIFACT_TYPES:
        artifact = service.register_artifact(
            major=package.major,
            version=package.version,
            artifact_type=atype,
            payload=payloads[atype],
            path=path_map.get(atype, ""),
        )
        registered[atype] = artifact.to_dict()
    return registered


def register_missing_package(
    service: KnowledgeRegistryService,
    repository,
    package: MajorKnowledgePackage,
    path_map: dict[ArtifactType, str] | None = None,
) -> dict[ArtifactType, dict]:
    """只登记**缺失**的 artifact（已登记的类型保留原状态，含 APPROVED）。

    发布 / 重跑场景使用：重复登记不会丢失人工审批状态；
    缺失资产（新版本新增）以 DRAFT 登记，等待人工审批。
    """
    existing = {
        a.artifact_type.value: a
        for a in repository.list_by_major(package.major, package.version)
    }
    path_map = path_map or {}
    registered: dict[ArtifactType, dict] = {}
    for atype in REQUIRED_ARTIFACT_TYPES:
        if atype.value in existing:
            registered[atype] = existing[atype.value].to_dict()
            continue
        payloads = build_artifact_payloads(package)
        artifact = service.register_artifact(
            major=package.major,
            version=package.version,
            artifact_type=atype,
            payload=payloads[atype],
            path=path_map.get(atype, ""),
        )
        registered[atype] = artifact.to_dict()
    return registered
