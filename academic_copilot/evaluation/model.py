"""GoldenStudentCase — Golden Dataset 样本模型（Commit 11 Step 1）。

黄金样本 = 一条「可复用的对账结论」：Copilot 判定 + 教务官方结论 + 差异分类，
长期沉淀用于准确率评估与回归验证。

设计要点：
- case_hash 确定性：**created_at 不参与哈希**（同一输入任意时间重建 → 同一 hash）；
- comparison_status 复用 reconciliation 层的 ComparisonStatus（MATCH/DIFFERENT/PENDING），
  不另造枚举，保证与对账层口径完全一致；
- difference_types 仅对 DIFFERENT 样本有意义；MATCH / PENDING 恒为空列表；
- 不保存学号等 PII（student_hash 为脱敏哈希，同对账层）。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum

from academic_copilot.reconciliation.model import ComparisonStatus


class DifferenceType(str, Enum):
    """差异分类体系（DIFFERENT 样本的根因分类）。

    PLAN_MISSING     培养方案缺失课程（课程不在方案 / 知识库未覆盖）
    COURSE_MAPPING   课程名称映射失败（未匹配本体 / 别名缺失）
    CREDIT_RULE      学分口径 / 学分规则差异
    PRACTICE_RULE    实践环节规则差异（实习 / 实践 / 毕业设计等）
    VERSION_MISMATCH 培养方案版本差异
    UNKNOWN          无法归类的差异
    """

    PLAN_MISSING = "PLAN_MISSING"
    COURSE_MAPPING = "COURSE_MAPPING"
    CREDIT_RULE = "CREDIT_RULE"
    PRACTICE_RULE = "PRACTICE_RULE"
    VERSION_MISMATCH = "VERSION_MISMATCH"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class GoldenStudentCase:
    """一条黄金样本（一个学生对账结论的长期归档）。

    Attributes:
        case_id: 样本标识（确定性：默认 = student_hash，同一学生重复导入幂等覆盖）。
        student_hash: 学生标识（脱敏哈希，不保存学号等 PII）。
        major / grade: 专业 / 年级（样本上下文）。
        release_id: 关联的知识发布标识（Commit 14 Step 8：accuracy 报告可
            按发布过滤；空字符串表示未绑定发布）。
        input_snapshot_hash: 输入快照哈希（Copilot 侧证据链哈希，判定输入的指纹）。
        copilot_status: Copilot 毕业判定（PASS/FAIL，来自对账记录）。
        official_status: 教务官方毕业审核结论（PASS/FAIL/空）。
        comparison_status: 对账结论（MATCH=正样本 / DIFFERENT=负样本 / PENDING=未定案）。
        difference_types: 差异类型列表（仅 DIFFERENT 非空；顺序确定性排序）。
        notes: 样本备注（导入时自动生成确定性摘要）。
        created_at: 创建时间（ISO-8601 UTC；**不参与 case_hash**）。
        case_hash: 确定性哈希（除 created_at 外全部字段参与）。
    """

    case_id: str
    student_hash: str
    major: str = ""
    grade: str = ""
    release_id: str = ""
    input_snapshot_hash: str = ""
    copilot_status: str = ""
    official_status: str = ""
    comparison_status: ComparisonStatus = ComparisonStatus.PENDING
    difference_types: tuple = ()
    notes: str = ""
    created_at: str = ""
    case_hash: str = ""

    def __post_init__(self):
        # 归一化：字符串 → DifferenceType，并按枚举值排序（输出顺序确定）
        object.__setattr__(
            self,
            "difference_types",
            tuple(
                sorted(
                    (
                        t if isinstance(t, DifferenceType) else DifferenceType(str(t))
                        for t in self.difference_types
                    ),
                    key=lambda d: d.value,
                )
            ),
        )
        if not self.comparison_status:
            object.__setattr__(self, "comparison_status", ComparisonStatus.PENDING)
        elif isinstance(self.comparison_status, str):
            object.__setattr__(self, "comparison_status", ComparisonStatus(self.comparison_status))
        if not self.created_at:
            object.__setattr__(self, "created_at", datetime.now(timezone.utc).isoformat())
        if not self.case_hash:
            object.__setattr__(self, "case_hash", compute_case_hash(self))

    def to_dict(self) -> dict:
        return {
            "case_id": self.case_id,
            "student_hash": self.student_hash,
            "major": self.major,
            "grade": self.grade,
            "release_id": self.release_id,
            "input_snapshot_hash": self.input_snapshot_hash,
            "copilot_status": self.copilot_status,
            "official_status": self.official_status,
            "comparison_status": self.comparison_status.value,
            "difference_types": [t.value for t in self.difference_types],
            "notes": self.notes,
            "created_at": self.created_at,
            "case_hash": self.case_hash,
        }

    @property
    def is_resolved(self) -> bool:
        """样本是否定案（MATCH/DIFFERENT；PENDING 未定案不进准确率分母）。"""
        return self.comparison_status in (ComparisonStatus.MATCH, ComparisonStatus.DIFFERENT)


def compute_case_hash(case: GoldenStudentCase) -> str:
    """确定性哈希：created_at 不参与（时间无关）；sort_keys 保证字段序无关。"""
    seed = {
        "case_id": case.case_id,
        "student_hash": case.student_hash,
        "major": case.major,
        "grade": case.grade,
        "release_id": case.release_id,
        "input_snapshot_hash": case.input_snapshot_hash,
        "copilot_status": case.copilot_status,
        "official_status": case.official_status,
        "comparison_status": (
            case.comparison_status.value
            if isinstance(case.comparison_status, ComparisonStatus)
            else str(case.comparison_status)
        ),
        "difference_types": sorted(
            t.value if isinstance(t, DifferenceType) else str(t) for t in case.difference_types
        ),
        "notes": case.notes,
    }
    return hashlib.sha256(
        json.dumps(seed, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()


def case_from_dict(data: dict) -> GoldenStudentCase:
    """反序列化（repository 读取路径）。"""
    return GoldenStudentCase(
        case_id=data.get("case_id") or data["student_hash"],
        student_hash=data["student_hash"],
        major=data.get("major", ""),
        grade=data.get("grade", ""),
        release_id=data.get("release_id", ""),
        input_snapshot_hash=data.get("input_snapshot_hash", ""),
        copilot_status=data.get("copilot_status", ""),
        official_status=data.get("official_status", ""),
        comparison_status=ComparisonStatus(data.get("comparison_status", "PENDING")),
        difference_types=tuple(DifferenceType(t) for t in data.get("difference_types", ())),
        notes=data.get("notes", ""),
        created_at=data.get("created_at", ""),
        case_hash=data.get("case_hash", ""),
    )
