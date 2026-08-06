"""
Step 2.3: Writer — Rows → SQLite

Transaction-based. All-or-nothing writes.
No business logic, no validation.
"""

from __future__ import annotations
import sqlite3

from .mapper import ProjectionResult


def write_projection(
    conn: sqlite3.Connection,
    result: ProjectionResult,
) -> None:
    """Write all projection rows to the database in a single transaction.

    Args:
        conn: Database connection (must be from migrate())
        result: Mapped rows from map_training_program() or map_all()

    Raises:
        sqlite3.Error: On write failure — caller should ROLLBACK
    """
    cur = conn.cursor()

    # Program Identities
    cur.executemany("""
        INSERT OR IGNORE INTO program_identity
        (program_id, identity_key, school_code, college_name, major_name, grade,
         effective_year, schema_version, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, [
        (r.program_id, r.identity_key, r.school_code, r.college_name, r.major_name,
         r.grade, r.effective_year, r.schema_version, r.created_at, r.updated_at)
        for r in result.identities
    ])

    # Compiler Builds
    cur.executemany("""
        INSERT OR IGNORE INTO compiler_build
        (build_id, compiler_version, profile, profile_version, sha256, schema_version, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, [
        (r.build_id, r.compiler_version, r.profile, r.profile_version,
         r.sha256, r.schema_version, r.created_at)
        for r in result.builds
    ])

    # Artifacts
    cur.executemany("""
        INSERT OR IGNORE INTO artifact
        (artifact_id, program_id, build_id, source_file, sha256, file_size,
         mime_type, source_url, download_time, compiled_json_path, is_canonical,
         schema_version, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, [
        (r.artifact_id, r.program_id, r.build_id, r.source_file, r.sha256,
         r.file_size, r.mime_type, r.source_url, r.download_time,
         r.compiled_json_path, r.is_canonical, r.schema_version, r.created_at)
        for r in result.artifacts
    ])

    # Training Programs (index view)
    cur.executemany("""
        INSERT OR IGNORE INTO training_program
        (artifact_id, program_id, total_credits, course_count, module_count,
         data_schema, compiler_schema, rule_schema, json_path, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, [
        (r.artifact_id, r.program_id, r.total_credits, r.course_count,
         r.module_count, r.data_schema, r.compiler_schema, r.rule_schema,
         r.json_path, r.status, r.created_at)
        for r in result.programs
    ])

    # Quality Reports
    cur.executemany("""
        INSERT OR IGNORE INTO quality_report
        (report_id, artifact_id, program_id, score, quality_status,
         confidence_level, blocking_issues, issues_json, schema_version, graded_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, [
        (r.report_id, r.artifact_id, r.program_id, r.score, r.quality_status,
         r.confidence_level, r.blocking_issues, r.issues_json, r.schema_version,
         r.graded_at)
        for r in result.quality_reports
    ])

    # Promotion Events (IMMUTABLE — only INSERT)
    cur.executemany("""
        INSERT INTO promotion_event
        (event_id, program_id, artifact_id, from_status, to_status, gate,
         reason, operator, quality_policy, schema_version, approved_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, [
        (r.event_id, r.program_id, r.artifact_id, r.from_status, r.to_status,
         r.gate, r.reason, r.operator, r.quality_policy, r.schema_version, r.approved_at)
        for r in result.promotions
    ])
