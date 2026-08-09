"""EvaluationRepository — Golden Dataset SQLite 仓库（Commit 11 Step 2）。

单表 golden_cases：case_id 主键 + comparison_status 索引列
（stats 按 MATCH/DIFFERENT/PENDING 计数，agreement_rate = MATCH/(MATCH+DIFFERENT)）。

add() 按 case_id 幂等覆盖（case_id 确定性 → 重复导入同一学生不产生重复样本）。

只做存取与统计；不参与任何毕业判定。
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import List

from academic_copilot.evaluation.model import GoldenStudentCase, case_from_dict
from academic_copilot.reconciliation.model import ComparisonStatus

_DEFAULT_DB = Path(__file__).resolve().parents[1] / "data" / "golden_cases.sqlite"


class EvaluationRepository:
    """golden_cases 单表仓库。"""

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
                """CREATE TABLE IF NOT EXISTS golden_cases (
                    case_id TEXT PRIMARY KEY,
                    comparison_status TEXT NOT NULL,
                    case_json TEXT NOT NULL
                )"""
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_golden_cases_status "
                "ON golden_cases (comparison_status)"
            )
            conn.commit()
        finally:
            conn.close()

    def add(self, case: GoldenStudentCase) -> None:
        """保存或覆盖一条黄金样本（按 case_id；重复导入幂等）。"""
        conn = self._connect()
        try:
            conn.execute(
                """INSERT INTO golden_cases
                       (case_id, comparison_status, case_json)
                   VALUES (?, ?, ?)
                   ON CONFLICT(case_id) DO UPDATE SET
                       comparison_status = excluded.comparison_status,
                       case_json = excluded.case_json""",
                (
                    case.case_id,
                    case.comparison_status.value,
                    json.dumps(case.to_dict(), ensure_ascii=False),
                ),
            )
            conn.commit()
        finally:
            conn.close()

    def get(self, case_id: str) -> GoldenStudentCase | None:
        """按样本标识读取；不存在返回 None。"""
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT case_json FROM golden_cases WHERE case_id = ?",
                (case_id,),
            ).fetchone()
        finally:
            conn.close()
        if row is None:
            return None
        return case_from_dict(json.loads(row[0]))

    def list(self) -> List[GoldenStudentCase]:
        """全部黄金样本（stats / evaluate 数据源）。"""
        conn = self._connect()
        try:
            rows = conn.execute("SELECT case_json FROM golden_cases ORDER BY case_id").fetchall()
        finally:
            conn.close()
        return [case_from_dict(json.loads(r[0])) for r in rows]

    def list_by_status(self, status: str | ComparisonStatus) -> List[GoldenStudentCase]:
        """按对账结论过滤（MATCH / DIFFERENT / PENDING）。"""
        if isinstance(status, ComparisonStatus):
            status = status.value
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT case_json FROM golden_cases WHERE comparison_status = ? ORDER BY case_id",
                (str(status),),
            ).fetchall()
        finally:
            conn.close()
        return [case_from_dict(json.loads(r[0])) for r in rows]

    def delete(self, case_id: str) -> bool:
        """删除一条样本；返回是否确有删除（不存在返回 False）。"""
        conn = self._connect()
        try:
            cur = conn.execute("DELETE FROM golden_cases WHERE case_id = ?", (case_id,))
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()

    def stats(self) -> dict:
        """数据集统计：{total_cases, match_count, different_count, pending_count,
        accuracy_rate}。

        accuracy_rate = MATCH / (MATCH + DIFFERENT)（PENDING 未定案不进分母；
        无定案样本时返回 None）。
        """
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT comparison_status, COUNT(*) FROM golden_cases GROUP BY comparison_status"
            ).fetchall()
        finally:
            conn.close()
        counts = {str(status): count for status, count in rows}
        match_count = counts.get(ComparisonStatus.MATCH.value, 0)
        different_count = counts.get(ComparisonStatus.DIFFERENT.value, 0)
        resolved = match_count + different_count
        return {
            "total_cases": sum(counts.values()),
            "match_count": match_count,
            "different_count": different_count,
            "pending_count": counts.get(ComparisonStatus.PENDING.value, 0),
            "accuracy_rate": (round(match_count / resolved, 4) if resolved else None),
        }
