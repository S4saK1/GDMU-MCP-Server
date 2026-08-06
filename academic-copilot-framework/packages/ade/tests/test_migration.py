"""Tests: Migration System — ADE Stage 2"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from knowledge.sqlite import migrate, reset_db, db_hash


TEST_DB = str(Path(__file__).parent / "fixtures" / "_test_migration.sqlite")


def setup_function():
    """Clean test database before each test."""
    reset_db(TEST_DB)


def teardown_function():
    """Clean up after each test."""
    reset_db(TEST_DB)


def test_migration_creates_all_tables():
    """Migration should create all 7 core tables + _projection_meta."""
    conn = migrate(TEST_DB)

    expected_tables = {
        "_migrations",
        "program_identity",
        "compiler_build",
        "artifact",
        "training_program",
        "quality_report",
        "promotion_event",
        "build_manifest",
    }
    tables = {row[0] for row in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'"
    ).fetchall()}

    for t in expected_tables:
        assert t in tables, f"Table '{t}' should exist after migration"

    conn.close()


def test_projection_meta_initialized():
    """_projection_meta should be pre-populated with version info."""
    conn = migrate(TEST_DB)

    rows = {row[0]: row[1] for row in conn.execute(
        "SELECT key, value FROM _projection_meta"
    ).fetchall()}

    assert rows.get("projection_version") == "1.0"
    assert rows.get("data_schema") == "1.0"
    assert rows.get("compiler_schema") == "0.1.0"
    assert rows.get("rule_schema") == "2026.1"
    assert "generated_at" in rows

    conn.close()


def test_migration_is_idempotent():
    """Running migration twice should not fail."""
    conn1 = migrate(TEST_DB)
    conn1.close()

    conn2 = migrate(TEST_DB)  # second run
    tables = {row[0] for row in conn2.execute(
        "SELECT name FROM sqlite_master WHERE type='table'"
    ).fetchall()}
    assert "program_identity" in tables
    conn2.close()


def test_migration_applies_sequential():
    """Both 0001 and 0002 should be recorded."""
    conn = migrate(TEST_DB)

    versions = {row[0]: row[1] for row in conn.execute(
        "SELECT version, filename FROM _migrations ORDER BY version"
    ).fetchall()}

    assert 1 in versions, "Migration 0001 should be applied"
    assert 2 in versions, "Migration 0002 should be applied"

    conn.close()


def test_fresh_database_is_queryable():
    """After migration, basic queries should work."""
    conn = migrate(TEST_DB)

    count = conn.execute("SELECT COUNT(*) FROM program_identity").fetchone()[0]
    assert count == 0, "Fresh database should have 0 programs"

    meta_count = conn.execute("SELECT COUNT(*) FROM _projection_meta").fetchone()[0]
    assert meta_count == 5

    conn.close()
