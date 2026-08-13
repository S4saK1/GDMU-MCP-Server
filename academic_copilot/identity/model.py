"""Student Identity + Academic Session 模型（Commit 37）。

建立 "谁在使用系统 + 这次工作对应哪个 Academic State" 的基础设施边界：

    StudentIdentity（student_hash + source_name）
        ↓
    AcademicSession（identity + snapshot_digest + session_id）
        ↓
    StudentDataSnapshot
        ↓
    Academic Core（Profile / Context / Planning / Explanation / Dashboard）

设计原则（Identity ≠ Session ≠ Acquisition ≠ Source ≠ Snapshot ≠ Intelligence）：

- **Identity** 只描述「当前学生是谁 + 当前用哪个 source」，绝不持有
  StudentDataSource / Registry / Snapshot 对象，只记录 source_name；
- **Session** 只保存 identity + snapshot_digest + lifecycle metadata
  （created_at），绝不持有可变 Snapshot 对象、绝不计算 GPA/risk/graduation/
  planning、绝不 import LLM/Agent/RAG、绝不网络/数据库/写操作；
- **确定性**：identity.digest() / session.digest() 复用项目既有
  `_canonical_json`（sort_keys + ensure_ascii=False）+ sha256 约定；
  student_hash 复用项目既有 `_HEX_HASH`（16-64 hex）约束；
- **created_at 是 provenance / lifecycle metadata**，不进入任何
  deterministic hash（session_id 只由 identity.digest + snapshot_digest 决定）；
- **PII-free**：只保存 student_hash（脱敏哈希），绝不含姓名 / 明文学号 /
  身份证 / 手机号 / password / cookie / token。

本模块只 import stdlib + 本包 errors；**不 import student_source /
acquisition / kernel / Academic Core**（AcademicSession.create 对 snapshot
做 duck-typing，只读 `.student_hash` 与 `.digest()`）。
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from typing import Any

from academic_copilot.identity.errors import (
    InvalidSessionError,
    InvalidStudentIdentityError,
    SessionSnapshotMismatchError,
    SessionSourceMismatchError,
)

__all__ = [
    "AcademicSession",
    "StudentIdentity",
    "compute_session_id",
]

# student_hash 形态（与全项目同口径：16 位 fixture 哈希或 64 位 SHA-256）
_HEX_HASH = re.compile(r"^[0-9a-fA-F]{16,64}$")

# sha256 摘要形态（64 hex，小写）
_SHA256_HEX = re.compile(r"^[0-9a-f]{64}$")


def _canonical_json(value: Any) -> str:
    """确定性 JSON：sort_keys + ensure_ascii=False（与项目各层同风格）。"""
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def _sha256(seed: Any) -> str:
    """确定性 64-hex 摘要（canonical JSON + sha256）。"""
    return hashlib.sha256(_canonical_json(seed).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class StudentIdentity:
    """学生身份（Commit 37）——「谁 + 哪个 source」，只读确定性。

    Attributes:
        student_hash: 确定性脱敏哈希（16-64 hex，小写归一化），
            **绝不允许明文学号 / 姓名 / 身份证 / 手机号**。
        source_name: 数据源名称（strip + lowercase，如 "fixture" /
            "gdmu" / "imported"）——只记录名称，绝不持有 source 对象。

    保证：
    - frozen / immutable；
    - deterministic：同 (student_hash, source_name) → 同 digest()；
    - 不同 student_hash 或不同 source_name → 不同 digest；
    - digest() 只 hash (student_hash, source_name)，不含无关字段。
    """

    student_hash: str
    source_name: str

    def __post_init__(self):
        if not isinstance(self.student_hash, str):
            raise InvalidStudentIdentityError("student_hash 必须为字符串")
        h = self.student_hash.strip().lower()
        if not h:
            raise InvalidStudentIdentityError("student_hash 不能为空")
        if not _HEX_HASH.fullmatch(h):
            raise InvalidStudentIdentityError(
                "student_hash 必须为确定性 hex 哈希（16-64 hex），"
                "绝不允许明文学号 / PII"
            )
        object.__setattr__(self, "student_hash", h)
        if not isinstance(self.source_name, str):
            raise InvalidStudentIdentityError("source_name 必须为字符串")
        s = self.source_name.strip().lower()
        if not s:
            raise InvalidStudentIdentityError("source_name 不能为空")
        object.__setattr__(self, "source_name", s)

    def to_dict(self) -> dict:
        """确定性输出（字段序固定，无 PII）。"""
        return {
            "student_hash": self.student_hash,
            "source_name": self.source_name,
        }

    def digest(self) -> str:
        """确定性身份摘要：sha256(student_hash, source_name)，64 hex。"""
        return _sha256(self.to_dict())


def compute_session_id(identity_digest: str, snapshot_digest: str) -> str:
    """确定性 session_id：sha256(identity_digest + snapshot_digest)。

    这是「逻辑身份」（lifecycle 无关），与 created_at / 调用次数 / 进程无关。
    """
    return _sha256(
        {
            "identity_digest": str(identity_digest or "").strip().lower(),
            "snapshot_digest": str(snapshot_digest or "").strip().lower(),
        }
    )


@dataclass(frozen=True)
class AcademicSession:
    """学业会话（Commit 37）——「这次工作对应哪个 Academic State」，只读。

    Attributes:
        session_id: 确定性逻辑身份 = sha256(identity.digest + snapshot_digest)；
            **不随机**，不进入 Academic Core 的任何 hash。
        identity: StudentIdentity（谁 + 哪个 source）。
        snapshot_digest: 关联的 StudentDataSnapshot.digest()（64 hex）；
            只存 digest，**不持有可变 snapshot 对象**。
        created_at: lifecycle metadata（ISO-8601 str | None，默认 None）；
            **不进入 digest**——相同 identity + snapshot 即使 created_at
            不同也得到相同 session_id / digest()。

    职责边界（Session 是「状态与身份边界」，不是 Intelligence）：
    - 只允许保存 identity / snapshot_digest / metadata、验证一致性、
      确定性序列化、生命周期描述；
    - 禁止计算 GPA / risk / graduation / planning / 解释 / 推荐；
      禁止 LLM / Agent / RAG / MCP / 网络 / 数据库 / Acquisition；
      禁止自动刷新学生数据。
    """

    session_id: str
    identity: StudentIdentity
    snapshot_digest: str
    created_at: str | None = None

    def __post_init__(self):
        if not isinstance(self.identity, StudentIdentity):
            raise InvalidSessionError("identity 必须为 StudentIdentity")
        sid = str(self.session_id or "").strip().lower()
        if not _SHA256_HEX.fullmatch(sid):
            raise InvalidSessionError(
                "session_id 必须为 64-hex（sha256 摘要）"
            )
        object.__setattr__(self, "session_id", sid)
        sd = str(self.snapshot_digest or "").strip().lower()
        if not _SHA256_HEX.fullmatch(sd):
            raise InvalidSessionError(
                "snapshot_digest 必须为 64-hex（sha256 摘要）"
            )
        object.__setattr__(self, "snapshot_digest", sd)
        if self.created_at is not None and not isinstance(self.created_at, str):
            raise InvalidSessionError("created_at 必须为字符串或 None")

    # ── 确定性身份 ───────────────────────────────────────

    def digest(self) -> str:
        """确定性 session digest == session_id（lifecycle 无关）。"""
        return self.session_id

    def to_dict(self) -> dict:
        """确定性输出（created_at 为 provenance，不进 digest）。"""
        return {
            "session_id": self.session_id,
            "identity": self.identity.to_dict(),
            "snapshot_digest": self.snapshot_digest,
            "created_at": self.created_at,
        }

    # ── 工厂：identity + snapshot → session（一致性校验）──

    @classmethod
    def create(
        cls,
        identity: StudentIdentity,
        snapshot: Any,
        *,
        source_name: str | None = None,
    ) -> AcademicSession:
        """identity + snapshot → AcademicSession（fail-fast 一致性校验）。

        - `snapshot`：只读快照（duck-typed，需提供 `.student_hash` 与
          `.digest()`——StudentDataSnapshot 满足此契约）；
        - 校验 `identity.student_hash == snapshot.student_hash`，不一致 →
          SESSION_SNAPSHOT_MISMATCH（禁止静默修正）；
        - 若提供 `source_name`（实际 source 名），校验
          `identity.source_name == source_name`，不一致 →
          SESSION_SOURCE_MISMATCH（防止 source 与 snapshot 来源错配）；
        - 不 import student_source / source registry / Academic Core。
        """
        if not isinstance(identity, StudentIdentity):
            raise InvalidSessionError("identity 必须为 StudentIdentity")

        snapshot_hash = _snapshot_student_hash(snapshot)
        if identity.student_hash != snapshot_hash:
            raise SessionSnapshotMismatchError(
                "identity.student_hash 与 snapshot.student_hash 不一致："
                f"{identity.student_hash} != {snapshot_hash}"
            )
        snapshot_digest = _snapshot_digest(snapshot)

        if source_name is not None:
            actual = str(source_name or "").strip().lower()
            if not actual:
                raise SessionSourceMismatchError("source_name 不能为空")
            if identity.source_name != actual:
                raise SessionSourceMismatchError(
                    "identity.source_name 与实际 source 不一致："
                    f"{identity.source_name} != {actual}"
                )

        session_id = compute_session_id(
            identity.digest(), snapshot_digest
        )
        return cls(
            session_id=session_id,
            identity=identity,
            snapshot_digest=snapshot_digest,
            created_at=None,
        )


# ── 内部：snapshot duck-typing 访问 ───────────────────────


def _snapshot_student_hash(snapshot: Any) -> str:
    """只读访问 snapshot.student_hash（duck-typed；小写归一化）。"""
    value = getattr(snapshot, "student_hash", None)
    if not isinstance(value, str):
        raise InvalidSessionError("snapshot 缺少 student_hash 属性")
    h = value.strip().lower()
    if not _HEX_HASH.fullmatch(h):
        raise InvalidSessionError(
            "snapshot.student_hash 必须为 16-64 hex"
        )
    return h


def _snapshot_digest(snapshot: Any) -> str:
    """只读访问 snapshot.digest()（duck-typed；须为 64-hex）。"""
    digest_fn = getattr(snapshot, "digest", None)
    if not callable(digest_fn):
        raise InvalidSessionError("snapshot 缺少 digest() 方法")
    digest = digest_fn()
    if not isinstance(digest, str):
        raise InvalidSessionError("snapshot.digest() 必须返回字符串")
    d = digest.strip().lower()
    if not _SHA256_HEX.fullmatch(d):
        raise InvalidSessionError("snapshot.digest() 必须返回 64-hex")
    return d
