"""Knowledge Registry 数据模型（Commit 13 Step 2）。

知识资产版本治理：把 pipeline 产物（plan / semantic metadata / seed /
coverage / accuracy）登记为**有版本、有状态、有哈希**的知识资产，
支撑审批流转（DRAFT → REVIEWING → APPROVED → DEPRECATED）与版本追溯。

- artifact_id 确定性：SHA256(major:version:artifact_type)[:16]，
  同输入同标识（跨环境可复现，与 ADE program_id 同风格）；
- source_hash 确定性：产物内容 sort_keys 序列化的 sha256（created_at 不参与，
  与 GoldenStudentCase.case_hash 同规则）；
- 本模块只做「登记/查询/状态流转」；不修改任何产物内容，不参与毕业判定。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum


class ArtifactType(str, Enum):
    """知识资产类型（pipeline 产物 + 评估产物）。"""

    PLAN = "PLAN"                # ADE plan JSON（module_groups + metadata）
    SEMANTIC = "SEMANTIC"        # 语义元数据（metadata.modules）
    SEED = "SEED"                # ontology seed（aliases + candidates）
    COVERAGE = "COVERAGE"        # coverage audit report
    ACCURACY = "ACCURACY"        # accuracy evaluation report


class ArtifactStatus(str, Enum):
    """知识资产生命周期状态（人工流转，禁止自动 APPROVED）。"""

    DRAFT = "DRAFT"              # 生成后初始状态
    REVIEWING = "REVIEWING"      # 人工审核中
    APPROVED = "APPROVED"        # 人工批准（可被消费）
    DEPRECATED = "DEPRECATED"    # 已废弃（被新版本替代）


def compute_artifact_id(major: str, version: str, artifact_type: ArtifactType) -> str:
    """确定性 artifact_id：SHA256(major:version:artifact_type)[:16]。"""
    canonical = f"{major}:{version}:{artifact_type.value}"
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def compute_source_hash(payload: dict | str) -> str:
    """产物内容确定性哈希：sort_keys 序列化后的 sha256。"""
    if isinstance(payload, str):
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class KnowledgeArtifact:
    """一条已登记的知识资产。

    Attributes:
        artifact_id: 确定性标识（major:version:type 派生，不随内容变化）。
        major: 专业名（如 英语(050201)）。
        version: 方案版本（如 2023）。
        artifact_type: 资产类型（PLAN / SEMANTIC / SEED / COVERAGE / ACCURACY）。
        path: 产物文件路径（相对或绝对；未写盘时为空字符串）。
        source_hash: 产物内容哈希（内容变化 → 哈希变化）。
        generated_at: 生成时间（ISO-8601 UTC；**不参与 artifact_id/source_hash**）。
        status: 生命周期状态（默认 DRAFT）。
    """

    artifact_id: str = ""
    major: str = ""
    version: str = ""
    artifact_type: ArtifactType = ArtifactType.PLAN
    path: str = ""
    source_hash: str = ""
    generated_at: str = ""
    status: ArtifactStatus = ArtifactStatus.DRAFT

    def __post_init__(self):
        if isinstance(self.artifact_type, str):
            object.__setattr__(self, "artifact_type", ArtifactType(self.artifact_type))
        if isinstance(self.status, str):
            object.__setattr__(self, "status", ArtifactStatus(self.status))
        if not self.artifact_id:
            object.__setattr__(
                self,
                "artifact_id",
                compute_artifact_id(self.major, self.version, self.artifact_type),
            )
        if not self.generated_at:
            object.__setattr__(
                self, "generated_at", datetime.now(timezone.utc).isoformat()
            )

    def to_dict(self) -> dict:
        return {
            "artifact_id": self.artifact_id,
            "major": self.major,
            "version": self.version,
            "artifact_type": self.artifact_type.value,
            "path": self.path,
            "source_hash": self.source_hash,
            "generated_at": self.generated_at,
            "status": self.status.value,
        }


def artifact_from_dict(data: dict) -> KnowledgeArtifact:
    """反序列化（repository 读取路径）。"""
    return KnowledgeArtifact(
        artifact_id=data.get("artifact_id", ""),
        major=data.get("major", ""),
        version=data.get("version", ""),
        artifact_type=ArtifactType(data.get("artifact_type", "PLAN")),
        path=data.get("path", ""),
        source_hash=data.get("source_hash", ""),
        generated_at=data.get("generated_at", ""),
        status=ArtifactStatus(data.get("status", "DRAFT")),
    )
