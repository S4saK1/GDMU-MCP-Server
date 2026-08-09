"""AuditRepository — 知识审计 SQLite 仓库（Commit 18 Step 4）。

单表 audit_events：**只追加（append-only）**——add() 恒 INSERT，**禁止
update / delete**（审计是不可变日志，历史不可改写；本仓库不提供任何
update/delete 方法）。

- event_id 确定性但**不唯一**：同一事件多次发生 → 相同 event_id 的多条记录
  （内容指纹相同，每次发生各自保留；get() 返回最近一条）；
- 查询：get / list（可选过滤）/ list_by_release / list_by_type / stats；
- 排序：created_at ASC（日志按发生顺序回放），同刻按插入序（rowid）稳定。

只做审计事件的存取与统计；不参与任何毕业判定，不影响 Gate / Accuracy / Release。
"""

from __future__ import annotations

import builtins
import json
import sqlite3
from pathlib import Path

from academic_copilot.knowledge_audit.model import (
    AuditEvent,
    AuditEventType,
    event_from_dict,
)

_DEFAULT_DB = Path(__file__).resolve().parents[1] / "data" / "knowledge_audit.sqlite"


class AuditRepository:
    """audit_events 单表仓库（不可变追加日志）。"""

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
                """CREATE TABLE IF NOT EXISTS audit_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    major TEXT NOT NULL,
                    version TEXT NOT NULL,
                    release_id TEXT NOT NULL,
                    gate_hash TEXT NOT NULL,
                    success INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    event_json TEXT NOT NULL
                )"""
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_audit_events_type "
                "ON audit_events (event_type)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_audit_events_release "
                "ON audit_events (release_id)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_audit_events_major "
                "ON audit_events (major, version)"
            )
            conn.commit()
        finally:
            conn.close()

    # ── 写（只追加）──────────────────────────────────────

    def add(self, event: AuditEvent) -> None:
        """追加一条审计事件（恒 INSERT；同 event_id 重复发生 → 多条记录）。"""
        conn = self._connect()
        try:
            conn.execute(
                """INSERT INTO audit_events
                       (event_id, event_type, major, version, release_id,
                        gate_hash, success, created_at, event_json)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    event.event_id,
                    event.event_type.value,
                    event.major,
                    event.version,
                    event.release_id,
                    event.gate_hash,
                    1 if event.success else 0,
                    event.created_at,
                    json.dumps(event.to_dict(), ensure_ascii=False),
                ),
            )
            conn.commit()
        finally:
            conn.close()

    # ── 读 ───────────────────────────────────────────────

    def get(self, event_id: str) -> AuditEvent | None:
        """按事件标识读取（同 event_id 多条 → 返回最近一条）；不存在返回 None。"""
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT event_json FROM audit_events WHERE event_id = ? "
                "ORDER BY id DESC LIMIT 1",
                (event_id,),
            ).fetchone()
        finally:
            conn.close()
        if row is None:
            return None
        return event_from_dict(json.loads(row[0]))

    def list(
        self,
        major: str = "",
        version: str = "",
        release_id: str = "",
        event_type: str | AuditEventType | None = None,
        limit: int = 0,
    ) -> builtins.list[AuditEvent]:
        """审计事件（日志顺序：created_at ASC，同刻按插入序）。

        可选按 major / version / release_id / event_type 过滤；limit>0 时
        截断为最近 limit 条（在过滤结果内按时间倒序取尾再回正序）。
        """
        where, params = [], []
        if major:
            where.append("major = ?")
            params.append(major)
        if version:
            where.append("version = ?")
            params.append(version)
        if release_id:
            where.append("release_id = ?")
            params.append(release_id)
        if event_type:
            where.append("event_type = ?")
            params.append(
                event_type.value if isinstance(event_type, AuditEventType) else str(event_type)
            )
        clause = f"WHERE {' AND '.join(where)}" if where else ""
        conn = self._connect()
        try:
            if limit > 0:
                # WHERE 由固定片段拼接，值全部参数化（?），无注入面
                rows = conn.execute(
                    f"SELECT event_json FROM audit_events {clause} "  # noqa: S608
                    "ORDER BY created_at DESC, id DESC LIMIT ?",
                    (*params, limit),
                ).fetchall()
                rows = list(reversed(rows))
            else:
                rows = conn.execute(
                    f"SELECT event_json FROM audit_events {clause} "  # noqa: S608
                    "ORDER BY created_at ASC, id ASC",
                    tuple(params),
                ).fetchall()
        finally:
            conn.close()
        return [event_from_dict(json.loads(r[0])) for r in rows]

    def list_by_release(self, release_id: str) -> builtins.list[AuditEvent]:
        """按发布标识过滤（该发布相关的全部事件，日志顺序）。"""
        return self.list(release_id=release_id)

    def list_by_major_version(
        self, major: str, version: str
    ) -> builtins.list[AuditEvent]:
        """按专业 + 版本过滤（该专业该版本的全部事件，日志顺序）。

        Commit 22 Step 4：Provenance 聚合按 major:version 定位事件流；
        与 list_by_release / list_by_type 同风格（薄封装，复用 list 的参数化
        过滤，无独立 SQL）。
        """
        return self.list(major=major, version=version)

    def list_by_type(
        self, event_type: str | AuditEventType
    ) -> builtins.list[AuditEvent]:
        """按事件类型过滤（如 GATE_CHECK / ACCURACY_EVALUATION）。"""
        return self.list(event_type=event_type)

    def stats(self) -> dict:
        """审计统计：{total_events, by_type, by_success, by_major}。"""
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT event_type, major, success, COUNT(*) FROM audit_events "
                "GROUP BY event_type, major, success"
            ).fetchall()
        finally:
            conn.close()
        by_type: dict[str, int] = {}
        by_success = {"success": 0, "failure": 0}
        by_major: dict[str, int] = {}
        for event_type, major, success, count in rows:
            by_type[event_type] = by_type.get(event_type, 0) + count
            key = "success" if success else "failure"
            by_success[key] = by_success.get(key, 0) + count
            by_major[major] = by_major.get(major, 0) + count
        return {
            "total_events": sum(by_type.values()),
            "by_type": dict(sorted(by_type.items())),
            "by_success": by_success,
            "by_major": dict(sorted(by_major.items())),
        }
