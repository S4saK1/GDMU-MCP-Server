"""Identity / Session 错误契约（Commit 37）。

独立于 student_source / acquisition 错误体系（identity ≠ source ≠ acquisition）。
统一错误携带稳定 code 向上传播，不吞异常；detail 不含 PII / 凭据 / 学号。

    IdentityError（基类，继承 ValueError——与 StudentDataSnapshot 等模型
                  的 ValueError 校验契约保持兼容）
    ├── InvalidStudentIdentityError   INVALID_STUDENT_IDENTITY   身份非法
    ├── InvalidSessionError           INVALID_SESSION            session 非法
    ├── SessionSnapshotMismatchError  SESSION_SNAPSHOT_MISMATCH  identity↔snapshot 不一致
    └── SessionSourceMismatchError    SESSION_SOURCE_MISMATCH    source_name 不一致

约定：继承 ValueError，使既有 `except ValueError` catch 契约无需改动；
每个错误携带稳定 code（INVALID_STUDENT_IDENTITY / SESSION_SNAPSHOT_MISMATCH /
INVALID_SESSION / SESSION_SOURCE_MISMATCH），detail 为可读描述。
"""

from __future__ import annotations

__all__ = [
    "INVALID_SESSION",
    "INVALID_STUDENT_IDENTITY",
    "SESSION_SNAPSHOT_MISMATCH",
    "SESSION_SOURCE_MISMATCH",
    "IdentityError",
    "InvalidSessionError",
    "InvalidStudentIdentityError",
    "SessionSnapshotMismatchError",
    "SessionSourceMismatchError",
]

INVALID_STUDENT_IDENTITY = "INVALID_STUDENT_IDENTITY"
INVALID_SESSION = "INVALID_SESSION"
SESSION_SNAPSHOT_MISMATCH = "SESSION_SNAPSHOT_MISMATCH"
SESSION_SOURCE_MISMATCH = "SESSION_SOURCE_MISMATCH"


class IdentityError(ValueError):
    """Identity / Session 层错误基类（继承 ValueError——兼容既有 catch 契约）。"""

    code = "IDENTITY_ERROR"

    def __init__(self, detail: str = ""):
        super().__init__(detail)
        self.detail = str(detail)

    def to_dict(self) -> dict:
        return {"code": self.code, "detail": self.detail}


class InvalidStudentIdentityError(IdentityError):
    """学生身份非法（空白 / 非 hex 哈希 / 非法 source_name）。

    detail 不含 PII / 凭据 / 明文学号（只描述字段级错误）。
    """

    code = INVALID_STUDENT_IDENTITY


class InvalidSessionError(IdentityError):
    """session 非法（非法 session_id / 非法 snapshot_digest / 非法 identity）。"""

    code = INVALID_SESSION


class SessionSnapshotMismatchError(IdentityError):
    """identity.student_hash 与 snapshot.student_hash 不一致。

    创建 session 时 fail-fast，禁止静默修正（不依赖调用者自己保证）。
    """

    code = SESSION_SNAPSHOT_MISMATCH


class SessionSourceMismatchError(IdentityError):
    """identity.source_name 与实际 source name 不一致。

    例如 source="gdmu" 但 snapshot 来自 imported → 拒绝。
    """

    code = SESSION_SOURCE_MISMATCH
