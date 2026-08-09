"""Gap Analyzer — 从 AttributionReport 生成知识缺口报告（Commit 9 Step 2）。

输入 AttributionReport（Commit 8 产物），输出 KnowledgeGapReport：

    {
        program_id,
        coverage_rate,
        gaps: [KnowledgeGap.to_dict()],
        suggestions: [...],
        report_hash,
    }

核心原则：
- **复用** Commit 8 的 build_attribution_report —— 本模块不复制任何匹配逻辑，
  只消费其 unmatched_courses 输出；
- **不自动修改培养方案**：gap 生成后状态为 CANDIDATE，等待人工确认；
- 类别推断走数据驱动 infer_category（Step 3）。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

from .attribution import AttributionReport
from .category import infer_category_detail
from .gap import KnowledgeGap, KnowledgeGapStatus

# 建议动作（人工确认后执行；本模块只生成建议，不执行）
_ACTION_ADD_TO_PLAN = "ADD_TO_PLAN"


@dataclass(frozen=True)
class KnowledgeGapReport:
    """知识缺口报告：覆盖率 + gap 列表 + 建议 + 确定性哈希。"""

    program_id: str
    coverage_rate: float
    gaps: tuple = ()
    suggestions: tuple = ()
    report_hash: str = ""

    def __post_init__(self):
        object.__setattr__(self, "gaps", tuple(self.gaps))
        object.__setattr__(self, "suggestions", tuple(self.suggestions))
        if not self.report_hash:
            seed = {
                "program_id": self.program_id,
                "coverage_rate": self.coverage_rate,
                "gaps": [g.to_dict() for g in self.gaps],
                "suggestions": list(self.suggestions),
            }
            object.__setattr__(
                self,
                "report_hash",
                hashlib.sha256(
                    json.dumps(seed, sort_keys=True, ensure_ascii=False).encode()
                ).hexdigest(),
            )

    def to_dict(self) -> dict:
        return {
            "program_id": self.program_id,
            "coverage_rate": self.coverage_rate,
            "gaps": [g.to_dict() for g in self.gaps],
            "suggestions": list(self.suggestions),
            "report_hash": self.report_hash,
        }


def _aggregate_unmatched(
    unmatched: tuple[Any, ...], program_id: str
) -> dict[str, KnowledgeGap]:
    """按课程名聚合未归属课程（重复课程合并，学分取首次记录）。

    聚合后每门未归属课程只出现一次（避免同一课程多学期/多次重修产生重复 gap）。
    """
    aggregated: dict[str, KnowledgeGap] = {}
    for attr in unmatched:
        name = attr.course_name
        if name in aggregated:
            continue  # 同课程已存在（重复课程/重修），不重复生成 gap
        category, confidence, _ = infer_category_detail(name)
        aggregated[name] = KnowledgeGap(
            course_name=name,
            credits=float(attr.credits or 0.0),
            student_count=1,
            category_guess=category,
            source_program=program_id,
            status=KnowledgeGapStatus.CANDIDATE,
            confidence=confidence,
        )
    return aggregated


def build_gap_report(
    attribution: AttributionReport,
    program_id: str,
) -> KnowledgeGapReport:
    """AttributionReport → KnowledgeGapReport。

    Args:
        attribution: Commit 8 build_attribution_report 的输出（已含 unmatched）。
        program_id: 培养方案身份标识（如 "英语(050201):2023"）。

    Returns:
        KnowledgeGapReport：coverage_rate = 课程覆盖率（与 Attribution 口径一致）。
    """
    aggregated = _aggregate_unmatched(attribution.unmatched_courses, program_id)
    gaps = tuple(aggregated.values())

    # 建议：CANDIDATE 且有类别推断的 gap → ADD_TO_PLAN（人工确认后执行）
    suggestions = tuple(
        {
            "course_name": gap.course_name,
            "action": _ACTION_ADD_TO_PLAN,
            "category": gap.category_guess,
            "confidence": gap.confidence,
        }
        for gap in gaps
        if gap.category_guess != "UNKNOWN"
    )

    coverage_rate = (
        round(attribution.attributed_courses / attribution.total_courses, 4)
        if attribution.total_courses
        else 0.0
    )
    return KnowledgeGapReport(
        program_id=program_id,
        coverage_rate=coverage_rate,
        gaps=gaps,
        suggestions=suggestions,
    )
