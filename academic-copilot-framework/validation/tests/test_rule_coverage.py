"""
Tests: Rule Coverage (Epic 2)

Covers:
  - never-hit / low-hit / insufficient-evidence classification
  - deterministic analysis
  - JSON artifact structure
"""

from __future__ import annotations
import json
import sys
import tempfile
from pathlib import Path

# Path setup
_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
_VALIDATION_ROOT = Path(__file__).resolve().parent.parent
_ADE_ROOT = _PROJECT_ROOT / "packages" / "ade"

for p in [str(_VALIDATION_ROOT), str(_ADE_ROOT), str(_PROJECT_ROOT)]:
    if p not in sys.path:
        sys.path.insert(0, p)

import pytest


PLAN_DIR = _ADE_ROOT / "data" / "plans" / "gdmru"
SEED_PATH = _ADE_ROOT / "knowledge" / "ontology" / "data" / "nursing_seed.json"
CASES_DIR = _VALIDATION_ROOT / "cases" / "nursing"
RULES_REAL = CASES_DIR / "nursing_2023_rules_real.json"


def _build_traces():
    """Run the real pipeline once and return RuleTraces."""
    from audit.trace import RuleTracer
    from golden.dataset import GoldenDataset
    from knowledge.builder import build_projection
    from knowledge.repository import KnowledgeRepository
    from runner import ADEValidationRunner

    db = str(Path(tempfile.gettempdir()) / "_rule_coverage.sqlite")
    build_projection(str(_ADE_ROOT / "data" / "plans"), db_path=db)
    repo = KnowledgeRepository(db)

    cases = GoldenDataset(CASES_DIR).load()
    runner = ADEValidationRunner()
    tracer = RuleTracer()
    traces = []
    for case in cases:
        result = runner.run_case(case, repo, str(RULES_REAL))
        assert result.decision_success
        traces.extend(
            tracer.trace_decision(result.decision_result, case_id=case.case_id)
        )
    Path(db).unlink(missing_ok=True)
    return traces


@pytest.fixture(scope="module")
def coverage():
    from rule_coverage.analyzer import RuleCoverageAnalyzer
    return RuleCoverageAnalyzer().analyze(_build_traces())


class TestRuleCoverage:
    def test_structure(self, coverage):
        assert coverage["total_rules"] == 10
        assert coverage["total_decisions"] == 100
        assert "overall_pass_rate" in coverage
        assert set(coverage["categories"]) == {
            "never_hit", "low_hit", "insufficient_evidence",
        }
        assert len(coverage["rules"]) == 10

    def test_per_rule_fields(self, coverage):
        for rule in coverage["rules"]:
            for key in (
                "rule_name", "evaluated", "passed", "failed", "skipped",
                "pass_rate", "never_hit", "low_hit",
                "insufficient_evidence", "evidence_count",
                "evidence_with_matched_courses", "decisions",
            ):
                assert key in rule, key
            assert rule["evaluated"] == 10

    def test_never_hit_contains_total_credits(self, coverage):
        # 总学分要求 passes only on the synthetic full-credit cases:
        # 3/10 -> low hit (real transcripts are all below 185).
        assert "总学分要求" in coverage["categories"]["low_hit"]
        entry = next(
            r for r in coverage["rules"] if r["rule_name"] == "总学分要求"
        )
        assert entry["pass_rate"] == 0.3
        assert entry["never_hit"] is False
        assert entry["low_hit"] is True

    def test_insufficient_evidence(self, coverage):
        # Certificate rule has no course evidence (no certificate data, v0.1).
        assert "第二课堂成绩单" in coverage["categories"]["insufficient_evidence"]

    def test_module_rules_have_course_evidence(self, coverage):
        entry = next(
            r for r in coverage["rules"] if r["rule_name"] == "实习学分"
        )
        assert entry["insufficient_evidence"] is False
        assert entry["evidence_with_matched_courses"] >= 3

    def test_deterministic(self):
        from rule_coverage.analyzer import RuleCoverageAnalyzer

        analyzer = RuleCoverageAnalyzer()
        traces = _build_traces()
        assert analyzer.analyze(traces) == analyzer.analyze(traces)
        assert analyzer.analyze([])["total_decisions"] == 0

    def test_artifact_written_by_main(self, monkeypatch):
        from rule_coverage import analyzer as module

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "rule_coverage.json"
            monkeypatch.setattr(module, "DEFAULT_OUTPUT", target)
            rc = module.main()
            assert rc == 0
            assert target.exists()
            data = json.loads(target.read_text(encoding="utf-8"))
            assert data["total_rules"] == 10
            assert data["total_decisions"] == 100
