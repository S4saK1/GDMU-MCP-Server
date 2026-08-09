"""ReconciliationRepository — 对账记录 SQLite 仓库（Commit 10 Step 3 支撑）。

单表 graduation_audit_records：student_hash 主键 + comparison_status 索引列
（golden dataset 收集时可按 MATCH/DIFFERENT 过滤，见 docs/GRADUATION_RECONCILIATION.md）。

只做存取；不参与任何毕业判定。
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from .model import ComparisonStatus, GraduationAuditRecord, record_from_dict

_DEFAULT_DB = Path(__file__).resolve().parents[1] / "data" / "reconciliation.sqlite"


class ReconciliationRepository:
    """graduation_audit_records 单表仓库。"""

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
                """CREATE TABLE IF NOT EXISTS graduation_audit_records (
                    student_hash TEXT PRIMARY KEY,
                    comparison_status TEXT NOT NULL,
                    record_json TEXT NOT NULL
                )"""
            )
            conn.commit()
        finally:
            conn.close()

    def get(self, student_hash: str) -> GraduationAuditRecord | None:
        """读取对账记录；不存在返回 None。"""
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT record_json FROM graduation_audit_records "
                "WHERE student_hash = ?",
                (student_hash,),
            ).fetchone()
        finally:
            conn.close()
        if row is None:
            return None
        return record_from_dict(json.loads(row[0]))

    def upsert(self, record: GraduationAuditRecord) -> None:
        """保存或覆盖对账记录（按 student_hash）。"""
        conn = self._connect()
        try:
            conn.execute(
                """INSERT INTO graduation_audit_records
                       (student_hash, comparison_status, record_json)
                   VALUES (?, ?, ?)
                   ON CONFLICT(student_hash) DO UPDATE SET
                       comparison_status = excluded.comparison_status,
                       record_json = excluded.record_json""",
                (
                    record.student_hash,
                    record.comparison_status.value,
                    json.dumps(record.to_dict(), ensure_ascii=False),
                ),
            )
            conn.commit()
        finally:
            conn.close()

    def list_by_status(
        self, status: str | ComparisonStatus
    ) -> list[GraduationAuditRecord]:
        """golden dataset 收集：按对账结论过滤（MATCH/DIFFERENT/PENDING）。"""
        if isinstance(status, ComparisonStatus):
            status = status.value
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT record_json FROM graduation_audit_records "
                "WHERE comparison_status = ?",
                (str(status),),
            ).fetchall()
        finally:
            conn.close()
        return [record_from_dict(json.loads(r[0])) for r in rows]

    def all(self) -> list[GraduationAuditRecord]:
        """全部对账记录（记录数统计）。"""
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT record_json FROM graduation_audit_records"
            ).fetchall()
        finally:
            conn.close()
        return [record_from_dict(json.loads(r[0])) for r in rows]
