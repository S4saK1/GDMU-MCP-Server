"""KnowledgeGateEnforcer — 知识编译闸门强制层（Commit 17 Step 2）。

把 Commit 16 的**查询型闸门**升级为 **Runtime 强制边界**：未通过 Knowledge Gate
的知识版本，不允许进入 Kernel / ADE 加载流程（fail-fast）。

规则：
- 复用现有 KnowledgeGateChecker（五项检查）；
- 默认 raise_on_fail=True：任一检查未通过 → KnowledgeGateError
  （消息明确 "knowledge release cannot be loaded"）；
- 通过 → 返回 GateResult（调用方可用于审计 / gate_hash 记录）；
- **禁止**：自动修复、自动发布、自动降级、bypass 参数——enforce 只判读，
  不触发任何状态流转；
- Commit 18：enforce 结果**异步落审计日志**（GATE_CHECK，success=闸门结果）；
  **Gate is source of truth, Audit is observer**——审计失败不影响闸门
  （吞异常，绝不让日志写入破坏 fail-fast 语义）。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from academic_copilot.knowledge_gate.checker import KnowledgeGateChecker
from academic_copilot.knowledge_gate.exceptions import KnowledgeGateError
from academic_copilot.knowledge_gate.model import GateResult
from academic_copilot.knowledge_registry.release_repository import (
    KnowledgeReleaseRepository,
)
from academic_copilot.knowledge_registry.repository import (
    KnowledgeRegistryRepository,
)

if TYPE_CHECKING:  # 避免循环导入（knowledge_audit.service 引用 knowledge_gate.model）
    from academic_copilot.knowledge_audit.service import KnowledgeAuditService


class KnowledgeGateEnforcer:
    """知识编译闸门强制器（只读校验 + fail-fast 异常语义）。"""

    def __init__(
        self,
        registry_repository: KnowledgeRegistryRepository | None = None,
        release_repository: KnowledgeReleaseRepository | None = None,
        audit_service: KnowledgeAuditService | None = None,
    ):
        self._checker = KnowledgeGateChecker(
            registry_repository=registry_repository,
            release_repository=release_repository,
        )
        # Commit 18：审计观察者（可选注入；None = 不记录）
        self._audit_service = audit_service

    def enforce(
        self,
        major: str,
        version: str,
        release_id: str = "",
    ) -> GateResult:
        """强制校验（fail-fast）。

        - 通过：返回 GateResult（ok=True）；
        - 未通过：抛 KnowledgeGateError，消息明确
          "knowledge release cannot be loaded: {major}:{version} — gate failed: …"
          （异常携带完整 GateResult，供结构化错误契约）。

        release_id 空 = 该校验该 major:version 的当前生效发布（latest）。

        Commit 18：无论通过/未通过，都记录 GATE_CHECK 审计事件
        （success = 闸门结果）；审计失败不影响闸门本身。
        """
        try:
            result = self._checker.validate_knowledge_release(
                major,
                version,
                release_id=release_id,
                raise_on_fail=True,
            )
        except KnowledgeGateError as exc:
            if exc.result is not None:
                self._record_audit(exc.result)  # GATE_CHECK success=false
            failed = (
                ", ".join(exc.result.failed_checks)
                if exc.result is not None
                else str(exc)
            )
            raise KnowledgeGateError(
                f"knowledge release cannot be loaded: {major}:{version} "
                f"— gate failed: {failed}",
                result=exc.result,
            ) from exc
        self._record_audit(result)  # GATE_CHECK success=true
        return result

    def _record_audit(self, result: GateResult) -> None:
        """审计观察者：记录 GATE_CHECK。

        原则：**Gate is source of truth, Audit is observer**——任何审计
        失败（DB 异常等）都被吞掉，绝不反向影响闸门的通过/拒绝语义。
        """
        if self._audit_service is None:
            return
        try:
            self._audit_service.record_gate_result(result)
        except Exception:  # noqa: BLE001, S110 — 审计是观察者：失败静默，绝不反向影响 Gate
            pass
