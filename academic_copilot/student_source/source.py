"""StudentDataSource Protocol — 学生数据源契约（Commit 31）。

稳定只读接口（未来 adapter 的最小实现面）：

    StudentDataSource
    ├── FixtureStudentDataSource     ← Commit 31（data/students/*.json）
    ├── GDMUStudentDataSource        ← Future（真实教务，禁止本 Commit 实现）
    ├── ImportedTranscriptSource     ← Future
    └── OtherUniversitySource        ← Future

契约：
- `get_snapshot(student_hash) -> StudentDataSnapshot`：单个学生的结构化
  只读快照；学生不存在 → StudentNotFoundError；标识非法 →
  InvalidStudentHashError；数据源不可用/数据损坏 → SourceUnavailableError；
- `list_students() -> list[dict]`：学生清单元数据（student_hash / major /
  major_code / name——name 仅 fixture 演示 label，真实 adapter 必须为空）。

硬性边界（全部 adapter 通用）：
- **read-only**：不创建/修改数据库、不访问网络、不触碰
  Registry / Release / Audit / Gate / state；
- **deterministic**：同 student_hash 连续调用结果完全一致；
- **PII-free**：快照仅含脱敏哈希，不含姓名 / 明文学号 / 身份证 /
  手机号 / password / cookie / 认证信息；
- 不吞异常：错误按上述 code 契约向上传播。
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from academic_copilot.student_source.errors import InvalidStudentHashError
from academic_copilot.student_source.model import StudentDataSnapshot

__all__ = ["StudentDataSource", "validate_student_hash"]


def validate_student_hash(value: str) -> str:
    """学生标识基础校验：空白 / 非字符串 → InvalidStudentHashError。

    返回 strip 后的标识。非空白标识交由具体 adapter 解析
    （fixture 源接受 stem 或 student_hash；未来严格哈希 adapter
    在此追加 hex 形态校验）。
    """
    key = str(value or "").strip()
    if not key:
        raise InvalidStudentHashError("student identifier is empty")
    return key


@runtime_checkable
class StudentDataSource(Protocol):
    """只读学生数据源协议（鸭子类型，可被任何只读适配器满足）。"""

    def get_snapshot(self, student_hash: str) -> StudentDataSnapshot:
        """单个学生 → StudentDataSnapshot（只读；错误按 code 契约传播）。"""
        ...

    def list_students(self) -> list[dict]:
        """学生清单元数据（只读；确定性排序，无文件路径泄露）。"""
        ...
