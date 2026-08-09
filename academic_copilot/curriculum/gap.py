"""KnowledgeGap — 培养方案知识缺口模型（Commit 9 Step 1）。

定义「学生课程存在、但培养方案未覆盖」的知识缺口条目。
只做「记录 + 状态流转」，绝不自动修改培养方案（修改权在人工/教务口径）。

status 流转：
    UNKNOWN   → 缺口已发现，类别未确定（category_guess 为空/UNKNOWN）
    CANDIDATE → 已给出类别推断，等待人工确认
    CONFIRMED → 人工确认：确实是方案缺失，可进入补全流程
    IGNORED   → 人工决定：非方案课程（方案外选修/过期课程），不补入
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any


class KnowledgeGapStatus(str, Enum):
    UNKNOWN = "UNKNOWN"
    CANDIDATE = "CANDIDATE"
    CONFIRMED = "CONFIRMED"
    IGNORED = "IGNORED"


@dataclass(frozen=True)
class KnowledgeGap:
    """一条培养方案知识缺口。

    Attributes:
        course_name: 学生成绩单中的课程名（未归属）。
        credits: 该课程学分。
        student_count: 修读该课程的学生数（多学生聚合时 >1；单学生恒 1）。
        category_guess: 课程类别推断（POLITICAL/MILITARY/.../UNKNOWN，数据驱动）。
        source_program: 缺口来源方案（如 "英语(050201):2023"）。
        status: 确认状态，初始 CANDIDATE（发现即候选，不自动确认）。
        confidence: 类别推断置信度 0-1（无推断时为 0.0）。
    """

    course_name: str
    credits: float
    student_count: int = 1
    category_guess: str = "UNKNOWN"
    source_program: str = ""
    status: KnowledgeGapStatus = KnowledgeGapStatus.CANDIDATE
    confidence: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "course_name": self.course_name,
            "credits": self.credits,
            "student_count": self.student_count,
            "category_guess": self.category_guess,
            "source_program": self.source_program,
            "status": self.status.value,
            "confidence": self.confidence,
        }
