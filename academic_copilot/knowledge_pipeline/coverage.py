"""课程覆盖审计报告（Commit 12 Step 2 coverage / 12.1 适配 / 12.3 复用 CourseAttribution）。

build_coverage_report()：CurriculumModel + StudentTranscript → CoverageReport。

口径：
- coverage_rate = matched_courses / transcript_courses
  （历史成绩样本对方案课程名的命中率，反映方案命名与真实成绩单的贴合度；
  接入前审计用，不参与任何毕业判定）；
- 匹配逻辑**复用** curriculum.attribution 的 CourseAttribution 管线
  （L1 精确 → L2 归一化 → L3 别名 → L4 未命中），不重新实现；
- matched_courses 按归一化名去重（重复成绩单课程只计一次命中）；
- 输出 CoverageReport（确定性 report_hash，同输入 → 同哈希）。
"""

from __future__ import annotations

from typing import Iterable

from academic_copilot.curriculum.attribution import (  # 复用，不重新实现匹配
    MatchConfidence,
    _alias_index,
    _build_index,
    attribute_course,
    normalize_name,
)
from academic_copilot.curriculum.model import CurriculumModel
from academic_copilot.knowledge_pipeline.model import CoverageReport, StudentTranscript


def build_coverage_report(
    curriculum: CurriculumModel,
    transcript: StudentTranscript | None = None,
    transcript_items: Iterable[dict] | None = None,
    seed_aliases: Iterable[dict] | None = None,
) -> CoverageReport:
    """方案 vs 成绩单覆盖报告。

    transcript：StudentTranscript（课程名序列，推荐入口）；
    transcript_items：原始成绩单条目（dict kcmc / str 列表），
        兼容旧调用，内部经 StudentTranscript.from_items 转换；
    seed_aliases：已有 seed 的 aliases（{alias, canonical_course}），
        经 CourseAttribution 的 L3 别名匹配提升命中。
    """
    if transcript is None:
        transcript = StudentTranscript.from_items(transcript_items or ())

    # 复用 attribution 的索引与多级匹配（不重新实现匹配逻辑）
    raw_index, norm_index, _ = _build_index(curriculum)
    alias_map = {
        str(a.get("alias") or "").strip(): str(a.get("canonical_course") or "").strip()
        for a in (seed_aliases or ())
        if a.get("alias") and a.get("canonical_course")
    }
    alias_index = _alias_index(alias_map)

    matched_norms: set[str] = set()
    unmatched: list[dict] = []
    for raw in transcript.course_names:
        if not raw:
            continue
        attr = attribute_course(raw, raw_index, norm_index, alias_index)
        if attr.confidence == MatchConfidence.UNMATCHED:
            unmatched.append({"name": raw, "reason": "no_plan_match"})
        else:
            matched_norms.add(normalize_name(raw))  # 按归一化名去重

    total = len(transcript.course_names)
    matched = len(matched_norms)
    return CoverageReport(
        major=curriculum.major,
        grade=curriculum.grade,
        program_courses=len(norm_index),
        transcript_courses=total,
        matched_courses=matched,
        coverage_rate=round(matched / total, 4) if total else None,
        unmatched_courses=tuple(unmatched),
    )
