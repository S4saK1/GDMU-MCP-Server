"""ontology seed 生成器（Commit 12 Step 2 seed_generator / 12.1 适配）。

输入：CurriculumModel（方案课程名 = canonical）+ 可选历史成绩单课程名。
输出：SeedArtifacts{aliases, candidates, warnings}。

alias 候选来源：
1. 归一化差异（确定性）：历史成绩课名与方案课名归一化后等价 → aliases
   （confidence 0.9，source=real_transcript）；归一化复用 ADE normalizer
   （全角→半角 / 罗马数字 / 空白折叠），因此「体育（一）」↔「体育(一)」
   类变体自动识别；
2. 序号括号剥离（体育(一)→体育）：确定性变换但语义需人工确认 →
   candidates（confidence 0.85，source=ordinal_variant），**不自动写入**；
3. 历史成绩模糊匹配：包含关系 / 编辑距离 ≤ 2 → candidates
   （confidence 0.7，source=real_transcript_fuzzy），**不自动写入**。

高风险别名只展示，人工确认后才并入 seed。
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Iterable

from academic_copilot.curriculum.model import CurriculumModel, ModuleType
from academic_copilot.knowledge_pipeline.model import (
    AliasCandidate,
    SeedArtifacts,
)
from academic_copilot.knowledge_pipeline.parser import parse_training_program

# 确定性等价 → aliases 的置信度
_EXACT_CONFIDENCE = 0.9
# 序号变体剥离（体育(一)→体育）置信度（仍属候选，不自动写入）
_ORDINAL_CONFIDENCE = 0.85
# 模糊候选置信度区间（不进 seed，只展示）
_FUZZY_CONFIDENCE = 0.7

# 尾部序号括号（一)/(1)/(I)…，括号已归一化为半角）
_ORDINAL_SUFFIX_RE = re.compile(r"[（(]\s*[一二三四五六七八九十百0-9IVX]+\s*[）)]\s*$")


def _strip_ordinal(name: str) -> str:
    """剥离尾部序号括号（确定性变换）：体育(一) → 体育；剥离失败原样返回。"""
    return _ORDINAL_SUFFIX_RE.sub("", name).strip()


def _normalize(name: str) -> str:
    """复用 ADE normalizer（全角→半角/罗马数字/空白折叠），零复制。"""
    try:
        from knowledge.ontology.normalizer import normalize_course_name

        return normalize_course_name(name)
    except ImportError:  # ADE 未装配（纯测试路径）
        return name


def _edit_distance(a: str, b: str) -> int:
    """小规模 Levenshtein（候选名称短，O(n·m) 足够）。"""
    if a == b:
        return 0
    rows = len(a) + 1
    cols = len(b) + 1
    prev = list(range(cols))
    for i in range(1, rows):
        cur = [i] + [0] * (cols - 1)
        for j in range(1, cols):
            cur[j] = min(
                prev[j] + 1,
                cur[j - 1] + 1,
                prev[j - 1] + (0 if a[i - 1] == b[j - 1] else 1),
            )
        prev = cur
    return prev[-1]


def _transcript_names(transcript_items: Iterable[dict] | None) -> list[str]:
    """成绩单条目 → 课程名列表（兼容 cj items 与纯字符串列表）。"""
    names: list[str] = []
    for item in transcript_items or ():
        if isinstance(item, str):
            names.append(item.strip())
        elif isinstance(item, dict):
            name = str(item.get("kcmc") or item.get("name") or "").strip()
            if name:
                names.append(name)
    return [n for n in names if n]


def _canonical_index(curriculum: CurriculumModel) -> dict[str, str]:
    """方案课程（normalize → 原始名）；UNKNOWN 模块课程不参与（防污染）。"""
    canonicals: dict[str, str] = {}
    for module in curriculum.modules:
        if module.module_type == ModuleType.UNKNOWN:
            continue
        for course_name in module.courses:
            canonicals.setdefault(_normalize(course_name), course_name)
    return canonicals


def generate_seed(
    curriculum: CurriculumModel,
    transcript_items: Iterable[dict] | None = None,
    output_path: str | Path | None = None,
) -> SeedArtifacts:
    """生成 ontology seed（aliases 低风险可写入；candidates 待人工确认）。

    transcript_items 缺省：只输出骨架 + 提示（不臆造别名）。
    output_path 给出时：把 aliases 确定性写入 seed JSON（candidates 不写入）。
    """
    canonicals = _canonical_index(curriculum)
    transcript = _transcript_names(transcript_items)
    warnings: list[str] = []
    if not transcript:
        warnings.append("未提供历史成绩单：无法生成 alias 候选，seed 仅含骨架（人工补充）")

    aliases: list[AliasCandidate] = []
    candidates: list[AliasCandidate] = []
    seen_exact: set[tuple[str, str]] = set()
    for raw in transcript:
        norm = _normalize(raw)
        if not norm:
            continue
        canonical = canonicals.get(norm)
        if canonical is not None:
            key = (raw, canonical)
            if key in seen_exact or raw == canonical:
                continue
            seen_exact.add(key)
            aliases.append(
                AliasCandidate(
                    alias=raw,
                    canonical_course=canonical,
                    confidence=_EXACT_CONFIDENCE,
                    source="real_transcript",
                    reason="归一化等价变体（全半角/罗马数字/空白）→ 方案课程",
                )
            )
            continue
        # 序号变体：剥离尾部序号括号后 exact 命中 → 确定性候选（不自动写入）
        stripped = _strip_ordinal(norm)
        if stripped and stripped != norm:
            canonical = canonicals.get(stripped)
            if canonical is not None:
                candidates.append(
                    AliasCandidate(
                        alias=raw,
                        canonical_course=canonical,
                        confidence=_ORDINAL_CONFIDENCE,
                        source="ordinal_variant",
                        reason="序号括号变体剥离（如 体育(一)→体育）→ 人工确认",
                    )
                )
                continue
        # 模糊：包含关系或编辑距离 ≤ 2（非等价）→ 候选，不自动写入
        best: tuple[int, str] | None = None
        for norm_canonical, name in canonicals.items():
            if norm in norm_canonical or norm_canonical in norm:
                score = abs(len(norm) - len(norm_canonical))
                if best is None or score < best[0]:
                    best = (score, name)
        if best is None:
            for norm_canonical, name in canonicals.items():
                dist = _edit_distance(norm, norm_canonical)
                if dist <= 2 and (best is None or dist < best[0]):
                    best = (dist, name)
        if best is not None:
            candidates.append(
                AliasCandidate(
                    alias=raw,
                    canonical_course=best[1],
                    confidence=_FUZZY_CONFIDENCE,
                    source="real_transcript_fuzzy",
                    reason="包含/近似匹配（编辑距离≤2）→ 人工确认",
                )
            )

    # 确定性排序（输出稳定）
    aliases.sort(key=lambda a: (a.alias, a.canonical_course))
    candidates.sort(key=lambda a: (a.alias, a.canonical_course))

    artifacts = SeedArtifacts(
        aliases=tuple(aliases),
        candidates=tuple(candidates),
        warnings=tuple(warnings),
    )
    if output_path and aliases:
        seed = {
            "schema_version": "1.0",
            "major": curriculum.major,
            "grade": curriculum.grade,
            "description": "auto-generated by knowledge_pipeline (review required)",
            "aliases": [a.to_dict() for a in aliases],
        }
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(seed, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        path.write_text(text, encoding="utf-8")
    return artifacts


def seed_from_plan_source(
    source: str | Path | dict,
    transcript_items: Iterable[dict] | None = None,
    output_path: str | Path | None = None,
) -> SeedArtifacts:
    """便捷入口：直接喂培养方案（内部先 parse）。"""
    return generate_seed(
        parse_training_program(source),
        transcript_items=transcript_items,
        output_path=output_path,
    )
