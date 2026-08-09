"""Academic Intelligence 数据模型（Commit 23 Step 2）。

面向学生的 Academic Copilot Intelligence Layer 第一版数据契约：

- AcademicRiskLevel：LOW / MEDIUM / HIGH（风险分级，用于 risks 逐项与整体风险）；
- GpaClass：excellent / good / normal / risk（GPA 四档分类，规则见 analyzer）；
- AcademicInsight：一次只读分析的输出快照
  {student_hash, gpa, gpa_class, credit_progress, graduation_status,
   risks, recommendations, risk_level, insight_hash}。

设计原则（Commit 23）：
- **deterministic**：同输入 → 同输出（risks / recommendations 确定性排序，
  数值统一 round(…, 4)）；
- **不包含时间**：insight_hash 与输出不含 created_at / 任何时间戳（与
  event_id / release_hash / gate_hash / provenance_hash 同风格）；
- **hash 可复现**：insight_hash = SHA256(稳定字段 sort_keys 序列化)，64 hex，
  跨环境重建一致；
- 本模块只建模与序列化；规则计算在 analyzer.py。

本模块不 import ADE、不 import 任何仓库——纯数据契约，零副作用。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

__all__ = [
    "AcademicInsight",
    "AcademicRiskLevel",
    "GpaClass",
    "compute_insight_hash",
]

# insight_hash 只覆盖稳定业务字段（时间无关）
_HASH_FIELDS = (
    "student_hash",
    "gpa",
    "gpa_class",
    "credit_progress",
    "graduation_status",
    "risks",
    "recommendations",
)


class AcademicRiskLevel(str, Enum):
    """学业风险分级（Commit 23 Step 2）。"""

    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class GpaClass(str, Enum):
    """GPA 四档分类（第一版规则：>=3.5 excellent / >=3.0 good /
    >=2.5 normal / else risk）。"""

    EXCELLENT = "excellent"
    GOOD = "good"
    NORMAL = "normal"
    RISK = "risk"


def _canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def compute_insight_hash(
    student_hash: str,
    gpa: float | None,
    gpa_class: str,
    credit_progress: dict,
    graduation_status: dict,
    risks: tuple,
    recommendations: tuple,
) -> str:
    """确定性 insight_hash：SHA256(稳定字段)，**不含任何时间**。

    七元组 sort_keys 序列化 → sha256 → 64 hex；字段序无关、时间无关。
    """
    seed = {
        "student_hash": str(student_hash or ""),
        "gpa": gpa,
        "gpa_class": str(gpa_class or ""),
        "credit_progress": dict(credit_progress or {}),
        "graduation_status": dict(graduation_status or {}),
        "risks": [dict(r) for r in risks],
        "recommendations": [dict(r) for r in recommendations],
    }
    return hashlib.sha256(
        _canonical_json(seed).encode("utf-8")
    ).hexdigest()


@dataclass(frozen=True)
class AcademicInsight:
    """一次学业智能分析的输出快照（不可变，确定性）。

    Attributes:
        student_hash: 学生标识（脱敏哈希）。
        gpa: 学分加权 GPA（4.0 标尺；无数值成绩时 None）。
        gpa_class: GPA 分类（excellent / good / normal / risk / unknown）。
        credit_progress: {completed_credits, required_credits, completion_rate}。
        graduation_status: {status, missing_required_credits,
            missing_mandatory_credits, missing_core_courses}（status 为
            knowledge context 的 ADE 判定回声，本层不独立判定毕业）。
        risks: 风险项 [{level, type, detail}]（确定性排序，type 升序）。
        recommendations: 建议 [{type, text}]（确定性排序）。
        risk_level: 整体风险（risks 中最高级别；无风险 → LOW）。
        insight_hash: 确定性哈希（时间无关）。
    """

    student_hash: str = ""
    gpa: float | None = None
    gpa_class: str = ""
    credit_progress: dict = field(default_factory=dict)
    graduation_status: dict = field(default_factory=dict)
    risks: tuple = field(default_factory=tuple)
    recommendations: tuple = field(default_factory=tuple)
    risk_level: AcademicRiskLevel = AcademicRiskLevel.LOW
    insight_hash: str = ""

    def __post_init__(self):
        object.__setattr__(
            self,
            "credit_progress",
            {str(k): v for k, v in dict(self.credit_progress or {}).items()},
        )
        object.__setattr__(
            self,
            "graduation_status",
            {str(k): v for k, v in dict(self.graduation_status or {}).items()},
        )
        object.__setattr__(
            self, "risks", tuple(dict(r) for r in self.risks)
        )
        object.__setattr__(
            self, "recommendations", tuple(dict(r) for r in self.recommendations)
        )
        if isinstance(self.risk_level, str):
            object.__setattr__(self, "risk_level", AcademicRiskLevel(self.risk_level))
        if not self.insight_hash:
            object.__setattr__(
                self,
                "insight_hash",
                compute_insight_hash(
                    self.student_hash,
                    self.gpa,
                    self.gpa_class,
                    self.credit_progress,
                    self.graduation_status,
                    self.risks,
                    self.recommendations,
                ),
            )

    def to_dict(self) -> dict:
        """确定性输出：不含任何时间戳；risks / recommendations 保持排序。"""
        return {
            "student_hash": self.student_hash,
            "gpa": self.gpa,
            "gpa_class": self.gpa_class,
            "credit_progress": dict(self.credit_progress),
            "graduation_status": dict(self.graduation_status),
            "risks": list(self.risks),
            "recommendations": list(self.recommendations),
            "risk_level": self.risk_level.value,
            "insight_hash": self.insight_hash,
        }
