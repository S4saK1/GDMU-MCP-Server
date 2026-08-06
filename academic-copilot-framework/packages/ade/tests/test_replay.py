"""
Tests: Snapshot Replay + Diff (M4.6 Tasks 4 & 5)

ReplayEngine diffs two AuditSnapshots and explains why a student's
decision changed (e.g. "Why didn't I graduate last year?").
"""

from __future__ import annotations
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest

from student.models import CourseRecord, TranscriptSnapshot


PLAN_DIR = Path(__file__).resolve().parent.parent / "data" / "plans" / "gdmru"
SEED_PATH = (
    Path(__file__).resolve().parent.parent
    / "knowledge" / "ontology" / "data" / "nursing_seed.json"
)


@pytest.fixture(scope="module")
def repository():
    from knowledge.ontology.repository import OntologyRepository

    files = sorted(PLAN_DIR.glob("*.json"))
    assert files, "nursing compiled plan not found"
    return OntologyRepository.from_compiled_json(files[0], SEED_PATH)


def _snapshot(repository, courses):
    """Run decision + audit for a course list, return the AuditSnapshot."""
    from audit.pipeline import run_audit
    from decision.engine import RuleEngine
    from decision.models import DecisionContext
    from matcher.matcher import build_program_match
    from rule.compiler import RuleCompiler
    from rule.models import RuleBundle

    transcript = TranscriptSnapshot(student_id="S1", courses=courses)
    match_result = build_program_match(transcript, repository, program_id="p1")
    rules = RuleBundle(
        program_id="p1",
        rules=[
            RuleCompiler().compile_rule(
                "totalCredits >= 20", "总学分要求", "p1"
            ),
            RuleCompiler().compile_rule(
                'module["护理学"].credits >= 8', "专业课学分", "p1"
            ),
        ],
    )
    ctx = DecisionContext(
        student_id="S1",
        program_id="p1",
        transcript=transcript,
        training_program=None,  # type: ignore
        rules=rules,
        match_result=match_result,
    )
    decision = RuleEngine().evaluate(ctx)
    return run_audit(decision, "p1", "S1").snapshot


def _base_courses():
    return [
        CourseRecord("军事理论", credits=2.5, grade=85.0, is_passed=True),
        CourseRecord("基础护理学(Ⅰ)", credits=2.0, grade=80.0, is_passed=True),
        CourseRecord("基础护理学(Ⅱ)", credits=3.5, grade=82.0, is_passed=True),
        CourseRecord("生理学(Ⅲ)", credits=3.5, grade=78.0, is_passed=True),
    ]


class TestReplayEngine:
    def test_diff_added_courses_and_credits(self, repository):
        from audit.replay import ReplayEngine

        snapshot_a = _snapshot(repository, _base_courses())
        snapshot_b = _snapshot(
            repository,
            _base_courses()
            + [
                CourseRecord("内科护理学", credits=7.5, grade=88.0, is_passed=True),
                CourseRecord("外科护理学", credits=6.5, grade=85.0, is_passed=True),
            ],
        )

        diff = ReplayEngine().diff(snapshot_a, snapshot_b)
        assert diff.status_change == ("FAIL", "PASS")
        assert diff.passed is True
        assert "内科护理学" in diff.added_passed_courses
        assert "外科护理学" in diff.added_passed_courses
        assert diff.credits_change > 0
        assert any(
            change.rule == "专业课学分"
            and change.status_a == "FAIL"
            and change.status_b == "PASS"
            for change in diff.evidence_changes
        )

    def test_diff_deterministic(self, repository):
        from audit.replay import ReplayEngine

        a = _snapshot(repository, _base_courses())
        b = _snapshot(
            repository,
            _base_courses()
            + [CourseRecord("内科护理学", credits=7.5, grade=88.0, is_passed=True)],
        )
        engine = ReplayEngine()
        assert engine.diff(a, b).to_dict() == engine.diff(a, b).to_dict()

    def test_diff_no_change(self, repository):
        from audit.replay import ReplayEngine

        a = _snapshot(repository, _base_courses())
        b = _snapshot(repository, _base_courses())
        diff = ReplayEngine().diff(a, b)
        assert diff.added_passed_courses == ()
        assert diff.credits_change == 0.0
        assert diff.evidence_changes == ()

    def test_explain_graduation_change(self, repository):
        from audit.replay import ReplayEngine

        a = _snapshot(repository, _base_courses())
        b = _snapshot(
            repository,
            _base_courses()
            + [CourseRecord("内科护理学", credits=7.5, grade=88.0, is_passed=True)],
        )
        explanation = ReplayEngine().explain_graduation_change(a, b)
        assert "FAIL" in explanation
        assert "PASS" in explanation
        assert "内科护理学" in explanation
        assert "学分变化" in explanation

    def test_evidence_change_structure(self, repository):
        from audit.replay import EvidenceChange, ReplayEngine

        a = _snapshot(repository, _base_courses())
        b = _snapshot(repository, _base_courses())
        diff = ReplayEngine().diff(a, b)
        assert all(
            isinstance(c, EvidenceChange) for c in diff.evidence_changes
        )
