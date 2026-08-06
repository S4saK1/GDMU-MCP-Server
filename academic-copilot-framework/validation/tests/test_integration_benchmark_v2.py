"""
Tests: M4.5 Integration Benchmark v2

Matcher is integrated into the Decision Engine; the real benchmark is
re-run over the 5 nursing golden cases.

Covers:
  - Rule Accuracy >= 80% (was 46% before M4.5)
  - deterministic benchmark (same DB -> same replay hash)
  - Evidence V2 five-layer chain on real pipeline output
"""

from __future__ import annotations
import argparse
import json
import sys
import tempfile
import uuid
from pathlib import Path

# Path setup
_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
_VALIDATION_ROOT = Path(__file__).resolve().parent.parent
_ADE_ROOT = _PROJECT_ROOT / "packages" / "ade"

for p in [str(_VALIDATION_ROOT), str(_ADE_ROOT), str(_PROJECT_ROOT)]:
    if p not in sys.path:
        sys.path.insert(0, p)

import pytest


NURSING_PLANS = _ADE_ROOT / "data" / "plans"
CASES_DIR = _VALIDATION_ROOT / "cases" / "nursing"
RULES_REAL = CASES_DIR / "nursing_2023_rules_real.json"


@pytest.fixture
def db_path():
    p = Path(tempfile.gettempdir()) / f"_test_m45_bench_{uuid.uuid4().hex[:8]}.sqlite"
    if p.exists():
        p.unlink()
    yield str(p)
    try:
        if Path(p).exists():
            Path(p).unlink()
    except PermissionError:
        pass


@pytest.fixture
def real_db(db_path):
    from knowledge.builder import build_projection

    build_projection(str(NURSING_PLANS), db_path=db_path)
    return db_path


@pytest.fixture
def nursing_cases():
    from golden.dataset import GoldenDataset
    return GoldenDataset(CASES_DIR).load()


def _identity(case_count):
    from benchmark import BenchmarkIdentity
    return BenchmarkIdentity.create(
        benchmark_version="real-v2",
        ade_version="Stage 4.8",
        dataset_version="2026.08.001",
        rules_version="nursing_2023_rules-real-v2",
        program_version="nursing_2023-v1",
        mode="real",
        major="nursing",
        benchmark_id="bm-real-nursing-v1",
        case_count=case_count,
        canonical_count=case_count,
    )


class TestIntegrationBenchmarkV2:
    def test_rule_accuracy_improves(self, real_db, nursing_cases):
        """Acceptance: Rule Accuracy >= 80% (baseline 46% pre-M4.5)."""
        from benchmark import BenchmarkRunner
        from knowledge.repository import KnowledgeRepository

        repo = KnowledgeRepository(str(real_db))
        with tempfile.TemporaryDirectory() as tmp:
            runner = BenchmarkRunner(output_root=tmp)
            result = runner.run(
                _identity(len(nursing_cases)),
                nursing_cases,
                repo,
                str(RULES_REAL),
            )
            assert result.metrics.total_cases == 10
            assert result.metrics.rule_accuracy >= 0.80, (
                f"Rule Accuracy {result.metrics.rule_accuracy:.1%} "
                f"below 80% target"
            )
            assert result.metrics.matched_rules > 0

    def test_benchmark_deterministic(self, real_db, nursing_cases):
        from benchmark import BenchmarkRunner
        from knowledge.repository import KnowledgeRepository

        repo = KnowledgeRepository(str(real_db))
        with tempfile.TemporaryDirectory() as tmp:
            runner = BenchmarkRunner(output_root=tmp)
            r1 = runner.run(_identity(len(nursing_cases)), nursing_cases, repo, str(RULES_REAL))
            r2 = runner.run(_identity(len(nursing_cases)), nursing_cases, repo, str(RULES_REAL))
            assert r1.replay_hash == r2.replay_hash
            assert r1.metrics.rule_accuracy == r2.metrics.rule_accuracy

    def test_evidence_v2_five_layer_chain(self, real_db):
        from golden.dataset import GoldenDataset
        from knowledge.repository import KnowledgeRepository
        from runner import ADEValidationRunner

        case = GoldenDataset(CASES_DIR).get_by_id("nursing_case_001")
        assert case is not None
        runner = ADEValidationRunner()
        result = runner.run_case(
            case, KnowledgeRepository(str(real_db)), str(RULES_REAL)
        )

        assert result.mode == "real"
        assert result.decision_success is True
        assert result.decision_result is not None

        # Every module-credit rule evidence carries the five-layer chain.
        for rr in result.decision_result.rule_results:
            for ev in rr.evidence:
                chain = ev.to_dict().get("chain", {})
                if rr.status in ("PASS", "FAIL"):
                    assert set(chain) == {
                        "student_course", "alias", "canonical_course",
                        "requirement", "rule",
                    }
                    assert chain["rule"] == rr.rule_name

    def test_audit_evidence_chain_present(self, real_db):
        from golden.dataset import GoldenDataset
        from knowledge.repository import KnowledgeRepository
        from runner import ADEValidationRunner

        case = GoldenDataset(CASES_DIR).get_by_id("nursing_case_002")
        assert case is not None
        result = ADEValidationRunner().run_case(
            case, KnowledgeRepository(str(real_db)), str(RULES_REAL)
        )
        snapshot = result.audit_result.snapshot
        assert snapshot.evidence_chain
        root = snapshot.evidence_chain[0]
        assert root.level == "RULE"
        assert root.children

    def test_cli_real_validate_rule_accuracy(self, real_db, capsys):
        from cli import cmd_validate

        with tempfile.TemporaryDirectory() as tmp:
            args = argparse.Namespace(
                command="validate",
                mode="real",
                cases_dir=str(CASES_DIR),
                rules_file=str(RULES_REAL),
                rule_golden=str(CASES_DIR / "nursing_2023_rule_golden.json"),
                output=tmp,
                case=None,
                program_id="nursing_2023",
                db_path=real_db,
                no_report=False,
                dry_run=False,
            )
            rc = cmd_validate(args)
            assert rc == 0
            metrics = json.loads(
                (Path(tmp) / "bm-real-nursing-v1" / "metrics.json").read_text(
                    encoding="utf-8"
                )
            )
            assert metrics["level_2_rules"]["accuracy"] >= 0.80
