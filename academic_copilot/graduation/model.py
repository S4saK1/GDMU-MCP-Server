"""GraduationRequirement — 毕业要求数据结构（Commit 7.1.1 Step 2）。

只是数据结构：对培养方案课程的分类清单。
不参与判定；判定仍由 ADE 全权负责。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class GraduationRequirement:
    """培养方案毕业要求分类（结构化只读视图）。"""

    required_credits: float = 0.0
    mandatory_credits: float = 0.0
    optional_credits: float = 0.0
    # 清单合计（可选池/清单完整性；与声明要求可能不一致——如实记录）
    mandatory_listed_credits: float = 0.0
    optional_listed_credits: float = 0.0

    mandatory_courses: tuple = ()
    optional_courses: tuple = ()
    track_courses: tuple = ()
    certificate_courses: tuple = ()
    unknown_courses: tuple = ()

    def __post_init__(self):
        for name in (
            "mandatory_courses",
            "optional_courses",
            "track_courses",
            "certificate_courses",
            "unknown_courses",
        ):
            object.__setattr__(self, name, tuple(getattr(self, name)))

    def to_dict(self) -> dict:
        return {
            "required_credits": self.required_credits,
            "mandatory_credits": self.mandatory_credits,
            "optional_credits": self.optional_credits,
            "mandatory_listed_credits": self.mandatory_listed_credits,
            "optional_listed_credits": self.optional_listed_credits,
            "mandatory_courses": list(self.mandatory_courses),
            "optional_courses": list(self.optional_courses),
            "track_courses": list(self.track_courses),
            "certificate_courses": list(self.certificate_courses),
            "unknown_courses": list(self.unknown_courses),
        }

    @property
    def course_count(self) -> int:
        return sum(
            len(x)
            for x in (
                self.mandatory_courses,
                self.optional_courses,
                self.track_courses,
                self.certificate_courses,
                self.unknown_courses,
            )
        )
