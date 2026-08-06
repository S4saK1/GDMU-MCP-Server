"""
Validation Pipeline Unit Tests — ADE Validation Workspace

Tests for:
  - TranscriptAdapter: conversion and validation
  - GoldenDataset: loading and case structure
  - AuditComparator: comparison logic
  - End-to-end pipeline

Isolated from core ADE tests — uses temp directories.
"""

from __future__ import annotations
import json
import tempfile
import sys
from pathlib import Path

# Path setup
_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
_VALIDATION_ROOT = Path(__file__).resolve().parent.parent
_ADE_ROOT = _PROJECT_ROOT / "packages" / "ade"

for p in [str(_VALIDATION_ROOT), str(_ADE_ROOT), str(_PROJECT_ROOT)]:
    if p not in sys.path:
        sys.path.insert(0, p)

import pytest


# ═══════════════════════════════════════════════
# TranscriptAdapter Tests
# ═══════════════════════════════════════════════

class TestTranscriptAdapter:
    """Test TranscriptAdapter conversion and validation."""

    def test_from_dict_valid(self):
        from adapter.transcript_adapter import TranscriptAdapter
        data = {
            "student_id": "TEST001",
            "gpa": 3.5,
            "source": "test",
            "courses": [
                {
                    "course_name": "测试课程1",
                    "credits": 3.0,
                    "grade": 85,
                    "course_type": "必修",
                    "is_passed": True,
                },
                {
                    "course_name": "测试课程2",
                    "credits": 2.0,
                    "grade": 55,
                    "course_type": "选修",
                    "is_passed": False,
                },
            ],
        }
        adapter = TranscriptAdapter()
        snapshot = adapter.from_dict(data)

        assert snapshot.student_id == "TEST001"
        assert snapshot.gpa == 3.5
        assert snapshot.course_count == 2
        assert len(snapshot.passed_courses) == 1
        assert snapshot.total_credits_earned == 3.0  # only passed course

    def test_from_dict_empty_courses(self):
        from adapter.transcript_adapter import TranscriptAdapter
        adapter = TranscriptAdapter()
        with pytest.raises(ValueError, match="at least one course"):
            adapter.from_dict({"student_id": "TEST002", "courses": []})

    def test_from_dict_missing_student_id(self):
        from adapter.transcript_adapter import TranscriptAdapter
        adapter = TranscriptAdapter()
        with pytest.raises(ValueError, match="student_id is required"):
            adapter.from_dict({
                "student_id": "",
                "courses": [{"course_name": "测试", "credits": 3.0}],
            })

    def test_course_type_normalization(self):
        from adapter.transcript_adapter import TranscriptAdapter, _normalize_course_type
        assert _normalize_course_type("required") == "必修"
        assert _normalize_course_type("elective") == "选修"
        assert _normalize_course_type("practice") == "实践"
        assert _normalize_course_type("必修") == "必修"

    def test_passed_detection(self):
        from adapter.transcript_adapter import _normalize_passed
        assert _normalize_passed(None, 85) is True
        assert _normalize_passed(None, 55) is False
        assert _normalize_passed("优秀", None) is True
        assert _normalize_passed("不及格", None) is False
        assert _normalize_passed(None, 60) is True
        assert _normalize_passed(None, 59) is False

    def test_snapshot_hash_deterministic(self):
        from adapter.transcript_adapter import TranscriptAdapter
        data = {
            "student_id": "TEST003",
            "courses": [
                {"course_name": "课程A", "credits": 3.0, "grade": 80},
                {"course_name": "课程B", "credits": 2.0, "grade": 75},
            ],
        }
        adapter = TranscriptAdapter()
        s1 = adapter.from_dict(data)
        s2 = adapter.from_dict(data)
        assert s1.snapshot_hash() == s2.snapshot_hash()

    def test_json_roundtrip(self):
        from adapter.transcript_adapter import TranscriptAdapter
        import tempfile, os

        data = {
            "student_id": "TEST004",
            "courses": [
                {"course_name": "课程A", "credits": 3.0, "grade": 80, "course_type": "必修"},
            ],
        }
        adapter = TranscriptAdapter()
        snapshot = adapter.from_dict(data)

        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        ) as f:
            json.dump(data, f)
            tmp_path = f.name

        try:
            loaded = adapter.from_json(tmp_path)
            assert loaded.student_id == snapshot.student_id
            assert loaded.snapshot_hash() == snapshot.snapshot_hash()
        finally:
            os.unlink(tmp_path)


# ═══════════════════════════════════════════════
# GoldenDataset Tests
# ═══════════════════════════════════════════════

class TestGoldenDataset:
    """Test GoldenDataset loading."""

    def test_load_nursing_cases(self):
        from golden.dataset import GoldenDataset
        cases_dir = (
            Path(__file__).resolve().parent.parent / "cases" / "nursing"
        )
        assert cases_dir.exists(), f"Cases dir not found: {cases_dir}"

        ds = GoldenDataset(cases_dir)
        cases = ds.load()

        assert len(cases) == 10, f"Expected 10 cases, got {len(cases)}"

        # Verify case IDs
        case_ids = {c.case_id for c in cases}
        expected_ids = {
            "nursing_case_001",
            "nursing_case_002",
            "nursing_case_003",
            "nursing_case_004",
            "nursing_case_005",
            "nursing_case_006",
            "nursing_case_007",
            "nursing_case_008",
            "nursing_case_009",
            "nursing_case_010",
        }
        assert case_ids == expected_ids

    def test_expected_distribution(self):
        from golden.dataset import GoldenDataset
        cases_dir = (
            Path(__file__).resolve().parent.parent / "cases" / "nursing"
        )
        ds = GoldenDataset(cases_dir)
        cases = ds.load()

        pass_cases = [c for c in cases if c.expected_overall == "PASS"]
        fail_cases = [c for c in cases if c.expected_overall == "FAIL"]

        assert len(pass_cases) == 5, f"Expected 5 PASS cases, got {len(pass_cases)}"
        assert len(fail_cases) == 5, f"Expected 5 FAIL cases, got {len(fail_cases)}"

    def test_cases_have_transcripts(self):
        from golden.dataset import GoldenDataset
        cases_dir = (
            Path(__file__).resolve().parent.parent / "cases" / "nursing"
        )
        ds = GoldenDataset(cases_dir)
        for case in ds.load():
            assert "student_id" in case.raw_transcript
            assert "courses" in case.raw_transcript
            assert len(case.raw_transcript["courses"]) > 0

    def test_cases_have_manual_findings(self):
        from golden.dataset import GoldenDataset
        cases_dir = (
            Path(__file__).resolve().parent.parent / "cases" / "nursing"
        )
        ds = GoldenDataset(cases_dir)
        for case in ds.load():
            assert len(case.manual_findings) > 0
            for mf in case.manual_findings:
                assert mf.rule_name
                assert mf.expected_status in ("PASS", "FAIL")

    def test_case_hash_reproducible(self):
        from golden.dataset import GoldenDataset
        cases_dir = (
            Path(__file__).resolve().parent.parent / "cases" / "nursing"
        )
        ds = GoldenDataset(cases_dir)
        for case in ds.load():
            h1 = case.case_hash
            h2 = case.case_hash
            assert h1 == h2, f"Case hash not deterministic for {case.case_id}"

    def test_summary(self):
        from golden.dataset import GoldenDataset
        cases_dir = (
            Path(__file__).resolve().parent.parent / "cases" / "nursing"
        )
        ds = GoldenDataset(cases_dir)
        ds.load()
        summary = ds.summary()
        assert summary["total_cases"] == 10
        assert summary["expected_pass"] == 5
        assert summary["expected_fail"] == 5
        assert "nursing" in summary["by_tag"]


# ═══════════════════════════════════════════════
# AuditComparator Tests
# ═══════════════════════════════════════════════

class TestAuditComparator:
    """Test AuditComparator comparison logic."""

    def test_perfect_match(self):
        from comparator.comparator import AuditComparator
        from golden.dataset import GoldenCase, ManualFinding

        # Create a mock golden case
        case = GoldenCase(
            case_id="test_match",
            student_id="TEST",
            description="test",
            expected_overall="PASS",
            raw_transcript={"student_id": "TEST", "courses": []},
            manual_findings=[
                ManualFinding("rule_a", "PASS"),
                ManualFinding("rule_b", "PASS"),
            ],
        )

        # Create a mock decision result
        class MockRuleResult:
            def __init__(self, name, status, actual):
                self.rule_name = name
                self.status = status
                self.actual = actual
                self.rule_id = "test"

        class MockDecisionResult:
            def __init__(self):
                self.status = "PASS"
                self.rule_results = [
                    MockRuleResult("rule_a", "PASS", 100.0),
                    MockRuleResult("rule_b", "PASS", 50.0),
                ]

        comparator = AuditComparator()
        result = comparator.compare(MockDecisionResult(), case)

        assert result.overall_match is True
        assert result.matched_rules == 2
        assert result.mismatched_rules == 0
        assert result.false_positives == 0
        assert result.false_negatives == 0

    def test_overall_mismatch(self):
        from comparator.comparator import AuditComparator
        from golden.dataset import GoldenCase, ManualFinding

        case = GoldenCase(
            case_id="test_mismatch",
            student_id="TEST",
            description="test",
            expected_overall="PASS",
            raw_transcript={"student_id": "TEST", "courses": []},
            manual_findings=[ManualFinding("rule_a", "PASS")],
        )

        class MockRuleResult:
            def __init__(self, name, status, actual):
                self.rule_name = name
                self.status = status
                self.actual = actual
                self.rule_id = "test"

        class MockDecisionResult:
            def __init__(self):
                self.status = "FAIL"
                self.rule_results = [
                    MockRuleResult("rule_a", "FAIL", 0.0),
                ]

        comparator = AuditComparator()
        result = comparator.compare(MockDecisionResult(), case)

        assert result.overall_match is False
        assert result.ade_overall == "FAIL"
        assert result.manual_overall == "PASS"
        assert result.false_positives == 1  # ADE FAIL but manual PASS

    def test_false_negative(self):
        from comparator.comparator import AuditComparator
        from golden.dataset import GoldenCase, ManualFinding

        case = GoldenCase(
            case_id="test_fn",
            student_id="TEST",
            description="test",
            expected_overall="FAIL",
            raw_transcript={"student_id": "TEST", "courses": []},
            manual_findings=[ManualFinding("rule_a", "FAIL")],
        )

        class MockRuleResult:
            def __init__(self, name, status, actual):
                self.rule_name = name
                self.status = status
                self.actual = actual
                self.rule_id = "test"

        class MockDecisionResult:
            def __init__(self):
                self.status = "PASS"
                self.rule_results = [
                    MockRuleResult("rule_a", "PASS", 100.0),
                ]

        comparator = AuditComparator()
        result = comparator.compare(MockDecisionResult(), case)

        assert result.overall_match is False
        assert result.false_negatives == 1  # ADE PASS but manual FAIL

    def test_aggregate_metrics(self):
        from comparator.comparator import compute_aggregate, ComparisonResult

        results = [
            ComparisonResult(
                case_id="c1", student_id="s1",
                overall_match=True, ade_overall="PASS", manual_overall="PASS",
                total_rules=2, matched_rules=2, mismatched_rules=0,
            ),
            ComparisonResult(
                case_id="c2", student_id="s2",
                overall_match=True, ade_overall="FAIL", manual_overall="FAIL",
                total_rules=2, matched_rules=2, mismatched_rules=0,
            ),
            ComparisonResult(
                case_id="c3", student_id="s3",
                overall_match=False, ade_overall="FAIL", manual_overall="PASS",
                total_rules=2, matched_rules=1, mismatched_rules=1,
                false_positives=1,
            ),
        ]

        metrics = compute_aggregate(results)

        assert metrics.total_cases == 3
        assert metrics.overall_matches == 2
        assert metrics.overall_accuracy == 2 / 3

        # Confusion matrix
        assert metrics.true_positive == 1   # ADE PASS, manual PASS
        assert metrics.true_negative == 1   # ADE FAIL, manual FAIL
        assert metrics.false_positive == 1  # ADE FAIL, manual PASS
        assert metrics.false_negative == 0  # ADE PASS, manual FAIL

        # Metrics: TP=1, FP=1, FN=0
        # Precision = TP/(TP+FP) = 1/2 = 0.5
        # Recall = TP/(TP+FN) = 1/1 = 1.0
        # F1 = 2*0.5*1/(0.5+1) = 2/3 ≈ 0.6667
        assert metrics.precision == 0.5
        assert metrics.recall == 1.0
        assert abs(metrics.f1_score - 0.6667) < 0.001


# ═══════════════════════════════════════════════
# Reporter Tests
# ═══════════════════════════════════════════════

class TestReporter:
    """Test ValidationReporter."""

    def test_generate_report(self):
        from comparator.comparator import compute_aggregate, ComparisonResult
        from reporter.reporter import ValidationReporter

        results = [
            ComparisonResult(
                case_id="c1", student_id="s1",
                overall_match=True, ade_overall="PASS", manual_overall="PASS",
                total_rules=2, matched_rules=2, mismatched_rules=0,
                description="test",
            ),
        ]
        metrics = compute_aggregate(results)

        reporter = ValidationReporter()
        report = reporter.generate(metrics, title="Test Report")

        assert report.title == "Test Report"
        assert report.metrics.total_cases == 1

    def test_save_report(self):
        from comparator.comparator import compute_aggregate, ComparisonResult
        from reporter.reporter import ValidationReporter
        import tempfile, os

        results = [
            ComparisonResult(
                case_id="c1", student_id="s1",
                overall_match=True, ade_overall="PASS", manual_overall="PASS",
                total_rules=2, matched_rules=2, mismatched_rules=0,
                description="test",
            ),
        ]
        metrics = compute_aggregate(results)

        reporter = ValidationReporter()
        report = reporter.generate(metrics, title="Test Report")

        with tempfile.TemporaryDirectory() as tmpdir:
            json_path, md_path = reporter.save(report, tmpdir, "test_report")

            assert Path(json_path).exists()
            assert Path(md_path).exists()

            # Verify JSON content
            with open(json_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            assert data["title"] == "Test Report"
            assert "metrics" in data

            # Verify Markdown content
            with open(md_path, "r", encoding="utf-8") as f:
                md_content = f.read()
            assert "Test Report" in md_content
            assert "混淆矩阵" in md_content or "Confusion" in md_content
