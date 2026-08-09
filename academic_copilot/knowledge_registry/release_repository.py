"""KnowledgeReleaseRepository — 知识发布 SQLite 仓库（Commit 14 Step 3 / Commit 15）。

单表 releases：release_id 主键（确定性，同内容幂等覆盖）+ major/version/status
索引列。支持 add / get / list / list_by_major / latest / rollback / supersede /
stats。

只做发布记录的存取与状态流转；不修改任何产物内容，不参与任何毕业判定。
"""

from __future__ import annotations

import builtins
import json
import sqlite3
from pathlib import Path

from academic_copilot.knowledge_registry.release import (
    KnowledgeRelease,
    ReleaseStatus,
    release_from_dict,
)

_DEFAULT_DB = Path(__file__).resolve().parents[1] / "data" / "knowledge_release.sqlite"


class KnowledgeReleaseRepository:
    """releases 单表仓库。"""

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
                """CREATE TABLE IF NOT EXISTS releases (
                    release_id TEXT PRIMARY KEY,
                    major TEXT NOT NULL,
                    version TEXT NOT NULL,
                    status TEXT NOT NULL,
                    released_at TEXT NOT NULL,
                    release_json TEXT NOT NULL
                )"""
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_releases_major "
                "ON releases (major, version)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_releases_status "
                "ON releases (status)"
            )
            conn.commit()
        finally:
            conn.close()

    def add(self, release: KnowledgeRelease) -> None:
        """登记或覆盖一条发布（按 release_id；同内容重复发布幂等）。"""
        conn = self._connect()
        try:
            conn.execute(
                """INSERT INTO releases
                       (release_id, major, version, status, released_at, release_json)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(release_id) DO UPDATE SET
                       major = excluded.major,
                       version = excluded.version,
                       status = excluded.status,
                       released_at = excluded.released_at,
                       release_json = excluded.release_json""",
                (
                    release.release_id,
                    release.major,
                    release.version,
                    release.status.value,
                    release.released_at,
                    json.dumps(release.to_dict(), ensure_ascii=False),
                ),
            )
            conn.commit()
        finally:
            conn.close()

    def _release_from_row(self, row) -> KnowledgeRelease:
        """行 → 模型；status 以列为准（rollback 只更新列，json 内 status 同步覆盖）。"""
        data = json.loads(row[1])
        data["status"] = row[0]
        return release_from_dict(data)

    def get(self, release_id: str) -> KnowledgeRelease | None:
        """按发布标识读取；不存在返回 None。"""
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT status, release_json FROM releases WHERE release_id = ?",
                (release_id,),
            ).fetchone()
        finally:
            conn.close()
        if row is None:
            return None
        return self._release_from_row(row)

    def list(self) -> builtins.list[KnowledgeRelease]:
        """全部发布记录（按发布时间倒序，最新在前；同刻按 release_id 稳定）。"""
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT status, release_json FROM releases "
                "ORDER BY released_at DESC, release_id DESC"
            ).fetchall()
        finally:
            conn.close()
        return [self._release_from_row(r) for r in rows]

    def list_by_major(
        self, major: str, version: str | None = None
    ) -> builtins.list[KnowledgeRelease]:
        """按专业过滤（可选再加版本过滤），最新在前。"""
        conn = self._connect()
        try:
            if version is None:
                rows = conn.execute(
                    "SELECT status, release_json FROM releases WHERE major = ? "
                    "ORDER BY released_at DESC, release_id DESC",
                    (major,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT status, release_json FROM releases "
                    "WHERE major = ? AND version = ? "
                    "ORDER BY released_at DESC, release_id DESC",
                    (major, version),
                ).fetchall()
        finally:
            conn.close()
        return [self._release_from_row(r) for r in rows]

    def latest(
        self, major: str | None = None, version: str | None = None
    ) -> KnowledgeRelease | None:
        """当前生效发布（status=RELEASED 中最新一条；可选按 major/version 过滤）。

        已回滚（ROLLED_BACK）的发布不参与。
        """
        conn = self._connect()
        try:
            if major is not None and version is not None:
                row = conn.execute(
                    "SELECT status, release_json FROM releases "
                    "WHERE status = ? AND major = ? AND version = ? "
                    "ORDER BY released_at DESC, release_id DESC LIMIT 1",
                    (ReleaseStatus.RELEASED.value, major, version),
                ).fetchone()
            elif major is not None:
                row = conn.execute(
                    "SELECT status, release_json FROM releases "
                    "WHERE status = ? AND major = ? "
                    "ORDER BY released_at DESC, release_id DESC LIMIT 1",
                    (ReleaseStatus.RELEASED.value, major),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT status, release_json FROM releases "
                    "WHERE status = ? "
                    "ORDER BY released_at DESC, release_id DESC LIMIT 1",
                    (ReleaseStatus.RELEASED.value,),
                ).fetchone()
        finally:
            conn.close()
        if row is None:
            return None
        return self._release_from_row(row)

    def rollback(self, release_id: str) -> bool:
        """状态流转 RELEASED → ROLLED_BACK；返回是否确有更新。"""
        conn = self._connect()
        try:
            cur = conn.execute(
                "UPDATE releases SET status = ? WHERE release_id = ? AND status = ?",
                (
                    ReleaseStatus.ROLLED_BACK.value,
                    release_id,
                    ReleaseStatus.RELEASED.value,
                ),
            )
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()

    def supersede(self, release_id: str) -> bool:
        """状态流转 RELEASED → SUPERSEDED（Commit 15 Step 3）；返回是否确有更新。

        只替代生效中的发布（SUPERSEDED / ROLLED_BACK 的记录不受影响）。
        """
        conn = self._connect()
        try:
            cur = conn.execute(
                "UPDATE releases SET status = ? WHERE release_id = ? AND status = ?",
                (
                    ReleaseStatus.SUPERSEDED.value,
                    release_id,
                    ReleaseStatus.RELEASED.value,
                ),
            )
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()

    def stats(self) -> dict:
        """发布统计：{total_releases, by_status, by_major}。"""
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT major, status, COUNT(*) FROM releases GROUP BY major, status"
            ).fetchall()
        finally:
            conn.close()
        by_status: dict[str, int] = {}
        by_major: dict[str, int] = {}
        for major, status, count in rows:
            by_status[status] = by_status.get(status, 0) + count
            by_major[major] = by_major.get(major, 0) + count
        return {
            "total_releases": sum(by_status.values()),
            "by_status": by_status,
            "by_major": by_major,
        }
