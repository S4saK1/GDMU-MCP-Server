"""Student Data Source Layer 错误契约（Commit 31）。

统一错误体系——Source 层**不吞异常**，错误携带稳定 code 向上传播，
由上层（kernel / webui / MCP）按 code 映射 HTTP 语义：

    StudentSourceError（基类，继承 ValueError——与既有 StudentProfileService
    StudentNotFoundError(ValueError) 的 catch 契约保持兼容）
    ├── StudentNotFoundError      STUDENT_NOT_FOUND     学生不存在（404）
    ├── InvalidStudentHashError   INVALID_STUDENT_HASH  学生标识非法（400）
    └── SourceUnavailableError    SOURCE_UNAVAILABLE    数据源不可用/数据损坏（500）

约定：`StudentNotFoundError` 同时作为 `student_profile.StudentNotFoundError`
的同一类导出（service.py 再导出，保证 webui / mcp 既有 catch 无需改动）。
"""

from __future__ import annotations

__all__ = [
    "INVALID_STUDENT_HASH",
    "SOURCE_UNAVAILABLE",
    "STUDENT_NOT_FOUND",
    "InvalidStudentHashError",
    "SourceUnavailableError",
    "StudentNotFoundError",
    "StudentSourceError",
]

STUDENT_NOT_FOUND = "STUDENT_NOT_FOUND"
INVALID_STUDENT_HASH = "INVALID_STUDENT_HASH"
SOURCE_UNAVAILABLE = "SOURCE_UNAVAILABLE"


class StudentSourceError(ValueError):
    """Source 层错误基类（继承 ValueError——兼容既有 catch 契约）。

    每个错误携带稳定 code（STUDENT_NOT_FOUND / INVALID_STUDENT_HASH /
    SOURCE_UNAVAILABLE），detail 为可读描述。
    """

    code = "STUDENT_SOURCE_ERROR"

    def __init__(self, detail: str = ""):
        super().__init__(detail)
        self.detail = str(detail)

    def to_dict(self) -> dict:
        return {"code": self.code, "detail": self.detail}


class StudentNotFoundError(StudentSourceError):
    """学生不存在（数据源未收录该 student_hash / 标识）。"""

    code = STUDENT_NOT_FOUND


class InvalidStudentHashError(StudentSourceError):
    """学生标识非法（空白 / 非字符串；未来严格哈希 adapter 亦用于非 hex 输入）。"""

    code = INVALID_STUDENT_HASH


class SourceUnavailableError(StudentSourceError):
    """数据源不可用或数据损坏（fixture 读取失败 / 结构非法 / 字段不合法）。"""

    code = SOURCE_UNAVAILABLE
