"""
Phase 3 Integration Tests — ADE Validation Workspace

Tests for:
  - BenchmarkIdentity (creation, hash, determinism)
  - BenchmarkRunner (execution, save, replay)
  - ValidationKnowledgeRepo (JSON mode, program resolution)
  - CLI commands (validate, list)
  - ADR-0022 Gate Check
  - Rule Golden Set comparison

All Phase 1+2 tests must still pass.
"""

from __future__ import annotations
import json
import sys
import tempfile
import os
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
# BenchmarkIdentity Tests
# ═══════════════════════════════════════════════

class TestBenchmarkIdentity:
    """Test BenchmarkIdentity creation and hash determinism."""

    def test_create_identity(self):
        from benchmark import BenchmarkIdentity
        identity = BenchmarkIdentity.create(
            benchmark_version="2026.08-v1",
            ade_version="Stage 4.5",
            dataset_version="2026.08.001",
            rules_version="nursing_2023_rules-v1",
            program_version="nursing_2023-v1",
            mode="mock",
            major="nursing",
        )
        assert identity.benchmark_id.startswith("bm-")
        assert "nursing" in identity.benchmark_id
        assert identity.ade_version == "Stage 4.5"
        assert identity.mode == "mock"

    def test_hash_deterministic(self):
        from benchmark import BenchmarkIdentity
        id1 = BenchmarkIdentity.create(
            benchmark_version="2026.08-v1",
            ade_version="Stage 4.5",
            dataset_version="2026.08.001",
            rules_version="nursing_2023_rules-v1",
            program_version="nursing_2023-v1",
            mode="mock",
            major="nursing",
        )
        id2 = BenchmarkIdentity.create(
            benchmark_version="2026.08-v1",
            ade_version="Stage 4.5",
            dataset_version="2026.08.001",
            rules_version="nursing_2023_rules-v1",
            program_version="nursing_2023-v1",
            mode="mock",
            major="nursing",
        )
        assert id1.compute_hash() == id2.compute_hash()

    def test_hash_different_for_different_versions(self):
        from benchmark import BenchmarkIdentity
        id1 = BenchmarkIdentity.create(
            benchmark_version="2026.08-v1",
            ade_version="Stage 4.5",
            dataset_version="2026.08.001",
            rules_version="v1",
            program_version="v1",
            mode="mock",
            major="nursing",
        )
        id2 = BenchmarkIdentity.create(
            benchmark_version="2026.08-v2",
            ade_version="Stage 4.5",
            dataset_version="2026.08.001",
            rules_version="v1",
            program_version="v1",
            mode="mock",
            major="nursing",
        )
        assert id1.compute_hash() != id2.compute_hash()

    def test_to_dict(self):
        from benchmark import BenchmarkIdentity
        identity = BenchmarkIdentity.create(
            benchmark_version="2026.08-v1",
            ade_version="Stage 4.5",
            dataset_version="2026.08.001",
            rules_version="nursing_2023_rules-v1",
            program_version="nursing_2023-v1",
            mode="real",
            major="nursing",
            case_count=5,
        )
        d = identity.to_dict()
        assert d["benchmark_id"].startswith("bm-")
        assert d["benchmark_hash"] == identity.compute_hash()
        assert d["mode"] == "real"
        assert d["case_count"] == 5


# ═══════════════════════════════════════════════
# BenchmarkRunner Tests
# ═══════════════════════════════════════════════

class TestBenchmarkRunner:
    """Test BenchmarkRunner execution."""

    @pytest.fixture
    def sample_cases(self):
        from golden.dataset import GoldenCase, ManualFinding
        return [
            GoldenCase(
                case_id="bm_case_001",
                student_id="BM001",
                description="Benchmark test case 1",
                expected_overall="PASS",
                raw_transcript={
                    "student_id": "BM001",
                    "source": "test",
                    "courses": [
                        {"course_name": "测试课程", "credits": 3.0, "grade": 85,
                         "course_type": "必修", "is_passed": True},
                    ],
                },
                manual_findings=[
                    ManualFinding("总学分要求", "PASS", expected_value=3.0),
                ],
            ),
            GoldenCase(
                case_id="bm_case_002",
                student_id="BM002",
                description="Benchmark test case 2",
                expected_overall="FAIL",
                raw_transcript={
                    "student_id": "BM002",
                    "source": "test",
                    "courses": [
                        {"course_name": "挂科课程", "credits": 3.0, "grade": 45,
                         "course_type": "必修", "is_passed": False},
                    ],
                },
                manual_findings=[
                    ManualFinding("总学分要求", "FAIL", expected_value=0.0),
                ],
            ),
        ]

    def test_runner_creates_result(self, sample_cases):
        from benchmark import BenchmarkRunner, BenchmarkIdentity
        identity = BenchmarkIdentity.create(
            benchmark_version="2026.08-v1",
            ade_version="Stage 4.5",
            dataset_version="2026.08.001",
            rules_version="v1",
            program_version="v1",
            mode="mock",
            major="nursing",
            case_count=len(sample_cases),
        )

        runner = BenchmarkRunner()
        result = runner.run(identity, sample_cases)

        assert result.identity.benchmark_id == identity.benchmark_id
        assert result.metrics.total_cases == 2
        assert len(result.replay_hash) == 16

    def test_runner_saves_benchmark(self, sample_cases):
        from benchmark import BenchmarkRunner, BenchmarkIdentity
        identity = BenchmarkIdentity.create(
            benchmark_version="2026.08-v1",
            ade_version="Stage 4.5",
            dataset_version="2026.08.001",
            rules_version="v1",
            program_version="v1",
            mode="mock",
            major="nursing",
            case_count=len(sample_cases),
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            runner = BenchmarkRunner(output_root=tmpdir)
            result = runner.run(identity, sample_cases)
            output_dir = runner.save(result)

            # Verify files exist
            assert (output_dir / "manifest.json").exists()
            assert (output_dir / "metrics.json").exists()
            assert (output_dir / "replay_hash.txt").exists()
            assert (output_dir / "benchmark_report.md").exists()

            # Verify manifest content
            with open(output_dir / "manifest.json", "r", encoding="utf-8") as f:
                manifest = json.load(f)
            assert manifest["benchmark_id"] == identity.benchmark_id

            # Verify replay hash
            with open(output_dir / "replay_hash.txt", "r") as f:
                saved_hash = f.read().strip()
            assert saved_hash == result.replay_hash

    def test_replay_deterministic(self, sample_cases):
        from benchmark import BenchmarkRunner, BenchmarkIdentity
        identity = BenchmarkIdentity.create(
            benchmark_version="2026.08-v1",
            ade_version="Stage 4.5",
            dataset_version="2026.08.001",
            rules_version="v1",
            program_version="v1",
            mode="mock",
            major="nursing",
            case_count=len(sample_cases),
        )

        runner = BenchmarkRunner()
        result1 = runner.run(identity, sample_cases)
        result2 = runner.run(identity, sample_cases)

        # Same inputs → same outputs
        assert result1.replay_hash == result2.replay_hash
        assert result1.metrics.overall_accuracy == result2.metrics.overall_accuracy

    def test_verify_replay(self, sample_cases):
        from benchmark import BenchmarkRunner, BenchmarkIdentity, verify_replay
        identity = BenchmarkIdentity.create(
            benchmark_version="2026.08-v1",
            ade_version="Stage 4.5",
            dataset_version="2026.08.001",
            rules_version="v1",
            program_version="v1",
            mode="mock",
            major="nursing",
            case_count=len(sample_cases),
        )

        runner = BenchmarkRunner()
        result1 = runner.run(identity, sample_cases)
        result2 = runner.run(identity, sample_cases)

        verification = verify_replay(result1, result2)
        assert verification["verified"] is True
        assert verification["identity_match"] is True
        assert verification["replay_match"] is True
        assert len(verification["metric_differences"]) == 0

    def test_markdown_report_content(self, sample_cases):
        from benchmark import BenchmarkRunner, BenchmarkIdentity
        identity = BenchmarkIdentity.create(
            benchmark_version="2026.08-v1",
            ade_version="Stage 4.5",
            dataset_version="2026.08.001",
            rules_version="v1",
            program_version="v1",
            mode="mock",
            major="nursing",
            case_count=len(sample_cases),
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            runner = BenchmarkRunner(output_root=tmpdir)
            result = runner.run(identity, sample_cases)
            output_dir = runner.save(result)

            with open(output_dir / "benchmark_report.md", "r", encoding="utf-8") as f:
                report = f.read()

            assert "Benchmark Report" in report
            assert "Executive Summary" in report
            assert "Confusion Matrix" in report
            assert "ADR-0022" in report
            assert "bm_case_001" in report


# ═══════════════════════════════════════════════
# ValidationKnowledgeRepo Tests
# ═══════════════════════════════════════════════

class TestValidationKnowledgeRepo:
    """Test the Knowledge Repository adapter."""

    def test_from_compiled_json(self):
        from adapter.knowledge_adapter import ValidationKnowledgeRepo
        compiled_json = (
            _ADE_ROOT / "data" / "plans" / "gdmru" / "护理学_2023_v1.json"
        )

        if not compiled_json.exists():
            pytest.skip("Compiled JSON not found (M4.2 not yet built)")

        adapter = ValidationKnowledgeRepo.from_compiled_json(
            _ADE_ROOT / "data" / "plans",
            {"nursing_2023": "gdmru/护理学_2023_v1.json"},
        )

        assert adapter.mode == "json"
        assert adapter.program_count == 1

        ctx = adapter.get_program("nursing_2023")
        assert ctx is not None
        assert ctx.major_name == "护理学"
        assert ctx.grade == "2023"
        assert ctx.total_credits == 185.0
        assert ctx.is_auditable is True

    def test_list_programs(self):
        from adapter.knowledge_adapter import ValidationKnowledgeRepo
        compiled_json = (
            _ADE_ROOT / "data" / "plans" / "gdmru" / "护理学_2023_v1.json"
        )

        if not compiled_json.exists():
            pytest.skip("Compiled JSON not found")

        adapter = ValidationKnowledgeRepo.from_compiled_json(
            _ADE_ROOT / "data" / "plans",
            {"nursing_2023": "gdmru/护理学_2023_v1.json"},
        )

        programs = adapter.list_programs()
        assert len(programs) == 1
        assert programs[0].display_name == "护理学 (2023级)"

    def test_find_by_major(self):
        from adapter.knowledge_adapter import ValidationKnowledgeRepo
        compiled_json = (
            _ADE_ROOT / "data" / "plans" / "gdmru" / "护理学_2023_v1.json"
        )

        if not compiled_json.exists():
            pytest.skip("Compiled JSON not found")

        adapter = ValidationKnowledgeRepo.from_compiled_json(
            _ADE_ROOT / "data" / "plans",
            {"nursing_2023": "gdmru/护理学_2023_v1.json"},
        )

        ctx = adapter.find_by_major("gdmru", "护理学", "2023")
        assert ctx is not None
        assert ctx.program_id == "nursing_2023"

    def test_get_program_missing(self):
        from adapter.knowledge_adapter import ValidationKnowledgeRepo
        adapter = ValidationKnowledgeRepo()
        ctx = adapter.get_program("nonexistent")
        assert ctx is None

    def test_get_program_ids(self):
        from adapter.knowledge_adapter import ValidationKnowledgeRepo
        compiled_json = (
            _ADE_ROOT / "data" / "plans" / "gdmru" / "护理学_2023_v1.json"
        )

        if not compiled_json.exists():
            pytest.skip("Compiled JSON not found")

        adapter = ValidationKnowledgeRepo.from_compiled_json(
            _ADE_ROOT / "data" / "plans",
            {"nursing_2023": "gdmru/护理学_2023_v1.json"},
        )

        ids = adapter.get_program_ids()
        assert "nursing_2023" in ids


# ═══════════════════════════════════════════════
# Rule Golden Set Tests
# ═══════════════════════════════════════════════

class TestRuleGoldenSet:
    """Test nursing_2023 rule golden set."""

    @pytest.fixture
    def rule_golden(self):
        path = (
            _VALIDATION_ROOT / "cases" / "nursing"
            / "nursing_2023_rule_golden.json"
        )
        if not path.exists():
            pytest.skip("Rule golden set not found")
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)

    def test_golden_set_structure(self, rule_golden):
        assert "rules" in rule_golden
        assert "expected_results" in rule_golden
        assert len(rule_golden["rules"]) == 10

    def test_all_rules_have_required_fields(self, rule_golden):
        for rule in rule_golden["rules"]:
            assert "rule_id" in rule
            assert "rule_name" in rule
            assert "severity" in rule
            assert "category" in rule

    def test_all_cases_have_results(self, rule_golden):
        expected = rule_golden["expected_results"]
        case_ids = [
            "nursing_case_001", "nursing_case_002",
            "nursing_case_003", "nursing_case_004",
            "nursing_case_005",
        ]
        for cid in case_ids:
            assert cid in expected, f"Missing: {cid}"
            case_rules = expected[cid]["rules"]
            assert len(case_rules) == 10

    def test_case_001_all_pass(self, rule_golden):
        case = rule_golden["expected_results"]["nursing_case_001"]
        assert case["expected_overall"] == "PASS"
        for status in case["rules"].values():
            assert status == "PASS"

    def test_case_002_has_failures(self, rule_golden):
        case = rule_golden["expected_results"]["nursing_case_002"]
        assert case["expected_overall"] == "FAIL"
        failures = [k for k, v in case["rules"].items() if v == "FAIL"]
        assert len(failures) >= 5  # multiple rules fail


# ═══════════════════════════════════════════════
# CLI Tests
# ═══════════════════════════════════════════════

class TestCLI:
    """Test the CLI interface."""

    def test_cli_list_works(self):
        from cli import cmd_list
        import argparse
        args = argparse.Namespace(
            command="list",
            cases_dir=str(_VALIDATION_ROOT / "cases" / "nursing"),
        )
        rc = cmd_list(args)
        assert rc == 0

    def test_cli_validate_dry_run(self):
        from cli import cmd_validate
        import argparse
        args = argparse.Namespace(
            command="validate",
            mode="mock",
            cases_dir=str(_VALIDATION_ROOT / "cases" / "nursing"),
            rules_file=str(_ADE_ROOT / "tests" / "fixtures" / "nursing_2023_rules.json"),
            rule_golden=str(_VALIDATION_ROOT / "cases" / "nursing" / "nursing_2023_rule_golden.json"),
            output=str(_VALIDATION_ROOT / "benchmarks"),
            case=None,
            program_id="nursing_2023",
            db_path=None,
            no_report=False,
            dry_run=True,
        )
        rc = cmd_validate(args)
        assert rc == 0

    def test_cli_validate_mock_mode(self):
        from cli import cmd_validate
        import argparse
        with tempfile.TemporaryDirectory() as tmpdir:
            args = argparse.Namespace(
                command="validate",
                mode="mock",
                cases_dir=str(_VALIDATION_ROOT / "cases" / "nursing"),
                rules_file=str(_ADE_ROOT / "tests" / "fixtures" / "nursing_2023_rules.json"),
                rule_golden=str(_VALIDATION_ROOT / "cases" / "nursing" / "nursing_2023_rule_golden.json"),
                output=tmpdir,
                case=None,
                program_id="nursing_2023",
                db_path=None,
                no_report=False,
                dry_run=False,
            )
            rc = cmd_validate(args)
            assert rc == 0

            # Check benchmark output
            benchmark_dir = Path(tmpdir)
            dirs = list(benchmark_dir.glob("bm-*"))
            assert len(dirs) > 0
            assert (dirs[0] / "manifest.json").exists()
            assert (dirs[0] / "benchmark_report.md").exists()


# ═══════════════════════════════════════════════
# ADR-0022 Gate Check Tests
# ═══════════════════════════════════════════════

class TestReleaseGate:
    """Test the ADR-0022 Release Gate logic."""

    def test_gate_pass_scenario(self):
        """With perfect mock results, gate should report (but WARNING since <10 canonical)."""
        from benchmark import BenchmarkRunner, BenchmarkIdentity
        from golden.dataset import GoldenCase, ManualFinding

        cases = [
            GoldenCase(
                case_id=f"gate_{i}",
                student_id=f"GATE{i:03d}",
                description=f"Gate test {i}",
                expected_overall="PASS",
                raw_transcript={
                    "student_id": f"GATE{i:03d}",
                    "source": "test",
                    "courses": [
                        {"course_name": "测试课程", "credits": 3.0, "grade": 85,
                         "course_type": "必修", "is_passed": True},
                    ],
                },
                manual_findings=[ManualFinding("总学分要求", "PASS")],
            )
            for i in range(5)
        ]

        identity = BenchmarkIdentity.create(
            benchmark_version="2026.08-v1",
            ade_version="Stage 4.5",
            dataset_version="2026.08.001",
            rules_version="v1",
            program_version="v1",
            mode="mock",
            major="nursing",
            case_count=len(cases),
        )

        runner = BenchmarkRunner()
        result = runner.run(identity, cases)

        m = result.metrics
        fp_rate = m.false_positive / m.total_cases if m.total_cases else 0
        fn_rate = m.false_negative / m.total_cases if m.total_cases else 0

        # Gate quantitative checks
        assert m.overall_accuracy >= 0.95, f"Accuracy: {m.overall_accuracy}"
        assert fp_rate < 0.01, f"FP Rate: {fp_rate}"
        assert fn_rate < 0.05, f"FN Rate: {fn_rate}"

        # But canonical count < 10 (all DRAFT)
        assert identity.canonical_count < 10

    def test_gate_metrics_in_report(self):
        """Verify ADR-0022 section appears in benchmark report."""
        from benchmark import BenchmarkRunner, BenchmarkIdentity
        from golden.dataset import GoldenCase, ManualFinding
        import tempfile

        cases = [
            GoldenCase(
                case_id="report_test",
                student_id="RT001",
                description="Report test",
                expected_overall="PASS",
                raw_transcript={
                    "student_id": "RT001",
                    "source": "test",
                    "courses": [
                        {"course_name": "测试", "credits": 3.0, "grade": 85,
                         "course_type": "必修", "is_passed": True},
                    ],
                },
                manual_findings=[ManualFinding("总学分要求", "PASS")],
            ),
        ]

        identity = BenchmarkIdentity.create(
            benchmark_version="2026.08-v1",
            ade_version="Stage 4.5",
            dataset_version="2026.08.001",
            rules_version="v1",
            program_version="v1",
            mode="mock",
            major="nursing",
            case_count=len(cases),
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            runner = BenchmarkRunner(output_root=tmpdir)
            result = runner.run(identity, cases)
            output_dir = runner.save(result)

            with open(output_dir / "benchmark_report.md", "r", encoding="utf-8") as f:
                report = f.read()

            assert "ADR-0022" in report
            assert "Release Gate Check" in report
            assert "Overall Accuracy" in report
            assert "FP Rate" in report
            assert "FN Rate" in report
