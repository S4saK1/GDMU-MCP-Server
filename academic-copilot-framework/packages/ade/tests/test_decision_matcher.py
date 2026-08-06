"""
Tests: M4.5 Rule Integration - MatcherService + Decision Engine

Covers:
  - MatcherService abstraction (resolve once -> ProgramMatchResult)
  - DecisionContext V2 (match_result four-piece set)
  - CourseEvaluator V2 (consumes match_result, never parses names)
  - Evidence V2 five-layer chain
  - determinism
"""

from __future__ import annotations
import json
import sys
import tempfile
import uuid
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
def ontology_repository():
    from knowledge.ontology.repository import OntologyRepository

    files = sorted(PLAN_DIR.glob("*.json"))
    assert files, "nursing compiled plan not found"
    return OntologyRepository.from_compiled_json(files[0], SEED_PATH)


@pytest.fixture(scope="module")
def service(ontology_repository):
    from decision.services.matcher_service import OntologyMatcherService
    return OntologyMatcherService(ontology_repository)


@pytest.fixture(scope="module")
def transcript():
    return TranscriptSnapshot(
        student_id="S-M45-001",
        courses=[
            CourseRecord("军事理论", credits=2.5, grade=85.0, is_passed=True),
            CourseRecord("内科护理学", credits=7.5, grade=88.0, is_passed=True),
            CourseRecord("艺术鉴赏", credits=2.0, grade=90.0, is_passed=True),
            CourseRecord("医学统计学", credits=3.0, grade=80.0, is_passed=True),
            CourseRecord("军事训练", credits=2.0, grade=92.0, is_passed=True),
            CourseRecord("毕业实习", credits=40.0, grade=95.0, is_passed=True),
        ],
    )


class TestMatcherService:
    def test_resolve_returns_program_match(self, service, transcript):
        result = service.resolve(transcript, None)
        assert result.transcript_hash == transcript.snapshot_hash()
        assert result.total_credits == 57.0
        assert len(result.required_courses) >= 60

    def test_resolve_is_deterministic(self, service, transcript):
        r1 = service.resolve(transcript, None)
        r2 = service.resolve(transcript, None)
        assert r1.to_dict() == r2.to_dict()

    def test_alias_and_equivalent_resolved(self, service, transcript):
        result = service.resolve(transcript, None)
        # 艺术鉴赏 -> 其他自选选修课程 (alias), 医学统计学 -> 卫生统计学 (equiv)
        assert result.course_credits.get("其他自选选修课程", 0.0) == 2.0
        assert result.course_credits.get("卫生统计学(Ⅰ)", 0.0) == 3.0

    def test_matcher_called_exactly_once(self, ontology_repository, transcript):
        """Acceptance: MatcherService.resolve is called exactly once per decision."""
        from decision.pipeline import run_decision
        from decision.services.matcher_service import OntologyMatcherService

        calls = {"count": 0}

        class CountingService:
            def resolve(self, transcript, program):
                calls["count"] += 1
                return OntologyMatcherService(ontology_repository).resolve(
                    transcript, program
                )

        svc = CountingService()
        from knowledge.builder import build_projection
        from knowledge.repository import KnowledgeRepository

        db = str(
            Path(tempfile.gettempdir()) / f"_m45_{uuid.uuid4().hex[:8]}.sqlite"
        )
        build_projection(str(PLAN_DIR), db_path=db)
        repo = KnowledgeRepository(db)
        program = repo.list_programs()[0]
        run_decision(
            transcript,
            program.program_id,
            repo,
            rules_json_path=None,
            matcher_service=svc,
        )
        assert calls["count"] == 1  # one resolve per decision
        Path(db).unlink(missing_ok=True)


class TestDecisionContextV2:
    def test_context_carries_match_result(self, service, transcript):
        from decision.models import DecisionContext
        from rule.compiler import RuleCompiler
        from rule.models import RuleBundle

        match = service.resolve(transcript, None)
        rule = RuleCompiler().compile_rule(
            "totalCredits >= 50", "总学分", "p1"
        )
        ctx = DecisionContext(
            student_id="S1",
            program_id="p1",
            transcript=transcript,
            training_program=None,  # type: ignore
            rules=RuleBundle(program_id="p1", rules=[rule]),
            match_result=match,
        )
        assert ctx.match_result is not None
        assert ctx.context_hash

    def test_context_hash_deterministic(self, service, transcript):
        from decision.models import DecisionContext
        from rule.compiler import RuleCompiler
        from rule.models import RuleBundle

        rule = RuleCompiler().compile_rule(
            "totalCredits >= 50", "总学分", "p1"
        )
        kwargs = dict(
            student_id="S1",
            program_id="p1",
            transcript=transcript,
            training_program=None,
            rules=RuleBundle(program_id="p1", rules=[rule]),
            match_result=service.resolve(transcript, None),
        )
        ctx1 = DecisionContext(**kwargs)
        ctx2 = DecisionContext(**kwargs)
        assert ctx1.context_hash == ctx2.context_hash


class TestCourseEvaluatorV2:
    def _context(self, service, transcript, expression, name):
        from decision.models import DecisionContext
        from rule.compiler import RuleCompiler
        from rule.models import RuleBundle

        rule = RuleCompiler().compile_rule(expression, name, "p1")
        return DecisionContext(
            student_id="S1",
            program_id="p1",
            transcript=transcript,
            training_program=None,  # type: ignore
            rules=RuleBundle(program_id="p1", rules=[rule]),
            match_result=service.resolve(transcript, None),
        )

    def test_module_credits_from_match_result(self, service, transcript):
        from decision.evaluator import CreditEvaluator

        ctx = self._context(
            service, transcript,
            'module["实习"].credits >= 40', "实习学分",
        )
        result = CreditEvaluator().evaluate(ctx.rules.rules[0], ctx)
        assert result is not None
        assert result.is_pass
        assert result.actual == 40.0

    def test_total_credits_from_match_result(self, service, transcript):
        from decision.evaluator import CreditEvaluator

        ctx = self._context(
            service, transcript, "totalCredits >= 57", "总学分",
        )
        result = CreditEvaluator().evaluate(ctx.rules.rules[0], ctx)
        assert result is not None
        assert result.is_pass
        assert result.actual == 57.0

    def test_course_passed_from_match_result(self, service, transcript):
        from decision.evaluator import CourseEvaluator

        ctx = self._context(
            service, transcript,
            'module["军事训练"].passed == true', "军事训练通过",
        )
        result = CourseEvaluator().evaluate(ctx.rules.rules[0], ctx)
        assert result is not None
        assert result.is_pass
        assert result.actual == 1.0

    def test_course_fail_from_match_result(self, service, transcript):
        from decision.evaluator import CourseEvaluator

        ctx = self._context(
            service, transcript,
            'module["毕业论文"].passed == true', "毕业论文通过",
        )
        result = CourseEvaluator().evaluate(ctx.rules.rules[0], ctx)
        assert result is not None
        assert not result.is_pass
        assert result.actual == 0.0


class TestEvidenceV2:
    def test_five_layer_chain(self, service, transcript):
        from decision.evaluator import CreditEvaluator
        from decision.models import DecisionContext
        from rule.compiler import RuleCompiler
        from rule.models import RuleBundle

        rule = RuleCompiler().compile_rule(
            'module["实习"].credits >= 40', "实习学分", "p1"
        )
        ctx = DecisionContext(
            student_id="S1",
            program_id="p1",
            transcript=transcript,
            training_program=None,  # type: ignore
            rules=RuleBundle(program_id="p1", rules=[rule]),
            match_result=service.resolve(transcript, None),
        )
        result = CreditEvaluator().evaluate(rule, ctx)
        assert result is not None
        ev = result.evidence[0]
        assert ev.student_course == "毕业实习"
        assert ev.canonical_course == "毕业实习"
        assert ev.requirement
        assert ev.rule == "实习学分"
        chain = ev.to_dict()["chain"]
        assert set(chain) == {
            "student_course", "alias", "canonical_course",
            "requirement", "rule",
        }

    def test_alias_recorded_in_chain(self, service, transcript):
        from decision.evaluator import CreditEvaluator
        from decision.models import DecisionContext
        from rule.compiler import RuleCompiler
        from rule.models import RuleBundle

        rule = RuleCompiler().compile_rule(
            'module["其他自选选修课程"].credits >= 2', "艺术类选修学分", "p1"
        )
        ctx = DecisionContext(
            student_id="S1",
            program_id="p1",
            transcript=transcript,
            training_program=None,  # type: ignore
            rules=RuleBundle(program_id="p1", rules=[rule]),
            match_result=service.resolve(transcript, None),
        )
        result = CreditEvaluator().evaluate(rule, ctx)
        assert result is not None
        ev = result.evidence[0]
        assert ev.student_course == "艺术鉴赏"
        assert ev.alias == "艺术鉴赏"      # matched by ALIAS stage
        assert ev.canonical_course == "其他自选选修课程"
        assert ev.rule == "艺术类选修学分"
