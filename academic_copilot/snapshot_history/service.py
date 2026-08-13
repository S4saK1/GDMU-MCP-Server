"""AcademicSnapshotService — Snapshot 捕获 / 查询 / Refresh 编排（Commit 38）。

    StudentDataSnapshot
        ↓ AcademicSession（Commit 37）
    AcademicSnapshotRecord
        ↓ ImmutableSnapshotRepository（append-only）
    data/academic_snapshots.sqlite

职责（仅此而已）：
- `capture(snapshot, session)`：snapshot + session → 不可变记录 →
  repository.add()（幂等：同 snapshot_digest 不产生第二条记录）；
- `get_latest / get_history / get_snapshot`：只读查询（capture order）；
- `refresh(student_hash, source=None)`：Source → 新 Snapshot → 与 latest
  比较 → digest 相同返回 unchanged，不同才 capture——**不计算 GPA /
  Risk / Graduation / Planning**（派生哈希留空，由 Kernel composition
  按需回填）。

不变量：
- Refresh 只做「获取新快照 + 判断 digest 是否变化 + 保存历史」；
- 错误不吞：学生不存在（StudentNotFoundError）/ 标识非法 /
  Source 不可用按 code 契约向上传播；
- 零 PII、零网络、零 Academic Core 计算；只依赖 student_source 家族 +
  identity.model + 本包 repository/model/errors。

本模块不 import acquisition / webui / mcp / context / planning /
explanation / dashboard / intelligence / student_profile。
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from academic_copilot.identity.model import (
    AcademicSession,
    StudentIdentity,
)
from academic_copilot.snapshot_history.errors import (
    InvalidSnapshotRecordError,
    SnapshotNotFoundError,
)
from academic_copilot.snapshot_history.model import AcademicSnapshotRecord
from academic_copilot.snapshot_history.repository import (
    ImmutableSnapshotRepository,
)
from academic_copilot.student_source.factory import create_default_registry
from academic_copilot.student_source.model import StudentDataSnapshot

__all__ = ["AcademicSnapshotService"]


class AcademicSnapshotService:
    """快照历史服务：capture / get_latest / get_history / get_snapshot / refresh。

    Args:
        repository: ImmutableSnapshotRepository（缺省默认库
            data/academic_snapshots.sqlite）。
        source_registry: StudentSourceRegistry（缺省 create_default_registry()
            ——fixture 默认 + gdmu + imported）；refresh 按名调度。
    """

    def __init__(
        self,
        repository: ImmutableSnapshotRepository | None = None,
        source_registry: Any | None = None,
    ):
        self._repository = repository or ImmutableSnapshotRepository()
        self._registry = source_registry or create_default_registry()

    @property
    def repository(self) -> ImmutableSnapshotRepository:
        return self._repository

    # ── capture（Step 4）────────────────────────────────

    def capture(
        self,
        snapshot: Any,
        session: Any | None = None,
        *,
        source_name: str | None = None,
        captured_at: str | None = None,
        derived_hashes: dict | None = None,
    ) -> AcademicSnapshotRecord:
        """StudentDataSnapshot + AcademicSession → 历史记录（幂等）。

        - `session` 缺省：从 snapshot.student_hash + source_name
          （缺省 registry 默认名）构造 Commit 37 session；
        - `session` 给定：一致性由 AcademicSnapshotRecord.capture 校验
          （student_hash / digest / source_name 不匹配 → fail-fast）；
        - 幂等：repository.add() 对 (student_hash, snapshot_digest) 去重，
          同 digest 重复 capture 返回既有记录，**不产生第二条记录**；
        - `captured_at` 缺省：当前 UTC ISO（仅 metadata，不进任何 hash）。
        """
        if session is None:
            name = self._normalize_source_name(source_name)
            identity = StudentIdentity(
                student_hash=_require_student_hash(snapshot),
                source_name=name,
            )
            session = AcademicSession.create(
                identity, snapshot, source_name=name
            )
        record = AcademicSnapshotRecord.capture(
            snapshot,
            session,
            captured_at=captured_at or _utc_now(),
            derived_hashes=derived_hashes,
        )
        stored, _inserted = self._repository.add(record)
        return stored

    # ── 只读查询（capture order）─────────────────────────

    def get_latest(self, student_hash: str) -> AcademicSnapshotRecord | None:
        """该学生最近一次捕获；无历史 → None。"""
        return self._repository.get_latest(student_hash)

    def get_history(self, student_hash: str) -> list[AcademicSnapshotRecord]:
        """该学生全部历史（capture order ASC）。"""
        return self._repository.get_history(student_hash)

    def get_snapshot(
        self, student_hash: str, snapshot_digest: str
    ) -> AcademicSnapshotRecord | None:
        """按唯一键取一条记录；不存在 → None。"""
        return self._repository.get_snapshot(student_hash, snapshot_digest)

    def resolve_student_snapshot(
        self, student_hash: str, snapshot_digest: str
    ) -> StudentDataSnapshot:
        """digest → StudentDataSnapshot（从历史 payload 确定性重建）。

        用于 Diff（只读，零重新计算）；记录不存在 → SnapshotNotFoundError。
        """
        record = self._repository.get_snapshot(student_hash, snapshot_digest)
        if record is None:
            raise SnapshotNotFoundError(
                f"快照不存在: student={student_hash} digest={snapshot_digest}"
            )
        try:
            return StudentDataSnapshot.from_dict(record.academic_snapshot)
        except (TypeError, ValueError) as e:
            raise InvalidSnapshotRecordError(
                "历史 payload 无法重建 StudentDataSnapshot"
            ) from e

    def history_count(self, student_hash: str) -> int:
        """该学生历史记录条数（确定性）。"""
        return self._repository.count(student_hash)

    # ── refresh（Step 5）：Source → Snapshot → History ───

    def refresh(
        self, student_hash: str, source: str | None = None
    ) -> dict:
        """显式刷新：获取新快照 → 与 latest 比较 → 变化才持久化。

        流程：
            student_hash → source registry（source 或默认）→
            StudentDataSource.get_snapshot() → 新 StudentDataSnapshot →
            与 latest.snapshot_digest 比较 → 相同：unchanged；不同：capture。

        返回（确定性字段 + lifecycle metadata）：
            {student_hash, source_name, status: "unchanged"|"captured",
             snapshot_digest, session_id, previous_digest, captured_at,
             seq, history_count}

        约束：
        - **不计算 GPA / Risk / Graduation / Planning**（派生哈希为空，
          由 Kernel composition 按需回填）；
        - 不自动重新规划 / 不通知 / 不选课（Read-only Academic Core）；
        - 学生不存在 / Source 不可用 → StudentSourceError 体系向上传播
          （不吞异常）；
        - captured_at 只作 metadata，不进 digest。
        """
        name = self._normalize_source_name(source)
        source_obj = self._registry.get(name)
        snapshot = source_obj.get_snapshot(student_hash)
        latest = self._repository.get_latest(student_hash)
        digest = snapshot.digest()
        previous_digest = latest.snapshot_digest if latest is not None else ""

        if latest is not None and latest.snapshot_digest == digest:
            return {
                "student_hash": snapshot.student_hash,
                "source_name": name,
                "status": "unchanged",
                "snapshot_digest": digest,
                "session_id": latest.session_id,
                "previous_digest": previous_digest,
                "captured_at": latest.captured_at,
                "seq": latest.seq,
                "history_count": self._repository.count(snapshot.student_hash),
            }

        record = self.capture(snapshot, source_name=name)
        return {
            "student_hash": snapshot.student_hash,
            "source_name": name,
            "status": "captured",
            "snapshot_digest": record.snapshot_digest,
            "session_id": record.session_id,
            "previous_digest": previous_digest,
            "captured_at": record.captured_at,
            "seq": record.seq,
            "history_count": self._repository.count(snapshot.student_hash),
        }

    # ── 内部 ─────────────────────────────────────────────

    def _normalize_source_name(self, source: str | None) -> str:
        """source 名称归一化；空 → registry 默认名（不新建注册表）。"""
        name = str(source or "").strip().lower()
        if not name:
            name = self._registry.default_name()
        return name


# ── 内部 helper ──────────────────────────────────────────


def _require_student_hash(snapshot: Any) -> str:
    value = getattr(snapshot, "student_hash", None)
    if not isinstance(value, str) or not value.strip():
        raise InvalidSnapshotRecordError("snapshot 缺少 student_hash 属性")
    return value.strip()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()
