"""StudentSnapshot — 学生画像快照（Commit 7.1）。

从 ADE CopilotContext 的既有字段组装，**不新增任何计算逻辑**：
  - 学分/完成度   ← context.progress（ADE ProgressBuilder）
  - 风险等级      ← context.risk（ADE RiskAnalyzer）
  - 毕业状态      ← context.snapshot（ADE AuditSnapshot）
  - context_hash  ← context.context_hash（ADE 内容寻址）

snapshot_hash 只对稳定业务字段求哈希（不含 created_at），保证两次生成一致。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any


def _canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


@dataclass(frozen=True, eq=False)
class StudentSnapshot:
    """学生学业画像快照（PII-free：仅 student_hash）。"""

    student_hash: str
    major: str
    grade: str
    credits_completed: float
    credits_required: float
    completion_rate: float
    risk_level: str
    decision_status: str
    context_hash: str
    created_at: str = ""
    snapshot_hash: str = ""

    def __post_init__(self):
        if not self.created_at:
            object.__setattr__(
                self, "created_at", datetime.now(timezone.utc).isoformat()
            )
        if not self.snapshot_hash:
            # 稳定字段哈希（created_at 不参与，保证两次生成一致）
            seed = {
                "student_hash": self.student_hash,
                "major": self.major,
                "grade": self.grade,
                "credits_completed": self.credits_completed,
                "credits_required": self.credits_required,
                "completion_rate": self.completion_rate,
                "risk_level": self.risk_level,
                "decision_status": self.decision_status,
                "context_hash": self.context_hash,
            }
            object.__setattr__(
                self,
                "snapshot_hash",
                hashlib.sha256(_canonical_json(seed).encode("utf-8")).hexdigest(),
            )

    def to_dict(self) -> dict:
        return {
            "student_hash": self.student_hash,
            "major": self.major,
            "grade": self.grade,
            "credits_completed": self.credits_completed,
            "credits_required": self.credits_required,
            "completion_rate": self.completion_rate,
            "risk_level": self.risk_level,
            "decision_status": self.decision_status,
            "context_hash": self.context_hash,
            "created_at": self.created_at,
            "snapshot_hash": self.snapshot_hash,
        }

    def digest(self) -> str:
        return self.snapshot_hash

    def __eq__(self, other):
        return isinstance(other, StudentSnapshot) and self.snapshot_hash == other.snapshot_hash

    def __hash__(self):
        return int(self.snapshot_hash, 16)

    @classmethod
    def from_context(cls, context: Any) -> "StudentSnapshot":
        """从 ADE CopilotContext 组装（全部字段来自 ADE 输出）。"""
        progress = context.progress
        return cls(
            student_hash=context.student_hash,
            major=context.profile.major,
            grade=context.profile.grade,
            credits_completed=float(progress.completed),
            credits_required=float(progress.total_required),
            completion_rate=float(progress.completion_percentage),
            risk_level=context.risk.risk_level.value,
            decision_status=context.snapshot.status,
            context_hash=context.context_hash,
        )
