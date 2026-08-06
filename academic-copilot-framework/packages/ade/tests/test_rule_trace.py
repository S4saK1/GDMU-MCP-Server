"""
Tests: RuleTrace - Rule Explainability (Epic 2)

Five-layer explanation: Rule -> Requirement -> Matched Course -> Evidence
-> Decision. Not a log: a real explanation object.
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
def decision():
    from decision.engine import RuleEngine
    from decision.models import DecisionContext
    from knowledge.ontology.repository import OntologyRepository
    from matcher.matcher import build_program_match
    from rule.compiler import RuleCompiler
    from rule.models import RuleBundle

    files = sorted(PLAN_DIR.glob("*.json"))
    repository = OntologyRepository.from_compiled_json(files[0], SEED_PATH)
    transcript = TranscriptSnapshot(
        student_id="S1",
        courses=[
            CourseRecord("艺术鉴赏", credits=2.0, grade=90.0, is_passed=True),
            CourseRecord("毕业实习", credits=40.0, grade=95.0, is_passed=True),
            CourseRecord("医学统计学", credits=3.0, grade=80.0, is_passed=True),
        ],
    )
    match = build_program_match(transcript, repository, program_id="p1")
    rules = RuleBundle(
        program_id="p1",
        rules=[
            RuleCompiler().compile_rule(
                'module["实习"].credits >= 40', "实习学分", "p1"
            ),
            RuleCompiler().compile_rule(
                'module["其他自选选修课程"].credits >= 2',
                "艺术类选修学分",
                "p1",
            ),
        ],
    )
    ctx = DecisionContext(
        student_id="S1",
        program_id="p1",
        transcript=transcript,
        training_program=None,  # type: ignore
        rules=rules,
        match_result=match,
    )
    return RuleEngine().evaluate(ctx)


class TestRuleTrace:
    def test_trace_five_layers(self, decision):
        from audit.trace import RuleTracer

        traces = RuleTracer().trace_decision(decision, case_id="case_1")
        assert len(traces) == 2

        internship = next(t for t in traces if t.rule_name == "实习学分")
        assert internship.status == "PASS"
        assert internship.requirement  # Requirement layer
        assert "毕业实习" in internship.matched_courses  # Matched Course layer
        assert internship.evidence  # Evidence layer
        assert internship.decision_id  # Decision layer
        assert internship.decision_status == "PASS"

    def test_trace_alias_chain(self, decision):
        from audit.trace import RuleTracer

        trace = next(
            t for t in RuleTracer().trace_decision(decision)
            if t.rule_name == "艺术类选修学分"
        )
        assert trace.status == "PASS"
        assert "艺术鉴赏" in trace.matched_courses
        chain = trace.evidence[0].get("chain", {})
        assert chain["student_course"] == "艺术鉴赏"
        assert chain["canonical_course"] == "其他自选选修课程"
        assert chain["rule"] == "艺术类选修学分"

    def test_render_is_explanation(self, decision):
        from audit.trace import RuleTracer

        trace = RuleTracer().trace_decision(decision)[0]
        text = trace.render()
        assert "Rule:" in text
        assert "Requirement:" in text
        assert "Matched Course:" in text
        assert "Evidence:" in text
        assert "Decision:" in text

    def test_trace_deterministic(self, decision):
        from audit.trace import RuleTracer

        tracer = RuleTracer()
        t1 = tracer.trace_decision(decision, case_id="c1")
        t2 = tracer.trace_decision(decision, case_id="c1")
        assert [t.to_dict() for t in t1] == [t.to_dict() for t in t2]

    def test_trace_all(self, decision):
        from audit.trace import RuleTracer

        traces = RuleTracer().trace_all([("c1", decision), ("c2", decision)])
        assert len(traces) == 4
        assert {t.case_id for t in traces} == {"c1", "c2"}
