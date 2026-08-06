"""
Step 2.4: Projection Builder — JSON → SQLite

Orchestrates Loader → Mapper → Writer.
Pure function semantics: same input → same database.
"""

from __future__ import annotations
from pathlib import Path
from typing import Optional

from .sqlite import migrate, reset_db
from .loader import load_training_programs
from .mapper import map_all
from .writer import write_projection


def build_projection(
    json_root: str | Path,
    db_path: str = "data/kb/ade.sqlite",
    compiler_version: str = "0.1.0",
) -> dict:
    """Build SQLite projection from TrainingProgram JSON files.

    Pure function: delete → rebuild → swap.
    All-or-nothing via transaction.

    Args:
        json_root: Root directory containing TrainingProgram JSONs
        db_path: Path to SQLite database
        compiler_version: Compiler version tag

    Returns:
        Stats dict: {programs, identities, artifacts, hash}

    Raises:
        RuntimeError: On write failure (database rolled back)
    """
    # Step 1: Reset → fresh database
    reset_db(db_path)

    # Step 2: Load all JSONs
    programs = load_training_programs(json_root)
    if not programs:
        return {"programs": 0, "identities": 0, "artifacts": 0, "hash": ""}

    # Step 3: Map to rows
    result = map_all(programs, compiler_version=compiler_version)

    # Step 4: Write in transaction
    conn = migrate(db_path)
    db_hash_val = ""
    try:
        conn.execute("BEGIN IMMEDIATE")
        write_projection(conn, result)
        conn.execute("COMMIT")

        # Update projection meta
        import hashlib
        from datetime import datetime
        with open(db_path, "rb") as f:
            db_hash_val = hashlib.sha256(f.read()).hexdigest()
        conn.execute("INSERT OR REPLACE INTO _projection_meta VALUES (?, ?, ?)",
                     ("db_hash", db_hash_val, datetime.now().isoformat()))
        conn.execute("INSERT OR REPLACE INTO _projection_meta VALUES (?, ?, ?)",
                     ("program_count", str(len(programs)), datetime.now().isoformat()))
        conn.commit()
    except Exception:
        conn.execute("ROLLBACK")
        raise RuntimeError("Projection build failed — database rolled back")
    finally:
        conn.close()

    return {
        "programs": len(programs),
        "identities": len(result.identities),
        "artifacts": len(result.artifacts),
        "hash": db_hash_val,
    }
