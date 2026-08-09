"""Compile Gate — ADE 知识编译边界（Commit 19 Step 2-5）。

把 Commit 17/18 的 Knowledge Gate 正式接入 ADE plan compile（plan JSON →
ade.sqlite，`build_projection`）边界：

    compile_knowledge(...)
        ↓
    resolve compile context（major / version / release_id）
        ↓
    KnowledgeGateEnforcer.enforce(...)          # 复用 Commit 17 五项检查
        ↓
    FAIL → KnowledgeGateError（带完整 GateResult）→ 立即终止
        ↓ PASS
    记录 COMPILE_GATE 审计事件（Commit 18 日志，观察者）
        ↓
    build_projection(...)                       # 原 compile 流程
        ↓
    artifact（ade.sqlite）

规则（Commit 19 Step 2/3/4/5/6）：
- **不复制五项检查**：直接复用 KnowledgeGateEnforcer.enforce()；
- **无 bypass 参数 / 无 silent fallback**：本边界恒强制 Gate；
- **无 release → Gate FAIL**；无法解析 major/version → KnowledgeGateError；
- **先 Gate 后写入**：build_projection 是 overwrite 模式（reset_db 全量重建），
  Gate FAIL 时绝不进入写入路径（不生成 / 不覆盖 / 不删除任何产物）；
- **不自动修复**：不 approve / 不 publish / 不 rollback / 不改 registry / release；
- **审计是观察者**：COMPILE_GATE 记录失败被吞掉，绝不反向影响 Gate / Compile。

本模块只接线（Gate → 原 compile）；不修改 ADE（packages/ade 零改动）、
不修改 Gate 五项检查、不修改 release 状态机、不修改 registry 生命周期。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from academic_copilot.knowledge_audit.repository import AuditRepository
from academic_copilot.knowledge_audit.service import KnowledgeAuditService
from academic_copilot.knowledge_gate.enforcer import KnowledgeGateEnforcer
from academic_copilot.knowledge_gate.exceptions import KnowledgeGateError
from academic_copilot.knowledge_gate.model import GateResult
from academic_copilot.knowledge_registry.release_repository import (
    KnowledgeReleaseRepository,
)
from academic_copilot.knowledge_registry.repository import (
    KnowledgeRegistryRepository,
)

# ADE projection builder（plan JSON → ade.sqlite）——来自保护路径 packages/ade，
# 本模块只调用不修改。ADE 为扁平包布局，先 install() 再加 sys.path 才能导入。
from academic_copilot.paths import install as _install_paths

_install_paths()

from knowledge.builder import build_projection  # ADE 路径已入 sys.path

__all__ = ["CompileContext", "compile_knowledge", "resolve_compile_context"]


@dataclass(frozen=True)
class CompileContext:
    """编译上下文（Commit 19 Step 3）：compile 必须能确定知识版本。

    Attributes:
        plans_dir: 培养方案 plan JSON 目录（compile 输入）。
        db_path: ADE 知识库 sqlite 路径（compile 输出）。
        major: 专业名（如 英语(050201)）。
        version: 方案版本（如 2023）。
        release_id: 指定发布；空字符串 = 该校验 major:version 的 latest。
    """

    plans_dir: str = ""
    db_path: str = ""
    major: str = ""
    version: str = ""
    release_id: str = ""

    def to_dict(self) -> dict:
        return {
            "plans_dir": self.plans_dir,
            "db_path": self.db_path,
            "major": self.major,
            "version": self.version,
            "release_id": self.release_id,
        }


def _resolve_major_version(plans_dir: Path) -> tuple[str, str]:
    """从培养方案 plan JSON 解析 (major, version)——与 kernel 同口径。

    major 支持 dict（{name}）与字符串两种形态；version = grade（如 2023）。
    解析失败抛 KnowledgeGateError（fail-fast：无法确定知识版本 = 不可编译）。
    """
    plan_json = min(plans_dir.glob("*.json"))
    try:
        plan = json.loads(plan_json.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise KnowledgeGateError(
            f"knowledge release cannot be loaded: 无法读取培养方案 {plan_json}"
        ) from exc
    major_raw = plan.get("major", {}) if isinstance(plan, dict) else {}
    major = (
        major_raw.get("name", "") if isinstance(major_raw, dict) else str(major_raw or "")
    )
    version = str(plan.get("grade") or "") if isinstance(plan, dict) else ""
    if not major or not version:
        raise KnowledgeGateError(
            f"knowledge release cannot be loaded: 培养方案缺少 major/grade "
            f"（{plan_json}）"
        )
    return major, version


def resolve_compile_context(
    plans_dir: str | Path,
    db_path: str | Path,
    major: str = "",
    version: str = "",
    release_id: str = "",
) -> CompileContext:
    """解析编译上下文（Commit 19 Step 3）。

    - major / version 显式传入 → 直接使用；
    - major / version 为空 → 从 plans_dir 的 plan JSON 解析（与 kernel 同口径）；
    - release_id 空 → gate 内部走 latest 解析；
    - plans_dir / db_path 为空 → ValueError（compile 必须显式声明输入输出）。
    """
    if not plans_dir or not db_path:
        raise ValueError("compile_knowledge 需要 plans_dir 与 db_path")
    plans_dir = Path(plans_dir)
    if not plans_dir.exists():
        raise KnowledgeGateError(
            f"knowledge release cannot be loaded: 培养方案目录不存在 {plans_dir}"
        )
    # 显式传入的 major/version 优先；只解析缺失项（不能丢弃显式值）
    if not major or not version:
        plan_major, plan_version = _resolve_major_version(plans_dir)
        if not major:
            major = plan_major
        if not version:
            version = plan_version
    return CompileContext(
        plans_dir=str(plans_dir),
        db_path=str(db_path),
        major=major,
        version=version,
        release_id=release_id,
    )


def compile_knowledge(
    plans_dir: str | Path,
    db_path: str | Path,
    major: str = "",
    version: str = "",
    release_id: str = "",
    registry_repository: KnowledgeRegistryRepository | None = None,
    release_repository: KnowledgeReleaseRepository | None = None,
    audit_repository: AuditRepository | None = None,
) -> dict:
    """ADE 知识编译（canonical compile boundary，Commit 19 Step 4）。

    流程：
    1) resolve compile context（major/version/release_id）；
    2) KnowledgeGateEnforcer.enforce(...)：
       - FAIL → KnowledgeGateError（携带完整 GateResult），**不进入写路径**；
       - PASS → 记录 COMPILE_GATE(success=True) → build_projection(...)；
    3) 返回 {gate, context, compiled}（compiled = build_projection 统计）。

    规则：恒强制 Gate（无 bypass 参数）；不自动 approve / publish / rollback；
    审计失败（observer）不影响 Gate 与 compile。
    """
    context = resolve_compile_context(plans_dir, db_path, major, version, release_id)

    audit_service = (
        KnowledgeAuditService(audit_repository)
        if audit_repository is not None
        else None
    )
    # enforcer 不挂通用审计（GATE_CHECK 留给加载边界/运行期 enforce）；
    # compile 边界自己的审计事件是 COMPILE_GATE（下方 _record_compile_gate），
    # 避免同一次 enforce 重复留痕。
    enforcer = KnowledgeGateEnforcer(
        registry_repository=registry_repository,
        release_repository=release_repository,
    )

    # ── Compile Gate：先 Gate，后写路径（overwrite 保护）──────────
    try:
        result: GateResult = enforcer.enforce(
            context.major, context.version, release_id=context.release_id
        )
    except KnowledgeGateError as exc:
        if exc.result is not None:
            _record_compile_gate(audit_service, exc.result, context.to_dict())
        raise  # fail-fast：不执行 compile、不生成/覆盖/删除任何产物

    _record_compile_gate(audit_service, result, context.to_dict())

    # ── 原 compile 流程（Gate PASS 才进入）────────────────────────
    stats = build_projection(context.plans_dir, db_path=context.db_path)
    return {
        "gate": result.to_dict(),
        "context": context.to_dict(),
        "compiled": stats,
    }


def _record_compile_gate(
    audit_service: KnowledgeAuditService | None,
    result: GateResult,
    context: dict,
) -> None:
    """COMPILE_GATE 审计（观察者）：失败被吞掉，绝不影响 Gate / Compile。"""
    if audit_service is None:
        return
    try:
        audit_service.record_compile_gate(result, context)
    except Exception:  # noqa: BLE001, S110 — 审计是观察者：失败静默，绝不反向影响编译
        pass
