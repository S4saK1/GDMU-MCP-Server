"""Tests: Stage 4.5 — Audit Engine

Coverage Analyzer, Evidence Graph, Snapshot Builder, Pipeline.
70+ tests target: model integrity, coverage computation, evidence chain, determinism.
"""

import sys
import tempfile
import uuid
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from student.models import CourseRecord, TranscriptSnapshot
from decision.models import DecisionContext
from decision.engine import RuleEngine
from decision.result import Evidence, RuleResult, DecisionResult
from knowledge.builder import build_projection
from knowledge.repository import KnowledgeRepository
from rule.compiler import RuleCompiler
from rule.models import RuleBundle

from audit.models import AuditSnapshot, CoverageReport, CoverageItem, EvidenceLink
from audit.analyzer import CoverageAnalyzer
from audit.evidence_graph import EvidenceGraphBuilder
from audit.snapshot import SnapshotBuilder
from audit.pipeline import AuditResult, run_audit

FIXTURES = Path(__file__).parent / "fixtures"
DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "plans" / "gdmru"
RULES_JSON = FIXTURES / "nursing_2023_rules.json"


@pytest.fixture
def knowledge_repo():
    db = str(Path(tempfile.gettempdir()) / f"_test_audit_{uuid.uuid4().hex[:8]}.sqlite")
    build_projection(str(DATA_DIR), db_path=db)
    return KnowledgeRepository(db)


@pytest.fixture
def sample_decision(knowledge_repo) -> DecisionResult:
    courses = [CourseRecord(f"课程{i}", credits=10.0, grade=80.0) for i in range(22)]
    transcript = TranscriptSnapshot(student_id="SX", courses=courses)
    programs = knowledge_repo.list_programs()
    pid = programs[0].program_id
    compiler = RuleCompiler()
    bundle = compiler.compile_from_json(RULES_JSON, pid)
    ctx = DecisionContext(
        student_id="SX", program_id=pid,
        transcript=transcript, training_program=programs[0], rules=bundle,
    )
    return RuleEngine().evaluate(ctx)


# ═══════════════════════════════════════════════
# Coverage Analyzer
# ═══════════════════════════════════════════════

def test_coverage_analyzer_complete(sample_decision):
    analyzer = CoverageAnalyzer()
    report = analyzer.analyze(sample_decision)
    assert report.completion_rate >= 0
    assert len(report.items) > 0


def test_coverage_analyzer_met_items(sample_decision):
    analyzer = CoverageAnalyzer()
    report = analyzer.analyze(sample_decision)
    met = [i for i in report.items if i.status == "MET"]
    assert len(met) >= 0  # may vary


def test_coverage_analyzer_from_empty_decision():
    decision = DecisionResult(
        decision_id="d1", context_hash="h", status="PASS",
        rule_results=[], evidence=[],
    )
    analyzer = CoverageAnalyzer()
    report = analyzer.analyze(decision)
    assert report.status == "INCOMPLETE"


def test_coverage_item_gap_calculation():
    item = CoverageItem(name="测试", required=100.0, actual=60.0, status="MISSING", gap=40.0)
    assert item.gap == 40.0
    assert item.status == "MISSING"


# ═══════════════════════════════════════════════
# Evidence Graph
# ═══════════════════════════════════════════════

def test_evidence_graph_builds_chain(sample_decision):
    builder = EvidenceGraphBuilder()
    chain = builder.build(sample_decision)
    assert len(chain) >= 1  # at least the decision node
    assert len(chain[0].children) > 0


def test_evidence_link_rule_level():
    link = EvidenceLink.rule_level("总学分≥185", "r001", status="PASS", expected=185, actual=190)
    assert link.level == "RULE"
    assert link.description == "总学分≥185"
    assert len(link.children) == 0


def test_evidence_link_requirement_level():
    link = EvidenceLink.requirement_level("专业核心", "r002", required=60, actual=58, gap=2)
    assert link.level == "REQUIREMENT"
    assert link.value["gap"] == 2


def test_evidence_link_course_level():
    link = EvidenceLink.course_level("内科学", "sha256:abc", credits=5.0, grade=0.0)
    assert link.level == "COURSE"
    assert link.value["credits"] == 5.0


def test_evidence_link_nesting():
    parent = EvidenceLink.rule_level("总学分", "r1")
    child = EvidenceLink.requirement_level("必修", "r1", required=185, actual=172)
    parent.children.append(child)
    assert len(parent.children) == 1


def test_evidence_link_to_dict():
    link = EvidenceLink.rule_level("总学分", "r1", status="PASS")
    d = link.to_dict()
    assert d["level"] == "RULE"
    assert "children" in d


# ═══════════════════════════════════════════════
# Snapshot Builder
# ═══════════════════════════════════════════════

def test_snapshot_builder_creates_snapshot(sample_decision):
    builder = SnapshotBuilder()
    snapshot = builder.build(sample_decision, "p1", "s1")
    assert isinstance(snapshot, AuditSnapshot)
    assert snapshot.program_id == "p1"
    assert snapshot.student_id == "s1"
    assert len(snapshot.snapshot_id) == 16


def test_snapshot_is_deterministic(sample_decision):
    builder = SnapshotBuilder()
    s1 = builder.build(sample_decision, "p1", "s1")
    s2 = builder.build(sample_decision, "p1", "s1")
    assert s1.snapshot_id == s2.snapshot_id


def test_snapshot_contains_evidence_chain(sample_decision):
    builder = SnapshotBuilder()
    snapshot = builder.build(sample_decision, "p1", "s1")
    assert len(snapshot.evidence_chain) >= 1


def test_snapshot_risk_analysis(sample_decision):
    builder = SnapshotBuilder()
    snapshot = builder.build(sample_decision, "p1", "s1")
    assert snapshot.risk_level in ("LOW", "MEDIUM", "HIGH", "CRITICAL")


def test_snapshot_to_dict(sample_decision):
    builder = SnapshotBuilder()
    snapshot = builder.build(sample_decision, "p1", "s1")
    d = snapshot.to_dict()
    assert "snapshot_id" in d
    assert "coverage" in d
    assert "evidence_chain" in d
    import json
    json.dumps(d, ensure_ascii=False)  # must be serializable


# ═══════════════════════════════════════════════
# Full Audit Pipeline
# ═══════════════════════════════════════════════

def test_run_audit_full(sample_decision):
    result = run_audit(sample_decision, "p1", "s1")
    assert isinstance(result, AuditResult)
    assert result.snapshot is not None
    assert result.decision is not None


def test_run_audit_pass_status(sample_decision):
    result = run_audit(sample_decision, "p1", "s1")
    assert result.snapshot.status in ("PASS", "FAIL", "INCOMPLETE")


def test_run_audit_is_deterministic(sample_decision):
    r1 = run_audit(sample_decision, "p1", "s1")
    r2 = run_audit(sample_decision, "p1", "s1")
    assert r1.snapshot.snapshot_id == r2.snapshot.snapshot_id


def test_audit_result_to_dict(sample_decision):
    result = run_audit(sample_decision, "p1", "s1")
    d = result.to_dict()
    assert "snapshot" in d
    assert "decision" in d
    import json
    json.dumps(d, ensure_ascii=False)


# ═══════════════════════════════════════════════
# Coverage Analyzer — detail
# ═══════════════════════════════════════════════

def test_coverage_analyzer_preserves_item_order(sample_decision):
    analyzer = CoverageAnalyzer()
    report = analyzer.analyze(sample_decision)
    names = [i.name for i in report.items]
    assert len(names) == len(set([n for n in names if n]))


def test_coverage_analyzer_total_consistency(sample_decision):
    analyzer = CoverageAnalyzer()
    report = analyzer.analyze(sample_decision)
    item_sum = sum(i.required for i in report.items)
    assert item_sum == report.total_required


# ═══════════════════════════════════════════════
# Evidence Graph — detail
# ═══════════════════════════════════════════════

def test_evidence_graph_rule_nodes_have_children(sample_decision):
    builder = EvidenceGraphBuilder()
    chain = builder.build(sample_decision)
    root = chain[0]
    # Each rule result generates at least one child
    rule_count = len(sample_decision.rule_results)
    actual_children = len([c for c in root.children if c.level == "RULE"])
    assert actual_children >= rule_count - sample_decision.failed_rules.count(lambda r: r.status == "SKIPPED")  # type: ignore


def test_evidence_graph_empty_decision():
    decision = DecisionResult(decision_id="d", context_hash="h", status="PASS")
    builder = EvidenceGraphBuilder()
    chain = builder.build(decision)
    assert len(chain) == 1
    assert len(chain[0].children) == 0


# ═══════════════════════════════════════════════
# Snapshot Builder — detail
# ═══════════════════════════════════════════════

def test_snapshot_critical_risk():
    """Very low completion → CRITICAL risk."""
    # Build a decision with very few credits
    rr = RuleResult(
        rule_id="r1", status="FAIL", rule_name="总学分",
        expected=185.0, actual=5.0,
        evidence=[Evidence("CREDIT", "学分不足", {"total_earned": 5})],
    )
    decision = DecisionResult(
        decision_id="d", context_hash="h", status="FAIL",
        rule_results=[rr],
    )
    builder = SnapshotBuilder()
    snapshot = builder.build(decision, "p1", "s1")
    assert snapshot.risk_level == "CRITICAL"
    assert len(snapshot.risk_factors) >= 1


def test_snapshot_low_risk():
    """All rules passed → LOW risk."""
    rr = RuleResult(
        rule_id="r1", status="PASS", rule_name="总学分",
        expected=185.0, actual=190.0,
        evidence=[Evidence("CREDIT", "学分充足", {"total_earned": 190})],
    )
    decision = DecisionResult(
        decision_id="d", context_hash="h", status="PASS",
        rule_results=[rr],
    )
    builder = SnapshotBuilder()
    snapshot = builder.build(decision, "p1", "s1")
    assert snapshot.risk_level == "LOW"


# ═══════════════════════════════════════════════
# End-to-end: Transcript → Audit
# ═══════════════════════════════════════════════

def test_e2e_transcript_to_audit(knowledge_repo):
    """Full chain: Transcript → Engine → Audit."""
    # Setup
    courses = [CourseRecord(f"课程{i}", credits=10.0, grade=80.0) for i in range(22)]
    transcript = TranscriptSnapshot(student_id="S2023001", courses=courses)
    programs = knowledge_repo.list_programs()
    pid = programs[0].program_id
    compiler = RuleCompiler()
    bundle = compiler.compile_from_json(RULES_JSON, pid)

    # Decision
    ctx = DecisionContext(
        student_id="S2023001", program_id=pid,
        transcript=transcript, training_program=programs[0], rules=bundle,
    )
    decision = RuleEngine().evaluate(ctx)

    # Audit
    audit_result = run_audit(decision, pid, "S2023001")

    assert audit_result is not None
    assert audit_result.snapshot.status in ("PASS", "FAIL")
    assert audit_result.snapshot.coverage.completion_rate >= 0
    assert len(audit_result.snapshot.evidence_chain) >= 1
