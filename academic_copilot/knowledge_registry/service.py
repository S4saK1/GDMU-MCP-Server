"""KnowledgeRegistryService — 知识资产治理服务（Commit 13 Step 2 / Commit 20 Step 3）。

- register_artifact()：把 pipeline 产物（plan/seed/coverage/accuracy 文件或 dict）
  登记进 registry（计算 source_hash + artifact_id，默认 DRAFT）；
- update_status()：**service 层统一状态流转入口**（Commit 20）——委托
  repository.update_status()，并在**实际发生**状态变化后记录 ARTIFACT_STATUS
  审计事件（审计是观察者，失败不影响流转）；
- create_manifest()：按 major:version 汇总已登记资产 → knowledge_manifest.json
  （确定性：artifact 有序 + source_hash 汇总）；
- validate_version()：版本完整性校验（该 major:version 的关键资产是否齐全、
  内容哈希是否与登记一致），输出缺口供人工补登。

只做登记/清单/校验；不修改产物内容，不参与任何毕业判定。
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path
from typing import TYPE_CHECKING

from academic_copilot.knowledge_registry.model import (
    ArtifactStatus,
    ArtifactType,
    KnowledgeArtifact,
    compute_source_hash,
)
from academic_copilot.knowledge_registry.repository import KnowledgeRegistryRepository

if TYPE_CHECKING:  # 仅类型注解（避免 registry ↔ audit 循环导入）
    from academic_copilot.knowledge_audit.service import KnowledgeAuditService

# 一个完整版本应具备的关键资产（validate_version 检查项）
_REQUIRED_TYPES: tuple[ArtifactType, ...] = (
    ArtifactType.PLAN,
    ArtifactType.SEMANTIC,
    ArtifactType.SEED,
    ArtifactType.COVERAGE,
)


def _load_payload(path: str | Path) -> dict | str:
    """产物文件 → dict（JSON）或原文（非 JSON，如 manifest 自身）。"""
    text = Path(path).read_text(encoding="utf-8")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


class KnowledgeRegistryService:
    """知识资产治理服务（repository + 产物文件双向）。"""

    def __init__(
        self,
        repository: KnowledgeRegistryRepository | None = None,
        audit_service: KnowledgeAuditService | None = None,
    ):
        self._repository = repository or KnowledgeRegistryRepository()
        # Commit 20：审计观察者（可选注入；None = 不记录 ARTIFACT_STATUS）
        self._audit_service = audit_service

    # ── 登记 ──────────────────────────────────────────────

    def register_artifact(
        self,
        major: str,
        version: str,
        artifact_type: ArtifactType,
        payload: dict | str | Path | None = None,
        path: str = "",
        status: str = "DRAFT",
    ) -> KnowledgeArtifact:
        """登记一条资产。

        payload：产物内容（dict）或产物文件路径（自动读文件并计算 source_hash）；
        path：产物落盘路径（与 payload 可不同，未写盘时传 ""）。
        """
        if payload is None:
            raise ValueError("register_artifact 需要 payload（dict 或文件路径）")
        if isinstance(payload, (str, Path)) and Path(payload).exists():
            source = _load_payload(payload)
            path = path or str(payload)
        else:
            source = payload
        artifact = KnowledgeArtifact(
            major=major,
            version=version,
            artifact_type=artifact_type,
            path=path,
            source_hash=compute_source_hash(source),
        )
        self._repository.add(artifact)
        if status and status != "DRAFT":
            self.update_status(artifact.artifact_id, status)
        return self._repository.get(artifact.artifact_id)  # type: ignore[return-value]

    def register_many(self, artifacts: Iterable[KnowledgeArtifact]) -> list[KnowledgeArtifact]:
        """批量登记（已构造好的 KnowledgeArtifact 列表）。"""
        for artifact in artifacts:
            self._repository.add(artifact)
        return [a for a in artifacts]

    # ── 状态流转（Commit 20：service 层统一入口 + ARTIFACT_STATUS 审计）──

    def update_status(
        self, artifact_id: str, status: str | ArtifactStatus
    ) -> bool:
        """状态流转（人工流程调用）；返回是否确有更新（同 repository 契约）。

        Commit 20：service 层统一状态变更入口——委托 repository.update_status()
        完成实际流转；**实际发生**状态变化（old != new）时记录 ARTIFACT_STATUS
        审计事件。审计是观察者：记录失败（吞异常）绝不影响状态流转本身；
        同状态重复调用 / 资产不存在 → 无审计事件（非状态变化），返回契约不变。
        """
        current = self._repository.get(artifact_id)
        if current is None:
            return False
        new_status = (
            status.value if isinstance(status, ArtifactStatus) else str(status)
        )
        changed = self._repository.update_status(artifact_id, status)
        if changed and current.status.value != new_status:
            self._record_status_audit(current, new_status)
        return changed

    def _record_status_audit(
        self, current: KnowledgeArtifact, new_status: str
    ) -> None:
        """审计观察者：记录 ARTIFACT_STATUS。

        原则：**状态流转是主体，审计是观察者**——审计失败（DB 异常等）被吞掉，
        绝不反向影响状态变更（沿用 Commit 18 observer 语义）。
        """
        if self._audit_service is None:
            return
        try:
            self._audit_service.record_artifact_status(
                major=current.major,
                version=current.version,
                artifact_id=current.artifact_id,
                artifact_type=current.artifact_type.value,
                old_status=current.status.value,
                new_status=new_status,
                source_hash=current.source_hash,
            )
        except Exception:  # noqa: BLE001, S110 — 审计是观察者：失败静默，绝不反向影响状态流转
            pass

    # ── 清单 ──────────────────────────────────────────────

    def create_manifest(
        self,
        major: str,
        version: str,
        pipeline_version: str = "1.0.0",
        output_path: str | Path | None = None,
    ) -> dict:
        """汇总 major:version 的已登记资产 → manifest dict（可选写盘）。

        {
          schema_version: "1.0",
          major, version, pipeline_version,
          generated_at,          # 清单生成时间（manifest 自身不确定，可后续对账）
          artifacts: [{artifact_id, artifact_type, path, source_hash, status}],
          artifact_hashes: {type: source_hash},
          manifest_hash: sha256（artifacts 部分，确定性）
        }
        """
        artifacts = self._repository.list_by_major(major, version)
        artifact_hashes = {
            a.artifact_type.value: a.source_hash for a in artifacts
        }
        manifest = {
            "schema_version": "1.0",
            "major": major,
            "version": version,
            "pipeline_version": pipeline_version,
            "artifacts": [a.to_dict() for a in artifacts],
            "artifact_hashes": artifact_hashes,
        }
        # 确定性 manifest_hash：只哈希 artifacts 部分（generated_at 不参与）
        from datetime import datetime, timezone

        seed = {
            "major": major,
            "version": version,
            "pipeline_version": pipeline_version,
            "artifacts": [a.to_dict() for a in artifacts],
        }
        from academic_copilot.knowledge_registry.model import compute_source_hash

        manifest["manifest_hash"] = compute_source_hash(seed)
        manifest["generated_at"] = datetime.now(timezone.utc).isoformat()
        if output_path:
            path = Path(output_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            text = json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
            path.write_text(text, encoding="utf-8")
        return manifest

    # ── 版本校验 ──────────────────────────────────────────

    def validate_version(
        self,
        major: str,
        version: str,
        require_approved: bool = False,
    ) -> dict:
        """版本完整性校验。

        {
          major, version,
          registered: {type: {status, source_hash, path}},
          missing: [缺失的 ArtifactType],
          hash_mismatch: [{artifact_type, expected, actual}],  # 登记哈希 vs 当前文件
          complete: bool,
        }

        require_approved=True 时，已登记但非 APPROVED 视为未就绪。
        """
        artifacts = self._repository.list_by_major(major, version)
        registered: dict[str, dict] = {
            a.artifact_type.value: {
                "status": a.status.value,
                "source_hash": a.source_hash,
                "path": a.path,
            }
            for a in artifacts
        }
        missing = [
            t.value for t in _REQUIRED_TYPES if t.value not in registered
        ]
        hash_mismatch: list[dict] = []
        for artifact in artifacts:
            if artifact.path and Path(artifact.path).exists():
                actual = compute_source_hash(_load_payload(artifact.path))
                if actual != artifact.source_hash:
                    hash_mismatch.append(
                        {
                            "artifact_type": artifact.artifact_type.value,
                            "expected": artifact.source_hash,
                            "actual": actual,
                        }
                    )
        not_approved = []
        if require_approved:
            not_approved = [
                a.artifact_type.value
                for a in artifacts
                if a.status != "APPROVED"
            ]
        complete = not missing and not hash_mismatch and not not_approved
        return {
            "major": major,
            "version": version,
            "registered": registered,
            "missing": sorted(missing),
            "hash_mismatch": hash_mismatch,
            "not_approved": sorted(not_approved),
            "complete": complete,
        }
