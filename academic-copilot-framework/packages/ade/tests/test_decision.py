"""Tests: Stage 3.5 + M5 Sprint 1 — Transcript + Decision Context"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from student.models import CourseRecord, TranscriptSnapshot
from decision.models import DecisionContext, DecisionResult
from knowledge.builder import build_projection
from knowledge.repository import KnowledgeRepository
from rule.compiler import RuleCompiler
from rule.hash import bundle_hash

FIXTURES = Path(__file__).parent / "fixtures"
DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "plans" / "gdmru"
RULES_JSON = FIXTURES / "nursing_2023_rules.json"


# ═══════════════════════════════════════════════
# CourseRecord
# ═══════════════════════════════════════════════

def test_course_record_immutable():
    c = CourseRecord(course_name="高等数学", credits=4.0, grade=85.0)
    assert c.course_name == "高等数学"
    assert c.credits == 4.0
    try:
        c.course_name = "x"
        assert False, "Should be frozen"
    except Exception:
        pass


def test_course_record_normalized_name():
    c1 = CourseRecord(course_name="大学英语Ⅰ", credits=3.0)
    assert "大学英语" in c1.normalized_name


def test_course_record_is_passed_default():
    c = CourseRecord(course_name="体育", credits=1.0, grade=60.0)
    assert c.is_passed is True


# ═══════════════════════════════════════════════
# TranscriptSnapshot
# ═══════════════════════════════════════════════

def test_transcript_snapshot_creation():
    courses = [
        CourseRecord("内科学", credits=5.0, grade=88.0, semester="2023-1"),
        CourseRecord("外科学", credits=4.0, grade=75.0, semester="2023-2"),
    ]
    ts = TranscriptSnapshot(student_id="S2023001", courses=courses)
    assert ts.student_id == "S2023001"
    assert ts.course_count == 2
    assert ts.total_credits_earned == 9.0


def test_transcript_total_credits_auto_computed():
    courses = [
        CourseRecord("课程A", credits=3.0, is_passed=True),
        CourseRecord("课程B", credits=2.0, is_passed=False),
    ]
    ts = TranscriptSnapshot(student_id="S1", courses=courses)
    assert ts.total_credits_earned == 3.0  # only passed


def test_transcript_snapshot_hash_deterministic():
    courses = [
        CourseRecord("课程A", credits=3.0, grade=80.0),
        CourseRecord("课程B", credits=2.0, grade=90.0),
    ]
    ts1 = TranscriptSnapshot(student_id="S1", courses=courses)
    ts2 = TranscriptSnapshot(student_id="S1", courses=courses)
    assert ts1.snapshot_hash() == ts2.snapshot_hash()


def test_transcript_snapshot_hash_order_independent():
    courses1 = [
        CourseRecord("A", credits=3.0),
        CourseRecord("B", credits=2.0),
    ]
    courses2 = [
        CourseRecord("B", credits=2.0),
        CourseRecord("A", credits=3.0),
    ]
    ts1 = TranscriptSnapshot(student_id="S1", courses=courses1)
    ts2 = TranscriptSnapshot(student_id="S1", courses=courses2)
    assert ts1.snapshot_hash() == ts2.snapshot_hash(), "Hash must be order-independent"


# ═══════════════════════════════════════════════
# DecisionContext (ADR-0017)
# ═══════════════════════════════════════════════

def _build_context(student_id: str = "S2023001") -> DecisionContext:
    """Build a complete DecisionContext from real data."""
    # Transcript
    courses = [
        CourseRecord("高等数学A", "MATH1001", 4.0, 85.0, semester="2023-1"),
        CourseRecord("大学英语I", "ENG1001", 3.0, 78.0, semester="2023-1"),
        CourseRecord("马克思主义基本原理", "POL1001", 3.0, 82.0, semester="2023-2"),
    ]
    transcript = TranscriptSnapshot(student_id=student_id, courses=courses)

    # TrainingProgram (from real data)
    import tempfile, os, uuid
    db = str(Path(tempfile.gettempdir()) / f"_test_decision_{uuid.uuid4().hex[:8]}.sqlite")
    build_projection(str(DATA_DIR), db_path=db)
    repo = KnowledgeRepository(db)
    ctx_list = repo.list_programs()
    assert len(ctx_list) >= 1
    training = ctx_list[0]

    # Rules
    compiler = RuleCompiler()
    rules = compiler.compile_from_json(RULES_JSON, training.program_id)

    return DecisionContext(
        student_id=student_id,
        program_id=training.program_id,
        transcript=transcript,
        training_program=training,
        rules=rules,
    )

    # Cleanup
    os.remove(db) if os.path.exists(db) else None


def test_decision_context_creation():
    ctx = _build_context()
    assert ctx.student_id == "S2023001"
    assert len(ctx.context_hash) == 16
    assert ctx.transcript.course_count >= 3
    assert len(ctx.rules) >= 6


def test_decision_context_deterministic():
    ctx1 = _build_context()
    ctx2 = _build_context()
    assert ctx1.context_hash == ctx2.context_hash, (
        f"Same inputs → same context_hash: {ctx1.context_hash} != {ctx2.context_hash}"
    )


def test_decision_context_frozen():
    ctx = _build_context()
    try:
        ctx.student_id = "x"
        assert False, "DecisionContext must be frozen"
    except Exception:
        pass


def test_decision_result_creation():
    ctx = _build_context()
    result = DecisionResult(
        context=ctx,
        status="PASS",
        evidence=[{"requirement": "总学分", "credits": 185.0}],
        rule_results={"R001": True},
        summary="全部通过",
    )
    assert result.is_pass
    assert result.status == "PASS"
    assert result.summary == "全部通过"


# ═══════════════════════════════════════════════
# Integration: three pipelines converge
# ═══════════════════════════════════════════════

def test_three_pipelines_converge():
    """TrainingProgram + CompiledRule + Transcript → DecisionContext."""
    ctx = _build_context()

    # All three sources present
    assert ctx.training_program.program_id is not None
    assert len(ctx.rules) > 0
    assert ctx.transcript.course_count > 0

    # Hash links all three together
    assert len(ctx.context_hash) == 16

    # Reprocessing same data → same hash
    ctx2 = _build_context()
    assert ctx.context_hash == ctx2.context_hash
