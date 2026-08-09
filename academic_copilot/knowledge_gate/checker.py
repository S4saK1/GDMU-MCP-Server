"""KnowledgeGateChecker — 知识编译闸门检查器（Commit 16 Step 4）。

知识进入 ADE / Copilot 前的统一验证层：校验「该 major:version 的当前生效发布
（或指定 release）是否具备可消费的知识」。

validate_knowledge_release() 五项检查（固定顺序，逐项报告）：
1. release_exists      发布存在（指定 release_id，或该 major:version 的 latest）；
2. release_released    发布状态 == RELEASED（SUPERSEDED / ROLLED_BACK 不可消费）；
3. required_artifacts  发布包含全部必需资产 PLAN / SEMANTIC / SEED / COVERAGE；
4. artifact_approved   发布内资产在注册表全部 APPROVED（人工审批）；
5. artifact_hash_match 注册表 source_hash 与发布快照 artifact_hashes 一致
                       （发布后内容被改动 → 哈希不匹配 → 拒绝）。

只读校验：不修改发布库 / 注册表，不修改任何产物，不参与任何毕业判定。
"""

from __future__ import annotations

from academic_copilot.knowledge_gate.exceptions import KnowledgeGateError
from academic_copilot.knowledge_gate.model import (
    GateResult,
    compute_gate_hash,
)
from academic_copilot.knowledge_registry.model import (
    ArtifactStatus,
    ArtifactType,
)
from academic_copilot.knowledge_registry.release import ReleaseStatus
from academic_copilot.knowledge_registry.release_repository import (
    KnowledgeReleaseRepository,
)
from academic_copilot.knowledge_registry.repository import (
    KnowledgeRegistryRepository,
)

# 闸门必备资产（与发布校验同口径：PLAN SEMANTIC SEED COVERAGE）
_REQUIRED_GATE_TYPES: tuple[ArtifactType, ...] = (
    ArtifactType.PLAN,
    ArtifactType.SEMANTIC,
    ArtifactType.SEED,
    ArtifactType.COVERAGE,
)


class KnowledgeGateChecker:
    """知识编译闸门（只读校验 registry + release 两层状态）。"""

    def __init__(
        self,
        registry_repository: KnowledgeRegistryRepository | None = None,
        release_repository: KnowledgeReleaseRepository | None = None,
    ):
        self._registry = registry_repository or KnowledgeRegistryRepository()
        self._releases = release_repository or KnowledgeReleaseRepository()

    def validate_knowledge_release(
        self,
        major: str,
        version: str,
        release_id: str = "",
        raise_on_fail: bool = False,
    ) -> GateResult:
        """五项检查 → GateResult（确定性输出；同输入同输出）。

        - release_id 空：取该 major:version 的 latest（status=RELEASED 中最新）；
        - release_id 给定：精确检查该发布（不存在 → release_exists 不通过）；
        - raise_on_fail=True 且未通过：抛 KnowledgeGateError（携带 result）。
        """
        release = self._resolve_release(major, version, release_id)
        checks = [
            self._check_release_exists(major, version, release, release_id),
            self._check_release_released(major, version, release),
            self._check_required_artifacts(major, version, release),
            self._check_artifact_approved(major, version, release),
            self._check_artifact_hash_match(major, version, release),
        ]
        result = GateResult(
            major=major,
            version=version,
            release_id=release.release_id if release is not None else (release_id or ""),
            release_status=(
                release.status.value if release is not None else ""
            ),
            checks=tuple(checks),
            gate_hash=compute_gate_hash(major, version, release_id, checks),
        )
        if raise_on_fail and not result.ok:
            raise KnowledgeGateError(
                "知识闸门未通过: " + ", ".join(result.failed_checks),
                result=result,
            )
        return result

    # ── 发布解析 ──────────────────────────────────────────

    def _resolve_release(self, major: str, version: str, release_id: str):
        """指定 release_id → 精确读取；空 → 该 major:version 的 latest。"""
        if release_id:
            return self._releases.get(release_id)
        return self._releases.latest(major=major, version=version)

    # ── 逐项检查（固定顺序，确定性）────────────────────────

    @staticmethod
    def _check_release_exists(major, version, release, release_id: str) -> dict:
        if release is not None:
            return {
                "name": "release_exists",
                "passed": True,
                "detail": f"release={release.release_id} "
                f"({release.major}:{release.version})",
            }
        if release_id:
            return {
                "name": "release_exists",
                "passed": False,
                "detail": f"release_id={release_id} 不存在",
            }
        return {
            "name": "release_exists",
            "passed": False,
            "detail": f"major:version={major}:{version} 无任何发布",
        }

    @staticmethod
    def _check_release_released(major, version, release) -> dict:
        if release is None:
            return {
                "name": "release_released",
                "passed": False,
                "detail": "release 不存在，无法校验状态",
            }
        passed = release.status == ReleaseStatus.RELEASED
        return {
            "name": "release_released",
            "passed": passed,
            "detail": (
                f"status={release.status.value}（仅 RELEASED 可消费）"
                if not passed
                else f"status={release.status.value}"
            ),
        }

    @staticmethod
    def _check_required_artifacts(major, version, release) -> dict:
        if release is None:
            return {
                "name": "required_artifacts",
                "passed": False,
                "detail": "release 不存在，无法校验必需资产",
            }
        included = set(release.artifact_hashes)
        missing = [t.value for t in _REQUIRED_GATE_TYPES if t.value not in included]
        return {
            "name": "required_artifacts",
            "passed": not missing,
            "detail": (
                f"release 缺少必需资产: {sorted(missing)}"
                if missing
                else f"release 包含 {sorted(included)}"
            ),
        }

    def _check_artifact_approved(self, major, version, release) -> dict:
        """发布内资产在注册表必须全部 APPROVED（人工审批）。"""
        if release is None:
            return {
                "name": "artifact_approved",
                "passed": False,
                "detail": "release 不存在，无法校验审批状态",
            }
        registry = {
            a.artifact_type.value: a
            for a in self._registry.list_by_major(major, version)
        }
        not_approved = []
        for atype in sorted(release.artifact_hashes):
            artifact = registry.get(atype)
            if artifact is None:
                not_approved.append(f"{atype}(未登记)")
            elif artifact.status != ArtifactStatus.APPROVED:
                not_approved.append(f"{atype}({artifact.status.value})")
        return {
            "name": "artifact_approved",
            "passed": not not_approved,
            "detail": (
                f"未全部 APPROVED: {not_approved}"
                if not_approved
                else "全部 APPROVED"
            ),
        }

    def _check_artifact_hash_match(self, major, version, release) -> dict:
        """注册表 source_hash 与发布快照 artifact_hashes 一致。"""
        if release is None:
            return {
                "name": "artifact_hash_match",
                "passed": False,
                "detail": "release 不存在，无法校验哈希",
            }
        registry = {
            a.artifact_type.value: a
            for a in self._registry.list_by_major(major, version)
        }
        mismatches = []
        for atype in sorted(release.artifact_hashes):
            artifact = registry.get(atype)
            expected = release.artifact_hashes.get(atype, "")
            actual = artifact.source_hash if artifact is not None else ""
            if artifact is None or actual != expected:
                mismatches.append(
                    f"{atype}(expected={expected[:12]}…, actual={actual[:12]}…)"
                )
        return {
            "name": "artifact_hash_match",
            "passed": not mismatches,
            "detail": (
                f"发布后内容被改动: {mismatches}" if mismatches else "哈希一致"
            ),
        }
