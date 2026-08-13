"""Academic Planning 数据模型（Commit 26 — Academic Planning Layer）。

把 Commit 25 Academic Copilot Context 的只读分析结果沉淀为
**确定性、可解释**的学业规划快照：

- AcademicPlan：student_hash / major / completed_credits /
  required_credits / remaining_credits / missing_courses /
  risk_level / recommended_actions / plan_hash。

设计原则（与 Commit 23/24/25 同风格）：
- **deterministic**：同输入 → 同输出（plan_hash 可复现）；
- **禁止时间字段**：模型无 created_at，plan_hash 只覆盖稳定业务字段，
  任意时刻重建 → 同哈希（与 profile_hash / insight_hash / context_hash
  同风格）；
- **immutable**：frozen dataclass，无任何写入方法；
- **不保存敏感信息**：只保留 student_id_hash（16-64 hex 确定性脱敏哈希），
  无姓名 / 明文学号 / 身份证字段；
- **只读规划**：本模型只是输出契约，不含任何判定逻辑（规则在 rules.py，
  装配在 planner.py），不写任何仓库、不自动选课。

本模块不 import ADE、不 import 任何仓库——纯数据契约，零副作用。
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any

from academic_copilot.intelligence.model import AcademicRiskLevel

# student_id_hash 形态（与 student_profile / context 同口径：16-64 hex）
_HEX_HASH = re.compile(r"^[0-9a-fA-F]{16,64}$")

__all__ = ["AcademicPlan", "compute_plan_hash"]


def _canonical_json(value: Any) -> str:
    """确定性 JSON：sort_keys + ensure_ascii=False（与 intelligence/snapshot 同风格）。"""
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def compute_plan_hash(
    student_hash: str,
    major: str,
    completed_credits: float,
    required_credits: float,
    remaining_credits: float,
    missing_courses: tuple,
    risk_level: str,
    recommended_actions: tuple,
) -> str:
    """确定性 plan_hash：SHA256(全部稳定字段)，**不含任何时间**。

    规则（Commit 26）：
        SHA256(student_hash, major, completed_credits, required_credits,
               remaining_credits, missing_courses, risk_level,
               recommended_actions)

    - 字段序无关（sort_keys 序列化）；
    - missing_courses 排序去重（确定性）；recommended_actions 逐项 dict；
    - 返回 64 hex（与 profile_hash / insight_hash / context_hash 同风格）。
    """
    seed = {
        "student_hash": str(student_hash or ""),
        "major": str(major or ""),
        "completed_credits": round(float(completed_credits or 0.0), 4),
        "required_credits": round(float(required_credits or 0.0), 4),
        "remaining_credits": round(float(remaining_credits or 0.0), 4),
        "missing_courses": sorted({str(c) for c in missing_courses}),
        "risk_level": str(risk_level or ""),
        "recommended_actions": [dict(a) for a in recommended_actions],
    }
    return hashlib.sha256(
        _canonical_json(seed).encode("utf-8")
    ).hexdigest()


@dataclass(frozen=True)
class AcademicPlan:
    """一次确定性学业规划的输出快照（Commit 26）。

    Attributes:
        student_hash: 学生标识——**确定性脱敏哈希**（16-64 hex），
            绝不允许明文学号 / 姓名等敏感信息。
        major: 专业名（知识数据集口径，如 英语）。
        completed_credits: 已获学分（PASSED 课程学分之和，round 2）。
        required_credits: 毕业要求学分（知识包 total_credits）。
        remaining_credits: 剩余学分缺口 = max(0, required - completed)。
        missing_courses: 缺失课程清单（核心课程未通过，规范化名，
            确定性排序去重）。
        risk_level: 规划风险分级（LOW / MEDIUM / HIGH）——由**本层规则**
            （rules.classify_risk：缺核心课或剩余≥20 → HIGH；10-20 → MEDIUM；
            <10 → LOW）计算，不等同 intelligence 段整体风险。
        recommended_actions: 建议行动 [{type, text, ...}]——确定性排序、
            **只读建议**（不自动选课、不修改任何数据）。
        plan_hash: 确定性哈希——SHA256(全部稳定字段)，时间无关。
    """

    student_hash: str
    major: str
    completed_credits: float = 0.0
    required_credits: float = 0.0
    remaining_credits: float = 0.0
    missing_courses: tuple = field(default_factory=tuple)
    risk_level: AcademicRiskLevel = AcademicRiskLevel.LOW
    recommended_actions: tuple = field(default_factory=tuple)
    plan_hash: str = ""

    def __post_init__(self):
        if not _HEX_HASH.match(str(self.student_hash or "")):
            raise ValueError(
                "student_hash must be a deterministic hex hash "
                "(16-64 hex), never a raw student id / PII"
            )
        credits = round(float(self.completed_credits or 0.0), 2)
        if credits < 0.0:
            raise ValueError("completed_credits 不能为负")
        object.__setattr__(self, "completed_credits", credits)
        required = round(float(self.required_credits or 0.0), 2)
        if required < 0.0:
            raise ValueError("required_credits 不能为负")
        object.__setattr__(self, "required_credits", required)
        remaining = round(float(self.remaining_credits or 0.0), 2)
        if remaining < 0.0:
            raise ValueError("remaining_credits 不能为负")
        object.__setattr__(self, "remaining_credits", remaining)
        object.__setattr__(
            self, "missing_courses", tuple(sorted({str(c) for c in self.missing_courses}))
        )
        if isinstance(self.risk_level, str):
            object.__setattr__(
                self, "risk_level", AcademicRiskLevel(self.risk_level)
            )
        object.__setattr__(
            self,
            "recommended_actions",
            tuple(dict(a) for a in self.recommended_actions),
        )
        if not self.plan_hash:
            object.__setattr__(
                self,
                "plan_hash",
                compute_plan_hash(
                    self.student_hash,
                    self.major,
                    self.completed_credits,
                    self.required_credits,
                    self.remaining_credits,
                    self.missing_courses,
                    self.risk_level.value,
                    self.recommended_actions,
                ),
            )

    def to_dict(self) -> dict:
        """确定性输出：不含任何时间戳；missing_courses / actions 排序稳定。"""
        return {
            "student_hash": self.student_hash,
            "major": self.major,
            "completed_credits": self.completed_credits,
            "required_credits": self.required_credits,
            "remaining_credits": self.remaining_credits,
            "missing_courses": list(self.missing_courses),
            "risk_level": self.risk_level.value,
            "recommended_actions": list(self.recommended_actions),
            "plan_hash": self.plan_hash,
        }
