"""GraduationAuditRecord — 毕业审核对账数据模型（Commit 10 Step 1）。

记录「Copilot 预测结果 vs 教务官方毕业审核结果」的人工校验对账条目。

设计要点：
- record_hash 确定性：**created_at 不参与哈希**（同一对账输入任意时间重跑 → 同一 hash）；
- 只做「记录 + 比较」，绝不修改任何判定（ADE / get_status 链路零影响）；
- 官方侧数据由人工录入（docs/templates/graduation_audit_template.json），
  本模型不推断、不补全、不保存学号等 PII（student_hash 为脱敏哈希）。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum


class ComparisonStatus(str, Enum):
    """对账结论。

    MATCH      官方与 Copilot 完全一致（状态 + 缺失项均一致）
    DIFFERENT  存在差异（毕业状态不一致，或缺失项明细不一致）
    PENDING    官方结果未录入，无法对账
    """

    MATCH = "MATCH"
    DIFFERENT = "DIFFERENT"
    PENDING = "PENDING"


@dataclass(frozen=True)
class GraduationAuditRecord:
    """一条毕业审核对账记录。

    Attributes:
        student_hash: 学生标识（脱敏哈希，不保存学号等 PII）。
        major / grade: 学生专业 / 年级（对账上下文）。
        copilot_status: Copilot 毕业判定（PASS/FAIL，来自 ADE decision.status）。
        copilot_missing_credits: Copilot 侧学分缺口（来自 ADE evidence credit_gap）。
        copilot_evidence_hash: Copilot 证据链确定性哈希（evidence 序列化 sha256）。
        official_status: 教务官方毕业审核结论（人工录入）。
        official_missing_items: 教务官方缺失项清单（人工录入）。
        official_source: 官方来源说明（默认 教务毕业审核）。
        comparison_status: 对账结论（MATCH / DIFFERENT / PENDING）。
        created_at: 记录创建时间（ISO-8601 UTC；**不参与 record_hash**）。
        record_hash: 确定性哈希（除 created_at 外全部字段参与）。
    """

    student_hash: str
    major: str = ""
    grade: str = ""
    copilot_status: str = ""
    copilot_missing_credits: float = 0.0
    copilot_evidence_hash: str = ""
    official_status: str = ""
    official_missing_items: tuple = ()
    official_source: str = ""
    comparison_status: ComparisonStatus = ComparisonStatus.PENDING
    created_at: str = ""
    record_hash: str = ""

    def __post_init__(self):
        object.__setattr__(
            self, "official_missing_items", tuple(self.official_missing_items)
        )
        if not self.comparison_status:
            object.__setattr__(self, "comparison_status", ComparisonStatus.PENDING)
        elif isinstance(self.comparison_status, str):
            object.__setattr__(
                self, "comparison_status", ComparisonStatus(self.comparison_status)
            )
        if not self.created_at:
            object.__setattr__(
                self, "created_at", datetime.now(timezone.utc).isoformat()
            )
        if not self.record_hash:
            object.__setattr__(self, "record_hash", compute_record_hash(self))

    def to_dict(self) -> dict:
        return {
            "student_hash": self.student_hash,
            "major": self.major,
            "grade": self.grade,
            "copilot_status": self.copilot_status,
            "copilot_missing_credits": self.copilot_missing_credits,
            "copilot_evidence_hash": self.copilot_evidence_hash,
            "official_status": self.official_status,
            "official_missing_items": list(self.official_missing_items),
            "official_source": self.official_source,
            "comparison_status": self.comparison_status.value,
            "created_at": self.created_at,
            "record_hash": self.record_hash,
        }

    def official_payload(self) -> dict:
        """官方侧负载（供 compare 与对账输出）：{status, missing_items, source}。"""
        return {
            "status": self.official_status,
            "missing_items": list(self.official_missing_items),
            "source": self.official_source,
        }


def compute_record_hash(record: GraduationAuditRecord) -> str:
    """确定性哈希：created_at 不参与（时间无关）；sort_keys 保证字段序无关。"""
    seed = {
        "student_hash": record.student_hash,
        "major": record.major,
        "grade": record.grade,
        "copilot_status": record.copilot_status,
        "copilot_missing_credits": record.copilot_missing_credits,
        "copilot_evidence_hash": record.copilot_evidence_hash,
        "official_status": record.official_status,
        "official_missing_items": sorted(record.official_missing_items),
        "official_source": record.official_source,
        "comparison_status": (
            record.comparison_status.value
            if isinstance(record.comparison_status, ComparisonStatus)
            else str(record.comparison_status)
        ),
    }
    return hashlib.sha256(
        json.dumps(seed, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()


def record_from_dict(data: dict) -> GraduationAuditRecord:
    """反序列化（repository 读取路径）。"""
    return GraduationAuditRecord(
        student_hash=data["student_hash"],
        major=data.get("major", ""),
        grade=data.get("grade", ""),
        copilot_status=data.get("copilot_status", ""),
        copilot_missing_credits=float(data.get("copilot_missing_credits", 0.0)),
        copilot_evidence_hash=data.get("copilot_evidence_hash", ""),
        official_status=data.get("official_status", ""),
        official_missing_items=tuple(data.get("official_missing_items", ())),
        official_source=data.get("official_source", ""),
        comparison_status=ComparisonStatus(data.get("comparison_status", "PENDING")),
        created_at=data.get("created_at", ""),
        record_hash=data.get("record_hash", ""),
    )
