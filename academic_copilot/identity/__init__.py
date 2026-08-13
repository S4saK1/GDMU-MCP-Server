"""Student Identity + Academic Session 层（Commit 37）。

把「当前学生是谁 / 当前用哪个 source / 当前 Academic Snapshot 是什么 /
本次工作对应哪个稳定状态」从 Acquisition 与 Academic Core 中进一步抽离：

    StudentIdentity（student_hash + source_name）
        ↓
    AcademicSession（identity + snapshot_digest + session_id）
        ↓
    StudentDataSnapshot
        ↓
    Academic Core（Profile → Context → Planning → Explanation → Dashboard）

核心原则：**Identity ≠ Session ≠ Acquisition ≠ Source ≠ Snapshot ≠
Intelligence**。Session 是「状态与身份边界」，不是 Intelligence——
不计算 GPA / risk / graduation / planning，不 import LLM/Agent/RAG，
不网络 / 数据库 / 写操作，不保存 PII / 凭据 / Cookie / Token。

定位：**纯只读基础设施层**（Academic Core 的上游）。本包只 import
stdlib + 本包 errors；不 import student_source / acquisition / kernel /
context / planning / explanation / dashboard / intelligence / webui / mcp。

- model.py   StudentIdentity / AcademicSession / compute_session_id
- errors.py  IdentityError 体系（INVALID_STUDENT_IDENTITY /
             SESSION_SNAPSHOT_MISMATCH / SESSION_SOURCE_MISMATCH /
             INVALID_SESSION）
"""

from academic_copilot.identity.errors import (
    INVALID_SESSION,
    INVALID_STUDENT_IDENTITY,
    SESSION_SNAPSHOT_MISMATCH,
    SESSION_SOURCE_MISMATCH,
    IdentityError,
    InvalidSessionError,
    InvalidStudentIdentityError,
    SessionSnapshotMismatchError,
    SessionSourceMismatchError,
)
from academic_copilot.identity.model import (
    AcademicSession,
    StudentIdentity,
    compute_session_id,
)

__all__ = [
    "INVALID_SESSION",
    "INVALID_STUDENT_IDENTITY",
    "SESSION_SNAPSHOT_MISMATCH",
    "SESSION_SOURCE_MISMATCH",
    "AcademicSession",
    "IdentityError",
    "InvalidSessionError",
    "InvalidStudentIdentityError",
    "SessionSnapshotMismatchError",
    "SessionSourceMismatchError",
    "StudentIdentity",
    "compute_session_id",
]
