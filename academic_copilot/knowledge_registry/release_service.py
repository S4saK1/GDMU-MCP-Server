"""KnowledgeReleaseService — 知识发布治理服务（Commit 14 Step 4 / Commit 15 Step 4）。

- validate_release()：发布校验——该 major:version 的 PLAN / SEMANTIC / SEED /
  COVERAGE 资产必须全部已登记且 APPROVED（规则：PLAN SEMANTIC SEED COVERAGE
  必须 APPROVED）；ACCURACY 可选（若已登记且 APPROVED 则一并纳入）。
  输出 artifact_ids / artifact_hashes / missing / not_approved。
- publish_release()：**只有校验通过才发布（禁止自动发布）**；发布人 released_by
  必须显式提供；流程（Commit 15 Step 4）：
    1) validate（必需资产 APPROVED，未就绪拒绝）
    2) policy check（同 major 生效发布检测，version_policy.check）
    3) supersede old（同 major 旧 RELEASED 自动 → SUPERSEDED，单一生效版本）
    4) publish new（生成确定性 release_id + release_hash，status=RELEASED）
- rollback_release()：把已发布记录标记为 ROLLED_BACK（保留审计轨迹，
  latest() 不再返回）；**不触发 supersede**；
- Commit 18：publish_release 成功后自动记录 RELEASE_PUBLISH 审计事件
  （Release 使用审计）；审计是观察者——审计失败不影响发布（吞异常）。
- Commit 20：每次真实 supersede（旧 RELEASED → SUPERSEDED）记录一条
  RELEASE_SUPERSEDE（details 含 old/new release_id）；每次真实 rollback
  （RELEASED → ROLLED_BACK）记录一条 RELEASE_ROLLBACK；均为观察者，
  失败不影响业务，不产生重复事件。

只做发布治理；不修改任何产物内容、不自动批准任何资产、不参与任何毕业判定。
"""

from __future__ import annotations

from academic_copilot.knowledge_audit.service import KnowledgeAuditService
from academic_copilot.knowledge_registry.model import (
    ArtifactStatus,
    ArtifactType,
)
from academic_copilot.knowledge_registry.release import (
    KnowledgeRelease,
    ReleaseStatus,
)
from academic_copilot.knowledge_registry.release_repository import (
    KnowledgeReleaseRepository,
)
from academic_copilot.knowledge_registry.repository import KnowledgeRegistryRepository
from academic_copilot.knowledge_registry.version_policy import VersionPolicy

# 发布必备资产（规则：PLAN SEMANTIC SEED COVERAGE 必须 APPROVED）
_REQUIRED_RELEASE_TYPES: tuple[ArtifactType, ...] = (
    ArtifactType.PLAN,
    ArtifactType.SEMANTIC,
    ArtifactType.SEED,
    ArtifactType.COVERAGE,
)


class KnowledgeReleaseService:
    """知识发布治理服务（registry 审批状态 → 发布记录）。"""

    def __init__(
        self,
        registry_repository: KnowledgeRegistryRepository | None = None,
        release_repository: KnowledgeReleaseRepository | None = None,
        audit_service: KnowledgeAuditService | None = None,
    ):
        self._registry = registry_repository or KnowledgeRegistryRepository()
        self._releases = release_repository or KnowledgeReleaseRepository()
        # Commit 18：审计观察者（可选注入；None = 不记录 RELEASE_PUBLISH）
        self._audit_service = audit_service

    # ── 校验 ──────────────────────────────────────────────

    def validate_release(self, major: str, version: str) -> dict:
        """发布校验：必需资产（PLAN/SEMANTIC/SEED/COVERAGE）必须 APPROVED。

        返回：
        {
          major, version,
          artifact_ids: [纳入发布的资产标识（确定性排序）],
          artifact_hashes: {type: source_hash},
          missing: [未登记的类型],
          not_approved: [已登记但未 APPROVED 的类型],
          valid: bool,
        }

        规则：
        - 必需类型必须全部登记且 APPROVED，缺一不可（missing / not_approved 非空
          → valid=False）；
        - ACCURACY 可选：未登记不影响发布；已登记则必须 APPROVED 才纳入
          （已登记但 DRAFT 不纳入，也不阻断发布）。
        """
        artifacts = self._registry.list_by_major(major, version)
        by_type = {a.artifact_type.value: a for a in artifacts}
        missing = [
            t.value for t in _REQUIRED_RELEASE_TYPES if t.value not in by_type
        ]
        not_approved = [
            t.value
            for t in _REQUIRED_RELEASE_TYPES
            if t.value in by_type
            and by_type[t.value].status != ArtifactStatus.APPROVED
        ]
        included = [
            t.value
            for t in _REQUIRED_RELEASE_TYPES
            if t.value in by_type
            and by_type[t.value].status == ArtifactStatus.APPROVED
        ]
        if (
            ArtifactType.ACCURACY.value in by_type
            and by_type[ArtifactType.ACCURACY.value].status == ArtifactStatus.APPROVED
        ):
            included.append(ArtifactType.ACCURACY.value)
        included = sorted(included)
        return {
            "major": major,
            "version": version,
            "artifact_ids": [by_type[t].artifact_id for t in included],
            "artifact_hashes": {t: by_type[t].source_hash for t in included},
            "missing": sorted(missing),
            "not_approved": sorted(not_approved),
            "valid": not missing and not not_approved,
        }

    # ── 发布 ──────────────────────────────────────────────

    def publish_release(
        self, major: str, version: str, released_by: str
    ) -> KnowledgeRelease:
        """发布（仅当校验通过；禁止自动发布，发布人必须显式提供）。

        流程（Commit 15 Step 4）：
        1) validate：必需资产 APPROVED，未就绪拒绝；
        2) policy check：同 major 生效发布检测（version_policy.check）；
        3) supersede old：同 major 旧 RELEASED 自动 → SUPERSEDED
           （单一生效版本；异常态多条 RELEASED 也自动收敛）；
        4) publish new：status=RELEASED。

        同内容同发布人 → 同 release_id（幂等覆盖）；内容或发布人变化 →
        新 release_id（新记录，历史保留）。
        """
        if not released_by or not str(released_by).strip():
            raise ValueError(
                "publish_release 需要 released_by（发布人）；禁止自动发布"
            )
        report = self.validate_release(major, version)
        if not report["valid"]:
            raise ValueError(
                "发布被拒绝：必需资产未就绪"
                f"（missing={report['missing']}, "
                f"not_approved={report['not_approved']}）——"
                "需先人工审批（DRAFT/REVIEWING → APPROVED）后才能发布"
            )
        # 版本策略（Commit 15 Step 2/4）：同 major 单一生效版本
        policy = VersionPolicy(self._releases)
        policy.check(major)  # 2) policy check：检测生效发布（异常态见 released_count）
        superseded_ids = policy.supersede_old(major)  # 3) supersede old：旧 RELEASED → SUPERSEDED
        release = KnowledgeRelease(
            major=major,
            version=version,
            artifact_ids=tuple(report["artifact_ids"]),
            artifact_hashes=report["artifact_hashes"],
            released_by=str(released_by).strip(),
            status=ReleaseStatus.RELEASED,
        )
        self._releases.add(release)
        # Commit 18：发布成功后自动记录 RELEASE_PUBLISH（审计观察者）
        self._record_release_audit(release)
        # Commit 20：每次真实 supersede 记录 RELEASE_SUPERSEDE（审计观察者）
        # （superseded_ids = 实际发生 RELEASED → SUPERSEDED 的旧发布；无则零事件）
        for old_id in superseded_ids:
            self._record_supersede_audit(old_id, release.release_id)
        return self._releases.get(release.release_id)  # type: ignore[return-value]

    def _record_release_audit(self, release: KnowledgeRelease) -> None:
        """审计观察者：记录 RELEASE_PUBLISH。

        原则：**发布是主体，审计是观察者**——审计失败（DB 异常等）被吞掉，
        绝不反向影响发布流程。
        """
        if self._audit_service is None:
            return
        try:
            self._audit_service.record_release_event(release)
        except Exception:  # noqa: BLE001, S110 — 审计是观察者：失败静默，绝不反向影响发布
            pass

    def _record_supersede_audit(self, old_release_id: str, new_release_id: str) -> None:
        """审计观察者：记录 RELEASE_SUPERSEDE（Commit 20 Step 5/7）。

        old_release_id 来自 supersede_old 的返回值（**实际发生** RELEASED →
        SUPERSEDED 的发布）；new_release_id = 本次新发布。一次真实 supersede
        = 一条 RELEASE_SUPERSEDE 事件（不重复）。审计失败被吞掉。
        """
        if self._audit_service is None:
            return
        try:
            old = self._releases.get(old_release_id)
            if old is None:
                return
            self._audit_service.record_release_supersede(old, new_release_id)
        except Exception:  # noqa: BLE001, S110 — 审计是观察者：失败静默，绝不反向影响发布
            pass

    def _record_rollback_audit(self, release: KnowledgeRelease) -> None:
        """审计观察者：记录 RELEASE_ROLLBACK（Commit 20 Step 6）。

        只在业务状态**实际发生** RELEASED → ROLLED_BACK 之后调用（不记录
        未发生的回滚）。审计失败被吞掉。
        """
        if self._audit_service is None:
            return
        try:
            self._audit_service.record_release_rollback(release)
        except Exception:  # noqa: BLE001, S110 — 审计是观察者：失败静默，绝不反向影响回滚
            pass

    # ── 回滚 ──────────────────────────────────────────────

    def rollback_release(self, release_id: str) -> KnowledgeRelease | None:
        """回滚：RELEASED → ROLLED_BACK；记录保留，latest() 不再返回。

        已回滚的记录重复回滚幂等；不存在返回 None。

        Commit 20：只在**实际发生** RELEASED → ROLLED_BACK 后记录
        RELEASE_ROLLBACK 审计事件（审计观察者，失败不影响回滚）；
        重复回滚（已 ROLLED_BACK）不产生新事件。
        """
        current = self._releases.get(release_id)
        if current is None:
            return None
        if current.status == ReleaseStatus.RELEASED and self._releases.rollback(
            release_id
        ):
            # 只在**实际发生** RELEASED → ROLLED_BACK 后记录（Commit 20）
            self._record_rollback_audit(current)
        return self._releases.get(release_id)

    # ── 查询 ──────────────────────────────────────────────

    def latest(
        self, major: str | None = None, version: str | None = None
    ) -> KnowledgeRelease | None:
        """当前生效发布（可选按 major/version 过滤）。"""
        return self._releases.latest(major=major, version=version)

    def list(self, major: str = "", version: str = "") -> list[KnowledgeRelease]:
        """发布记录（最新在前；可选按 major/version 过滤）。"""
        if major:
            return self._releases.list_by_major(major, version or None)
        return self._releases.list()

    def stats(self) -> dict:
        """发布统计：{total_releases, by_status, by_major}。"""
        return self._releases.stats()
