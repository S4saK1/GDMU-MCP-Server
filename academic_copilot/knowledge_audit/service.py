"""KnowledgeAuditService — 知识审计服务（Commit 18 Step 5）。

把治理层事件转换为不可变审计事件并追加到日志：

- record_gate_result(GateResult)      → GATE_CHECK（success=闸门是否通过，
  details 含 release_status + failed_checks）；
- record_accuracy_report(report dict) → ACCURACY_EVALUATION（details 含
  accuracy / case_count 等质量数字；success=True=评估完成）；
- record_release_event(KnowledgeRelease) → RELEASE_PUBLISH（details 含
  released_by / release_hash / artifact_ids）；
- record_compile_gate(GateResult, context) → COMPILE_GATE（Commit 19：
  compile 边界执行结果 + compile context）；
- record_artifact_status(...)         → ARTIFACT_STATUS（Commit 20：资产状态
  流转；details 含 artifact_id / old_status / new_status / source_hash）；
- record_knowledge_load(...)          → KNOWLEDGE_LOAD（Commit 21：Runtime
  知识加载；details 含 artifact_db / projection_hash）；
- record_release_supersede(...)       → RELEASE_SUPERSEDE（Commit 20：发布被
  替代；details 含 old_release_id / new_release_id）；
- record_release_rollback(...)        → RELEASE_ROLLBACK（Commit 20：发布回滚；
  details 含 release_id / old_status / new_status）；
- get_history(...) / stats()          → 只读回放与统计。

定位：**观察者**——Audit 只记录，绝不反向影响 Gate / Accuracy / Release
（集成点负责捕获异常；本服务如实落库，DB 故障如实上抛给集成点兜底）。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from academic_copilot.knowledge_audit.model import (
    AuditEvent,
    AuditEventType,
)
from academic_copilot.knowledge_audit.repository import AuditRepository
from academic_copilot.knowledge_registry.release import ReleaseStatus

if TYPE_CHECKING:  # 避免循环导入（enforcer 引用本服务；此处仅类型注解需要）
    from academic_copilot.knowledge_gate.model import GateResult
    from academic_copilot.knowledge_registry.release import KnowledgeRelease

__all__ = ["KnowledgeAuditService"]


class KnowledgeAuditService:
    """审计事件服务（追加不可变日志 + 只读查询）。"""

    def __init__(self, repository: AuditRepository | None = None):
        self._repository = repository or AuditRepository()

    # ── 记录（追加）───────────────────────────────────────

    def record_gate_result(self, result: GateResult) -> AuditEvent:
        """记录一次闸门执行（GATE_CHECK；success=result.ok）。

        闸门本身通过/失败由 GateResult 决定；审计只如实落账。
        """
        event = AuditEvent(
            event_type=AuditEventType.GATE_CHECK,
            major=result.major,
            version=result.version,
            release_id=result.release_id,
            gate_hash=result.gate_hash,
            success=result.ok,
            details={
                "release_status": result.release_status,
                "failed_checks": list(result.failed_checks),
            },
        )
        self._repository.add(event)
        return event

    def record_accuracy_report(
        self, report: dict, release_id: str = ""
    ) -> AuditEvent:
        """记录一次准确率评估（ACCURACY_EVALUATION）。

        report 为 AccuracyService.evaluate() 的输出字典；release_id 为本次
        评估的发布过滤（未过滤评估传 ""）。accuracy = agreement_rate。
        """
        event = AuditEvent(
            event_type=AuditEventType.ACCURACY_EVALUATION,
            release_id=release_id or "",
            success=True,
            details={
                "total_cases": int(report.get("total_cases", 0)),
                "match_count": int(report.get("match_count", 0)),
                "different_count": int(report.get("different_count", 0)),
                "pending_count": int(report.get("pending_count", 0)),
                "accuracy": report.get("agreement_rate"),
                "release_ids": list(report.get("release_ids", ())),
            },
        )
        self._repository.add(event)
        return event

    def record_release_event(self, release: KnowledgeRelease) -> AuditEvent:
        """记录一次知识发布（RELEASE_PUBLISH；success=True=发布成功）。"""
        event = AuditEvent(
            event_type=AuditEventType.RELEASE_PUBLISH,
            major=release.major,
            version=release.version,
            release_id=release.release_id,
            success=True,
            details={
                "released_by": release.released_by,
                "status": release.status.value,
                "artifact_ids": list(release.artifact_ids),
                "release_hash": release.release_hash,
            },
        )
        self._repository.add(event)
        return event

    def record_compile_gate(self, result: GateResult, context: dict) -> AuditEvent:
        """记录一次 ADE 知识编译闸门（COMPILE_GATE，Commit 19 Step 5）。

        编译边界每次执行（无论通过/未通过）都落账：
        - 事件字段：major / version / release_id / gate_hash / success（=闸门结果）；
        - details：compile context（plans_dir / db_path 等）+ failed_checks。
        """
        event = AuditEvent(
            event_type=AuditEventType.COMPILE_GATE,
            major=result.major,
            version=result.version,
            release_id=result.release_id,
            gate_hash=result.gate_hash,
            success=result.ok,
            details={
                "compile_context": dict(context or {}),
                "release_status": result.release_status,
                "failed_checks": list(result.failed_checks),
            },
        )
        self._repository.add(event)
        return event

    def record_knowledge_load(
        self,
        major: str,
        version: str,
        release_id: str,
        artifact_db: str,
        projection_hash: str,
    ) -> AuditEvent:
        """记录一次知识加载（KNOWLEDGE_LOAD，Commit 21 Step 2）。

        只在知识加载**成功**后调用（失败不记录）；success=True。
        details 仅含 {artifact_db, projection_hash}——禁止 student /
        token / password / 原始知识内容等敏感信息。
        """
        event = AuditEvent(
            event_type=AuditEventType.KNOWLEDGE_LOAD,
            major=major,
            version=version,
            release_id=release_id,
            success=True,
            details={
                "artifact_db": str(artifact_db or ""),
                "projection_hash": str(projection_hash or ""),
            },
        )
        self._repository.add(event)
        return event

    def record_artifact_status(
        self,
        major: str,
        version: str,
        artifact_id: str,
        artifact_type: str,
        old_status: str,
        new_status: str,
        source_hash: str = "",
    ) -> AuditEvent:
        """记录一次资产状态流转（ARTIFACT_STATUS，Commit 20 Step 3）。

        只在**实际发生**状态变化时调用（old != new）；success=True。
        details 回答「哪个 Artifact 从什么状态变成了什么状态」：
        {artifact_id, artifact_type, old_status, new_status, source_hash}。

        只记录状态事实，不记录原始产物内容；source_hash 为内容指纹。
        """
        event = AuditEvent(
            event_type=AuditEventType.ARTIFACT_STATUS,
            major=major,
            version=version,
            success=True,
            details={
                "artifact_id": artifact_id,
                "artifact_type": str(artifact_type),
                "old_status": str(old_status),
                "new_status": str(new_status),
                "source_hash": str(source_hash or ""),
            },
        )
        self._repository.add(event)
        return event

    def record_release_supersede(
        self, old_release: KnowledgeRelease, new_release_id: str
    ) -> AuditEvent:
        """记录一次发布被替代（RELEASE_SUPERSEDE，Commit 20 Step 5）。

        旧 RELEASED → SUPERSEDED；details 回答「哪个 release 被哪个新 release
        替代」：{old_release_id, new_release_id, major, version, old_status,
        new_status}。release_id 主字段 = 旧发布完整 ID（状态发生者）。
        """
        event = AuditEvent(
            event_type=AuditEventType.RELEASE_SUPERSEDE,
            major=old_release.major,
            version=old_release.version,
            release_id=old_release.release_id,
            success=True,
            details={
                "old_release_id": old_release.release_id,
                "new_release_id": new_release_id,
                "major": old_release.major,
                "version": old_release.version,
                "old_status": ReleaseStatus.RELEASED.value,
                "new_status": ReleaseStatus.SUPERSEDED.value,
            },
        )
        self._repository.add(event)
        return event

    def record_release_rollback(self, release: KnowledgeRelease) -> AuditEvent:
        """记录一次发布回滚（RELEASE_ROLLBACK，Commit 20 Step 6）。

        只在实际发生 RELEASED → ROLLED_BACK 后调用；details 含
        {release_id, major, version, old_status, new_status}。
        """
        event = AuditEvent(
            event_type=AuditEventType.RELEASE_ROLLBACK,
            major=release.major,
            version=release.version,
            release_id=release.release_id,
            success=True,
            details={
                "release_id": release.release_id,
                "major": release.major,
                "version": release.version,
                "old_status": ReleaseStatus.RELEASED.value,
                "new_status": ReleaseStatus.ROLLED_BACK.value,
            },
        )
        self._repository.add(event)
        return event

    # ── 查询（只读）───────────────────────────────────────

    def get_history(
        self,
        major: str = "",
        version: str = "",
        release_id: str = "",
        event_type: str | AuditEventType | None = None,
    ) -> list[AuditEvent]:
        """审计历史（日志顺序；可选按 major/version/release_id/event_type 过滤）。"""
        return self._repository.list(
            major=major,
            version=version,
            release_id=release_id,
            event_type=event_type,
        )

    def stats(self) -> dict:
        """审计统计：{total_events, by_type, by_success, by_major}。"""
        return self._repository.stats()
