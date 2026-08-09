"""Course Attribution — 成绩归属模型与管线（Commit 8 Step 1/2）。

只回答一个问题："这门成绩属于培养方案哪个模块？"
不做任何毕业判断；判定仍由 ADE 全权负责。

匹配级别（Step 3）：
  L1 EXACT     课程名精确匹配
  L2 FUZZY     归一化匹配（空格/全角半角/括号/罗马数字/中文数字/前后缀）
  L3 ALIAS     现有别名表（seed aliases / MAJOR_ALIASES）
  L4 UNMATCHED 如实输出 UNMATCHED，禁止猜测归属
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from .model import CurriculumModel, ModuleType

_MODULE_KEYS = {
    ModuleType.MANDATORY: "mandatory",
    ModuleType.OPTIONAL: "optional",
    ModuleType.TRACK: "track",
    ModuleType.PRACTICE: "practice",
    ModuleType.CERTIFICATE: "certificate",
    ModuleType.UNKNOWN: "unknown",
}

# 罗马数字 → 阿拉伯（Ⅰ/Ⅱ/Ⅲ…与全角变体）
_ROMAN = {
    "Ⅰ": "1", "Ⅱ": "2", "Ⅲ": "3", "Ⅳ": "4", "Ⅴ": "5",
    "Ⅵ": "6", "Ⅶ": "7", "Ⅷ": "8", "Ⅸ": "9", "Ⅹ": "10",
    "ⅰ": "1", "ⅱ": "2", "ⅲ": "3", "ⅳ": "4", "ⅴ": "5",
}
_CN_NUM = {
    "一": "1", "二": "2", "三": "3", "四": "4", "五": "5",
    "六": "6", "七": "7", "八": "8", "九": "9", "十": "10",
}


def normalize_name(name: str) -> str:
    """课程名归一化（纯文本变换，无语义判断）。

    - 去全部空白
    - 全角 ASCII → 半角
    - 括号统一为半角 ()
    - 罗马数字 / 括号内中文数字 → 阿拉伯数字
    - 去首尾空白与标点
    """
    text = str(name).strip()
    text = "".join(
        chr(ord(c) - 0xFEE0) if 0xFF01 <= ord(c) <= 0xFF5E else c for c in text
    )
    for k, v in _ROMAN.items():
        text = text.replace(k, v)
    text = text.replace("（", "(").replace("）", ")")
    text = re.sub(
        r"\(([一二三四五六七八九十]+)\)",
        lambda m: "(" + _CN_NUM.get(m.group(1), m.group(1)) + ")",
        text,
    )
    return "".join(text.split())


class MatchConfidence(str, Enum):
    EXACT = "EXACT"
    ALIAS = "ALIAS"
    FUZZY = "FUZZY"
    UNMATCHED = "UNMATCHED"


@dataclass(frozen=True)
class CourseAttribution:
    """一条成绩的归属结论。"""

    course_name: str
    credits: float
    source: str
    matched_module: str = ""
    matched_type: str = ""
    confidence: MatchConfidence = MatchConfidence.UNMATCHED
    reason: str = ""

    def to_dict(self) -> dict:
        return {
            "course_name": self.course_name,
            "credits": self.credits,
            "source": self.source,
            "matched_module": self.matched_module,
            "matched_type": self.matched_type,
            "confidence": self.confidence.value,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class ModuleSummary:
    """一个语义模块的聚合：要求 / 完成 / 课程。"""

    required: float
    completed: float
    courses: tuple = ()

    def __post_init__(self):
        object.__setattr__(self, "courses", tuple(self.courses))

    def to_dict(self) -> dict:
        return {
            "required": self.required,
            "completed": self.completed,
            "courses": list(self.courses),
        }


@dataclass(frozen=True)
class AttributionReport:
    """归属报告：课程计数 + 模块汇总 + 确定性哈希。"""

    total_courses: int
    attributed_courses: int
    unmatched_courses: tuple = ()
    module_summary: dict = field(default_factory=dict)
    report_hash: str = ""

    def __post_init__(self):
        object.__setattr__(self, "unmatched_courses", tuple(self.unmatched_courses))
        if not self.report_hash:
            seed = {
                "total_courses": self.total_courses,
                "attributed_courses": self.attributed_courses,
                "unmatched": [a.to_dict() for a in self.unmatched_courses],
                "modules": {
                    k: v.to_dict() for k, v in self.module_summary.items()
                },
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
            "total_courses": self.total_courses,
            "attributed_courses": self.attributed_courses,
            "unmatched_courses": [a.to_dict() for a in self.unmatched_courses],
            "module_summary": {k: v.to_dict() for k, v in self.module_summary.items()},
            "report_hash": self.report_hash,
        }


def _build_index(curriculum: CurriculumModel) -> tuple[dict, dict, dict]:
    """模块索引：raw name / normalized name → (module_name, type_key)。"""
    raw_index: dict[str, tuple[str, str]] = {}
    norm_index: dict[str, tuple[str, str]] = {}
    required: dict[str, float] = {}
    for module in curriculum.modules:
        type_key = _MODULE_KEYS.get(module.module_type, "unknown")
        required.setdefault(type_key, 0.0)
        required[type_key] += float(module.required_credits or 0.0)
        for course_name in module.courses:
            raw_index[course_name] = (module.name, type_key)
            norm_index.setdefault(normalize_name(course_name), (module.name, type_key))
    return raw_index, norm_index, required


def _alias_index(aliases: dict | None) -> dict:
    """别名索引：raw + normalized alias → canonical course name。"""
    index: dict[str, str] = {}
    for alias, canonical in (aliases or {}).items():
        index[alias] = canonical
        index.setdefault(normalize_name(alias), canonical)
    return index


def attribute_course(
    course_name: str,
    raw_index: dict,
    norm_index: dict,
    alias_index: dict,
    source: str = "transcript",
    credits: float = 0.0,
) -> CourseAttribution:
    """多级匹配：L1 exact → L2 normalized → L3 alias → L4 UNMATCHED。"""
    # L1 精确
    hit = raw_index.get(course_name)
    if hit is not None:
        return CourseAttribution(
            course_name=course_name, credits=credits, source=source,
            matched_module=hit[0], matched_type=hit[1],
            confidence=MatchConfidence.EXACT, reason="课程名精确匹配",
        )
    # L2 归一化
    norm = normalize_name(course_name)
    hit = norm_index.get(norm)
    if hit is not None:
        return CourseAttribution(
            course_name=course_name, credits=credits, source=source,
            matched_module=hit[0], matched_type=hit[1],
            confidence=MatchConfidence.FUZZY,
            reason=f"归一化匹配（→ {hit[0]}）",
        )
    # L3 别名
    canonical = alias_index.get(course_name) or alias_index.get(norm)
    if canonical:
        hit = raw_index.get(canonical) or norm_index.get(normalize_name(canonical))
        if hit is not None:
            return CourseAttribution(
                course_name=course_name, credits=credits, source=source,
                matched_module=hit[0], matched_type=hit[1],
                confidence=MatchConfidence.ALIAS,
                reason=f"别名匹配（{course_name} → {canonical}）",
            )
    # L4 未归属（不猜测）
    return CourseAttribution(
        course_name=course_name, credits=credits, source=source,
        confidence=MatchConfidence.UNMATCHED,
        reason="方案课程中无对应（含精确/归一化/别名）",
    )


def build_attribution_report(
    profile: Any,
    curriculum: CurriculumModel,
    aliases: dict | None = None,
    source: str = "transcript",
) -> AttributionReport:
    """StudentProfile.courses + CurriculumModel.modules → AttributionReport。"""
    raw_index, norm_index, required = _build_index(curriculum)
    alias_index = _alias_index(aliases)

    summary: dict[str, dict] = {}
    for key in ("mandatory", "optional", "track", "practice", "certificate", "unknown"):
        summary[key] = {"required": required.get(key, 0.0), "completed": 0.0, "courses": []}

    attributions: list[CourseAttribution] = []
    for course in profile.completed_courses:
        attr = attribute_course(
            course.course_name, raw_index, norm_index, alias_index,
            source=source, credits=float(course.credits or 0.0),
        )
        attributions.append(attr)
        if attr.confidence != MatchConfidence.UNMATCHED:
            # 完成学分只计通过课程（与 ADE progress.completed 口径一致）
            if getattr(course, "is_passed", True):
                summary[attr.matched_type]["completed"] += attr.credits
            summary[attr.matched_type]["courses"].append(attr.course_name)

    unmatched = [a for a in attributions if a.confidence == MatchConfidence.UNMATCHED]
    module_summary = {
        key: ModuleSummary(
            required=round(v["required"], 2),
            completed=round(v["completed"], 2),
            courses=tuple(sorted(set(v["courses"]))),
        )
        for key, v in summary.items()
    }
    return AttributionReport(
        total_courses=len(attributions),
        attributed_courses=len(attributions) - len(unmatched),
        unmatched_courses=tuple(unmatched),
        module_summary=module_summary,
    )
