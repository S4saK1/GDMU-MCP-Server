"""AcademicSnapshotRecord — 不可变 Academic Snapshot 历史记录模型（Commit 38）。

把「一个学生在某个时刻的学业状态」落成一条不可变历史记录：

    StudentDataSnapshot（source 层数据契约）
        ↓ AcademicSession（Commit 37：identity + snapshot_digest）
    AcademicSnapshotRecord（identity + payload + derived + lifecycle）
        ↓ ImmutableSnapshotRepository（append-only）
    data/academic_snapshots.sqlite

字段按职责严格分组：

1. **Snapshot identity（谁）**：student_hash（确定性脱敏哈希，PII-free）、
   source_name（数据源名称，strip + lowercase）；
2. **Snapshot payload（是什么）**：snapshot_digest（StudentDataSnapshot
   digest，64-hex，内容寻址）+ academic_snapshot（canonical payload dict，
   来自 StudentDataSnapshot.to_dict()——**Source 层已保证 PII-free，
   不设计第二套 sanitizer**）；
3. **Academic derived hashes（Academic Core 指纹）**：profile_hash /
   context_hash / plan_hash / explanation_hash / dashboard_hash——由
   Kernel composition 按需计算后传入（Repository / 本模型**不计算**
   GPA / Risk / Graduation / Planning）；未计算时为空串；
4. **Lifecycle metadata（何时/如何记录）**：session_id（Commit 37
   确定性 session，由 identity + snapshot_digest 唯一决定）、captured_at
   （ISO 时间，可为空）、seq（repository 插入序列，持久化后回填）。

硬性规则：
- `captured_at` / `session_id` / `seq` 属于 provenance / lifecycle，
  **绝不允许进入任何 deterministic hash**（snapshot_digest 与五个
  derived hash 全部时间无关、元数据无关）；
- 同 (student_hash, snapshot_digest) 必然得到同 session_id（Commit 37
  算法不变）；digest 不同 → session_id 不同；
- **immutable**：frozen dataclass，无任何写入方法；
- **无 PII**：只有 student_hash；academic_snapshot 只承载
  StudentDataSnapshot 的既有脱敏字段。

本模块只建模与序列化：不 import repository / service / Academic Core /
acquisition / webui / mcp；不写数据库、零网络。只依赖 stdlib +
本包 errors + identity.model（session_id 单一事实来源，Commit 37 算法
原样复用；snapshot duck-typed 只读 .student_hash / .digest() / .to_dict()）。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from academic_copilot.identity.model import StudentIdentity, compute_session_id
from academic_copilot.snapshot_history.errors import (
    InvalidSnapshotRecordError,
)

__all__ = [
    "DERIVED_HASH_FIELDS",
    "AcademicSnapshotRecord",
]

# student_hash 形态（与全项目同口径：16 位 fixture 哈希或 64 位 SHA-256）
_HEX_HASH = re.compile(r"^[0-9a-fA-F]{16,64}$")

# sha256 摘要形态（64 hex，小写）
_SHA256_HEX = re.compile(r"^[0-9a-f]{64}$")

# Academic Core 派生哈希字段（可空；非空时必须为 64-hex）
DERIVED_HASH_FIELDS = (
    "profile_hash",
    "context_hash",
    "plan_hash",
    "explanation_hash",
    "dashboard_hash",
)


def _normalize_student_hash(value: str) -> str:
    """student_hash 校验 + 归一化（strip + lowercase；非法 → INVALID_SNAPSHOT_RECORD）。"""
    if not isinstance(value, str):
        raise InvalidSnapshotRecordError("student_hash 必须为字符串")
    key = value.strip().lower()
    if not _HEX_HASH.fullmatch(key):
        raise InvalidSnapshotRecordError(
            "student_hash 必须为确定性 hex 哈希（16-64 hex），"
            "绝不允许明文学号 / PII"
        )
    return key


def _normalize_source_name(value: str) -> str:
    """source_name 归一化（strip + lowercase；空 → INVALID_SNAPSHOT_RECORD）。"""
    if not isinstance(value, str):
        raise InvalidSnapshotRecordError("source_name 必须为字符串")
    name = value.strip().lower()
    if not name:
        raise InvalidSnapshotRecordError("source_name 不能为空")
    return name


def _normalize_hash64(value: Any, field_name: str) -> str:
    """64-hex 摘要校验（空串/None 允许——表示未计算；非空必须 64-hex）。"""
    if value in (None, ""):
        return ""
    if not isinstance(value, str) or not _SHA256_HEX.fullmatch(value.strip().lower()):
        raise InvalidSnapshotRecordError(
            f"{field_name} 必须为 64 位 hex（sha256 摘要）或空串"
        )
    return value.strip().lower()


@dataclass(frozen=True)
class AcademicSnapshotRecord:
    """一条不可变 Academic Snapshot 历史记录（Commit 38）。

    Attributes:
        student_hash: 学生标识——确定性脱敏哈希（16-64 hex），PII-free。
        source_name: 数据源名称（如 fixture / gdmu / imported）。
        snapshot_digest: StudentDataSnapshot.digest()（64-hex，内容寻址；
            同内容必然同 digest）。
        session_id: Commit 37 确定性 session（sha256(identity.digest,
            snapshot_digest)）——同 digest 必然同 session_id；lifecycle
            元数据，不进任何 hash。
        captured_at: 捕获时间（ISO-8601 str | None）；仅 provenance，
            **不进 snapshot_digest / 五个 derived hash**。
        academic_snapshot: canonical payload（StudentDataSnapshot.to_dict()，
            已 PII-free）。
        profile_hash / context_hash / plan_hash / explanation_hash /
            dashboard_hash: Academic Core 派生指纹（空串 = 未计算；
            Refresh 不计算，由 Kernel composition 按需回填）。
        seq: repository 插入序列（持久化后回填；未持久化为 None；
            只用于 capture order 排序，不进任何 hash）。
    """

    student_hash: str
    source_name: str
    snapshot_digest: str
    session_id: str
    academic_snapshot: dict = field(default_factory=dict)
    captured_at: str | None = None
    profile_hash: str = ""
    context_hash: str = ""
    plan_hash: str = ""
    explanation_hash: str = ""
    dashboard_hash: str = ""
    seq: int | None = None

    def __post_init__(self):
        object.__setattr__(
            self, "student_hash", _normalize_student_hash(self.student_hash)
        )
        object.__setattr__(
            self, "source_name", _normalize_source_name(self.source_name)
        )
        object.__setattr__(
            self,
            "snapshot_digest",
            _normalize_hash64(self.snapshot_digest, "snapshot_digest"),
        )
        object.__setattr__(
            self, "session_id", _normalize_hash64(self.session_id, "session_id")
        )
        object.__setattr__(self, "academic_snapshot", dict(self.academic_snapshot))
        if self.captured_at is not None and not isinstance(self.captured_at, str):
            raise InvalidSnapshotRecordError("captured_at 必须为字符串或 None")
        for field_name in DERIVED_HASH_FIELDS:
            value = getattr(self, field_name)
            object.__setattr__(
                self,
                field_name,
                _normalize_hash64(value, field_name),
            )
        if self.seq is not None and (
            not isinstance(self.seq, int)
            or isinstance(self.seq, bool)
            or self.seq < 0
        ):
            raise InvalidSnapshotRecordError("seq 必须为非负整数或 None")
        # 一致性：session_id 必须与 (student_hash, source_name,
        # snapshot_digest) 的 Commit 37 确定性映射一致（fail-fast）。
        expected = compute_session_id(
            StudentIdentity(
                student_hash=self.student_hash,
                source_name=self.source_name,
            ).digest(),
            self.snapshot_digest,
        )
        if expected != self.session_id:
            raise InvalidSnapshotRecordError(
                "session_id 与 (student_hash, source_name, snapshot_digest) "
                "不一致（Commit 37 确定性 session）"
            )

    # ── 序列化（确定性字段序）────────────────────────────

    def to_dict(self) -> dict:
        """确定性输出（字段序固定；captured_at / seq 为 provenance）。"""
        return {
            "student_hash": self.student_hash,
            "source_name": self.source_name,
            "snapshot_digest": self.snapshot_digest,
            "session_id": self.session_id,
            "captured_at": self.captured_at,
            "seq": self.seq,
            "academic_snapshot": dict(self.academic_snapshot),
            "profile_hash": self.profile_hash,
            "context_hash": self.context_hash,
            "plan_hash": self.plan_hash,
            "explanation_hash": self.explanation_hash,
            "dashboard_hash": self.dashboard_hash,
        }

    @classmethod
    def from_dict(cls, data: dict) -> AcademicSnapshotRecord:
        """dict → 记录（校验同构造器；academic_snapshot 原样回声）。"""
        return cls(
            student_hash=str(data.get("student_hash") or ""),
            source_name=str(data.get("source_name") or ""),
            snapshot_digest=str(data.get("snapshot_digest") or ""),
            session_id=str(data.get("session_id") or ""),
            academic_snapshot=dict(data.get("academic_snapshot") or {}),
            captured_at=data.get("captured_at"),
            profile_hash=str(data.get("profile_hash") or ""),
            context_hash=str(data.get("context_hash") or ""),
            plan_hash=str(data.get("plan_hash") or ""),
            explanation_hash=str(data.get("explanation_hash") or ""),
            dashboard_hash=str(data.get("dashboard_hash") or ""),
            seq=data.get("seq"),
        )

    # ── 工厂：snapshot + session → 记录（Commit 37 一致性校验）──

    @classmethod
    def capture(
        cls,
        snapshot: Any,
        session: Any,
        *,
        captured_at: str | None = None,
        derived_hashes: dict | None = None,
    ) -> AcademicSnapshotRecord:
        """StudentDataSnapshot + AcademicSession → 不可变历史记录。

        - `snapshot`：只读快照（duck-typed，需 `.student_hash` 与
          `.digest()`——StudentDataSnapshot 满足契约）；
        - `session`：Commit 37 AcademicSession——一致性 fail-fast：
          session.identity.student_hash == snapshot.student_hash 且
          session.snapshot_digest == snapshot.digest()，不一致 → 抛错
          （禁止静默修正）；source_name 取 session.identity.source_name；
        - `derived_hashes`：可选 {profile_hash, context_hash, plan_hash,
          explanation_hash, dashboard_hash}（未计算字段留空串）；
          未知键 → 抛错（防拼写错误）；
        - 只读 duck-typing：不 import student_source / identity 之外的
          任何层。
        """
        derived = dict(derived_hashes or {})
        unknown = set(derived) - set(DERIVED_HASH_FIELDS)
        if unknown:
            raise InvalidSnapshotRecordError(
                f"未知 derived hash 字段: {sorted(unknown)}"
            )
        snapshot_student_hash = _snapshot_student_hash(snapshot)
        session_student_hash = _session_student_hash(session)
        snapshot_digest = _snapshot_digest(snapshot)
        session_digest = _session_snapshot_digest(session)
        if snapshot_student_hash != session_student_hash:
            raise InvalidSnapshotRecordError(
                "session.identity.student_hash 与 snapshot.student_hash "
                f"不一致：{session_student_hash} != {snapshot_student_hash}"
            )
        if snapshot_digest != session_digest:
            raise InvalidSnapshotRecordError(
                "session.snapshot_digest 与 snapshot.digest() 不一致："
                f"{session_digest} != {snapshot_digest}"
            )
        return cls(
            student_hash=snapshot_student_hash,
            source_name=_session_source_name(session),
            snapshot_digest=snapshot_digest,
            session_id=_session_session_id(session),
            academic_snapshot=_snapshot_payload(snapshot),
            captured_at=captured_at,
            **{k: str(v or "") for k, v in derived.items()},
        )


# ── 内部：snapshot / session duck-typing 只读访问 ─────────


def _snapshot_student_hash(snapshot: Any) -> str:
    value = getattr(snapshot, "student_hash", None)
    if not isinstance(value, str):
        raise InvalidSnapshotRecordError("snapshot 缺少 student_hash 属性")
    return _normalize_student_hash(value)


def _snapshot_digest(snapshot: Any) -> str:
    digest_fn = getattr(snapshot, "digest", None)
    if not callable(digest_fn):
        raise InvalidSnapshotRecordError("snapshot 缺少 digest() 方法")
    digest = digest_fn()
    if not isinstance(digest, str):
        raise InvalidSnapshotRecordError("snapshot.digest() 必须返回字符串")
    return _normalize_hash64(digest, "snapshot.digest()")


def _snapshot_payload(snapshot: Any) -> dict:
    to_dict = getattr(snapshot, "to_dict", None)
    if not callable(to_dict):
        raise InvalidSnapshotRecordError("snapshot 缺少 to_dict() 方法")
    payload = to_dict()
    if not isinstance(payload, dict):
        raise InvalidSnapshotRecordError("snapshot.to_dict() 必须返回 dict")
    return payload


def _session_student_hash(session: Any) -> str:
    identity = getattr(session, "identity", None)
    value = getattr(identity, "student_hash", None)
    if not isinstance(value, str):
        raise InvalidSnapshotRecordError("session.identity 缺少 student_hash")
    return _normalize_student_hash(value)


def _session_source_name(session: Any) -> str:
    identity = getattr(session, "identity", None)
    value = getattr(identity, "source_name", None)
    if not isinstance(value, str):
        raise InvalidSnapshotRecordError("session.identity 缺少 source_name")
    return _normalize_source_name(value)


def _session_session_id(session: Any) -> str:
    value = getattr(session, "session_id", None)
    if not isinstance(value, str):
        raise InvalidSnapshotRecordError("session 缺少 session_id")
    return _normalize_hash64(value, "session.session_id")


def _session_snapshot_digest(session: Any) -> str:
    value = getattr(session, "snapshot_digest", None)
    if not isinstance(value, str):
        raise InvalidSnapshotRecordError("session 缺少 snapshot_digest")
    return _normalize_hash64(value, "session.snapshot_digest")
