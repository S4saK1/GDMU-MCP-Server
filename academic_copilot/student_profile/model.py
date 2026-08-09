"""Student Academic Profile — 学生域模型（Commit 25 Step 3/4 + Commit 24 扩展）。

Personal Academic Knowledge System 的数据模型（只读）：

- CompletedCourse   已修课程（course_id / course_name / credits / grade /
                    semester / status：PASSED|FAILED|IN_PROGRESS|UNKNOWN）
- StudentProfile    学生档案（student_id（**fixture 使用哈希**，不存敏感信息）/
                    name / major / major_code / grade / academic_year /
                    completed_courses / earned_credits）
- ModuleProgress    模块进度（required/earned/completed）
- MissingRequirement 未完成毕业要求（缺口学分 + 缺口课程数）
- GraduationProgress 毕业进度（total_credit / earned_credit / completion_rate /
                    completed_modules / missing_requirements / ...）
- ProfileCourse     成绩单课程（Commit 24 Student Academic Profile Layer：
                    course_name / credits / grade / semester / is_passed）
- StudentAcademicProfile 学生学业画像（Commit 24：student_id_hash /
                    major / major_code / grade / academic_year /
                    completed_courses / credits_completed / credits_required /
                    gpa / gpa_level / graduation_progress / risk_level /
                    created_at / profile_hash）

原则：**不保存敏感信息**——fixture student_id 一律为确定性哈希；
只读数据模型，无任何写入方法；不触碰教务系统。
StudentAcademicProfile 同样只保留 student_id_hash（16-64 hex），
**不保存姓名 / 身份证号等敏感字段**。
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

# 课程状态（成绩单口径）
COURSE_STATUSES = ("PASSED", "FAILED", "IN_PROGRESS", "UNKNOWN")

# student_id_hash 形态：确定性 hex（16 位 fixture 哈希或 64 位 SHA-256）
_HEX_HASH = re.compile(r"^[0-9a-fA-F]{16,64}$")

__all__ = [
    "COURSE_STATUSES",
    "CompletedCourse",
    "GraduationProgress",
    "MissingRequirement",
    "ModuleProgress",
    "ProfileCourse",
    "StudentAcademicProfile",
    "StudentProfile",
]


@dataclass(frozen=True)
class CompletedCourse:
    """成绩单中的一门课（Commit 25 Step 4 Transcript Model）。"""

    course_id: str
    course_name: str
    credits: float
    grade: float | None = None
    semester: int | None = None
    status: str = "PASSED"

    def __post_init__(self):
        if self.status not in COURSE_STATUSES:
            raise ValueError(f"未知课程状态: {self.status}（{COURSE_STATUSES}）")

    @property
    def passed(self) -> bool:
        return self.status == "PASSED"

    def to_dict(self) -> dict:
        return {
            "course_id": self.course_id,
            "course_name": self.course_name,
            "credits": self.credits,
            "grade": self.grade,
            "semester": self.semester,
            "status": self.status,
        }

    @classmethod
    def from_dict(cls, data: dict) -> CompletedCourse:
        grade = data.get("grade")
        return cls(
            course_id=str(data.get("course_id") or ""),
            course_name=str(data.get("course_name") or ""),
            credits=float(data.get("credits") or 0.0),
            grade=float(grade) if grade is not None else None,
            semester=data.get("semester"),
            status=str(data.get("status") or "PASSED"),
        )


@dataclass(frozen=True)
class StudentProfile:
    """学生学业档案（只读；不保存敏感信息）。"""

    student_id: str
    name: str
    major: str
    major_code: str
    grade: str = ""
    academic_year: str = ""
    completed_courses: tuple = field(default_factory=tuple)

    def __post_init__(self):
        object.__setattr__(self, "completed_courses", tuple(self.completed_courses))

    @property
    def earned_credits(self) -> float:
        """已获得学分 = PASSED 课程学分之和（实时计算，不冗余存储）。"""
        return round(
            sum(c.credits for c in self.completed_courses if c.passed), 2
        )

    @property
    def course_count(self) -> int:
        return len(self.completed_courses)

    def to_dict(self) -> dict:
        return {
            "student_id": self.student_id,
            "name": self.name,
            "major": self.major,
            "major_code": self.major_code,
            "grade": self.grade,
            "academic_year": self.academic_year,
            "completed_courses": [c.to_dict() for c in self.completed_courses],
            "earned_credits": self.earned_credits,
        }

    @classmethod
    def from_dict(cls, data: dict) -> StudentProfile:
        return cls(
            student_id=str(data.get("student_id") or ""),
            name=str(data.get("name") or ""),
            major=str(data.get("major") or ""),
            major_code=str(data.get("major_code") or ""),
            grade=str(data.get("grade") or ""),
            academic_year=str(data.get("academic_year") or ""),
            completed_courses=tuple(
                CompletedCourse.from_dict(c)
                for c in data.get("courses", ())
                if isinstance(c, dict)
            ),
        )


@dataclass(frozen=True)
class ModuleProgress:
    """培养模块进度（学分口径 + 课程口径）。"""

    module: str
    name: str
    type: str
    required_credits: float
    earned_credits: float
    course_count: int
    passed_course_count: int
    completed: bool = False

    @property
    def completion_rate(self) -> float:
        if self.required_credits <= 0:
            return 1.0 if self.completed else 0.0
        return round(min(1.0, self.earned_credits / self.required_credits), 4)

    def to_dict(self) -> dict:
        return {
            "module": self.module,
            "name": self.name,
            "type": self.type,
            "required_credits": self.required_credits,
            "earned_credits": self.earned_credits,
            "course_count": self.course_count,
            "passed_course_count": self.passed_course_count,
            "completed": self.completed,
            "completion_rate": self.completion_rate,
        }


@dataclass(frozen=True)
class MissingRequirement:
    """未完成毕业要求（模块级缺口）。"""

    module: str
    name: str
    required_credits: float
    earned_credits: float
    missing_credits: float
    missing_course_count: int

    def to_dict(self) -> dict:
        return {
            "module": self.module,
            "name": self.name,
            "required_credits": self.required_credits,
            "earned_credits": self.earned_credits,
            "missing_credits": self.missing_credits,
            "missing_course_count": self.missing_course_count,
        }


@dataclass(frozen=True)
class GraduationProgress:
    """毕业进度（AcademicProgressAnalyzer 输出，Commit 25 Step 5）。"""

    major: str
    major_code: str
    version: str
    total_credit: float
    earned_credit: float
    completion_rate: float
    module_progress: tuple = field(default_factory=tuple)
    completed_modules: tuple = field(default_factory=tuple)
    missing_requirements: tuple = field(default_factory=tuple)
    missing_courses: tuple = field(default_factory=tuple)
    matched_courses: int = 0
    unmatched_courses: tuple = field(default_factory=tuple)

    def __post_init__(self):
        object.__setattr__(self, "module_progress", tuple(self.module_progress))
        object.__setattr__(self, "completed_modules", tuple(self.completed_modules))
        object.__setattr__(
            self, "missing_requirements", tuple(self.missing_requirements)
        )
        object.__setattr__(self, "missing_courses", tuple(self.missing_courses))
        object.__setattr__(self, "unmatched_courses", tuple(self.unmatched_courses))

    def to_dict(self) -> dict:
        return {
            "major": self.major,
            "major_code": self.major_code,
            "version": self.version,
            "total_credit": self.total_credit,
            "earned_credit": self.earned_credit,
            "completion_rate": self.completion_rate,
            "module_progress": [m.to_dict() for m in self.module_progress],
            "completed_modules": list(self.completed_modules),
            "missing_requirements": [
                m.to_dict() for m in self.missing_requirements
            ],
            "missing_courses": list(self.missing_courses),
            "matched_courses": self.matched_courses,
            "unmatched_courses": list(self.unmatched_courses),
        }


# ═══ Commit 24 — Student Academic Profile Layer ═══════════


def _canonical_json(value) -> str:
    """确定性 JSON：sort_keys + ensure_ascii=False（与 intelligence/snapshot 同风格）。"""
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


@dataclass(frozen=True)
class ProfileCourse:
    """成绩单中的一门课（Commit 24 Adapter 输出；ADE CourseRecord 的脱敏投影）。

    与 ADE CourseRecord 字段对应（course_name / credits / grade / semester /
    is_passed），**不含学号、姓名等敏感信息**；semester 统一为字符串
    （"2023-1" 形态），保证 GPA 趋势分析（intelligence._gpa_drop）可排序。
    """

    course_name: str
    course_id: str = ""
    credits: float = 0.0
    grade: float | None = None
    semester: str = ""
    is_passed: bool = True

    @property
    def passed(self) -> bool:
        """兼容 AcademicProgressAnalyzer（matcher 用 course.passed 过滤）。"""
        return self.is_passed

    def to_dict(self) -> dict:
        return {
            "course_name": self.course_name,
            "course_id": self.course_id,
            "credits": self.credits,
            "grade": self.grade,
            "semester": self.semester,
            "is_passed": self.is_passed,
        }

    @classmethod
    def from_dict(cls, data: dict) -> ProfileCourse:
        grade = data.get("grade")
        return cls(
            course_name=str(data.get("course_name") or ""),
            course_id=str(data.get("course_id") or ""),
            credits=float(data.get("credits") or 0.0),
            grade=float(grade) if grade is not None else None,
            semester=str(data.get("semester") or ""),
            is_passed=bool(data.get("is_passed", True)),
        )


@dataclass(frozen=True)
class StudentAcademicProfile:
    """学生学业画像（Commit 24 Step 2）——不可变，确定性哈希。

    Attributes（字段契约，与 Commit 24 规格一致）:
        student_id_hash: 学生标识——**确定性脱敏哈希**（16-64 hex），
            绝不允许明文学号 / 姓名 / 身份证等敏感信息。
        major / major_code: 专业名 / 专业代码（如 英语 / 050201）。
        grade: 入学年级（如 2023）。
        academic_year: 学年度（知识数据集年份，如 2025）。
        completed_courses: 已修课程（ProfileCourse，成绩单投影）。
        credits_completed: 已获学分（PASSED 课程学分之和；缺省由课程推导）。
        credits_required: 毕业要求学分（知识数据集 total_credits）。
        gpa: 学分加权 GPA（4.0 标尺；无数值成绩 → None，不伪造）。
        gpa_level: GPA 分类（excellent/good/normal/risk/unknown）。
        graduation_progress: 毕业进度（0-1；缺省 = credits_completed /
            credits_required）。
        risk_level: 学业风险（LOW/MEDIUM/HIGH；由 AcademicInsight 回填）。
        created_at: 生成时间（UTC ISO；**不参与 profile_hash**）。
        profile_hash: 确定性哈希——SHA256(稳定业务字段)，**时间无关**。

    保证：
    - **immutable**（frozen dataclass，无任何写入方法）；
    - **deterministic hash**：profile_hash 只覆盖稳定业务字段
      （student_id_hash / major / major_code / grade / academic_year /
      completed_courses / credits_completed / credits_required / gpa /
      gpa_level / graduation_progress / risk_level），同输入任意时刻
      重建 → 同哈希；
    - **不保存敏感信息**：无 name / 明文学号 / 身份证字段。
    """

    student_id_hash: str
    major: str
    major_code: str
    grade: str = ""
    academic_year: str = ""
    completed_courses: tuple = field(default_factory=tuple)
    credits_completed: float = 0.0
    credits_required: float = 0.0
    gpa: float | None = None
    gpa_level: str = ""
    graduation_progress: float | None = None
    risk_level: str = "LOW"
    created_at: str = ""
    profile_hash: str = ""

    def __post_init__(self):
        if not _HEX_HASH.match(str(self.student_id_hash or "")):
            raise ValueError(
                "student_id_hash must be a deterministic hex hash "
                "(16-64 hex), never a raw student id / PII"
            )
        object.__setattr__(
            self, "completed_courses", tuple(self.completed_courses)
        )
        credits = round(float(self.credits_completed or 0.0), 2)
        if credits <= 0.0 and self.completed_courses:
            credits = round(
                sum(c.credits for c in self.completed_courses if c.passed), 2
            )
        if credits < 0.0:
            raise ValueError("credits_completed 不能为负")
        object.__setattr__(self, "credits_completed", credits)
        required = round(float(self.credits_required or 0.0), 2)
        if required < 0.0:
            raise ValueError("credits_required 不能为负")
        object.__setattr__(self, "credits_required", required)
        if self.gpa is not None and not 0.0 <= float(self.gpa) <= 4.0:
            raise ValueError(f"gpa 超出 0-4 区间: {self.gpa}")
        if self.graduation_progress is None:
            progress = (
                round(min(1.0, credits / required), 4) if required > 0 else 0.0
            )
        else:
            progress = float(self.graduation_progress)
            if not 0.0 <= progress <= 1.0:
                raise ValueError(
                    f"graduation_progress 超出 0-1 区间: {progress}"
                )
            progress = round(progress, 4)
        object.__setattr__(self, "graduation_progress", progress)
        if not self.created_at:
            object.__setattr__(
                self, "created_at", datetime.now(timezone.utc).isoformat()
            )
        if not self.profile_hash:
            seed = self._hash_seed()
            object.__setattr__(
                self,
                "profile_hash",
                hashlib.sha256(_canonical_json(seed).encode("utf-8")).hexdigest(),
            )

    def _hash_seed(self) -> dict:
        """profile_hash 覆盖的稳定字段（**不含 created_at**，时间无关）。"""
        return {
            "student_id_hash": self.student_id_hash,
            "major": self.major,
            "major_code": self.major_code,
            "grade": self.grade,
            "academic_year": self.academic_year,
            "completed_courses": [c.to_dict() for c in self.completed_courses],
            "credits_completed": self.credits_completed,
            "credits_required": self.credits_required,
            "gpa": self.gpa,
            "gpa_level": self.gpa_level,
            "graduation_progress": self.graduation_progress,
            "risk_level": self.risk_level,
        }

    @property
    def credits_earned(self) -> float:
        """兼容 AcademicAnalyzer（Commit 23 用 profile.credits_earned）。"""
        return self.credits_completed

    @property
    def course_count(self) -> int:
        return len(self.completed_courses)

    def to_dict(self) -> dict:
        return {
            "student_id_hash": self.student_id_hash,
            "major": self.major,
            "major_code": self.major_code,
            "grade": self.grade,
            "academic_year": self.academic_year,
            "completed_courses": [c.to_dict() for c in self.completed_courses],
            "credits_completed": self.credits_completed,
            "credits_required": self.credits_required,
            "gpa": self.gpa,
            "gpa_level": self.gpa_level,
            "graduation_progress": self.graduation_progress,
            "risk_level": self.risk_level,
            "created_at": self.created_at,
            "profile_hash": self.profile_hash,
        }

    @classmethod
    def from_dict(cls, data: dict) -> StudentAcademicProfile:
        grade = data.get("gpa")
        return cls(
            student_id_hash=str(data.get("student_id_hash") or ""),
            major=str(data.get("major") or ""),
            major_code=str(data.get("major_code") or ""),
            grade=str(data.get("grade") or ""),
            academic_year=str(data.get("academic_year") or ""),
            completed_courses=tuple(
                ProfileCourse.from_dict(c)
                for c in data.get("completed_courses", ())
                if isinstance(c, dict)
            ),
            credits_completed=float(data.get("credits_completed") or 0.0),
            credits_required=float(data.get("credits_required") or 0.0),
            gpa=float(grade) if grade is not None else None,
            gpa_level=str(data.get("gpa_level") or ""),
            graduation_progress=data.get("graduation_progress"),
            risk_level=str(data.get("risk_level") or "LOW"),
            created_at=str(data.get("created_at") or ""),
            profile_hash=str(data.get("profile_hash") or ""),
        )
