"""
Tests: Matcher Benchmark (ADE M4.4)

Covers:
  - 5 nursing golden cases -> matcher metrics
  - Matcher Accuracy / Alias / Equivalent / Unmatched hard metrics
  - determinism (same inputs -> same metrics)
  - benchmark artifacts (metrics / unmatched report / report with hard page)
  - CLI integration
"""

from __future__ import annotations
import argparse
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


@pytest.fixture(scope="module")
def repository():
    from knowledge.ontology.repository import OntologyRepository

    files = sorted(PLAN_DIR.glob("*.json"))
    assert files, "nursing compiled plan not found"
    return OntologyRepository.from_compiled_json(files[0], SEED_PATH)


@pytest.fixture(scope="module")
def occurrences():
    from matcher.models import CourseOccurrence

    result = []
    for case_file in sorted(CASES_DIR.glob("case_*.json")):
        case = json.loads(case_file.read_text(encoding="utf-8"))
        case_id = case.get("case_id", case_file.stem)
        for course in case.get("transcript", {}).get("courses", []):
            result.append(
                CourseOccurrence(
                    case_id=case_id,
                    course_name=course.get("course_name", ""),
                    credits=float(course.get("credits", 0) or 0),
                )
            )
    assert len(result) >= 200
    return result


class TestMatcherBenchmark:
    def test_metrics_over_5_cases(self, occurrences, repository):
        from matcher.benchmark import compute_matcher_metrics

        metrics = compute_matcher_metrics(occurrences, repository)
        assert metrics["total_occurrences"] == len(occurrences)
        assert metrics["matcher_accuracy"] == 1.0
        assert metrics["unmatched_occurrences"] == 0
        assert metrics["alias_match_rate"] == 1.0
        assert metrics["equivalent_match_rate"] == 1.0
        assert metrics["non_exact_resolution_rate"] == 1.0
        assert metrics["alias_matched_occurrences"] > 0
        assert metrics["equivalent_matched_occurrences"] > 0
        assert metrics["alternative_matched_occurrences"] >= 1

    def test_metrics_deterministic(self, occurrences, repository):
        from matcher.benchmark import compute_matcher_metrics

        m1 = compute_matcher_metrics(occurrences, repository)
        m2 = compute_matcher_metrics(occurrences, repository)
        assert m1 == m2

    def test_hard_metrics_targets_present(self, occurrences, repository):
        from matcher.benchmark import (
            HARD_METRICS_TARGETS,
            compute_matcher_metrics,
            render_hard_metrics,
        )

        metrics = compute_matcher_metrics(occurrences, repository)
        page = render_hard_metrics(metrics, rule_accuracy=0.46)
        assert "Hard Metrics" in page
        assert "Rule Accuracy" in page
        assert "Matcher Accuracy" in page
        assert "Alias Match Rate" in page
        assert "Equivalent Match Rate" in page
        assert "Unmatched Courses" in page
        assert "≥ 98%" in page
        assert "≥ 95%" in page
        assert "趋于 0" in page
        for name in (
            "rule_accuracy",
            "matcher_accuracy",
            "alias_match_rate",
            "equivalent_match_rate",
            "unmatched_courses",
        ):
            assert name in HARD_METRICS_TARGETS

    def test_save_artifacts(self, occurrences, repository):
        from matcher.benchmark import (
            compute_dependency_stats,
            compute_matcher_metrics,
            save_matcher_benchmark,
        )

        metrics = compute_matcher_metrics(occurrences, repository)
        dep = compute_dependency_stats(occurrences, repository)
        with tempfile.TemporaryDirectory() as tmp:
            out = save_matcher_benchmark(tmp, metrics, dep, rule_accuracy=0.46)
            assert out.name == "bm-matcher-nursing-v1"
            assert (out / "matcher_metrics.json").exists()
            assert (out / "unmatched_report.json").exists()
            assert (out / "matcher_report.md").exists()

            saved = json.loads(
                (out / "matcher_metrics.json").read_text(encoding="utf-8")
            )
            assert saved["matcher_accuracy"] == 1.0
            assert saved["unmatched_occurrences"] == 0
            assert saved["rule_accuracy"] == 0.46

            report = (out / "matcher_report.md").read_text(encoding="utf-8")
            assert "## Hard Metrics (M4.4)" in report
            assert "## Unmatched Report" in report
            assert "Matcher Accuracy" in report

    def test_dependency_stats(self, occurrences, repository):
        from matcher.benchmark import compute_dependency_stats

        dep = compute_dependency_stats(occurrences, repository)
        assert dep["dependency_checks"] > 0
        assert 0.0 <= dep["dependency_satisfaction_rate"] <= 1.0

    def test_append_hard_metrics_idempotent(self, occurrences, repository):
        from matcher.benchmark import (
            append_hard_metrics_to_report,
            compute_matcher_metrics,
        )

        metrics = compute_matcher_metrics(occurrences, repository)
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "report.md"
            report.write_text("# Benchmark\n\ntext\n", encoding="utf-8")
            assert append_hard_metrics_to_report(report, metrics, 0.46) is True
            text1 = report.read_text(encoding="utf-8")
            assert text1.count("## Hard Metrics (M4.4)") == 1

            assert append_hard_metrics_to_report(report, metrics, 0.46) is True
            text2 = report.read_text(encoding="utf-8")
            assert text2.count("## Hard Metrics (M4.4)") == 1
            assert text2 == text1


class TestMatcherCLI:
    def test_cli_benchmark(self, repository):
        from matcher.cli import cmd_benchmark

        files = sorted(PLAN_DIR.glob("*.json"))
        with tempfile.TemporaryDirectory() as tmp:
            args = argparse.Namespace(
                command="benchmark",
                plan=str(files[0]),
                seed=str(SEED_PATH),
                cases_dir=str(CASES_DIR),
                output=tmp,
            )
            rc = cmd_benchmark(args)
            assert rc == 0
            out = Path(tmp) / "bm-matcher-nursing-v1"
            assert out.is_dir()
            assert (out / "matcher_metrics.json").exists()
            assert (out / "matcher_report.md").exists()
            assert (out / "unmatched_report.json").exists()
