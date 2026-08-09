"""Knowledge Pipeline 数据模型（Commit 12 / 12.1 / 12.3）。

- PipelineInput       输入：培养方案 JSON（path + 已加载数据）
- GeneratedArtifacts  build 产物信息（major / plan_path / seed_path /
                      semantic_modules / warnings / artifact_hash）
- SeedArtifacts       seed 生成结果（aliases 低风险可写 + candidates 待人工确认）
- StudentTranscript   成绩单输入（覆盖审计）：课程名列表（Commit 12.3）
- CoverageReport      覆盖审计报告（Commit 12.3）：major / program_courses /
                      matched_courses / coverage_rate / unmatched_courses / report_hash

ModuleType **复用** curriculum.model.ModuleType（不复制枚举），保证 pipeline
分类与语义层口径一致：MANDATORY / OPTIONAL / TRACK / PRACTICE /
CERTIFICATE / UNKNOWN。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Iterable

from academic_copilot.curriculum.model import ModuleType  # 复用，不复制

__all__ = [
    "AliasCandidate",
    "CoverageReport",
    "GeneratedArtifacts",
    "ModuleType",
    "PipelineInput",
    "SeedArtifacts",
    "StudentTranscript",
]


@dataclass(frozen=True)
class PipelineInput:
    """一份待接入的培养方案。

    Attributes:
        major: 专业名（含专业代码变体，如 英语(050201)）。
        grade: 年级（如 2023）。
        source_path: 源培养方案 JSON 路径（文档用途；数据本身在 data）。
        data: 已加载的培养方案 JSON（教学大纲风格或已编译 IR 风格）。
    """

    major: str
    grade: str
    source_path: str = ""
    data: dict = field(default_factory=dict)


@dataclass(frozen=True)
class GeneratedArtifacts:
    """build 产物信息（CLI / 测试断言用）。

    Attributes:
        major: 专业名（产物归属）。
        plan_path: ADE plan JSON 输出路径（preview 路径为空字符串）。
        seed_path: ontology seed JSON 输出路径（未写入时为空字符串）。
        semantic_modules: metadata.modules 内容（{name,type,credits,courses}）。
        warnings: 生成侧提示（UNKNOWN 模块 / 空模块 / 人工确认项）。
        artifact_hash: 产物确定性哈希（plan 内容 sort_keys 序列化的 sha256，
            同输入同输出，created_at 等时间信息不参与）。
    """

    major: str = ""
    plan_path: str = ""
    seed_path: str = ""
    semantic_modules: tuple = ()
    warnings: tuple = ()
    artifact_hash: str = ""

    def __post_init__(self):
        object.__setattr__(self, "semantic_modules", tuple(self.semantic_modules))
        object.__setattr__(self, "warnings", tuple(self.warnings))

    def to_dict(self) -> dict:
        return {
            "major": self.major,
            "plan_path": self.plan_path,
            "seed_path": self.seed_path,
            "semantic_modules": list(self.semantic_modules),
            "warnings": list(self.warnings),
            "artifact_hash": self.artifact_hash,
        }


@dataclass(frozen=True)
class AliasCandidate:
    """一条 ontology alias 候选（seed_generator 输出）。"""

    alias: str
    canonical_course: str
    confidence: float
    source: str
    reason: str = ""

    def to_dict(self) -> dict:
        return {
            "alias": self.alias,
            "canonical_course": self.canonical_course,
            "confidence": self.confidence,
            "source": self.source,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class SeedArtifacts:
    """seed 生成结果：aliases（低风险，可写入 seed）+ candidates（待人工确认）。"""

    aliases: tuple = ()
    candidates: tuple = ()
    warnings: tuple = ()

    def __post_init__(self):
        object.__setattr__(self, "aliases", tuple(self.aliases))
        object.__setattr__(self, "candidates", tuple(self.candidates))
        object.__setattr__(self, "warnings", tuple(self.warnings))

    def to_dict(self) -> dict:
        return {
            "aliases": [a.to_dict() for a in self.aliases],
            "candidates": [c.to_dict() for c in self.candidates],
            "warnings": list(self.warnings),
        }


@dataclass(frozen=True)
class StudentTranscript:
    """成绩单（覆盖审计输入，Commit 12.3）。

    只保留课程名序列（覆盖审计只关心「成绩单课程名 vs 方案课程名」的命中率，
    不需要学分/成绩明细）。可从原始教务条目构造（from_items），
    或直接以字符串课程名列表构造。
    """

    course_names: tuple = ()

    def __post_init__(self):
        object.__setattr__(self, "course_names", tuple(self.course_names))

    @classmethod
    def from_items(cls, items: Iterable) -> "StudentTranscript":
        """原始成绩单条目 → StudentTranscript（兼容 cj items 与纯字符串列表）。

        dict 条目取 kcmc/name 字段；str 条目直接用；其余对象尝试 course_name。
        """
        names: list[str] = []
        for item in items or ():
            if isinstance(item, str):
                name = item.strip()
            elif isinstance(item, dict):
                name = str(item.get("kcmc") or item.get("name") or "").strip()
            else:
                name = str(getattr(item, "course_name", "") or "").strip()
            if name:
                names.append(name)
        return cls(course_names=tuple(names))

    def to_dict(self) -> dict:
        return {"course_names": list(self.course_names)}


@dataclass(frozen=True)
class CoverageReport:
    """培养方案覆盖率审计报告（Commit 12.3）。

    - program_courses      方案课程数（归一化去重）
    - matched_courses      成绩单课程中被方案命中的数量（归一化去重）
    - coverage_rate        matched_courses / transcript_courses（成绩单为空 → None）
    - unmatched_courses    未命中成绩单课程（{name, reason}，确定性排序）
    - report_hash          报告内容确定性 sha256（同输入 → 同哈希）
    """

    major: str = ""
    grade: str = ""
    program_courses: int = 0
    transcript_courses: int = 0
    matched_courses: int = 0
    coverage_rate: float | None = None
    unmatched_courses: tuple = ()
    report_hash: str = ""

    def __post_init__(self):
        object.__setattr__(self, "unmatched_courses", tuple(self.unmatched_courses))
        if not self.report_hash:
            seed = {
                "major": self.major,
                "grade": self.grade,
                "program_courses": self.program_courses,
                "transcript_courses": self.transcript_courses,
                "matched_courses": self.matched_courses,
                "coverage_rate": self.coverage_rate,
                "unmatched": list(self.unmatched_courses),
            }
            object.__setattr__(
                self,
                "report_hash",
                hashlib.sha256(
                    json.dumps(seed, sort_keys=True, ensure_ascii=False).encode("utf-8")
                ).hexdigest(),
            )

    def to_dict(self) -> dict:
        return {
            "major": self.major,
            "grade": self.grade,
            "program_courses": self.program_courses,
            "transcript_courses": self.transcript_courses,
            "matched_courses": self.matched_courses,
            "coverage_rate": self.coverage_rate,
            "unmatched_courses": list(self.unmatched_courses),
            "report_hash": self.report_hash,
        }
