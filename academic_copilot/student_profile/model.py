"""Student Academic Profile — 学生域模型（Commit 25 Step 3/4）。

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

原则：**不保存敏感信息**——fixture student_id 一律为确定性哈希；
只读数据模型，无任何写入方法；不触碰教务系统。
"""

from __future__ import annotations

from dataclasses import dataclass, field

# 课程状态（成绩单口径）
COURSE_STATUSES = ("PASSED", "FAILED", "IN_PROGRESS", "UNKNOWN")

__all__ = [
    "COURSE_STATUSES",
    "CompletedCourse",
    "GraduationProgress",
    "MissingRequirement",
    "ModuleProgress",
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
    def from_dict(cls, data: dict) -> "CompletedCourse":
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
    def from_dict(cls, data: dict) -> "StudentProfile":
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
