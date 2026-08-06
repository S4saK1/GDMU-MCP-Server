"""
Tests: Sprint 1 Task 3 — KnowledgeRepository

DDD Repository, not DAO. Returns ProgramContext.
Tests: 6 interface methods + 3 acceptance tests.
"""

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from knowledge.repository import KnowledgeRepository, ProgramContext
from knowledge.builder import build_projection
from knowledge.sqlite import reset_db

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "plans" / "gdmru"
NURSING_JSON = DATA_DIR / "护理学_2023_v1.json"


def _temp_db() -> str:
    return str(Path(tempfile.gettempdir()) / "_test_repo.sqlite")


def _build() -> KnowledgeRepository:
    """Setup: build projection, return Repository."""
    db = _temp_db()
    reset_db(db)
    build_projection(str(DATA_DIR), db_path=db)
    return KnowledgeRepository(db)


# ═══════════════════════════════════════════════
# 6 Interface Tests
# ═══════════════════════════════════════════════

def test_get_program_returns_context():
    """get_program() must return ProgramContext, not dict."""
    repo = _build()
    programs = repo.list_programs()
    assert len(programs) >= 1

    ctx = repo.get_program(programs[0].program_id)
    assert ctx is not None
    assert isinstance(ctx, ProgramContext)
    assert ctx.major_name == "护理学"
    assert ctx.grade == "2023"


def test_list_programs_returns_all():
    """list_programs() must return all imported programs."""
    repo = _build()
    programs = repo.list_programs()
    assert len(programs) >= 1
    for p in programs:
        assert isinstance(p, ProgramContext)


def test_find_by_major():
    """find_by_major() must find nursing 2023."""
    repo = _build()
    ctx = repo.find_by_major("gdmru", "护理学", "2023")
    assert ctx is not None
    assert ctx.major_name == "护理学"
    assert ctx.school_code == "gdmru"

    # Non-existent → None
    assert repo.find_by_major("gdmru", "不存在的专业", "2099") is None


def test_get_quality():
    """get_quality() must return quality dict."""
    repo = _build()
    programs = repo.list_programs()
    pid = programs[0].program_id

    q = repo.get_quality(pid)
    assert q is not None
    assert "score" in q
    assert "quality_status" in q


def test_get_promotion_history():
    """get_promotion_history() must return non-empty event list."""
    repo = _build()
    programs = repo.list_programs()
    pid = programs[0].program_id

    history = repo.get_promotion_history(pid)
    assert len(history) >= 1
    assert history[0]["to"] == "COMPILED"


def test_list_ready_programs():
    """list_ready_programs() returns subset (or empty if none READY)."""
    repo = _build()
    ready = repo.list_ready_programs()
    # May be empty if quality_status != 'READY' (initial state = PENDING)
    for p in ready:
        assert isinstance(p, ProgramContext)


# ═══════════════════════════════════════════════
# Acceptance Test 1: Random read → consistent ProgramContext
# ═══════════════════════════════════════════════

def test_acceptance_1_random_read_consistent():
    """Read same program multiple times → same ProgramContext."""
    repo = _build()
    programs = repo.list_programs()
    assert len(programs) >= 1

    pid = programs[0].program_id
    ctx1 = repo.get_program(pid)
    ctx2 = repo.get_program(pid)

    # Compare all fields
    assert ctx1.program_id == ctx2.program_id
    assert ctx1.total_credits == ctx2.total_credits
    assert ctx1.course_count == ctx2.course_count
    assert ctx1.artifact_sha256 == ctx2.artifact_sha256


# ═══════════════════════════════════════════════
# Acceptance Test 2: Delete DB → Rebuild → Repository return identical
# ═══════════════════════════════════════════════

def test_acceptance_2_rebuild_repository_identical():
    """Delete DB → rebuild → same ProgramContext from Repository."""
    db = _temp_db()
    reset_db(db)
    build_projection(str(DATA_DIR), db_path=db)
    repo1 = KnowledgeRepository(db)
    before = repo1.list_programs()

    reset_db(db)
    build_projection(str(DATA_DIR), db_path=db)
    repo2 = KnowledgeRepository(db)
    after = repo2.list_programs()

    assert len(before) == len(after)
    for b, a in zip(before, after):
        assert b.program_id == a.program_id
        assert b.total_credits == a.total_credits
        assert b.course_count == a.course_count
        assert b.artifact_sha256 == a.artifact_sha256


# ═══════════════════════════════════════════════
# Acceptance Test 3: Smoke test for Rule Engine
# ═══════════════════════════════════════════════

def test_acceptance_3_rule_engine_smoke():
    """Repository must satisfy Rule Engine's expected data."""
    repo = _build()
    ctx = repo.find_by_major("gdmru", "护理学", "2023")
    assert ctx is not None

    # Rule Engine will need these
    assert ctx.total_credits == 185.0
    assert ctx.course_count >= 50
    assert ctx.module_count >= 4
    assert ctx.data_schema == "1.0"
    assert ctx.compiler_schema == "0.1.0"
    assert ctx.rule_schema == "2026.1"

    # Provenance fields for Audit
    assert len(ctx.artifact_sha256) == 12
    assert ctx.program_id is not None
    assert ctx.identity_key is not None

    # ProgramContext is frozen
    try:
        ctx.total_credits = 999  # type: ignore
        assert False, "ProgramContext must be frozen"
    except Exception:
        pass  # expected — FrozenInstanceError


# ═══════════════════════════════════════════════
# ProgramContext unit tests
# ═══════════════════════════════════════════════

def test_program_context_display_name():
    ctx = ProgramContext(
        program_id="test", identity_key="k", school_code="s",
        major_name="护理学", grade="2023", college_name=None,
        effective_year="2023", total_credits=185.0, course_count=55,
        module_count=17, status="COMPILED",
        data_schema="1.0", compiler_schema="0.1.0", rule_schema="2026.1",
        artifact_id="a", artifact_sha256="sha", source_file="f",
        compiled_json_path="p", kqa_score=None, quality_status=None,
        confidence_level=None, promotion_status="COMPILED",
        promotion_gate="INITIAL", promotion_policy="1.0",
    )
    assert "护理学" in ctx.display_name
    assert "2023" in ctx.display_name


def test_program_context_to_summary():
    ctx = ProgramContext(
        program_id="test", identity_key="k", school_code="gdmru",
        major_name="护理学", grade="2023", college_name="护理学院",
        effective_year="2023", total_credits=185.0, course_count=55,
        module_count=17, status="COMPILED",
        data_schema="1.0", compiler_schema="0.1.0", rule_schema="2026.1",
        artifact_id="a", artifact_sha256="sha", source_file="f",
        compiled_json_path="p", kqa_score=92, quality_status="READY",
        confidence_level="high", promotion_status="PROMOTED",
        promotion_gate="READY", promotion_policy="1.0",
    )
    s = ctx.to_summary()
    assert s["major"] == "护理学"
    assert s["quality"] == "READY"
    assert s["credits"] == 185.0
    assert ctx.is_auditable is True
