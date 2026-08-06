"""
Tests: Academic Matcher (ADE M4.4 / ADR-0025)

Covers the pipeline:
    Normalize -> Alias -> Equivalent -> Dependency -> Alternative
        -> Match -> MatchEvidence

And the mandatory evidence fields:
    matched_by / confidence / canonical_course / reason
"""

from __future__ import annotations
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest

from knowledge.ontology.repository import OntologyRepository
from matcher.matcher import AcademicMatcher


PLAN_DIR = Path(__file__).resolve().parent.parent / "data" / "plans" / "gdmru"
SEED_PATH = (
    Path(__file__).resolve().parent.parent
    / "knowledge" / "ontology" / "data" / "nursing_seed.json"
)


@pytest.fixture(scope="module")
def repository():
    files = sorted(PLAN_DIR.glob("*.json"))
    assert files, "nursing compiled plan not found"
    return OntologyRepository.from_compiled_json(files[0], SEED_PATH)


class TestMatchPipeline:
    def test_canonical_exact(self, repository):
        result = AcademicMatcher().match("军事理论", repository)
        assert result.matched is True
        assert result.matched_by == "CANONICAL"
        assert result.canonical_course == "军事理论"
        assert result.evidence.confidence == 1.0

    def test_canonical_after_normalize(self, repository):
        # plan stores half-width parentheses; full-width query still matches.
        result = AcademicMatcher().match("生理学（Ⅲ）", repository)
        assert result.matched is True
        assert result.matched_by == "CANONICAL"
        assert result.canonical_course == "生理学(Ⅲ)"

    def test_alias_stage(self, repository):
        result = AcademicMatcher().match("艺术鉴赏", repository)
        assert result.matched is True
        assert result.matched_by == "ALIAS"
        assert result.canonical_course == "其他自选选修课程"
        assert result.evidence.confidence == 0.85

    def test_equivalent_stage(self, repository):
        result = AcademicMatcher().match("医学统计学", repository)
        assert result.matched is True
        assert result.matched_by == "EQUIVALENT"
        assert result.canonical_course == "卫生统计学(Ⅰ)"
        assert result.evidence.confidence == 0.8

    def test_alternative_stage(self, repository):
        result = AcademicMatcher().match("老年康复护理", repository)
        assert result.matched is True
        assert result.matched_by == "ALTERNATIVE"
        assert result.canonical_course == "康复护理学"
        assert result.evidence.confidence == 0.7

    def test_dependency_attached(self, repository):
        result = AcademicMatcher().match("内科护理学", repository)
        assert result.matched is True
        assert len(result.dependencies) >= 1
        assert result.dependencies[0].prerequisite == "基础护理学(Ⅰ)"

    def test_unmatched(self, repository):
        result = AcademicMatcher().match("完全不存在的课程XYZ", repository)
        assert result.matched is False
        assert result.matched_by == "NONE"
        assert result.canonical_course == ""
        assert result.evidence.confidence == 0.0


class TestMatchEvidence:
    def test_required_fields_present(self, repository):
        for query in ("军事理论", "艺术鉴赏", "医学统计学", "老年康复护理"):
            result = AcademicMatcher().match(query, repository)
            ev = result.evidence
            assert ev.matched_by
            assert 0.0 <= ev.confidence <= 1.0
            assert ev.canonical_course
            assert ev.reason
            assert ev.stage_trace

    def test_evidence_trace_has_all_stages(self, repository):
        result = AcademicMatcher().match("艺术鉴赏", repository)
        stages = [s for s, _ in result.evidence.stage_trace]
        assert "NORMALIZE" in stages
        assert "ALIAS" in stages
        assert "EQUIVALENT" in stages
        assert "DEPENDENCY" in stages
        assert "ALTERNATIVE" in stages
        assert "MATCH" in stages
        assert "MATCH_EVIDENCE" in stages


class TestDeterminism:
    def test_same_query_same_result(self, repository):
        matcher = AcademicMatcher()
        for query in ("艺术鉴赏", "医学统计学", "军事理论", "未知课程"):
            r1 = matcher.match(query, repository)
            r2 = matcher.match(query, repository)
            assert r1.to_dict() == r2.to_dict()

    def test_matcher_pure_no_state(self, repository):
        matcher = AcademicMatcher()
        r1 = matcher.match("艺术鉴赏", repository)
        r2 = matcher.match("艺术鉴赏", repository)
        assert r1.evidence.stage_trace == r2.evidence.stage_trace
