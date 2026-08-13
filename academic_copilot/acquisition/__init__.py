"""GDMU Acquisition Boundary（Commit 35）。

把「学生数据从哪里获取」与「如何理解学生」彻底解耦，建立单向依赖：

    External Source（未来 CAS / HTTP / EAMS；当前离线文件）
        ↓ StudentDataAcquisition.acquire()
    RawStudentDataSnapshot（sanitized raw + provenance，不进 Academic hash）
        ↓ GDMUStudentDataSource.from_payload()
    StudentDataSnapshot
        ↓ Academic Core（Profile → Context → Planning → Explanation → Dashboard）

核心原则：**Acquisition ≠ Source ≠ Intelligence**。

- model.py    RawStudentDataSnapshot（source / schema_version / student_hash /
              payload / captured_at；provenance 与 payload 严格分离）
- source.py   StudentDataAcquisition Protocol（acquire → RawStudentDataSnapshot）
- errors.py   AcquisitionError 体系（含 SanitizationError）
- sanitizer.py sanitize_gdmu_payload()（credential / PII 默认 REJECT）
- offline.py  OfflineGDMUAcquisition（读 data/gdmu/students/*.json）

定位：**纯只读数据获取层**。零写入、零网络、零数据库；
不 import ADE / student_profile / context / planning / explanation /
dashboard / kernel / mcp / webui；无 Agent / 无 LLM / 无 RAG；
不计算 GPA / 风险 / 毕业判定 / 规划。

单向依赖红线：本包不 import `academic_copilot.student_source`；
`academic_copilot.student_source` 也不 import 本包——两者靠 payload
（普通 dict）协作，由上层组合。
"""

from academic_copilot.acquisition.errors import (
    ACQUISITION_AUTH_FAILED,
    ACQUISITION_FORBIDDEN,
    ACQUISITION_NETWORK_FAILED,
    ACQUISITION_NOT_FOUND,
    ACQUISITION_PARSE_FAILED,
    ACQUISITION_UNAVAILABLE,
    INVALID_ACQUISITION_HASH,
    SANITIZATION_ERROR,
    AcquisitionAuthFailedError,
    AcquisitionError,
    AcquisitionForbiddenError,
    AcquisitionNetworkFailedError,
    AcquisitionNotFoundError,
    AcquisitionParseFailedError,
    AcquisitionUnavailableError,
    InvalidAcquisitionHashError,
    SanitizationError,
)
from academic_copilot.acquisition.gdmu_live import (
    GDMUCredentials,
    GDMUHttpClient,
    GDMUResponse,
    GDMUTransportError,
    LiveGDMUAcquisition,
    hash_student_id,
)
from academic_copilot.acquisition.model import (
    ACQUISITION_SOURCES,
    SCHEMA_VERSION,
    RawStudentDataSnapshot,
)
from academic_copilot.acquisition.offline import (
    DEFAULT_ACQUISITION_ROOT,
    OfflineGDMUAcquisition,
)
from academic_copilot.acquisition.sanitizer import sanitize_gdmu_payload
from academic_copilot.acquisition.source import StudentDataAcquisition

__all__ = [
    "ACQUISITION_AUTH_FAILED",
    "ACQUISITION_FORBIDDEN",
    "ACQUISITION_NETWORK_FAILED",
    "ACQUISITION_NOT_FOUND",
    "ACQUISITION_PARSE_FAILED",
    "ACQUISITION_SOURCES",
    "ACQUISITION_UNAVAILABLE",
    "DEFAULT_ACQUISITION_ROOT",
    "INVALID_ACQUISITION_HASH",
    "SANITIZATION_ERROR",
    "SCHEMA_VERSION",
    "AcquisitionAuthFailedError",
    "AcquisitionError",
    "AcquisitionForbiddenError",
    "AcquisitionNetworkFailedError",
    "AcquisitionNotFoundError",
    "AcquisitionParseFailedError",
    "AcquisitionUnavailableError",
    "GDMUCredentials",
    "GDMUHttpClient",
    "GDMUResponse",
    "GDMUTransportError",
    "InvalidAcquisitionHashError",
    "LiveGDMUAcquisition",
    "OfflineGDMUAcquisition",
    "RawStudentDataSnapshot",
    "SanitizationError",
    "StudentDataAcquisition",
    "hash_student_id",
    "sanitize_gdmu_payload",
]
