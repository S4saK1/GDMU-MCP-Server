"""Knowledge Release 数据模型（Commit 14 Step 2 / Commit 15 Step 3）。

知识发布管理：把已 APPROVED 的知识资产（PLAN / SEMANTIC / SEED / COVERAGE，
可选 ACCURACY）打包为一次「发布」——有版本、有状态、有内容哈希、有发布人 /
发布时间，支持发布（publish）、回滚（rollback）与版本替代（supersede），
`latest()` 提供当前生效版本。

设计要点（与 registry 同风格）：
- release_hash 确定性：{major, version, artifact_ids, artifact_hashes, released_by}
  的 sort_keys 序列化 sha256；**released_at 不参与**（同输入任意时刻重建 → 同哈希）；
- release_id 确定性 = release_hash[:16]：同内容同发布人 → 同标识（重复发布幂等覆盖）；
  任一 artifact 内容变化（source_hash 变化）或发布人变化 → 新 release_id
  （新记录，历史保留，回滚可审计）；
- 状态机：RELEASED（已发布 / 生效）→ SUPERSEDED（已被新版本替代）/ ROLLED_BACK（已回滚）；
  状态**不参与** release_hash（Commit 15：SUPERSEDED 后哈希不变，可追溯原内容）；
- 本模块只建模与序列化；发布校验规则（必需资产必须 APPROVED）在 release_service.py，
  版本互斥策略（同 major 单一生效版本）在 version_policy.py。

只做发布记录登记；不修改任何产物内容，不参与任何毕业判定。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum


class ReleaseStatus(str, Enum):
    """知识发布生命周期状态（Commit 15：新增 SUPERSEDED，向后兼容）。

    流转：
    - 发布 → RELEASED（当前生效，latest() 返回）；
    - 新版本发布 → 旧 RELEASED 自动 SUPERSEDED（版本互斥，见 version_policy.py）；
    - 人工回滚 → RELEASED → ROLLED_BACK（不触发 supersede）。

    状态**不参与** release_hash（SUPERSEDED / ROLLED_BACK 后内容哈希不变）。
    """

    RELEASED = "RELEASED"            # 已发布（当前生效，latest() 返回）
    SUPERSEDED = "SUPERSEDED"        # 已被新版本替代（非生效，保留审计轨迹）
    ROLLED_BACK = "ROLLED_BACK"      # 已回滚（被撤销，保留审计轨迹）


def compute_release_hash(
    major: str,
    version: str,
    artifact_ids: tuple | list,
    artifact_hashes: dict,
    released_by: str,
) -> str:
    """发布内容确定性哈希：released_at 不参与；sort_keys 保证字段序无关。"""
    seed = {
        "major": major,
        "version": version,
        "artifact_ids": sorted(artifact_ids),
        "artifact_hashes": {
            str(k): str(artifact_hashes.get(k, "")) for k in sorted(artifact_hashes)
        },
        "released_by": released_by,
    }
    return hashlib.sha256(
        json.dumps(seed, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()


@dataclass(frozen=True)
class KnowledgeRelease:
    """一次知识发布。

    Attributes:
        release_id: 确定性标识（release_hash[:16]；同内容同发布人幂等）。
        major: 专业名（如 英语(050201)）。
        version: 方案版本（如 2023）。
        artifact_ids: 本次发布包含的资产标识（确定性排序）。
        artifact_hashes: {artifact_type: source_hash}（发布内容指纹，参与哈希）。
        released_by: 发布人（人工操作者标识；**禁止自动发布**）。
        released_at: 发布时间（ISO-8601 UTC；不参与 release_hash）。
        status: 发布状态（RELEASED / SUPERSEDED / ROLLED_BACK）。
        release_hash: 内容确定性哈希（64 hex；不随状态变化）。
    """

    release_id: str = ""
    major: str = ""
    version: str = ""
    artifact_ids: tuple = ()
    artifact_hashes: dict = field(default_factory=dict, compare=False)
    released_by: str = ""
    released_at: str = ""
    status: ReleaseStatus = ReleaseStatus.RELEASED
    release_hash: str = ""

    def __post_init__(self):
        object.__setattr__(self, "artifact_ids", tuple(sorted(self.artifact_ids)))
        object.__setattr__(self, "artifact_hashes", dict(self.artifact_hashes or {}))
        if isinstance(self.status, str):
            object.__setattr__(self, "status", ReleaseStatus(self.status))
        if not self.released_at:
            object.__setattr__(
                self, "released_at", datetime.now(timezone.utc).isoformat()
            )
        if not self.release_hash:
            object.__setattr__(
                self,
                "release_hash",
                compute_release_hash(
                    self.major,
                    self.version,
                    self.artifact_ids,
                    self.artifact_hashes,
                    self.released_by,
                ),
            )
        if not self.release_id:
            object.__setattr__(self, "release_id", self.release_hash[:16])

    def to_dict(self) -> dict:
        return {
            "release_id": self.release_id,
            "major": self.major,
            "version": self.version,
            "artifact_ids": list(self.artifact_ids),
            "artifact_hashes": dict(sorted(self.artifact_hashes.items())),
            "released_by": self.released_by,
            "released_at": self.released_at,
            "status": self.status.value,
            "release_hash": self.release_hash,
        }


def release_from_dict(data: dict) -> KnowledgeRelease:
    """反序列化（repository 读取路径）。"""
    return KnowledgeRelease(
        release_id=data.get("release_id", ""),
        major=data.get("major", ""),
        version=data.get("version", ""),
        artifact_ids=tuple(data.get("artifact_ids", ())),
        artifact_hashes=dict(data.get("artifact_hashes", {})),
        released_by=data.get("released_by", ""),
        released_at=data.get("released_at", ""),
        status=ReleaseStatus(data.get("status", "RELEASED")),
        release_hash=data.get("release_hash", ""),
    )
