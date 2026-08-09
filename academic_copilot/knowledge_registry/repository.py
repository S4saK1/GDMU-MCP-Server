"""KnowledgeRegistryRepository — 知识资产 SQLite 仓库（Commit 13 Step 2）。

单表 artifacts：artifact_id 主键（确定性，同输入幂等覆盖）+ status 索引列。
支持 add / get / list / list_by_major / list_by_status。

只做登记与查询；不修改产物内容，不参与任何毕业判定。
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import List

from academic_copilot.knowledge_registry.model import (
    ArtifactStatus,
    KnowledgeArtifact,
    artifact_from_dict,
)

_DEFAULT_DB = Path(__file__).resolve().parents[1] / "data" / "knowledge_registry.sqlite"


class KnowledgeRegistryRepository:
    """artifacts 单表仓库。"""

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
                """CREATE TABLE IF NOT EXISTS artifacts (
                    artifact_id TEXT PRIMARY KEY,
                    major TEXT NOT NULL,
                    version TEXT NOT NULL,
                    artifact_type TEXT NOT NULL,
                    status TEXT NOT NULL,
                    artifact_json TEXT NOT NULL
                )"""
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_artifacts_major "
                "ON artifacts (major, version)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_artifacts_status "
                "ON artifacts (status)"
            )
            conn.commit()
        finally:
            conn.close()

    def add(self, artifact: KnowledgeArtifact) -> None:
        """登记或覆盖一条资产（按 artifact_id；重复登记幂等）。"""
        conn = self._connect()
        try:
            conn.execute(
                """INSERT INTO artifacts
                       (artifact_id, major, version, artifact_type, status, artifact_json)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(artifact_id) DO UPDATE SET
                       major = excluded.major,
                       version = excluded.version,
                       artifact_type = excluded.artifact_type,
                       status = excluded.status,
                       artifact_json = excluded.artifact_json""",
                (
                    artifact.artifact_id,
                    artifact.major,
                    artifact.version,
                    artifact.artifact_type.value,
                    artifact.status.value,
                    json.dumps(artifact.to_dict(), ensure_ascii=False),
                ),
            )
            conn.commit()
        finally:
            conn.close()

    def get(self, artifact_id: str) -> KnowledgeArtifact | None:
        """按标识读取；不存在返回 None。"""
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT artifact_json FROM artifacts WHERE artifact_id = ?",
                (artifact_id,),
            ).fetchone()
        finally:
            conn.close()
        if row is None:
            return None
        return artifact_from_dict(json.loads(row[0]))

    def list(self) -> List[KnowledgeArtifact]:
        """全部资产（按 artifact_id 排序，确定性）。"""
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT artifact_json FROM artifacts ORDER BY artifact_id"
            ).fetchall()
        finally:
            conn.close()
        return [artifact_from_dict(json.loads(r[0])) for r in rows]

    def list_by_major(self, major: str, version: str | None = None) -> List[KnowledgeArtifact]:
        """按专业过滤（可选再加版本过滤）。"""
        conn = self._connect()
        try:
            if version is None:
                rows = conn.execute(
                    "SELECT artifact_json FROM artifacts WHERE major = ? ORDER BY artifact_id",
                    (major,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT artifact_json FROM artifacts WHERE major = ? AND version = ? "
                    "ORDER BY artifact_id",
                    (major, version),
                ).fetchall()
        finally:
            conn.close()
        return [artifact_from_dict(json.loads(r[0])) for r in rows]

    def list_by_status(self, status: str | ArtifactStatus) -> List[KnowledgeArtifact]:
        """按生命周期状态过滤。"""
        if isinstance(status, ArtifactStatus):
            status = status.value
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT artifact_json FROM artifacts WHERE status = ? ORDER BY artifact_id",
                (str(status),),
            ).fetchall()
        finally:
            conn.close()
        return [artifact_from_dict(json.loads(r[0])) for r in rows]

    def update_status(self, artifact_id: str, status: str | ArtifactStatus) -> bool:
        """状态流转（人工流程调用）；返回是否确有更新。

        status 列与 artifact_json 同步更新（get/list 读 JSON 状态不滞后），
        保证 list_by_major / get 返回的 status 始终与列一致（Commit 14 Step 4
        发布校验依赖审批状态，必须读得到 APPROVED）。
        """
        if isinstance(status, ArtifactStatus):
            status = status.value
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT artifact_json FROM artifacts WHERE artifact_id = ?",
                (artifact_id,),
            ).fetchone()
            if row is None:
                return False
            data = json.loads(row[0])
            data["status"] = str(status)
            cur = conn.execute(
                "UPDATE artifacts SET status = ?, artifact_json = ? WHERE artifact_id = ?",
                (str(status), json.dumps(data, ensure_ascii=False), artifact_id),
            )
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()

    def stats(self) -> dict:
        """注册表统计：{total_artifacts, by_status, by_type}。"""
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT artifact_type, status, COUNT(*) FROM artifacts "
                "GROUP BY artifact_type, status"
            ).fetchall()
        finally:
            conn.close()
        by_status: dict[str, int] = {}
        by_type: dict[str, int] = {}
        for atype, status, count in rows:
            by_status[status] = by_status.get(status, 0) + count
            by_type[atype] = by_type.get(atype, 0) + count
        return {
            "total_artifacts": sum(by_status.values()),
            "by_status": by_status,
            "by_type": by_type,
        }
