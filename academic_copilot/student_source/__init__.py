"""Student Data Source Layer（Commit 31）——把"学生数据从哪里来"与
"Academic Copilot 如何理解学生"彻底解耦。

    StudentDataSource（Protocol）
    ├── FixtureStudentDataSource     ← Commit 31（data/students/*.json）
    ├── ImportedTranscriptDataSource ← Commit 32（data/imports/students/*.json，
                                      导入成绩单，本地只读确定性 adapter）
    ├── GDMUStudentDataSource        ← Commit 34（data/gdmu/students/*.json，
                                      GDMU/EAMS 离线 raw，只读确定性 adapter）
    └── OtherUniversitySource        ← Future

- model.py   StudentDataSnapshot / SourceCourseRecord（frozen、PII-free、
             deterministic；CourseRecord 兼容投影）
- source.py  StudentDataSource Protocol + validate_student_hash
- fixture.py FixtureStudentDataSource（data/students/ 唯一入口）
- imported.py ImportedTranscriptDataSource（导入成绩单，严格校验）
- gdmu.py    GDMUStudentDataSource（GDMU/EAMS 离线 raw，严格校验）
- registry.py StudentSourceRegistry（多数据源按名调度，Commit 33）
- factory.py create_default_registry（fixture 默认 + imported）
- errors.py  StudentSourceError 体系（STUDENT_NOT_FOUND /
             INVALID_STUDENT_HASH / SOURCE_UNAVAILABLE）

定位：**纯只读数据源层**。零写入、零网络、零数据库；
不 import ADE / student_profile / 任何仓库；无 Agent / 无 LLM / 无 RAG；
不计算 GPA / 风险 / 毕业判定 / 规划——业务语义仍在 ProfileBuilder /
Intelligence 层。
"""

from academic_copilot.student_source.errors import (
    INVALID_STUDENT_HASH,
    SOURCE_UNAVAILABLE,
    STUDENT_NOT_FOUND,
    InvalidStudentHashError,
    SourceUnavailableError,
    StudentNotFoundError,
    StudentSourceError,
)
from academic_copilot.student_source.factory import (
    DEFAULT_SOURCE_NAME,
    create_default_registry,
)
from academic_copilot.student_source.fixture import FixtureStudentDataSource
from academic_copilot.student_source.gdmu import GDMUStudentDataSource
from academic_copilot.student_source.imported import ImportedTranscriptDataSource
from academic_copilot.student_source.model import (
    COURSE_STATUSES,
    CURRENT_STATUSES,
    SourceCourseRecord,
    StudentDataSnapshot,
)
from academic_copilot.student_source.registry import (
    SourceRegistryError,
    StudentSourceRegistry,
)
from academic_copilot.student_source.source import (
    StudentDataSource,
    validate_student_hash,
)

__all__ = [
    "COURSE_STATUSES",
    "CURRENT_STATUSES",
    "DEFAULT_SOURCE_NAME",
    "INVALID_STUDENT_HASH",
    "SOURCE_UNAVAILABLE",
    "STUDENT_NOT_FOUND",
    "FixtureStudentDataSource",
    "GDMUStudentDataSource",
    "ImportedTranscriptDataSource",
    "InvalidStudentHashError",
    "SourceCourseRecord",
    "SourceRegistryError",
    "SourceUnavailableError",
    "StudentDataSnapshot",
    "StudentDataSource",
    "StudentNotFoundError",
    "StudentSourceError",
    "StudentSourceRegistry",
    "create_default_registry",
    "validate_student_hash",
]
