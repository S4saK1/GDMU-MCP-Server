"""Knowledge Provenance — 知识溯源只读聚合（Commit 22 Step 2/3）。

把既有 Audit Event Stream（Commit 18-21 的不可变事件日志）+ Release 记录 +
Registry 资产，**只读聚合**为一次快照式的 Knowledge Provenance Graph：

    get_provenance(major, version, release_id="")
        → KnowledgeProvenance {release, artifacts, gate, compile, load,
                               accuracy, provenance_hash}

设计原则（Commit 22）：
- **只读聚合**：本模块零写入——不写审计事件、不登记资产、不发布/回滚，
  不触发任何状态流转（构造时注入的三个仓库只调用其读方法）；
- **不新增状态机 / 不新增 bypass**：状态完全复用 release 既有
  RELEASED/SUPERSEDED/ROLLED_BACK 与 registry 既有 DRAFT/REVIEWING/APPROVED/
  DEPRECATED；无任何「绕过闸门」参数；
- **审计源是唯一事实**：gate / compile / load / accuracy 四段全部来自
  Audit Event Stream（按 release_id 绑定的事件，取最近一次）；
  release / artifacts 两段来自发布记录与注册表（图的可读上下文）；
- **provenance_hash 确定性**：SHA256(release_id, artifact_ids, gate_hash,
  projection_hash, accuracy_summary)，**created_at / 任何时间不参与**——
  同一图任意时刻重建 → 同一哈希，可跨环境复现（与 event_id / release_hash /
  gate_hash / source_hash 同风格）。

本模块只做只读聚合；不参与任何毕业判定、不触碰 ADE（packages/ade 零改动）。
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass, field

from academic_copilot.knowledge_audit.model import AuditEvent, AuditEventType
from academic_copilot.knowledge_audit.repository import AuditRepository
from academic_copilot.knowledge_registry.release import KnowledgeRelease
from academic_copilot.knowledge_registry.release_repository import (
    KnowledgeReleaseRepository,
)
from academic_copilot.knowledge_registry.repository import (
    KnowledgeRegistryRepository,
)

__all__ = [
    "KnowledgeProvenance",
    "KnowledgeProvenanceService",
    "compute_provenance_hash",
]

# accuracy_summary 只取质量数字字段（确定性；created_at / release_ids 不参与）
_ACCURACY_SUMMARY_FIELDS = (
    "total_cases",
    "match_count",
    "different_count",
    "pending_count",
    "accuracy",
)


def compute_provenance_hash(
    release_id: str,
    artifact_ids: Iterable[str],
    gate_hash: str,
    projection_hash: str,
    accuracy_summary: dict | None,
) -> str:
    """确定性 provenance_hash：SHA256(五元组)，**不含任何时间**。

    规则（Commit 22 Step 3）：
        SHA256(release_id, artifact_ids, gate_hash, projection_hash,
               accuracy_summary)

    - artifact_ids 排序去重（字段序无关）；
    - accuracy_summary 为质量数字 dict，sort_keys 序列化（字段序无关）；
    - 时间字段（created_at / released_at / generated_at）一律不参与；
    - 返回 64 hex（与 release_hash / gate_hash / source_hash 同风格）。
    """
    seed = {
        "release_id": str(release_id or ""),
        "artifact_ids": sorted({str(a) for a in artifact_ids}),
        "gate_hash": str(gate_hash or ""),
        "projection_hash": str(projection_hash or ""),
        "accuracy_summary": json.dumps(
            dict(accuracy_summary or {}), sort_keys=True, ensure_ascii=False
        ),
    }
    return hashlib.sha256(
        json.dumps(seed, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()


@dataclass(frozen=True)
class KnowledgeProvenance:
    """一次只读聚合的知识溯源图（Commit 22 Step 2）。

    Attributes:
        major / version: 图查询上下文（回声，确定性输出的一部分）。
        release_id: 实际聚合的发布标识（release_id="" 时 = latest 的
            release_id；发布不存在 = 空字符串）。
        release: 发布记录（KnowledgeRelease.to_dict()；不存在为 None）。
        artifacts: 发布内资产的注册表快照（release.artifact_ids 顺序；
            仅含注册表命中的资产）。
        gate: 该发布最近一次 GATE_CHECK 审计事件（to_dict；无则 None）。
        compile: 该发布最近一次 COMPILE_GATE 审计事件（to_dict；无则 None）。
        load: 该发布最近一次 KNOWLEDGE_LOAD 审计事件（to_dict；无则 None）。
        accuracy: 该发布最近一次 ACCURACY_EVALUATION 审计事件（to_dict；
            无则 None）。
        provenance_hash: 确定性哈希（时间无关；见 compute_provenance_hash）。
    """

    major: str = ""
    version: str = ""
    release_id: str = ""
    release: dict | None = None
    artifacts: tuple = field(default_factory=tuple)  # tuple[dict, ...]
    gate: dict | None = None
    compile: dict | None = None
    load: dict | None = None
    accuracy: dict | None = None
    provenance_hash: str = ""

    def __post_init__(self):
        object.__setattr__(self, "artifacts", tuple(dict(a) for a in self.artifacts))
        object.__setattr__(self, "release", dict(self.release) if self.release else None)
        object.__setattr__(self, "gate", dict(self.gate) if self.gate else None)
        object.__setattr__(self, "compile", dict(self.compile) if self.compile else None)
        object.__setattr__(self, "load", dict(self.load) if self.load else None)
        object.__setattr__(self, "accuracy", dict(self.accuracy) if self.accuracy else None)
        if not self.provenance_hash:
            object.__setattr__(
                self,
                "provenance_hash",
                compute_provenance_hash(
                    self.release_id,
                    tuple((self.release or {}).get("artifact_ids", ())),
                    (self.gate or {}).get("gate_hash", ""),
                    ((self.load or {}).get("details") or {}).get(
                        "projection_hash", ""
                    ),
                    self._accuracy_summary(),
                ),
            )

    def _accuracy_summary(self) -> dict:
        """从 accuracy 段提取确定性质量数字（非数字字段不参与哈希）。"""
        if not self.accuracy:
            return {}
        details = (
            self.accuracy.get("details")
            if isinstance(self.accuracy.get("details"), dict)
            else self.accuracy
        )
        return {k: details.get(k) for k in _ACCURACY_SUMMARY_FIELDS}

    def to_dict(self) -> dict:
        """确定性输出：不含任何额外时间字段；含 provenance_hash。"""
        return {
            "major": self.major,
            "version": self.version,
            "release_id": self.release_id,
            "release": self.release,
            "artifacts": list(self.artifacts),
            "gate": self.gate,
            "compile": self.compile,
            "load": self.load,
            "accuracy": self.accuracy,
            "provenance_hash": self.provenance_hash,
        }


class KnowledgeProvenanceService:
    """Knowledge Provenance 只读聚合服务（Commit 22 Step 2）。

    只读 audit / registry / release 三层；**绝不写任何状态**、不触发任何
    状态流转（Gate 执行 / 发布 / 回滚 / 审批均与本服务无关）。
    """

    def __init__(
        self,
        audit_repository: AuditRepository | None = None,
        registry_repository: KnowledgeRegistryRepository | None = None,
        release_repository: KnowledgeReleaseRepository | None = None,
    ):
        self._audit = audit_repository or AuditRepository()
        self._registry = registry_repository or KnowledgeRegistryRepository()
        self._releases = release_repository or KnowledgeReleaseRepository()

    def get_provenance(
        self, major: str, version: str, release_id: str = ""
    ) -> KnowledgeProvenance:
        """聚合 major:version 的知识溯源图（只读）。

        - release_id 空 → 该 major:version 的当前生效发布（latest，
          status=RELEASED，与闸门同口径）；
        - release_id 给定 → 精确聚合该发布（含 SUPERSEDED / ROLLED_BACK
          历史发布——历史可溯源）；
        - 发布不存在 → 返回空图（release=None、各阶段 None/[]，
          provenance_hash 仍确定性）；
        - gate/compile/load/accuracy 四段 = 绑定该 release_id 的审计事件中
          最近一次（created_at 不参与哈希，参与「最近」排序）。
        """
        release = self._resolve_release(major, version, release_id)
        resolved_release_id = (
            release.release_id if release is not None else (release_id or "")
        )
        artifacts = self._artifacts_for(release, major, version)
        # 审计事件：按 major + version + release_id 绑定（日志顺序 ASC）
        events = self._audit.list(
            major=major, version=version, release_id=resolved_release_id
        )
        # ACCURACY_EVALUATION 事件**不带 major/version**（record_accuracy_report
        # 只绑定 release_id）→ 单独按 release_id 聚合，避免被 major/version
        # 过滤漏掉；无发布（release_id 空）→ 无 accuracy 段（不跨专业泄漏）。
        accuracy = None
        if resolved_release_id:
            accuracy = self._latest(
                self._audit.list(release_id=resolved_release_id),
                AuditEventType.ACCURACY_EVALUATION,
            )
        return KnowledgeProvenance(
            major=major,
            version=version,
            release_id=resolved_release_id,
            release=release.to_dict() if release is not None else None,
            artifacts=artifacts,
            gate=self._latest(events, AuditEventType.GATE_CHECK),
            compile=self._latest(events, AuditEventType.COMPILE_GATE),
            load=self._latest(events, AuditEventType.KNOWLEDGE_LOAD),
            accuracy=accuracy,
        )

    # ── 只读内部辅助 ──────────────────────────────────────

    def _resolve_release(
        self, major: str, version: str, release_id: str
    ) -> KnowledgeRelease | None:
        """指定 release_id → 精确读取；空 → 该 major:version 的 latest。"""
        if release_id:
            return self._releases.get(release_id)
        return self._releases.latest(major=major, version=version)

    def _artifacts_for(
        self, release: KnowledgeRelease | None, major: str, version: str
    ) -> tuple[dict, ...]:
        """发布内资产 → 注册表快照（保持 release.artifact_ids 确定性顺序）。"""
        if release is None:
            return ()
        by_id = {a.artifact_id: a for a in self._registry.list_by_major(major, version)}
        return tuple(
            by_id[artifact_id].to_dict()
            for artifact_id in release.artifact_ids
            if artifact_id in by_id
        )

    @staticmethod
    def _latest(
        events: Iterable[AuditEvent], event_type: AuditEventType
    ) -> dict | None:
        """绑定事件的最近一次（日志顺序 ASC → 倒序首个命中）。"""
        for event in reversed(tuple(events)):
            if event.event_type == event_type:
                return event.to_dict()
        return None
