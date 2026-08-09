"""Knowledge Audit 数据模型（Commit 18 Step 3）。

把治理层事件（Gate 执行 / Accuracy 评估 / Release 发布）沉淀为
**不可变、确定性标识**的审计事件日志。

设计要点：
- event_id 确定性：SHA256(event_type, major, version, release_id, gate_hash,
  success)[:16]，**created_at 不参与**——同一事件任意时刻重建 → 同一标识，
  可跨环境复现 / 回归验证（与 GateResult.gate_hash / release_id 同风格）；
- 只追加：同一事件多次发生 → 相同 event_id 的**多条记录**（不可变日志
  保留每次发生；event_id 是内容指纹，发生次数由 created_at / 行序区分）；
- success 归一化为 bool：参与哈希与序列化的口径一致（True → "true"），
  字符串 "true"/"false"/"1"/"0" 均正确归一；
- 本模块只建模与序列化；持久化在 repository.py，事件语义在 service.py。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum

__all__ = [
    "AuditEvent",
    "AuditEventType",
    "compute_event_id",
    "event_from_dict",
]


class AuditEventType(str, Enum):
    """审计事件类型（Commit 18 Step 3 / Commit 19 Step 5）。

    GATE_CHECK          知识闸门执行结果（success=闸门是否通过）
    KNOWLEDGE_LOAD      知识加载事件（保留类型；加载路径接入时启用）
    ACCURACY_EVALUATION 准确率评估事件（success=True=评估完成，质量数字在 details）
    RELEASE_PUBLISH     知识发布事件（success=True=发布成功）
    COMPILE_GATE        ADE 知识编译闸门事件（Commit 19：compile 边界执行结果，
                        success=闸门是否通过；details 含 compile context）
    ARTIFACT_STATUS     知识资产状态流转事件（Commit 20：DRAFT→REVIEWING→APPROVED
                        →DEPRECATED 每次实际变化；details 含 artifact_id / 新旧状态）
    RELEASE_SUPERSEDE   发布被替代事件（Commit 20：RELEASED→SUPERSEDED；
                        details 含 old_release_id / new_release_id）
    RELEASE_ROLLBACK    发布回滚事件（Commit 20：RELEASED→ROLLED_BACK；
                        details 含 release_id / 新旧状态）
    """

    GATE_CHECK = "GATE_CHECK"
    KNOWLEDGE_LOAD = "KNOWLEDGE_LOAD"
    ACCURACY_EVALUATION = "ACCURACY_EVALUATION"
    RELEASE_PUBLISH = "RELEASE_PUBLISH"
    COMPILE_GATE = "COMPILE_GATE"
    ARTIFACT_STATUS = "ARTIFACT_STATUS"
    RELEASE_SUPERSEDE = "RELEASE_SUPERSEDE"
    RELEASE_ROLLBACK = "RELEASE_ROLLBACK"


def _normalize_bool(value: object) -> bool:
    """success 归一化：bool 原样；int/float 走 truthiness；字符串按常见真值词。"""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    return str(value).strip().lower() in ("1", "true", "yes", "on")


def compute_event_id(
    event_type: AuditEventType | str,
    major: str,
    version: str,
    release_id: str,
    gate_hash: str,
    success: bool,
) -> str:
    """确定性事件标识：SHA256(六元组)[:16]，时间无关、字段序无关。"""
    seed = {
        "event_type": (
            event_type.value if isinstance(event_type, AuditEventType) else str(event_type)
        ),
        "major": major,
        "version": version,
        "release_id": release_id,
        "gate_hash": gate_hash,
        "success": _normalize_bool(success),
    }
    return hashlib.sha256(
        json.dumps(seed, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()[:16]


@dataclass(frozen=True)
class AuditEvent:
    """一条审计事件（不可变）。

    Attributes:
        event_id: 确定性标识（六元组哈希 [:16]；created_at 不参与）。
        event_type: 事件类型（GATE_CHECK / KNOWLEDGE_LOAD /
            ACCURACY_EVALUATION / RELEASE_PUBLISH）。
        major / version: 事件上下文（专业 / 方案版本；不适用时为空字符串）。
        release_id: 关联发布标识（不适用时为空字符串）。
        gate_hash: 闸门结果哈希（非闸门事件为空字符串）。
        success: 事件结果（bool；Gate 通过 / 评估完成 / 发布成功 = True）。
        details: 事件明细（如 failed_checks / accuracy / released_by）。
        created_at: 发生时间（ISO-8601 UTC；**不参与 event_id**）。
    """

    event_id: str = ""
    event_type: AuditEventType = AuditEventType.GATE_CHECK
    major: str = ""
    version: str = ""
    release_id: str = ""
    gate_hash: str = ""
    success: bool = False
    details: dict = field(default_factory=dict)
    created_at: str = ""

    def __post_init__(self):
        if isinstance(self.event_type, str):
            object.__setattr__(self, "event_type", AuditEventType(self.event_type))
        object.__setattr__(self, "success", _normalize_bool(self.success))
        object.__setattr__(self, "details", dict(self.details or {}))
        if not self.created_at:
            object.__setattr__(
                self, "created_at", datetime.now(timezone.utc).isoformat()
            )
        if not self.event_id:
            object.__setattr__(
                self,
                "event_id",
                compute_event_id(
                    self.event_type,
                    self.major,
                    self.version,
                    self.release_id,
                    self.gate_hash,
                    self.success,
                ),
            )

    def to_dict(self) -> dict:
        return {
            "event_id": self.event_id,
            "event_type": self.event_type.value,
            "major": self.major,
            "version": self.version,
            "release_id": self.release_id,
            "gate_hash": self.gate_hash,
            "success": self.success,
            "details": dict(self.details),
            "created_at": self.created_at,
        }


def event_from_dict(data: dict) -> AuditEvent:
    """反序列化（repository 读取路径 / 测试往返）。"""
    return AuditEvent(
        event_id=data.get("event_id", ""),
        event_type=AuditEventType(data.get("event_type", "GATE_CHECK")),
        major=data.get("major", ""),
        version=data.get("version", ""),
        release_id=data.get("release_id", ""),
        gate_hash=data.get("gate_hash", ""),
        success=data.get("success", False),
        details=dict(data.get("details", {})),
        created_at=data.get("created_at", ""),
    )
