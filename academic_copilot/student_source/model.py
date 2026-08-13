"""StudentDataSnapshot — 学生数据源只读契约（Commit 31）。

Source Layer 的唯一输出模型：**一个学生的结构化只读学业数据快照**。

    StudentDataSource（get_snapshot / list_students）
        ↓
    StudentDataSnapshot（frozen、PII-free、deterministic）
        ↓
    ProfileBuilder / AcademicContextBuilder / StudentProfileService（鸭子输入，零改动消费）

字段契约（与 ADE StudentProfile（student/profile.py）对齐——student_id_hash /
major / grade / completed_courses / credits_earned / current_status，另加
major_code / academic_year 以支持培养方案定位与既有 fixture 无损投影）：

- student_hash：学生标识——**确定性脱敏哈希**（16-64 hex），绝不允许
  明文学号 / 姓名 / 身份证 / 手机号；Source 层不生成哈希，只校验与回声；
- major / major_code：专业名 / 专业代码（如 英语 / 050201）；
- grade：入学年级（如 2023）；
- academic_year：学年度（如 2025；知识数据集年份口径，缺省 ""）；
- completed_courses：已修课程（SourceCourseRecord 元组，CourseRecord 兼容
  结构——course_id / course_name / credits / grade / semester / status +
  派生属性 is_passed / passed / course_code）；
- credits_earned：已获学分（PASSED 课程学分之和；缺省由课程推导）；
- current_status：学籍状态（ACTIVE / GRADUATED / AT_RISK / BLOCKED，
  缺省 ACTIVE）。

保证：
- **immutable**：frozen dataclass，无任何写入方法；
- **deterministic**：同输入 → 同 to_dict / digest（无时间字段、无随机）；
- **无 PII**：不包含 password / cookie / 明文学号 / 身份证 / 手机号 /
  认证信息 / 姓名；
- **不复制业务逻辑**：不计算 GPA / 风险 / 毕业判定 / 规划——只做结构
  化快照的建模与序列化；不 import ADE / student_profile / 任何仓库。

本模块只建模与序列化；读取逻辑在 fixture.py（FixtureStudentDataSource）。
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any

# 课程状态（与 student_profile 同口径：PASSED/FAILED/IN_PROGRESS/UNKNOWN）
COURSE_STATUSES = ("PASSED", "FAILED", "IN_PROGRESS", "UNKNOWN")

# 学籍状态（与 ADE StudentStatus 同口径：ACTIVE/GRADUATED/AT_RISK/BLOCKED）
CURRENT_STATUSES = ("ACTIVE", "GRADUATED", "AT_RISK", "BLOCKED")

# student_hash 形态：确定性 hex（16 位 fixture 哈希或 64 位 SHA-256）
_HEX_HASH = re.compile(r"^[0-9a-fA-F]{16,64}$")

__all__ = [
    "COURSE_STATUSES",
    "CURRENT_STATUSES",
    "SourceCourseRecord",
    "StudentDataSnapshot",
]


def _canonical_json(value: Any) -> str:
    """确定性 JSON：sort_keys + ensure_ascii=False（与既有层同风格）。"""
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


@dataclass(frozen=True)
class SourceCourseRecord:
    """成绩单中的一门课（Source Layer 投影，CourseRecord 兼容结构）。

    与 ADE CourseRecord（course_name / course_code / credits / grade /
    semester / is_passed）及 fixture CompletedCourse（course_id /
    course_name / credits / grade / semester / status）双方兼容：

    - 存储字段取 fixture 口径（course_id + status）；
    - `is_passed` / `passed` 由 status 派生（PASSED → True）——满足
      CourseRecordAdapter / AcademicProgressAnalyzer / AcademicAnalyzer
      三个鸭子契约，无需消费方改动；
    - `course_code` 为 course_id 的别名（ADE 口径）。

    不做任何业务判定：不计算 GPA / 绩点 / 通过与否之外的状态推导。
    """

    course_id: str = ""
    course_name: str = ""
    credits: float = 0.0
    grade: float | None = None
    semester: Any = None
    status: str = "PASSED"

    def __post_init__(self):
        if self.status not in COURSE_STATUSES:
            raise ValueError(
                f"未知课程状态: {self.status}（{COURSE_STATUSES}）"
            )

    @property
    def passed(self) -> bool:
        """fixture 口径：status == PASSED。"""
        return self.status == "PASSED"

    @property
    def is_passed(self) -> bool:
        """ADE 口径：与 passed 同值（PASSED → True）。"""
        return self.passed

    @property
    def course_code(self) -> str:
        """ADE CourseRecord 兼容别名。"""
        return self.course_id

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
    def from_dict(cls, data: dict) -> SourceCourseRecord:
        grade = data.get("grade")
        return cls(
            course_id=str(data.get("course_id") or ""),
            course_name=str(data.get("course_name") or ""),
            credits=float(data.get("credits") or 0.0),
            grade=float(grade) if grade is not None else None,
            semester=data.get("semester"),
            status=str(data.get("status") or "PASSED"),
        )

    @classmethod
    def from_course_record(cls, course: Any) -> SourceCourseRecord:
        """ADE CourseRecord 鸭子投影（不 import ADE，只读属性访问）。

        course_code → course_id；is_passed → status（PASSED / FAILED，
        丢失 IN_PROGRESS / UNKNOWN 细粒度——真实成绩单口径只有通过与未通过）。
        """
        grade = getattr(course, "grade", None)
        passed = bool(getattr(course, "is_passed", True))
        return cls(
            course_id=str(getattr(course, "course_code", "") or ""),
            course_name=str(getattr(course, "course_name", "") or ""),
            credits=float(getattr(course, "credits", 0.0) or 0.0),
            grade=float(grade) if grade is not None else None,
            semester=getattr(course, "semester", None),
            status="PASSED" if passed else "FAILED",
        )


@dataclass(frozen=True)
class StudentDataSnapshot:
    """学生结构化只读学业数据快照（Commit 31 Source Contract）。

    字段契约见模块 docstring。保证：
    - **immutable**：frozen dataclass；
    - **deterministic**：同输入任意时刻重建 → 同 to_dict / digest；
    - **无 PII**：仅 student_hash（确定性脱敏哈希）标识学生；
    - 零业务计算：credits_earned 只做 PASSED 学分求和（缺省推导），
      不计算 GPA / 风险 / 毕业判定 / 规划。
    """

    student_hash: str
    major: str
    major_code: str = ""
    grade: str = ""
    academic_year: str = ""
    completed_courses: tuple = field(default_factory=tuple)
    credits_earned: float = 0.0
    current_status: str = "ACTIVE"

    def __post_init__(self):
        if not _HEX_HASH.match(str(self.student_hash or "")):
            raise ValueError(
                "student_hash must be a deterministic hex hash "
                "(16-64 hex), never a raw student id / PII"
            )
        courses = tuple(self.completed_courses)
        for course in courses:
            if not isinstance(course, SourceCourseRecord):
                raise TypeError(
                    "completed_courses 必须是 SourceCourseRecord 实例"
                )
        object.__setattr__(self, "completed_courses", courses)
        if str(self.current_status or "") not in CURRENT_STATUSES:
            raise ValueError(
                f"未知学籍状态: {self.current_status}（{CURRENT_STATUSES}）"
            )
        credits = round(float(self.credits_earned or 0.0), 2)
        if credits <= 0.0 and courses:
            credits = round(
                sum(c.credits for c in courses if c.passed), 2
            )
        if credits < 0.0:
            raise ValueError("credits_earned 不能为负")
        object.__setattr__(self, "credits_earned", credits)

    # ── 鸭子兼容（ProfileBuilder / CourseRecordAdapter 契约）──

    @property
    def student_id_hash(self) -> str:
        """ProfileBuilder.build 契约：student_id_hash 属性。"""
        return self.student_hash

    @property
    def course_count(self) -> int:
        return len(self.completed_courses)

    # ── 序列化（确定性）──────────────────────────────────

    def to_dict(self) -> dict:
        """确定性输出（字段序固定；无时间字段；无任何敏感字段）。"""
        return {
            "student_hash": self.student_hash,
            "major": self.major,
            "major_code": self.major_code,
            "grade": self.grade,
            "academic_year": self.academic_year,
            "completed_courses": [c.to_dict() for c in self.completed_courses],
            "credits_earned": self.credits_earned,
            "current_status": self.current_status,
        }

    @classmethod
    def from_dict(cls, data: dict) -> StudentDataSnapshot:
        credits = data.get("credits_earned")
        return cls(
            student_hash=str(data.get("student_hash") or ""),
            major=str(data.get("major") or ""),
            major_code=str(data.get("major_code") or ""),
            grade=str(data.get("grade") or ""),
            academic_year=str(data.get("academic_year") or ""),
            completed_courses=tuple(
                SourceCourseRecord.from_dict(c)
                for c in data.get("completed_courses", ())
                if isinstance(c, dict)
            ),
            credits_earned=float(credits) if credits is not None else 0.0,
            current_status=str(data.get("current_status") or "ACTIVE"),
        )

    def digest(self) -> str:
        """确定性内容哈希（稳定字段，时间无关；同输入同输出）。"""
        content = _canonical_json(self.to_dict())
        return hashlib.sha256(content.encode("utf-8")).hexdigest()
