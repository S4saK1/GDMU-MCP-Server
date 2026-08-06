"""
Tests: Sprint 1 Task 4+5 — Rebuild Verification + Deterministic Hash

Task 4: 4 rebuild cases (A/B/C/D)
Task 5: 3-level hash determinism
P0: Cross-platform encoding determinism
"""

import json
import os
import sys
import tempfile
import random
import uuid
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from knowledge.builder import build_projection
from knowledge.sqlite import migrate
from knowledge.repository import KnowledgeRepository
from knowledge.loader import load_training_programs
from knowledge.mapper import map_all
from knowledge.writer import write_projection
from knowledge.hash import program_hash, artifact_hash, projection_hash, batch_hash

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "plans" / "gdmru"


@pytest.fixture
def db_path():
    """Unique temp DB per test — auto-cleanup."""
    p = str(Path(tempfile.gettempdir()) / f"_test_rebuild_{uuid.uuid4().hex[:8]}.sqlite")
    if os.path.exists(p):
        os.remove(p)
    yield p
    try:
        if os.path.exists(p):
            os.remove(p)
    except PermissionError:
        pass


# ═══════════════════════════════════════════════
# Hash tests (Task 5)
# ═══════════════════════════════════════════════

def test_program_hash_deterministic():
    tp = json.loads((DATA_DIR / "护理学_2023_v1.json").read_text(encoding="utf-8"))
    h1 = program_hash(tp)
    h2 = program_hash(tp)
    assert h1 == h2
    assert len(h1) == 64


def test_program_hash_different_for_different_content():
    tp1 = json.loads((DATA_DIR / "护理学_2023_v1.json").read_text(encoding="utf-8"))
    tp2 = dict(tp1)
    tp2["total_credits"] = 999.0
    assert program_hash(tp1) != program_hash(tp2)


def test_artifact_hash_deterministic():
    file_path = str(DATA_DIR / "护理学_2023_v1.json")
    h1 = artifact_hash(file_path)
    h2 = artifact_hash(file_path)
    assert h1 == h2
    assert len(h1) == 64


def test_projection_hash_deterministic(db_path):
    """L3: Same projection → same hash."""
    build_projection(str(DATA_DIR), db_path=db_path)
    h1 = projection_hash(db_path)

    os.remove(db_path)
    build_projection(str(DATA_DIR), db_path=db_path)
    h2 = projection_hash(db_path)

    assert h1 == h2


def test_projection_hash_changes_with_different_input(db_path):
    """L3: Different JSON → different projection hash."""
    build_projection(str(DATA_DIR), db_path=db_path)
    h1 = projection_hash(db_path)

    tp = json.loads((DATA_DIR / "护理学_2023_v1.json").read_text(encoding="utf-8"))
    tp["total_credits"] = 999.0
    modified_dir = Path(tempfile.mkdtemp())
    (modified_dir / "modified.json").write_text(json.dumps(tp, ensure_ascii=False), encoding="utf-8")

    alt_db = str(Path(tempfile.gettempdir()) / f"_test_alt_{uuid.uuid4().hex[:8]}.sqlite")
    build_projection(str(modified_dir), db_path=alt_db)
    h2 = projection_hash(alt_db)
    os.remove(alt_db)

    assert h1 != h2


def test_batch_hash_order_independent():
    hashes = ["ccc", "aaa", "bbb"]
    h1 = batch_hash(hashes)
    h2 = batch_hash(["aaa", "bbb", "ccc"])
    assert h1 == h2


def test_cross_platform_encoding_determinism():
    """P0: sorted_keys + UTF-8 + LF — platform-independent."""
    tp = {
        "school": {"name": "广东医科大学", "code": "gdmru"},
        "major": {"name": "护理学"},
        "grade": "2023",
        "total_credits": 185.0,
    }
    tp_reordered = {
        "grade": "2023",
        "total_credits": 185.0,
        "major": {"name": "护理学"},
        "school": {"name": "广东医科大学", "code": "gdmru"},
    }
    assert program_hash(tp) == program_hash(tp_reordered)
    s = json.dumps(tp, sort_keys=True, ensure_ascii=False)
    assert "\r\n" not in s


# ═══════════════════════════════════════════════
# Task 4: Rebuild Verification
# ═══════════════════════════════════════════════

def test_rebuild_a_normal(db_path):
    """A: Delete → Rebuild → Repository returns identical ProgramContext."""
    build_projection(str(DATA_DIR), db_path=db_path)
    repo1 = KnowledgeRepository(db_path)
    ctx1 = repo1.list_programs()

    os.remove(db_path)
    build_projection(str(DATA_DIR), db_path=db_path)
    repo2 = KnowledgeRepository(db_path)
    ctx2 = repo2.list_programs()

    assert len(ctx1) == len(ctx2)
    for c1, c2 in zip(ctx1, ctx2):
        assert c1.program_id == c2.program_id
        assert c1.total_credits == c2.total_credits
        assert c1.course_count == c2.course_count
        assert c1.artifact_sha256 == c2.artifact_sha256


def test_rebuild_b_random_order(db_path):
    """B: 3 random shuffles → same projection hash and ProgramContext."""
    programs = load_training_programs(DATA_DIR)
    hashes = []

    for seed in [42, 99, 777]:
        shuffled = list(programs)
        random.Random(seed).shuffle(shuffled)

        os.remove(db_path) if os.path.exists(db_path) else None
        conn = migrate(db_path)
        conn.execute("BEGIN IMMEDIATE")
        result = map_all(shuffled)
        write_projection(conn, result)
        conn.execute("COMMIT")
        conn.close()

        hashes.append(projection_hash(db_path))

    assert len(set(hashes)) == 1, (
        f"All 3 shuffles must produce same hash: {set(h[:12] for h in hashes)}"
    )


def test_rebuild_c_idempotent(db_path):
    """C: 10x delete → rebuild → same projection hash every time."""
    hashes = []

    for _ in range(10):
        if os.path.exists(db_path):
            os.remove(db_path)
        build_projection(str(DATA_DIR), db_path=db_path)
        hashes.append(projection_hash(db_path))

    assert len(set(hashes)) == 1, (
        f"10 rebuilds must produce identical hash, got {len(set(hashes))} variants"
    )


def test_rebuild_d_failure_rollback(db_path):
    """D: Writer exception → ROLLBACK, no partial state."""
    build_projection(str(DATA_DIR), db_path=db_path)

    os.remove(db_path)

    conn = migrate(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        programs = load_training_programs(DATA_DIR)
        result = map_all(programs)
        write_projection(conn, result)
        raise RuntimeError("simulated mid-write failure")
    except RuntimeError:
        conn.execute("ROLLBACK")
    finally:
        conn.close()

    conn2 = migrate(db_path)
    count = conn2.execute("SELECT COUNT(*) FROM program_identity").fetchone()[0]
    conn2.close()

    assert count == 0, f"Rollback must leave 0 programs, got {count}"


def test_builder_projection_hash_is_stable(db_path):
    """Builder output → projection_hash consistent across rebuilds."""
    build_projection(str(DATA_DIR), db_path=db_path)
    h1 = projection_hash(db_path)

    os.remove(db_path)
    build_projection(str(DATA_DIR), db_path=db_path)
    h2 = projection_hash(db_path)

    assert h1 == h2
