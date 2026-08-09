"""Golden Dataset 导入器（Commit 11 Step 3）。

把对账层沉淀的 GraduationAuditRecord 转换成可长期复用的 GoldenStudentCase：

- MATCH     → 正样本（difference_types 为空）；
- DIFFERENT → 负样本（按差异明细自动分类）；
- PENDING   → 未定案样本（官方未录入，先进集但不进准确率分母）。

分类是**确定性关键词启发式**：只读 record 字段（官方缺失项文本 + 学分缺口），
不 import ADE、不重跑判定。分类结果可追溯、可回归。
"""

from __future__ import annotations

from collections.abc import Iterable

from academic_copilot.evaluation.model import (
    DifferenceType,
    GoldenStudentCase,
)
from academic_copilot.evaluation.repository import EvaluationRepository
from academic_copilot.reconciliation.model import (
    ComparisonStatus,
    GraduationAuditRecord,
)

# 关键词信号（优先级从上到下；命中即归类，不再继续匹配）
_MAPPING_KEYWORDS = ("未匹配", "未识别", "映射", "别名")
_VERSION_KEYWORDS = ("方案", "版本", "培养计划", "培养方案")
_PRACTICE_KEYWORDS = ("实习", "实践", "实训", "实验", "见习", "毕业设计", "论文")
_CREDIT_KEYWORDS = ("学分", "绩点", "学时")


def classify_differences(record: GraduationAuditRecord) -> list[DifferenceType]:
    """DIFFERENT 记录 → 差异类型列表（确定性，同输入同输出）。

    规则（按优先级）：
    - official_missing_items 逐条关键词分类：
        未匹配/未识别 → COURSE_MAPPING；方案/版本 → VERSION_MISMATCH；
        实习/实践/实验 → PRACTICE_RULE；学分/绩点 → CREDIT_RULE；
        其余（含纯课程名）默认 → PLAN_MISSING；
    - 无官方明细时：copilot 有学分缺口 → CREDIT_RULE（学分口径差异）；
      否则 → UNKNOWN。

    返回按枚举值排序（顺序确定）。
    """
    types = set()
    for item in record.official_missing_items:
        text = str(item)
        if any(k in text for k in _MAPPING_KEYWORDS):
            types.add(DifferenceType.COURSE_MAPPING)
        elif any(k in text for k in _VERSION_KEYWORDS):
            types.add(DifferenceType.VERSION_MISMATCH)
        elif any(k in text for k in _PRACTICE_KEYWORDS):
            types.add(DifferenceType.PRACTICE_RULE)
        elif any(k in text for k in _CREDIT_KEYWORDS):
            types.add(DifferenceType.CREDIT_RULE)
        else:
            types.add(DifferenceType.PLAN_MISSING)
    if not types:
        if record.copilot_missing_credits > 0:
            types.add(DifferenceType.CREDIT_RULE)
        else:
            types.add(DifferenceType.UNKNOWN)
    return sorted(types, key=lambda t: t.value)


def _build_notes(record: GraduationAuditRecord) -> str:
    """确定性备注摘要（同输入同 notes；参与 case_hash）。"""
    parts = [
        f"copilot={record.copilot_status or '(无判定)'}",
        f"official={record.official_status or '(未录入)'}",
    ]
    if record.copilot_missing_credits > 0:
        parts.append(f"缺{record.copilot_missing_credits}学分")
    return " ".join(parts)


def to_golden_case(
    record: GraduationAuditRecord, release_id: str = ""
) -> GoldenStudentCase:
    """单条 GraduationAuditRecord → GoldenStudentCase。

    case_id 确定性 = student_hash（同一学生重复导入幂等覆盖）。
    input_snapshot_hash = record.copilot_evidence_hash（Copilot 判定输入的指纹）。
    release_id：关联的知识发布标识（Commit 14 Step 8；缺省不绑定）。
    """
    difference_types = (
        classify_differences(record)
        if record.comparison_status == ComparisonStatus.DIFFERENT
        else []
    )
    return GoldenStudentCase(
        case_id=record.student_hash,
        student_hash=record.student_hash,
        major=record.major,
        grade=record.grade,
        release_id=release_id,
        input_snapshot_hash=record.copilot_evidence_hash,
        copilot_status=record.copilot_status,
        official_status=record.official_status,
        comparison_status=record.comparison_status,
        difference_types=tuple(difference_types),
        notes=_build_notes(record),
    )


def import_from_reconciliation(
    records: Iterable[GraduationAuditRecord],
    golden_repo: EvaluationRepository | None = None,
    release_id: str = "",
) -> list[GoldenStudentCase]:
    """批量导入对账记录 → GoldenStudentCase 列表。

    golden_repo 缺省：只返回转换结果（纯函数，不落库）；
    传入 golden_repo：逐条 add()（按 case_id 幂等覆盖）并返回样本列表。
    release_id：批量绑定知识发布（Commit 14 Step 8；缺省不绑定）。
    """
    cases = [to_golden_case(record, release_id=release_id) for record in records]
    if golden_repo is not None:
        for case in cases:
            golden_repo.add(case)
    return cases
