"""Academic Copilot Context 数据模型（Commit 25 — Academic Copilot Context Layer）。

把三层只读资产组合为**稳定、只读、确定性**的 Academic Copilot Context：

    Student Profile      （student_profile 层：StudentAcademicProfile，
                          含确定性 profile_hash）
  + Academic Knowledge   （knowledge_dataset + academic_view 层：
                          AcademicProfile 只读视图，模块/毕业要求/数据集校验）
  + Academic Intelligence（intelligence 层：AcademicInsight，
                          含确定性 insight_hash）
  → AcademicCopilotContext（frozen；context_hash 时间无关、可复现）

设计原则（与 Commit 23/24 同风格）：
- **immutable**：frozen dataclass，无任何写入方法；
- **deterministic**：同输入 → 同输出——student / knowledge / intelligence
  三源任一变化 → context_hash 变化；同输入任意时刻重建 → 同哈希；
- **时间无关**：context_hash 只覆盖稳定业务字段（student_hash /
  profile_hash / knowledge / insight_hash），created_at 不参与；
- **hash 可复现**：context_hash = SHA256(四元组 sort_keys 序列化)，64 hex，
  跨环境重建一致（与 profile_hash / insight_hash / provenance_hash 同风格）；
- **不保存敏感信息**：student 段为 StudentAcademicProfile（student_id_hash
  确定性脱敏哈希，无姓名/学号/身份证）；knowledge 段为数据集投影（无学生数据）。

本模块只建模与序列化；组合逻辑在 builder.py。不 import ADE、不 import
任何仓库——纯数据契约，零副作用。
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from academic_copilot.intelligence.model import AcademicInsight
from academic_copilot.student_profile.model import StudentAcademicProfile

# student_id_hash 形态（与 student_profile 同口径：16 位 fixture 哈希或 64 位 SHA-256）
_HEX_HASH = re.compile(r"^[0-9a-fA-F]{16,64}$")

__all__ = ["AcademicCopilotContext", "compute_context_hash"]


def _canonical_json(value: Any) -> str:
    """确定性 JSON：sort_keys + ensure_ascii=False（与 intelligence/snapshot 同风格）。"""
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def compute_context_hash(
    student_hash: str,
    profile_hash: str,
    knowledge: dict,
    insight_hash: str,
) -> str:
    """确定性 context_hash：SHA256(四元组)，**不含任何时间**。

    规则（Commit 25）：
        SHA256(student_hash, profile_hash, knowledge, insight_hash)

    - student_hash：脱敏学生标识（回声，稳定字段）；
    - profile_hash：StudentAcademicProfile 既有确定性哈希（**复用**，
      不重算画像字段）；
    - knowledge：Academic Knowledge 段（AcademicProfile 只读视图 dict，
      sort_keys 序列化，字段序无关）；
    - insight_hash：AcademicInsight 既有确定性哈希（**复用**，不重算
      风险/建议字段）；
    - created_at / 任何时间不参与；
    - 返回 64 hex（与 profile_hash / insight_hash / provenance_hash 同风格）。
    """
    seed = {
        "student_hash": str(student_hash or ""),
        "profile_hash": str(profile_hash or ""),
        "knowledge": dict(knowledge or {}),
        "insight_hash": str(insight_hash or ""),
    }
    return hashlib.sha256(
        _canonical_json(seed).encode("utf-8")
    ).hexdigest()


@dataclass(frozen=True)
class AcademicCopilotContext:
    """Academic Copilot 的一次完整只读上下文快照（Commit 25）。

    Attributes:
        student_hash: 学生标识——**确定性脱敏哈希**（16-64 hex），
            与 StudentAcademicProfile 同口径；绝不允许明文学号。
        student: Student Profile 段（StudentAcademicProfile：
            credits_completed / credits_required / gpa / gpa_level /
            graduation_progress / risk_level / profile_hash；
            **无姓名/明文学号等敏感信息**）。
        knowledge: Academic Knowledge 段（AcademicProfile 只读视图 dict：
            major / major_code / college / degree / duration / version /
            academic_year / total_credit / course_count / modules /
            graduation_requirements / source_type / source_note /
            validation_ok）。
        intelligence: Academic Intelligence 段（AcademicInsight：
            gpa / credit_progress / graduation_status / risks /
            recommendations / risk_level / insight_hash）。
        created_at: 生成时间（UTC ISO；**不参与 context_hash**）。
        context_hash: 确定性哈希——SHA256(student_hash, profile_hash,
            knowledge, insight_hash)，时间无关。

    保证：
    - **immutable**：frozen dataclass，无任何写入方法；
    - **deterministic hash**：同输入任意时刻重建 → 同 context_hash；
    - **只读组合**：三个段全部来自既有只读层（student_profile /
      knowledge_dataset + academic_view / intelligence），本层零写入；
    - **不参与毕业判定**：intelligence 段 graduation_status.status 沿用
      画像层 UNKNOWN 声明（毕业判定只回声 ADE）。
    """

    student_hash: str
    student: StudentAcademicProfile
    knowledge: dict = field(default_factory=dict)
    intelligence: AcademicInsight = field(default_factory=AcademicInsight)
    created_at: str = ""
    context_hash: str = ""

    def __post_init__(self):
        if not _HEX_HASH.match(str(self.student_hash or "")):
            raise ValueError(
                "student_hash must be a deterministic hex hash "
                "(16-64 hex), never a raw student id / PII"
            )
        object.__setattr__(self, "knowledge", dict(self.knowledge or {}))
        if not isinstance(self.intelligence, AcademicInsight):
            raise TypeError("intelligence 必须是 AcademicInsight 实例")
        if not self.created_at:
            object.__setattr__(
                self, "created_at", datetime.now(timezone.utc).isoformat()
            )
        if not self.context_hash:
            object.__setattr__(
                self,
                "context_hash",
                compute_context_hash(
                    self.student_hash,
                    self.student.profile_hash,
                    self.knowledge,
                    self.intelligence.insight_hash,
                ),
            )

    def to_dict(self) -> dict:
        """确定性输出：三段 + created_at + context_hash。

        - 不含任何额外时间字段（context_hash 时间无关）；
        - knowledge 为 AcademicProfile 只读视图 dict（字段序确定）。
        """
        return {
            "student_hash": self.student_hash,
            "student": self.student.to_dict(),
            "knowledge": dict(self.knowledge),
            "intelligence": self.intelligence.to_dict(),
            "created_at": self.created_at,
            "context_hash": self.context_hash,
        }
