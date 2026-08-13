"""ImmutableSnapshotRepository — 不可变 Snapshot 历史存储（Commit 38）。

专用 SQLite（**默认 data/academic_snapshots.sqlite**，绝不触碰
knowledge_registry / knowledge_release / knowledge_audit /
student_state 等任何既有治理 / 缓存库）：

    一个 student_hash 可以有 N 个 snapshots：
        student_hash
            ├── snapshot A（seq 1）
            ├── snapshot B（seq 2）
            └── snapshot C（seq 3）

语义：
- **append-only**：只有 add()，无 update / delete（类上根本没有这两个
  方法——架构测试断言）；
- **幂等去重**：唯一键 (student_hash, snapshot_digest)——同 digest 重复
  add 不产生第二条记录，返回既有记录（INSERT OR IGNORE + 回读）；
- **capture order**：seq INTEGER PRIMARY KEY AUTOINCREMENT（单调递增，
  永不回收——本库永不删除）是唯一排序依据；`captured_at` 只是 metadata，
  **绝不参与排序 / 任何 hash**；
- **可重复查询**：history / latest 按 seq 排序，任意次数调用结果一致；
- 快照内容存 canonical JSON（StudentDataSnapshot.to_dict()，已 PII-free）；
  派生哈希（profile_hash 等）为空串或 64-hex，本层**不计算**
  GPA / Risk / Graduation / Planning。

SQL 全部为**字面量常量**（字段名是编译期常量，值一律 `?` 参数化绑定）：
无运行时字符串拼接 → 无注入面（ruff S608 零告警）。

只读业务边界：本模块不 import acquisition / webui / mcp / Academic Core；
只依赖 stdlib + 本包 model / errors。零网络、零 PII。
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from academic_copilot.snapshot_history.errors import (
    InvalidSnapshotRecordError,
)
from academic_copilot.snapshot_history.model import AcademicSnapshotRecord

__all__ = ["DEFAULT_SNAPSHOT_DB", "ImmutableSnapshotRepository"]

# 默认快照历史库（与既有仓库同约定：academic_copilot/data/<name>.sqlite）
DEFAULT_SNAPSHOT_DB = (
    Path(__file__).resolve().parents[1] / "data" / "academic_snapshots.sqlite"
)

# 全字面量 SQL（无 f-string / join 拼接；参数一律 ? 绑定）
_INSERT_SQL = (
    "INSERT OR IGNORE INTO academic_snapshots "
    "(student_hash, source_name, snapshot_digest, session_id, captured_at, "
    "academic_snapshot, profile_hash, context_hash, plan_hash, "
    "explanation_hash, dashboard_hash) "
    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
)
_SELECT_BY_SEQ = (
    "SELECT seq, student_hash, source_name, snapshot_digest, session_id, "
    "captured_at, academic_snapshot, profile_hash, context_hash, plan_hash, "
    "explanation_hash, dashboard_hash FROM academic_snapshots WHERE seq = ?"
)
_SELECT_BY_KEY = (
    "SELECT seq, student_hash, source_name, snapshot_digest, session_id, "
    "captured_at, academic_snapshot, profile_hash, context_hash, plan_hash, "
    "explanation_hash, dashboard_hash FROM academic_snapshots "
    "WHERE student_hash = ? AND snapshot_digest = ?"
)
_SELECT_LATEST = (
    "SELECT seq, student_hash, source_name, snapshot_digest, session_id, "
    "captured_at, academic_snapshot, profile_hash, context_hash, plan_hash, "
    "explanation_hash, dashboard_hash FROM academic_snapshots "
    "WHERE student_hash = ? ORDER BY seq DESC LIMIT 1"
)
_SELECT_HISTORY = (
    "SELECT seq, student_hash, source_name, snapshot_digest, session_id, "
    "captured_at, academic_snapshot, profile_hash, context_hash, plan_hash, "
    "explanation_hash, dashboard_hash FROM academic_snapshots "
    "WHERE student_hash = ? ORDER BY seq ASC"
)
_SELECT_BEFORE = (
    "SELECT seq, student_hash, source_name, snapshot_digest, session_id, "
    "captured_at, academic_snapshot, profile_hash, context_hash, plan_hash, "
    "explanation_hash, dashboard_hash FROM academic_snapshots "
    "WHERE student_hash = ? AND seq < ? ORDER BY seq DESC LIMIT 1"
)


class ImmutableSnapshotRepository:
    """append-only 快照历史仓库（student_hash → N 条不可变记录）。

    - add(record)：幂等插入；(student_hash, snapshot_digest) 已存在 →
      返回既有记录（不重复插入、不覆盖）；
    - get_latest / get_snapshot / get_history / count：只读查询，
      全部按 seq（capture order）确定性排序；
    - **没有 update / delete**：历史不可变（append-only 架构测试断言）。
    """

    def __init__(self, db_path: str | Path | None = None):
        self._db_path = str(
            db_path if db_path is not None else DEFAULT_SNAPSHOT_DB
        )
        Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @property
    def db_path(self) -> str:
        return self._db_path

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self._db_path)

    def _init_schema(self) -> None:
        conn = self._connect()
        try:
            conn.execute(
                """CREATE TABLE IF NOT EXISTS academic_snapshots (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    student_hash TEXT NOT NULL,
                    source_name TEXT NOT NULL,
                    snapshot_digest TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    captured_at TEXT NOT NULL DEFAULT '',
                    academic_snapshot TEXT NOT NULL,
                    profile_hash TEXT NOT NULL DEFAULT '',
                    context_hash TEXT NOT NULL DEFAULT '',
                    plan_hash TEXT NOT NULL DEFAULT '',
                    explanation_hash TEXT NOT NULL DEFAULT '',
                    dashboard_hash TEXT NOT NULL DEFAULT '',
                    UNIQUE(student_hash, snapshot_digest)
                )"""
            )
            conn.commit()
        finally:
            conn.close()

    # ── 写入（仅 add；append-only）────────────────────────

    def add(self, record: AcademicSnapshotRecord) -> tuple[AcademicSnapshotRecord, bool]:
        """幂等插入一条历史记录。

        - 返回 (持久化记录, inserted)；inserted=True 表示新写入，
          False 表示 (student_hash, snapshot_digest) 已存在（幂等命中）；
        - 已存在时**不覆盖、不更新**——返回既有记录（不可变语义）；
        - 永不删除 / 永不修改：重复 digest 不产生第二条记录。
        """
        if not isinstance(record, AcademicSnapshotRecord):
            raise InvalidSnapshotRecordError(
                "add 只接受 AcademicSnapshotRecord 实例"
            )
        conn = self._connect()
        try:
            cur = conn.execute(_INSERT_SQL, _record_values(record))
            conn.commit()
            if cur.rowcount == 1:
                row = conn.execute(
                    _SELECT_BY_SEQ, (cur.lastrowid,)
                ).fetchone()
                return _row_to_record(row), True
            row = conn.execute(
                _SELECT_BY_KEY, (record.student_hash, record.snapshot_digest)
            ).fetchone()
            return _row_to_record(row), False
        finally:
            conn.close()

    # ── 只读查询（全部按 capture order = seq）────────────

    def exists(self, student_hash: str, snapshot_digest: str) -> bool:
        """唯一键是否存在（确定性）。"""
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT 1 FROM academic_snapshots "
                "WHERE student_hash = ? AND snapshot_digest = ?",
                (student_hash, snapshot_digest),
            ).fetchone()
        finally:
            conn.close()
        return row is not None

    def get_snapshot(
        self, student_hash: str, snapshot_digest: str
    ) -> AcademicSnapshotRecord | None:
        """按唯一键取一条记录；不存在 → None。"""
        conn = self._connect()
        try:
            row = conn.execute(
                _SELECT_BY_KEY, (student_hash, snapshot_digest)
            ).fetchone()
        finally:
            conn.close()
        return _row_to_record(row) if row is not None else None

    def get_latest(self, student_hash: str) -> AcademicSnapshotRecord | None:
        """该学生最近一次捕获（capture order 最后一条）；无记录 → None。"""
        conn = self._connect()
        try:
            row = conn.execute(_SELECT_LATEST, (student_hash,)).fetchone()
        finally:
            conn.close()
        return _row_to_record(row) if row is not None else None

    def get_history(self, student_hash: str) -> list[AcademicSnapshotRecord]:
        """该学生全部历史（capture order ASC，可重复查询）。"""
        conn = self._connect()
        try:
            rows = conn.execute(
                _SELECT_HISTORY, (student_hash,)
            ).fetchall()
        finally:
            conn.close()
        return [_row_to_record(row) for row in rows]

    def get_history_before(
        self, student_hash: str, seq: int
    ) -> AcademicSnapshotRecord | None:
        """capture order 中严格早于 seq 的最后一条（diff 前向解析用）。

        - 返回 seq' < seq 且最大的记录（即 before_digest 缺省时的
          「上一次快照」）；无更早记录 → None。
        """
        conn = self._connect()
        try:
            row = conn.execute(
                _SELECT_BEFORE, (student_hash, seq)
            ).fetchone()
        finally:
            conn.close()
        return _row_to_record(row) if row is not None else None

    def count(self, student_hash: str) -> int:
        """该学生历史记录条数（确定性）。"""
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT COUNT(*) FROM academic_snapshots "
                "WHERE student_hash = ?",
                (student_hash,),
            ).fetchone()
        finally:
            conn.close()
        return int(row[0]) if row else 0


# ── 内部：行 ↔ 记录映射 ─────────────────────────────────


def _record_values(record: AcademicSnapshotRecord) -> tuple:
    """记录 → 持久化元组（captured_at None → ''；snapshot 存 canonical JSON）。"""
    return (
        record.student_hash,
        record.source_name,
        record.snapshot_digest,
        record.session_id,
        record.captured_at or "",
        json.dumps(record.academic_snapshot, sort_keys=True, ensure_ascii=False),
        record.profile_hash,
        record.context_hash,
        record.plan_hash,
        record.explanation_hash,
        record.dashboard_hash,
    )


def _row_to_record(row: Any) -> AcademicSnapshotRecord:
    """SQLite 行 → AcademicSnapshotRecord（seq 回填为 metadata）。"""
    seq = int(row[0])
    rest = {
        "student_hash": row[1],
        "source_name": row[2],
        "snapshot_digest": row[3],
        "session_id": row[4],
        "captured_at": row[5],
        "academic_snapshot": row[6],
        "profile_hash": row[7],
        "context_hash": row[8],
        "plan_hash": row[9],
        "explanation_hash": row[10],
        "dashboard_hash": row[11],
    }
    captured_at = rest["captured_at"] or None
    try:
        payload = json.loads(rest["academic_snapshot"])
    except json.JSONDecodeError as e:
        raise InvalidSnapshotRecordError(
            "历史记录 academic_snapshot 损坏（非 JSON）"
        ) from e
    if not isinstance(payload, dict):
        raise InvalidSnapshotRecordError(
            "历史记录 academic_snapshot 损坏（非对象）"
        )
    return AcademicSnapshotRecord(
        student_hash=rest["student_hash"],
        source_name=rest["source_name"],
        snapshot_digest=rest["snapshot_digest"],
        session_id=rest["session_id"],
        captured_at=captured_at,
        academic_snapshot=payload,
        profile_hash=rest["profile_hash"],
        context_hash=rest["context_hash"],
        plan_hash=rest["plan_hash"],
        explanation_hash=rest["explanation_hash"],
        dashboard_hash=rest["dashboard_hash"],
        seq=seq,
    )
