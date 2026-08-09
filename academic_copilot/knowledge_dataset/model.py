"""Academic Knowledge Dataset 数据模型（Commit 23 修正）。

结构化知识包模型：从 academic_copilot/data/knowledge/<major_code>_<name>/<version>/
的 major.json / courses.json / graduation.json 加载为类型化对象：

- Course              课程（id / name / credits / semester / type / module）
- GraduationRule      毕业规则（type / value）
- GraduationModule    毕业模块（module / name / type / required_credits / rules）
- MajorKnowledgePackage  完整知识包（major 元数据 + 课程 + 毕业要求 + requirements）

字段口径（Commit 23 修正）：
- major.json:  name / major_code / college / degree / duration / version /
               academic_year / total_credits / source_type(official|imported) / source_note
- courses.json: courses[]: {id, name, credits, semester, type, module}
- graduation.json: modules[]: {module, name, type, required_credits, rules}
                + requirements: {required/elective/practice/thesis: {credits}}

知识包是 **只读数据视图**：不含学生数据、不含判定逻辑。
to_plan_dict() 复用 knowledge_pipeline.generator.build_plan_dict 生成 ADE plan
（零复制逻辑），供 registry / release / compile / kernel 消费。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

# 模块分类 → 语义层 ModuleType 兜底映射（GraduationModule.type 优先）
_MODULE_TYPE_MAP: dict[str, str] = {
    "general_required": "MANDATORY",
    "general_optional": "OPTIONAL",
    "major_basic": "MANDATORY",
    "major_core": "MANDATORY",
    "major_optional": "OPTIONAL",
    "practice": "PRACTICE",
    "thesis": "PRACTICE",
}

# 已知规则类型（validator 校验用）
KNOWN_RULE_TYPES = ("minimum_course_count", "minimum_credits", "must_complete_course")

# 课程 type 枚举
COURSE_TYPES = ("required", "elective", "track", "practice", "thesis", "certificate")

# 来源类型（官方 / 导入待核验；**不使用 fixture**）
SOURCE_TYPES = ("official", "imported")

__all__ = [
    "COURSE_TYPES",
    "KNOWN_RULE_TYPES",
    "SOURCE_TYPES",
    "Course",
    "GraduationModule",
    "GraduationRule",
    "MajorKnowledgePackage",
]


@dataclass(frozen=True)
class Course:
    """一门课程。module 指向 graduation 模块标识（如 major_core / 必修课）。"""

    id: str
    name: str
    credits: float
    semester: int | None = None
    type: str = "required"  # required|elective|track|practice|thesis|certificate
    module: str = ""

    @property
    def required(self) -> bool:
        return self.type == "required"

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "credits": self.credits,
            "semester": self.semester,
            "type": self.type,
            "module": self.module,
        }

    @classmethod
    def from_dict(cls, data: dict) -> Course:
        return cls(
            id=str(data.get("id") or ""),
            name=str(data.get("name") or ""),
            credits=float(data.get("credits") or 0.0),
            semester=data.get("semester"),
            type=str(data.get("type") or "required"),
            module=str(data.get("module") or ""),
        )


@dataclass(frozen=True)
class GraduationRule:
    """一条毕业规则（如 minimum_course_count=10）。"""

    type: str
    value: float | str

    def to_dict(self) -> dict:
        return {"type": self.type, "value": self.value}

    @classmethod
    def from_dict(cls, data: dict) -> GraduationRule:
        return cls(type=str(data.get("type") or ""), value=data.get("value"))


@dataclass(frozen=True)
class GraduationModule:
    """毕业要求的一个模块（与 courses[].module 对应）。

    type：语义层 ModuleType（MANDATORY/OPTIONAL/PRACTICE/TRACK/CERTIFICATE）；
    空字符串 = 按 module 标识在 _MODULE_TYPE_MAP 兜底映射。
    """

    module: str
    name: str
    required_credits: float
    type: str = ""
    rules: tuple = field(default_factory=tuple)

    def __post_init__(self):
        object.__setattr__(self, "rules", tuple(self.rules))

    def to_dict(self) -> dict:
        return {
            "module": self.module,
            "name": self.name,
            "type": self.type,
            "required_credits": self.required_credits,
            "rules": [r.to_dict() for r in self.rules],
        }

    @classmethod
    def from_dict(cls, data: dict) -> GraduationModule:
        rules = tuple(
            GraduationRule.from_dict(r)
            for r in data.get("rules", ())
            if isinstance(r, dict)
        )
        return cls(
            module=str(data.get("module") or ""),
            name=str(data.get("name") or ""),
            required_credits=float(data.get("required_credits") or 0.0),
            type=str(data.get("type") or ""),
            rules=rules,
        )


@dataclass(frozen=True)
class MajorKnowledgePackage:
    """一个专业的一个版本（major + courses + graduation）的结构化知识包。

    只读数据视图：不含学生数据、不含任何判定逻辑。
    root：数据集目录（<major_code>_<name>/<version>/，可为空字符串）。
    requirements：graduation.json 的 {required/elective/practice/thesis: {credits}}。
    """

    name: str
    major_code: str
    college: str
    degree: str
    duration: int
    version: str
    academic_year: str
    total_credits: float
    source_type: str
    source_note: str
    provenance: dict = field(default_factory=dict)
    courses: tuple = field(default_factory=tuple)
    modules: tuple = field(default_factory=tuple)
    requirements: dict = field(default_factory=dict)
    root: str = ""
    file_meta: dict = field(default_factory=dict)

    def __post_init__(self):
        object.__setattr__(self, "courses", tuple(self.courses))
        object.__setattr__(self, "modules", tuple(self.modules))
        object.__setattr__(self, "requirements", dict(self.requirements))

    # ── 标识 ──────────────────────────────────────────────

    @property
    def major(self) -> str:
        """registry / release / ADE plan 使用的专业字符串（沿用 英语(050201) 约定）。"""
        return f"{self.name}({self.major_code})"

    @property
    def module_keys(self) -> tuple[str, ...]:
        """毕业模块标识（确定性顺序）。"""
        return tuple(m.module for m in self.modules)

    def module_type(self, module_key: str) -> str:
        """模块标识 → 语义层 ModuleType 字符串。

        GraduationModule.type 优先（真实方案模块）；未知标识按兜底映射。
        """
        for module in self.modules:
            if module.module == module_key and module.type:
                return module.type
        return _MODULE_TYPE_MAP.get(module_key, "UNKNOWN")

    def course_type(self, course: Course) -> str:
        """课程 type（课程自身 type 优先；空则按模块推导）。"""
        if course.type:
            return course.type
        module_type = self.module_type(course.module)
        return {
            "MANDATORY": "required",
            "OPTIONAL": "elective",
            "TRACK": "track",
            "PRACTICE": "practice",
            "CERTIFICATE": "certificate",
        }.get(module_type, "required")

    def courses_by_category(self, module_key: str) -> tuple[Course, ...]:
        """按模块标识取课程（确定性：按 id 排序）。"""
        return tuple(
            c for c in sorted(self.courses, key=lambda c: c.id)
            if c.module == module_key
        )

    def module_credits_sum(self) -> float:
        """各毕业模块 required_credits 之和（validator 与 total_credits 容差对齐校验）。"""
        return round(sum(m.required_credits for m in self.modules), 2)

    def course_credits_sum(self) -> float:
        """全部课程学分之和（真实方案课程和可能大于总学分——选修池/实践课均列举）。"""
        return round(sum(c.credits for c in self.courses), 2)

    def required_course_credits_sum(self) -> float:
        """必修（type=required）课程学分之和（validator: 不得超过 total_credits）。"""
        return round(
            sum(c.credits for c in self.courses if c.type == "required"), 2
        )

    # ── 序列化 / 转换 ─────────────────────────────────────

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "major_code": self.major_code,
            "college": self.college,
            "degree": self.degree,
            "duration": self.duration,
            "version": self.version,
            "academic_year": self.academic_year,
            "total_credits": self.total_credits,
            "source_type": self.source_type,
            "source_note": self.source_note,
            "provenance": dict(self.provenance),
            "courses": [c.to_dict() for c in self.courses],
            "modules": [m.to_dict() for m in self.modules],
            "requirements": dict(self.requirements),
            "root": self.root,
            "file_meta": dict(self.file_meta),
        }

    def to_curriculum(self) -> Any:
        """知识包 → CurriculumModel（复用语义层模型；供 pipeline generator 转 ADE plan）。

        metadata 携带 major_code / college / degree / edu_length ——
        generator 输出 plan 时透传（保证与人工产物一致的 plan 元数据）。
        """
        from academic_copilot.curriculum.model import (
            CurriculumModel,
            CurriculumModule,
            ModuleType,
        )

        modules = []
        for m in self.modules:
            courses = self.courses_by_category(m.module)
            module_type = ModuleType(self.module_type(m.module))
            modules.append(
                CurriculumModule(
                    name=m.name,
                    category=m.module,
                    module_type=module_type,
                    required_credits=m.required_credits,
                    courses=tuple(c.name for c in courses),
                    metadata={
                        "course_credits": {c.name: c.credits for c in courses},
                    },
                )
            )
        return CurriculumModel(
            major=self.major,
            grade=self.version,
            total_credits=self.total_credits,
            modules=tuple(modules),
            metadata={
                "major_code": self.major_code,
                "college": self.college,
                "degree": self.degree,
                "edu_level": "本科",
                "edu_length": self.duration,
            },
        )

    def to_plan_dict(self, source_file: str = "") -> dict:
        """知识包 → ADE plan JSON dict（**复用** pipeline generator，零复制逻辑）。

        同输入 → 同输出（确定性；无时间戳）。metadata.modules 由 generator 生成，
        SEMANTIC artifact 即取其 plan["metadata"]（与 knowledge_pipeline CLI 同口径）。
        """
        from academic_copilot.knowledge_pipeline.generator import build_plan_dict

        curriculum = self.to_curriculum()
        plan = build_plan_dict(curriculum, source_file=source_file)
        return plan

    def seed_dict(self) -> dict:
        """SEED artifact 载荷：确定性骨架 seed（不臆造 alias）。

        无历史成绩单 → aliases 为空数组，如实标注 source_type；
        绝不伪造归一化等价或模糊别名（与 knowledge_pipeline.seed_generator 的
        「未提供成绩单不臆造」语义一致）。
        """
        return {
            "schema_version": "1.0",
            "major": self.major,
            "grade": self.version,
            "source_type": self.source_type,
            "description": (
                "skeleton seed: 无历史成绩单，不生成 alias 候选（不臆造数据）；人工补充"
            ),
            "aliases": [],
            "candidates": [],
        }

    def coverage_dict(self) -> dict:
        """COVERAGE artifact 载荷：**复用** pipeline build_coverage_report。

        无成绩单输入 → coverage_rate=None、unmatched 为空：如实反映
        「方案 vs 成绩单覆盖」尚未审计（数据集不携带学生成绩单）。
        """
        from academic_copilot.knowledge_pipeline.coverage import (
            build_coverage_report,
        )

        report = build_coverage_report(self.to_curriculum())
        data = report.to_dict()
        data["source_type"] = self.source_type
        return data
