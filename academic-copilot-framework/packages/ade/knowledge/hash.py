"""
Task 5: Deterministic Hash — ADE Projection Verification

Three-level hash system for provenance tracking:
  L1: Program Hash  — JSON Canonical SHA256 (content fingerprint)
  L2: Artifact Hash — source file SHA256 (origin fingerprint)
  L3: Projection Hash — all DB rows canonical SHA256 (projection fingerprint)

All hashes are deterministic: same input → same hash, across platforms.
"""

from __future__ import annotations
import hashlib
import json
from pathlib import Path
from typing import Optional


def program_hash(training_program: dict) -> str:
    """L1: Canonical SHA256 of a TrainingProgram JSON.

    Deterministic across platforms: sorted keys, UTF-8, LF newlines.
    Same JSON content → same hash, regardless of file path or OS.
    """
    canonical = json.dumps(training_program, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def artifact_hash(file_path: str | Path) -> str:
    """L2: SHA256 of the source file (PDF/DOCX/JSON).

    Full file hash — detects content changes even with same filename.
    """
    with open(file_path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def projection_hash(db_path: str | Path) -> str:
    """L3: Canonical SHA256 of all projection rows.

    Queries all data tables in sorted order, concatenates row data,
    and hashes the result. Deterministic:
    - Same JSON inputs → same projection hash
    - Order-independent (sorted queries)
    - Ignores _projection_meta timestamps
    """
    from .sqlite import get_connection

    conn = get_connection(str(db_path))
    h = hashlib.sha256()

    tables = [
        "program_identity",
        "compiler_build",
        "artifact",
        "training_program",
        "quality_report",
        "promotion_event",
        "build_manifest",
    ]

    # Columns to EXCLUDE from hash: timestamps and metadata
    TS_COLS = {
        "created_at", "updated_at", "approved_at", "graded_at",
        "download_time",
    }

    for table in tables:
        # Get column names
        cols = [c[1] for c in conn.execute(f"PRAGMA table_info({table})").fetchall()]
        content_cols = [c for c in cols if c not in TS_COLS]

        rows = conn.execute(
            f"SELECT {', '.join(content_cols)} FROM {table} ORDER BY 1"
        ).fetchall()
        for row in rows:
            row_data = "|".join(str(v) if v is not None else "\x00" for v in row)
            h.update(row_data.encode("utf-8"))

    conn.close()
    return h.hexdigest()


def batch_hash(program_hashes: list[str]) -> str:
    """Aggregate hash of all program hashes.

    sort() → concat → SHA256.
    Used for build_manifest.source_snapshot_hash.
    """
    sorted_hashes = sorted(program_hashes)
    return hashlib.sha256("".join(sorted_hashes).encode("utf-8")).hexdigest()
