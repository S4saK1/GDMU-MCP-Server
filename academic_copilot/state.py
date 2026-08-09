"""Student state cache — SQLite 单表（无 TTL / 无事件 / 无历史版本）。

缓存 student_hash → profile 快照 + 最近一次 CopilotResponse（response_json）。
response_json 命中后 get_status 直接返回，**跳过 ADE pipeline 与教务抓取**。
刷新由调用方显式 `refresh=True` 控制。
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

_DEFAULT_DB = Path(__file__).resolve().parent / "data" / "student_state.sqlite"


@dataclass(frozen=True)
class StudentState:
    """一行 student_state 的映射对象。"""

    student_hash: str
    profile_json: str
    context_hash: str
    snapshot_id: str
    updated_at: str
    response_json: str = ""


class StateRepository:
    """student_state 单表仓库。"""

    def __init__(self, db_path: str | Path | None = None):
        self._db_path = str(db_path) if db_path is not None else str(_DEFAULT_DB)
        Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self._db_path)

    def _init_schema(self) -> None:
        conn = self._connect()
        try:
            conn.execute(
                """CREATE TABLE IF NOT EXISTS student_state (
                    student_hash TEXT PRIMARY KEY,
                    profile_json TEXT NOT NULL,
                    context_hash TEXT NOT NULL,
                    snapshot_id TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    response_json TEXT NOT NULL DEFAULT ''
                )"""
            )
            # 迁移：旧库无 response_json 列（v0.1.0 → v0.1.1）
            columns = {
                row[1]
                for row in conn.execute(
                    "PRAGMA table_info(student_state)"
                ).fetchall()
            }
            if "response_json" not in columns:
                conn.execute(
                    "ALTER TABLE student_state "
                    "ADD COLUMN response_json TEXT NOT NULL DEFAULT ''"
                )
            conn.commit()
        finally:
            conn.close()

    def get(self, student_hash: str) -> StudentState | None:
        """读取缓存；不存在返回 None。"""
        conn = self._connect()
        try:
            row = conn.execute(
                """SELECT student_hash, profile_json, context_hash,
                          snapshot_id, updated_at, response_json
                   FROM student_state WHERE student_hash = ?""",
                (student_hash,),
            ).fetchone()
        finally:
            conn.close()
        if row is None:
            return None
        return StudentState(*row)

    def upsert(self, state: StudentState) -> None:
        """保存或覆盖缓存（按 student_hash）。"""
        conn = self._connect()
        try:
            conn.execute(
                """INSERT INTO student_state
                       (student_hash, profile_json, context_hash, snapshot_id,
                        updated_at, response_json)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(student_hash) DO UPDATE SET
                       profile_json = excluded.profile_json,
                       context_hash = excluded.context_hash,
                       snapshot_id = excluded.snapshot_id,
                       updated_at = excluded.updated_at,
                       response_json = excluded.response_json""",
                (
                    state.student_hash,
                    state.profile_json,
                    state.context_hash,
                    state.snapshot_id,
                    state.updated_at,
                    state.response_json,
                ),
            )
            conn.commit()
        finally:
            conn.close()

    def delete(self, student_hash: str) -> None:
        """删除缓存。"""
        conn = self._connect()
        try:
            conn.execute(
                "DELETE FROM student_state WHERE student_hash = ?", (student_hash,)
            )
            conn.commit()
        finally:
            conn.close()
