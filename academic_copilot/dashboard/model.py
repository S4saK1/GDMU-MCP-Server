"""Academic Dashboard 数据模型（Commit 28 — Academic Dashboard View Layer）。

把 Commit 25 AcademicContext + Commit 26 AcademicPlan + Commit 27
AcademicExplanation + StudentProfile 组合为**学生视角综合学业状态展示**：

- AcademicDashboard：student_hash / major / academic_status / credits /
  gpa / risk_level / risk_summary / plan_summary / explanations /
  recommendations / dashboard_hash。

设计原则（与既有层同风格）：
- **immutable**：frozen dataclass，无任何写入方法；
- **deterministic**：dashboard_hash = SHA256(student_hash, profile_hash,
  context_hash, plan_hash, explanation_hash)——五个稳定哈希的聚合指纹，
  **禁止 timestamp / random / PII**；
- **只组合不重算**：GPA / 风险 / 毕业状态等指标全部回声既有层
  （student_profile / intelligence / planning / explanation），本模型
  只是展示契约；
- **不保存敏感信息**：只保留 student_id_hash（16-64 hex 确定性脱敏哈希）。

dashboard_hash 需要 profile_hash / context_hash / plan_hash /
explanation_hash（四个既有哈希），由 builder 计算后传入（本模型不做
自动计算，避免重复组装）。本模块不 import ADE、不 import 任何仓库。
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any

from academic_copilot.intelligence.model import AcademicRiskLevel

# student_id_hash 形态（与既有层同口径）
_HEX_HASH = re.compile(r"^[0-9a-fA-F]{16,64}$")
_HASH64 = re.compile(r"^[0-9a-f]{64}$")

__all__ = ["AcademicDashboard", "compute_dashboard_hash"]


def _canonical_json(value: Any) -> str:
    """确定性 JSON：sort_keys + ensure_ascii=False（与既有层同风格）。"""
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def compute_dashboard_hash(
    student_hash: str,
    profile_hash: str,
    context_hash: str,
    plan_hash: str,
    explanation_hash: str,
) -> str:
    """确定性 dashboard_hash：SHA256(五元组)，**不含任何时间**。

    规则（Commit 28）：
        SHA256(student_hash, profile_hash, context_hash, plan_hash,
               explanation_hash)

    - 五个输入均为既有层确定性哈希 / 脱敏标识（字段序无关，sort_keys）；
    - **禁止 timestamp / random / PII**——输入全部时间无关；
    - 返回 64 hex（与 profile_hash / context_hash / plan_hash /
      explanation_hash 同风格）。
    """
    seed = {
        "student_hash": str(student_hash or ""),
        "profile_hash": str(profile_hash or ""),
        "context_hash": str(context_hash or ""),
        "plan_hash": str(plan_hash or ""),
        "explanation_hash": str(explanation_hash or ""),
    }
    return hashlib.sha256(
        _canonical_json(seed).encode("utf-8")
    ).hexdigest()


@dataclass(frozen=True)
class AcademicDashboard:
    """学生视角综合学业状态展示快照（Commit 28 Step 2）。

    Attributes:
        student_hash: 学生标识——**确定性脱敏哈希**（16-64 hex）。
        major: 专业名（知识数据集口径）。
        academic_status: 毕业状态回声（context.intelligence 段
            graduation_status.status；无 ADE 回声 → "UNKNOWN"，不伪造）。
        credits: 学分视图 {completed_credits, required_credits,
            remaining_credits}（plan 回声）。
        gpa: 学分加权 GPA（4.0 标尺；无数值成绩 → None，不伪造）。
        risk_level: 规划风险分级（plan 回声，LOW/MEDIUM/HIGH）。
        risk_summary: 风险摘要（explanation.summary 复用，确定性文本）。
        plan_summary: 规划摘要（builder 确定性模板：剩余学分 / 缺失课程 /
            建议数组织文本，**不重新计算任何指标**）。
        explanations: 解释项回声（explanation.explanations）。
        recommendations: 建议回声（plan.recommended_actions，只读建议）。
        dashboard_hash: SHA256(student_hash, profile_hash, context_hash,
            plan_hash, explanation_hash)——builder 计算传入。
    """

    student_hash: str
    major: str
    academic_status: str = "UNKNOWN"
    credits: dict = field(default_factory=dict)
    gpa: float | None = None
    risk_level: AcademicRiskLevel = AcademicRiskLevel.LOW
    risk_summary: str = ""
    plan_summary: str = ""
    explanations: tuple = field(default_factory=tuple)
    recommendations: tuple = field(default_factory=tuple)
    dashboard_hash: str = ""

    def __post_init__(self):
        if not _HEX_HASH.match(str(self.student_hash or "")):
            raise ValueError(
                "student_hash must be a deterministic hex hash "
                "(16-64 hex), never a raw student id / PII"
            )
        object.__setattr__(self, "credits", dict(self.credits or {}))
        if isinstance(self.risk_level, str):
            object.__setattr__(
                self, "risk_level", AcademicRiskLevel(self.risk_level)
            )
        object.__setattr__(
            self,
            "explanations",
            tuple(
                e.to_dict() if hasattr(e, "to_dict") else dict(e)
                for e in self.explanations
            ),
        )
        object.__setattr__(
            self,
            "recommendations",
            tuple(
                a.to_dict() if hasattr(a, "to_dict") else dict(a)
                for a in self.recommendations
            ),
        )
        if not _HASH64.match(str(self.dashboard_hash or "")):
            raise ValueError(
                "dashboard_hash 必须为 64 位 hex（由 compute_dashboard_hash 计算传入）"
            )

    def to_dict(self) -> dict:
        """确定性输出：不含任何时间戳；explanations / recommendations 排序稳定。"""
        return {
            "student_hash": self.student_hash,
            "major": self.major,
            "academic_status": self.academic_status,
            "credits": dict(self.credits),
            "gpa": self.gpa,
            "risk_level": self.risk_level.value,
            "risk_summary": self.risk_summary,
            "plan_summary": self.plan_summary,
            "explanations": [dict(e) for e in self.explanations],
            "recommendations": [dict(a) for a in self.recommendations],
            "dashboard_hash": self.dashboard_hash,
        }
