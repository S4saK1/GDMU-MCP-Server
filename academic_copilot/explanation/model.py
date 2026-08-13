"""Academic Explanation 数据模型（Commit 27 — Academic Explanation Layer）。

把 Commit 26 AcademicPlan + Commit 25 AcademicContext 的只读分析结果
沉淀为**确定性、结构化、可解释**的解释快照：

- ExplanationItem：一条解释 {type, title, description, evidence, rule}；
- AcademicExplanation：{student_hash, major, risk_level, explanations,
  summary, explanation_hash}。

设计原则（与 Commit 23/24/25/26 同风格）：
- **deterministic**：同输入 → 同输出（explanation_hash 可复现）；
- **禁止时间 / 随机 / PII**：模型无时间戳字段，explanation_hash 只覆盖
  稳定业务字段；只保留 student_id_hash（16-64 hex 确定性脱敏哈希），
  无姓名 / 明文学号 / 身份证字段；
- **immutable**：frozen dataclass，无任何写入方法；
- **structured**：每条解释携带结构化 evidence（dict）与 rule 标识，
  上层可直接消费做可追溯展示。

本模块不 import ADE、不 import 任何仓库——纯数据契约，零副作用。
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any

from academic_copilot.intelligence.model import AcademicRiskLevel

# student_id_hash 形态（与 student_profile / context / planning 同口径）
_HEX_HASH = re.compile(r"^[0-9a-fA-F]{16,64}$")

__all__ = ["AcademicExplanation", "ExplanationItem", "compute_explanation_hash"]


def _canonical_json(value: Any) -> str:
    """确定性 JSON：sort_keys + ensure_ascii=False（与既有层同风格）。"""
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def compute_explanation_hash(
    student_hash: str,
    major: str,
    risk_level: str,
    explanations: tuple,
    summary: str,
) -> str:
    """确定性 explanation_hash：SHA256(全部稳定字段)。

    - **禁止时间 / 随机 / PII**：字段全部来自确定性规则输出；
    - explanations 逐项 dict，sort_keys 序列化（字段序无关）；
    - 返回 64 hex（与 plan_hash / context_hash / insight_hash 同风格）。
    """
    seed = {
        "student_hash": str(student_hash or ""),
        "major": str(major or ""),
        "risk_level": str(risk_level or ""),
        "explanations": [
            e.to_dict() if isinstance(e, ExplanationItem) else dict(e)
            for e in explanations
        ],
        "summary": str(summary or ""),
    }
    return hashlib.sha256(
        _canonical_json(seed).encode("utf-8")
    ).hexdigest()


@dataclass(frozen=True)
class ExplanationItem:
    """一条确定性解释（Commit 27 Step 3）。

    Attributes:
        type: 解释类型（CREDIT_GAP / CORE_COURSE_MISSING / GPA_RISK /
            MANDATORY_COURSE_MISSING / KEEP_PACE）。
        title: 标题（规则模板生成，如「剩余学分超过风险阈值」）。
        description: 描述（含具体数字/清单，可解释）。
        evidence: 结构化证据 dict（如 {required_credit, completed_credit,
            remaining_credit} 或 {gpa, threshold}）——上层可直接消费。
        rule: 规则标识（如 planning.rules:credit_gap），可追溯。
    """

    type: str
    title: str
    description: str
    evidence: dict = field(default_factory=dict)
    rule: str = ""

    def __post_init__(self):
        object.__setattr__(self, "evidence", dict(self.evidence or {}))

    def to_dict(self) -> dict:
        return {
            "type": self.type,
            "title": self.title,
            "description": self.description,
            "evidence": dict(self.evidence),
            "rule": self.rule,
        }


@dataclass(frozen=True)
class AcademicExplanation:
    """一次确定性学业解释的输出快照（Commit 27 Step 3）。

    Attributes:
        student_hash: 学生标识——**确定性脱敏哈希**（16-64 hex）。
        major: 专业名（知识数据集口径）。
        risk_level: 风险分级（回声 AcademicPlan.risk_level，LOW/MEDIUM/HIGH）。
        explanations: 解释项元组（确定性排序；无触发 → 单条 KEEP_PACE）。
        summary: 一段话总结（规则模板生成，确定性文本）。
        explanation_hash: SHA256(全部稳定字段)，无时间/随机/PII。
    """

    student_hash: str
    major: str
    risk_level: AcademicRiskLevel = AcademicRiskLevel.LOW
    explanations: tuple = field(default_factory=tuple)
    summary: str = ""
    explanation_hash: str = ""

    def __post_init__(self):
        if not _HEX_HASH.match(str(self.student_hash or "")):
            raise ValueError(
                "student_hash must be a deterministic hex hash "
                "(16-64 hex), never a raw student id / PII"
            )
        if isinstance(self.risk_level, str):
            object.__setattr__(
                self, "risk_level", AcademicRiskLevel(self.risk_level)
            )
        object.__setattr__(
            self,
            "explanations",
            tuple(
                e if isinstance(e, ExplanationItem) else ExplanationItem(**dict(e))
                for e in self.explanations
            ),
        )
        if not self.explanation_hash:
            object.__setattr__(
                self,
                "explanation_hash",
                compute_explanation_hash(
                    self.student_hash,
                    self.major,
                    self.risk_level.value,
                    self.explanations,
                    self.summary,
                ),
            )

    def to_dict(self) -> dict:
        """确定性输出：不含任何时间戳；explanations 排序稳定。"""
        return {
            "student_hash": self.student_hash,
            "major": self.major,
            "risk_level": self.risk_level.value,
            "explanations": [e.to_dict() for e in self.explanations],
            "summary": self.summary,
            "explanation_hash": self.explanation_hash,
        }
