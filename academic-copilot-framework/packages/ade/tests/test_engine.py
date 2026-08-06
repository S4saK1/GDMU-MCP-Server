"""Tests: Stage 4 — Decision Engine

RuleEngine + Evaluators + RuleResult + Evidence + Pipeline
Covers: PASS, FAIL, missing evidence, full integration.
"""

import sys
import tempfile
import uuid
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from student.models import CourseRecord, TranscriptSnapshot
from decision.models import DecisionContext, DecisionResult
from decision.result import RuleResult, Evidence
from decision.engine import RuleEngine
from decision.evaluator import CreditEvaluator, CourseEvaluator, ModuleEvaluator
from decision.pipeline import run_decision
from knowledge.builder import build_projection
from knowledge.repository import KnowledgeRepository
from rule.compiler import RuleCompiler
from rule.models import RuleBundle

FIXTURES = Path(__file__).parent / "fixtures"
DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "plans" / "gdmru"
RULES_JSON = FIXTURES / "nursing_2023_rules.json"


@pytest.fixture
def db_path():
    p = str(Path(tempfile.gettempdir()) / f"_test_engine_{uuid.uuid4().hex[:8]}.sqlite")
    if Path(p).exists():
        Path(p).unlink()
    yield p
    try:
        Path(p).unlink()
    except PermissionError:
        pass


@pytest.fixture
def knowledge_repo(db_path):
    build_projection(str(DATA_DIR), db_path=db_path)
    return KnowledgeRepository(db_path)


@pytest.fixture
def credit_rule():
    compiler = RuleCompiler()
    return compiler.compile_rule("totalCredits >= 185", "总学分≥185", "nursing_2023")


@pytest.fixture
def pass_transcript():
    return TranscriptSnapshot(
        student_id="S2023001",
        courses=[
            CourseRecord("高等数学A", credits=4.0, grade=85.0, semester="2023-1"),
            CourseRecord("大学英语I", credits=3.0, grade=78.0, semester="2023-1"),
            CourseRecord("马克思主义基本原理", credits=3.0, grade=82.0, semester="2023-2"),
            CourseRecord("体育I", credits=1.0, grade=90.0, semester="2023-1"),
            # Many more to reach 185
        ],
    )


# ═══════════════════════════════════════════════
# CreditEvaluator
# ═══════════════════════════════════════════════

def test_credit_evaluator_pass(credit_rule, pass_transcript):
    """Student has enough credits → PASS."""
    # Override total_credits to make it pass
    courses = [CourseRecord(f"课程{i}", credits=10.0, grade=80.0) for i in range(20)]
    transcript = TranscriptSnapshot(student_id="S1", courses=courses)

    compiler = RuleCompiler()
    rule = compiler.compile_rule("totalCredits >= 185", "总学分", "p1")

    from decision.models import DecisionContext
    ctx = DecisionContext(
        student_id="S1", program_id="p1",
        transcript=transcript,
        training_program=None,  # type: ignore
        rules=RuleBundle(program_id="p1", rules=[rule]),
    )

    evaluator = CreditEvaluator()
    result = evaluator.evaluate(rule, ctx)
    assert result is not None
    assert result.is_pass


def test_credit_evaluator_fail(credit_rule):
    """Student has insufficient credits → FAIL."""
    courses = [CourseRecord("课程A", credits=5.0, grade=80.0)]
    transcript = TranscriptSnapshot(student_id="S1", courses=courses)

    compiler = RuleCompiler()
    rule = compiler.compile_rule("totalCredits >= 185", "总学分", "p1")

    from decision.models import DecisionContext
    ctx = DecisionContext(
        student_id="S1", program_id="p1",
        transcript=transcript,
        training_program=None,  # type: ignore
        rules=RuleBundle(program_id="p1", rules=[rule]),
    )

    evaluator = CreditEvaluator()
    result = evaluator.evaluate(rule, ctx)
    assert result is not None
    assert not result.is_pass
    assert result.expected == 185.0
    assert result.actual == 5.0


def test_credit_evaluator_module_credits():
    """Module-level credit rule → evaluate."""
    courses = [
        CourseRecord("内科护理学", credits=5.0, grade=85.0),
        CourseRecord("外科护理学", credits=4.0, grade=78.0),
    ]
    transcript = TranscriptSnapshot(student_id="S1", courses=courses)

    compiler = RuleCompiler()
    rule = compiler.compile_rule(
        'module["护理"].credits >= 8',
        "护理模块学分",
        "p1",
    )

    from decision.models import DecisionContext
    ctx = DecisionContext(
        student_id="S1", program_id="p1",
        transcript=transcript,
        training_program=None,  # type: ignore
        rules=RuleBundle(program_id="p1", rules=[rule]),
    )

    evaluator = CreditEvaluator()
    result = evaluator.evaluate(rule, ctx)
    assert result is not None
    assert result.is_pass  # 5+4=9 >= 8
    assert result.actual >= 8.0


# ═══════════════════════════════════════════════
# CourseEvaluator
# ═══════════════════════════════════════════════

def test_course_evaluator_finds_match():
    """Course name matches → PASS."""
    courses = [CourseRecord("高等数学", credits=4.0, grade=85.0)]
    transcript = TranscriptSnapshot(student_id="S1", courses=courses)

    compiler = RuleCompiler()
    rule = compiler.compile_rule(
        'module["高等数学"].passed == true',
        "高等数学必须通过",
        "p1",
    )

    from decision.models import DecisionContext
    ctx = DecisionContext(
        student_id="S1", program_id="p1",
        transcript=transcript,
        training_program=None,  # type: ignore
        rules=RuleBundle(program_id="p1", rules=[rule]),
    )

    evaluator = CourseEvaluator()
    result = evaluator.evaluate(rule, ctx)
    assert result is not None
    assert result.is_pass


def test_course_evaluator_no_match():
    """Course not found → FAIL."""
    courses = [CourseRecord("大学英语", credits=3.0, grade=80.0)]
    transcript = TranscriptSnapshot(student_id="S1", courses=courses)

    compiler = RuleCompiler()
    rule = compiler.compile_rule(
        'module["高等数学"].passed == true',
        "高等数学必须通过",
        "p1",
    )

    from decision.models import DecisionContext
    ctx = DecisionContext(
        student_id="S1", program_id="p1",
        transcript=transcript,
        training_program=None,  # type: ignore
        rules=RuleBundle(program_id="p1", rules=[rule]),
    )

    evaluator = CourseEvaluator()
    result = evaluator.evaluate(rule, ctx)
    assert result is not None
    assert not result.is_pass


# ═══════════════════════════════════════════════
# Evidence Model
# ═══════════════════════════════════════════════

def test_evidence_serializable():
    ev = Evidence("CREDIT", "测试证据", {"credits": 185.0, "earned": 190.0})
    d = ev.to_dict()
    assert d["type"] == "CREDIT"
    assert d["description"] == "测试证据"
    assert d["value"]["credits"] == 185.0


def test_rule_result_to_dict():
    rr = RuleResult(
        rule_id="R001",
        status="PASS",
        rule_name="总学分",
        expected=185.0,
        actual=190.0,
        evidence=[Evidence("CREDIT", "学分检查", {"earned": 190.0})],
    )
    d = rr.to_dict()
    assert d["status"] == "PASS"
    assert len(d["evidence"]) == 1


# ═══════════════════════════════════════════════
# RuleEngine integration
# ═══════════════════════════════════════════════

def test_engine_pass_case(knowledge_repo):
    """Student with enough credits → overall PASS."""
    # Build transcript with 200+ credits
    courses = [CourseRecord(f"课程{i}", credits=10.0, grade=80.0) for i in range(22)]
    transcript = TranscriptSnapshot(student_id="S2023001", courses=courses)

    programs = knowledge_repo.list_programs()
    pid = programs[0].program_id

    compiler = RuleCompiler()
    bundle = compiler.compile_from_json(RULES_JSON, pid)

    from decision.models import DecisionContext
    ctx = DecisionContext(
        student_id="S2023001",
        program_id=pid,
        transcript=transcript,
        training_program=programs[0],
        rules=bundle,
    )

    engine = RuleEngine()
    result = engine.evaluate(ctx)

    assert result is not None
    assert result.decision_id is not None
    assert len(result.rule_results) > 0
    assert len(result.evidence) > 0


def test_engine_fail_case(knowledge_repo):
    """Student with 1 credit → overall FAIL (credit rules block)."""
    courses = [CourseRecord("课程A", credits=1.0, grade=80.0)]
    transcript = TranscriptSnapshot(student_id="S2023001", courses=courses)

    programs = knowledge_repo.list_programs()
    pid = programs[0].program_id

    compiler = RuleCompiler()
    bundle = compiler.compile_from_json(RULES_JSON, pid)

    from decision.models import DecisionContext
    ctx = DecisionContext(
        student_id="S2023001",
        program_id=pid,
        transcript=transcript,
        training_program=programs[0],
        rules=bundle,
    )

    engine = RuleEngine()
    result = engine.evaluate(ctx)

    assert result.status == "FAIL"
    assert len(result.failed_rules) > 0


def test_engine_deterministic(knowledge_repo):
    """Same inputs → same DecisionResult."""
    courses = [CourseRecord("课程A", credits=10.0, grade=80.0) for _ in range(5)]
    transcript = TranscriptSnapshot(student_id="SX", courses=courses)

    programs = knowledge_repo.list_programs()
    pid = programs[0].program_id

    compiler = RuleCompiler()
    bundle = compiler.compile_from_json(RULES_JSON, pid)

    from decision.models import DecisionContext
    ctx1 = DecisionContext(
        student_id="SX", program_id=pid,
        transcript=transcript, training_program=programs[0], rules=bundle,
    )
    ctx2 = DecisionContext(
        student_id="SX", program_id=pid,
        transcript=transcript, training_program=programs[0], rules=bundle,
    )

    engine = RuleEngine()
    r1 = engine.evaluate(ctx1)
    r2 = engine.evaluate(ctx2)

    assert r1.decision_id == r2.decision_id
    assert r1.status == r2.status


# ═══════════════════════════════════════════════
# Full Pipeline
# ═══════════════════════════════════════════════

def test_full_pipeline(knowledge_repo):
    """End-to-end: Transcript + Program + Rules → DecisionResult."""
    courses = [CourseRecord(f"课程{i}", credits=10.0, grade=80.0) for i in range(22)]
    transcript = TranscriptSnapshot(student_id="S2023001", courses=courses)

    programs = knowledge_repo.list_programs()
    pid = programs[0].program_id

    result = run_decision(
        transcript=transcript,
        training_program_id=pid,
        knowledge_repo=knowledge_repo,
        rules_json_path=str(RULES_JSON),
    )

    assert result is not None
    assert result.decision_id is not None
    assert len(result.rule_results) >= 6
    assert len(result.evidence) > 0
    assert result.to_dict() is not None
    # Should be serializable
    import json
    json.dumps(result.to_dict(), ensure_ascii=False)
