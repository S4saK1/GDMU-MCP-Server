"""
Step 3: Repository — ADE Knowledge Repository (DDD)

KnowledgeRepository is the SINGLE database entry point for all ADE modules.
Returns ProgramContext (frozen domain object), not dict/sqlite.Row/ORM.

Rule Engine / Matcher / Audit MUST use this interface.
Direct sqlite3 access by any other module = architecture violation.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional, Protocol

from .sqlite import get_connection


# ═══════════════════════════════════════════════
# ProgramContext — frozen domain object
# ═══════════════════════════════════════════════

@dataclass(frozen=True)
class ProgramContext:
    """Complete domain view of a TrainingProgram for Rule Engine consumption.

    Aggregates all 6 projection tables into a single read-only object.
    Rule Engine never sees SQLite tables directly.
    """

    program_id: str
    identity_key: str
    school_code: str
    major_name: str
    grade: str
    college_name: Optional[str]
    effective_year: str

    # TrainingProgram index
    total_credits: float
    course_count: int
    module_count: int
    status: str

    # Schema versions
    data_schema: str
    compiler_schema: str
    rule_schema: str

    # Artifact
    artifact_id: str
    artifact_sha256: str
    source_file: str
    compiled_json_path: str

    # Quality
    kqa_score: Optional[int]
    quality_status: Optional[str]
    confidence_level: Optional[str]

    # Promotion
    promotion_status: Optional[str]
    promotion_gate: Optional[str]
    promotion_policy: Optional[str]

    @property
    def is_auditable(self) -> bool:
        """Can this program be used by Audit Engine?"""
        return self.quality_status in ("READY",) and self.promotion_status in (
            "PROMOTED", "RULE_ENGINE_READY"
        )

    @property
    def display_name(self) -> str:
        return f"{self.major_name} ({self.grade}级)"

    def to_summary(self) -> dict:
        """Compact summary for list queries."""
        return {
            "program_id": self.program_id,
            "major": self.major_name,
            "grade": self.grade,
            "school": self.school_code,
            "status": self.status,
            "quality": self.quality_status,
            "credits": self.total_credits,
            "courses": self.course_count,
        }


# ═══════════════════════════════════════════════
# Repository Interface (Protocol for future swap)
# ═══════════════════════════════════════════════

class KnowledgeRepositoryProtocol(Protocol):
    """Protocol for KnowledgeRepository — allows future swap to PostgreSQL/DuckDB."""

    def get_program(self, program_id: str) -> Optional[ProgramContext]: ...
    def list_programs(self) -> list[ProgramContext]: ...
    def list_ready_programs(self) -> list[ProgramContext]: ...
    def find_by_major(self, school: str, major: str, grade: str) -> Optional[ProgramContext]: ...
    def get_quality(self, program_id: str) -> Optional[dict]: ...
    def get_promotion_history(self, program_id: str) -> list[dict]: ...


# ═══════════════════════════════════════════════
# SQLite Implementation
# ═══════════════════════════════════════════════

_JOIN_SQL = """
    SELECT
        pi.program_id, pi.identity_key, pi.school_code, pi.major_name,
        pi.grade, pi.college_name, pi.effective_year,
        tp.total_credits, tp.course_count, tp.module_count, tp.status,
        tp.data_schema, tp.compiler_schema, tp.rule_schema,
        a.artifact_id, a.sha256 AS artifact_sha256, a.source_file,
        COALESCE(a.compiled_json_path, tp.json_path) AS compiled_json_path,
        qr.score AS kqa_score, qr.quality_status, qr.confidence_level,
        (SELECT to_status FROM promotion_event pe
         WHERE pe.program_id = pi.program_id
         ORDER BY pe.approved_at DESC LIMIT 1) AS promotion_status,
        (SELECT gate FROM promotion_event pe
         WHERE pe.program_id = pi.program_id
         ORDER BY pe.approved_at DESC LIMIT 1) AS promotion_gate,
        (SELECT quality_policy FROM promotion_event pe
         WHERE pe.program_id = pi.program_id
         ORDER BY pe.approved_at DESC LIMIT 1) AS promotion_policy
    FROM program_identity pi
    JOIN training_program tp ON pi.program_id = tp.program_id
    JOIN artifact a ON tp.artifact_id = a.artifact_id AND a.is_canonical = 1
    LEFT JOIN quality_report qr ON a.artifact_id = qr.artifact_id
"""


def _row_to_context(row: tuple) -> ProgramContext:
    """Map a SQL row to ProgramContext — single translation point."""
    return ProgramContext(
        program_id=row[0],
        identity_key=row[1],
        school_code=row[2],
        major_name=row[3],
        grade=row[4],
        college_name=row[5],
        effective_year=row[6],
        total_credits=row[7] or 0.0,
        course_count=row[8] or 0,
        module_count=row[9] or 0,
        status=row[10] or "COMPILED",
        data_schema=row[11] or "1.0",
        compiler_schema=row[12] or "0.1.0",
        rule_schema=row[13] or "2026.1",
        artifact_id=row[14] or "",
        artifact_sha256=row[15] or "",
        source_file=row[16] or "",
        compiled_json_path=row[17] or "",
        kqa_score=row[18],
        quality_status=row[19],
        confidence_level=row[20],
        promotion_status=row[21],
        promotion_gate=row[22],
        promotion_policy=row[23],
    )


class KnowledgeRepository:
    """SQLite implementation of KnowledgeRepositoryProtocol.

    Usage:
        repo = KnowledgeRepository("data/kb/ade.sqlite")
        ctx = repo.get_program("a1b2c3d4e5f6a7b8")
    """

    def __init__(self, db_path: str = "data/kb/ade.sqlite"):
        self._db_path = db_path

    def _conn(self):
        return get_connection(self._db_path)

    # ── Primary queries ──────────────────────────

    def get_program(self, program_id: str) -> Optional[ProgramContext]:
        conn = self._conn()
        row = conn.execute(
            _JOIN_SQL + " WHERE pi.program_id = ?", (program_id,)
        ).fetchone()
        conn.close()
        return _row_to_context(row) if row else None

    def list_programs(self) -> list[ProgramContext]:
        conn = self._conn()
        rows = conn.execute(_JOIN_SQL + " ORDER BY pi.major_name, pi.grade").fetchall()
        conn.close()
        return [_row_to_context(r) for r in rows]

    def list_ready_programs(self) -> list[ProgramContext]:
        """Programs with quality_status='READY' that can enter Audit Engine."""
        conn = self._conn()
        rows = conn.execute(
            _JOIN_SQL + " WHERE qr.quality_status = 'READY' ORDER BY pi.major_name"
        ).fetchall()
        conn.close()
        return [_row_to_context(r) for r in rows]

    # ── Lookup ───────────────────────────────────

    def find_by_major(
        self, school: str, major: str, grade: str
    ) -> Optional[ProgramContext]:
        conn = self._conn()
        row = conn.execute(
            _JOIN_SQL
            + " WHERE pi.school_code = ? AND pi.major_name = ? AND pi.grade = ?",
            (school, major, grade),
        ).fetchone()
        conn.close()
        return _row_to_context(row) if row else None

    # ── Detail queries ───────────────────────────

    def get_quality(self, program_id: str) -> Optional[dict]:
        conn = self._conn()
        row = conn.execute(
            """SELECT score, quality_status, confidence_level, blocking_issues,
                      issues_json, graded_at
               FROM quality_report
               WHERE program_id = ?
               ORDER BY graded_at DESC LIMIT 1""",
            (program_id,),
        ).fetchone()
        conn.close()
        if not row:
            return None
        return {
            "score": row[0],
            "quality_status": row[1],
            "confidence_level": row[2],
            "blocking_issues": row[3],
            "issues_json": row[4],
            "graded_at": row[5],
        }

    def get_promotion_history(self, program_id: str) -> list[dict]:
        conn = self._conn()
        rows = conn.execute(
            """SELECT from_status, to_status, gate, reason, operator,
                      quality_policy, approved_at
               FROM promotion_event
               WHERE program_id = ?
               ORDER BY approved_at""",
            (program_id,),
        ).fetchall()
        conn.close()
        return [
            {
                "from": r[0],
                "to": r[1],
                "gate": r[2],
                "reason": r[3],
                "operator": r[4],
                "quality_policy": r[5],
                "approved_at": r[6],
            }
            for r in rows
        ]
