"""
Knowledge Database — ADE Stage 2 (ADR-0015 v5 Frozen)

Migration system + CRUD stubs for Stage 2 knowledge infrastructure.
Repository layer is the ONLY database entry point — no module may import
sqlite3 directly except this package.
"""

from __future__ import annotations
import sqlite3
import os
from pathlib import Path
from typing import Optional


# ═══════════════════════════════════════════════
# Migration System
# ═══════════════════════════════════════════════

def migrate(db_path: str = "data/kb/ade.sqlite") -> sqlite3.Connection:
    """Run all pending migrations. Idempotent — safe to call repeatedly.

    Returns a connection to the migrated database.
    """
    db_file = Path(db_path)
    db_file.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(str(db_file))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")

    # Ensure migration tracking table exists (from 0001 or fresh)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS _migrations (
            version     INTEGER PRIMARY KEY,
            filename    TEXT NOT NULL,
            applied_at  TEXT NOT NULL DEFAULT (datetime('now'))
        )
    """)

    # Find applied migrations
    applied = {row[0] for row in conn.execute("SELECT version FROM _migrations").fetchall()}

    # Find and apply pending migrations in order
    migration_dir = Path(__file__).parent / "migrations"
    if migration_dir.is_dir():
        for sql_file in sorted(migration_dir.glob("*.sql")):
            version = int(sql_file.stem.split("_")[0])
            if version in applied:
                continue

            sql = sql_file.read_text(encoding="utf-8")
            conn.executescript(sql)
            conn.commit()

    return conn


def init_db(db_path: str = "data/kb/ade.sqlite") -> sqlite3.Connection:
    """Alias for migrate() — initialize/upgrade database."""
    return migrate(db_path)


def reset_db(db_path: str = "data/kb/ade.sqlite") -> None:
    """Delete database file. For rebuild testing."""
    if os.path.exists(db_path):
        os.remove(db_path)


def get_connection(db_path: str = "data/kb/ade.sqlite") -> sqlite3.Connection:
    """Get a connection to an already-migrated database."""
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def db_hash(db_path: str = "data/kb/ade.sqlite") -> str:
    """SHA256 of the entire database for Rebuild determinism check."""
    import hashlib
    if not os.path.exists(db_path):
        return ""
    with open(db_path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()
