"""
Stage 4.8 Real Validation Tests - ADE Production Validation Integration

Covers (ADR-0022 / ADR-0023):
  - real repo loading (knowledge build CLI + KnowledgeRepository)
  - deterministic benchmark (same DB -> same replay hash)
  - rebuild consistency (delete -> rebuild -> identical projection + results)
  - evidence chain (AuditSnapshot -> evidence/ artifacts)
  - CLI real validation integration (ade validate --mode real --db ...)
"""

from __future__ import annotations
import argparse
import json
import os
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
RULES_GOLDEN = CASES_DIR / "nursing_2023_rule_golden.json"


@pytest.fixture
def db_path():
    """Unique temp DB per test - auto-cleanup."""
    p = Path(tempfile.gettempdir()) / f"_test_real_validation_{uuid.uuid4().hex[:8]}.sqlite"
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
    """Build a real knowledge DB from compiled nursing JSON."""
    from knowledge.builder import build_projection
    stats = build_projection(str(NURSING_PLANS), db_path=db_path)
    assert stats["programs"] >= 1
    return db_path


@pytest.fixture
def nursing_cases():
    from golden.dataset import GoldenDataset
    return GoldenDataset(CASES_DIR).load()


def _real_identity(case_count: int):
    from benchmark import BenchmarkIdentity
    return BenchmarkIdentity.create(
        benchmark_version="real-v1",
        ade_version="Stage 4.8",
        dataset_version="2026.08.001",
        rules_version="nursing_2023_rules-real-v1",
        program_version="nursing_2023-v1",
        mode="real",
        major="nursing",
        benchmark_id="bm-real-nursing-v1",
        case_count=case_count,
        canonical_count=case_count,
    )


def _real_repo(db_path):
    from knowledge.repository import KnowledgeRepository
    return KnowledgeRepository(str(db_path))


# ---------------------------------------------------------------------------
# 1. Real repo loading (knowledge build CLI + repository read)
# ---------------------------------------------------------------------------
class TestRealRepoLoading:
    """The knowledge DB is built through loader -> mapper -> writer -> builder
    and read back through KnowledgeRepository only."""

    def test_knowledge_build_cli_writes_readable_db(self, db_path):
        from knowledge.cli import cmd_build

        args = argparse.Namespace(
            knowledge_command="build",
            json_root=str(NURSING_PLANS),
            db=str(db_path),
            compiler_version="0.1.0",
            dry_run=False,
            verify=False,
        )
        rc = cmd_build(args)
        assert rc == 0
        assert Path(db_path).exists()

        repo = _real_repo(db_path)
        programs = repo.list_programs()
        assert len(programs) >= 1

        nursing = repo.find_by_major("gdmru", "护理学", "2023")
        assert nursing is not None
        assert nursing.major_name == "护理学"
        assert nursing.grade == "2023"
        assert nursing.total_credits == 185.0
        assert nursing.course_count > 0

    def test_knowledge_build_cli_dry_run_writes_nothing(self, db_path):
        from knowledge.cli import cmd_build

        args = argparse.Namespace(
            knowledge_command="build",
            json_root=str(NURSING_PLANS),
            db=str(db_path),
            compiler_version="0.1.0",
            dry_run=True,
            verify=False,
        )
        rc = cmd_build(args)
        assert rc == 0
        assert not Path(db_path).exists()

    def test_real_repo_adapter_resolves_nursing(self, real_db):
        from adapter.knowledge_adapter import ValidationKnowledgeRepo

        adapter = ValidationKnowledgeRepo.from_real_repo(_real_repo(real_db))
        assert adapter.mode == "real"

        # Logical benchmark id is not the repository hash id; identity lookup works.
        resolved = adapter.find_by_major("gdmru", "护理学", "2023")
        assert resolved is not None
        assert resolved.major_name == "护理学"
        assert resolved.is_auditable is False  # quality still PENDING in raw projection


# ---------------------------------------------------------------------------
# 2. Deterministic benchmark
# ---------------------------------------------------------------------------
class TestDeterministicBenchmark:
    """Same DB + same cases + same rules -> identical replay hash and metrics."""

    def test_benchmark_replay_is_deterministic(self, real_db, nursing_cases):
        from benchmark import BenchmarkRunner

        repo = _real_repo(real_db)
        identity = _real_identity(len(nursing_cases))

        with tempfile.TemporaryDirectory() as tmp:
            runner = BenchmarkRunner(output_root=tmp)
            r1 = runner.run(identity, nursing_cases, repo, str(RULES_REAL))
            r2 = runner.run(identity, nursing_cases, repo, str(RULES_REAL))

            assert r1.replay_hash == r2.replay_hash
            assert r1.metrics.overall_accuracy == r2.metrics.overall_accuracy
            assert r1.metrics.total_rule_comparisons == r2.metrics.total_rule_comparisons
            assert r1.identity.compute_hash() == r2.identity.compute_hash()

    def test_benchmark_runs_in_real_mode(self, real_db, nursing_cases):
        from benchmark import BenchmarkRunner

        repo = _real_repo(real_db)
        identity = _real_identity(len(nursing_cases))
        with tempfile.TemporaryDirectory() as tmp:
            runner = BenchmarkRunner(output_root=tmp)
            result = runner.run(identity, nursing_cases, repo, str(RULES_REAL))
            assert result.identity.mode == "real"
            assert result.metrics.total_cases == 10
            # Rule names are aligned with the golden vocabulary, so the
            # comparison is a real evaluation, not an all-MISSING artifact.
            assert result.metrics.total_rule_comparisons > 0
            assert result.metrics.matched_rules > 0

    def test_replay_hash_stable_across_saves(self, real_db, nursing_cases):
        from benchmark import BenchmarkRunner

        repo = _real_repo(real_db)
        identity = _real_identity(len(nursing_cases))
        with tempfile.TemporaryDirectory() as tmp:
            runner = BenchmarkRunner(output_root=tmp)
            result = runner.run(identity, nursing_cases, repo, str(RULES_REAL))
            runner.save(result)
            saved = (Path(tmp) / "bm-real-nursing-v1" / "replay_hash.txt").read_text().strip()
            assert saved == result.replay_hash


# ---------------------------------------------------------------------------
# 3. Rebuild consistency
# ---------------------------------------------------------------------------
class TestRebuildConsistency:
    """Delete -> rebuild -> identical projection hash and identical benchmark."""

    def _run_benchmark(self, db_path, nursing_cases):
        from benchmark import BenchmarkRunner

        repo = _real_repo(db_path)
        identity = _real_identity(len(nursing_cases))
        runner = BenchmarkRunner(output_root=tempfile.gettempdir())
        return runner.run(identity, nursing_cases, repo, str(RULES_REAL))

    def test_rebuild_projection_hash_stable(self, db_path, nursing_cases):
        from knowledge.builder import build_projection
        from knowledge.hash import projection_hash

        build_projection(str(NURSING_PLANS), db_path=db_path)
        h1 = projection_hash(db_path)
        r1 = self._run_benchmark(db_path, nursing_cases)

        if Path(db_path).exists():
            Path(db_path).unlink()
        build_projection(str(NURSING_PLANS), db_path=db_path)
        h2 = projection_hash(db_path)
        r2 = self._run_benchmark(db_path, nursing_cases)

        assert h1 == h2
        assert r1.replay_hash == r2.replay_hash
        assert r1.metrics.overall_accuracy == r2.metrics.overall_accuracy

    def test_rebuild_returns_same_program_context(self, db_path):
        from knowledge.builder import build_projection
        from knowledge.repository import KnowledgeRepository

        build_projection(str(NURSING_PLANS), db_path=db_path)
        ctx1 = KnowledgeRepository(db_path).find_by_major("gdmru", "护理学", "2023")

        Path(db_path).unlink()
        build_projection(str(NURSING_PLANS), db_path=db_path)
        ctx2 = KnowledgeRepository(db_path).find_by_major("gdmru", "护理学", "2023")

        assert ctx1 is not None and ctx2 is not None
        assert ctx1.program_id == ctx2.program_id
        assert ctx1.total_credits == ctx2.total_credits
        assert ctx1.course_count == ctx2.course_count
        assert ctx1.artifact_sha256 == ctx2.artifact_sha256


# ---------------------------------------------------------------------------
# 4. Evidence chain
# ---------------------------------------------------------------------------
class TestEvidenceChain:
    """AuditSnapshot evidence chain and benchmark evidence/ artifacts."""

    def test_pipeline_audit_has_evidence_chain(self, real_db):
        from golden.dataset import GoldenDataset
        from runner import ADEValidationRunner

        case = GoldenDataset(CASES_DIR).get_by_id("nursing_case_001")
        assert case is not None

        runner = ADEValidationRunner()
        result = runner.run_case(case, _real_repo(real_db), str(RULES_REAL))

        assert result.mode == "real"
        assert result.decision_success is True
        assert result.audit_success is True

        snapshot = result.audit_result.snapshot
        assert snapshot.snapshot_id
        assert snapshot.program_id == "a818567f8c36ed6d"
        assert len(snapshot.evidence_chain) >= 1

        root = snapshot.evidence_chain[0]
        assert root.level == "RULE"
        assert root.children  # rule -> requirement/course links

    def test_saved_benchmark_contains_audit_and_evidence(self, real_db, nursing_cases):
        from benchmark import BenchmarkRunner

        repo = _real_repo(real_db)
        identity = _real_identity(len(nursing_cases))
        with tempfile.TemporaryDirectory() as tmp:
            runner = BenchmarkRunner(output_root=tmp)
            result = runner.run(identity, nursing_cases, repo, str(RULES_REAL))
            output_dir = runner.save(result)

            assert (output_dir / "manifest.json").exists()
            assert (output_dir / "metrics.json").exists()
            assert (output_dir / "report.md").exists()

            snap_dir = output_dir / "audit_snapshots"
            ev_dir = output_dir / "evidence"
            assert (snap_dir / "nursing_case_001.json").exists()
            assert (ev_dir / "nursing_case_001.json").exists()
            assert (snap_dir / "index.json").exists()
            assert (ev_dir / "index.json").exists()

            snapshot = json.loads(
                (snap_dir / "nursing_case_001.json").read_text(encoding="utf-8")
            )
            assert snapshot["status"] in ("PASS", "FAIL")
            assert snapshot["evidence_chain"]

            evidence = json.loads(
                (ev_dir / "nursing_case_001.json").read_text(encoding="utf-8")
            )
            assert evidence["case_id"] == "nursing_case_001"
            assert evidence["snapshot_id"] == snapshot["snapshot_id"]
            assert evidence["decision_id"]
            assert evidence["evidence_chain"][0]["level"] == "RULE"


# ---------------------------------------------------------------------------
# 5. CLI integration: ade validate --mode real --db data/ade.sqlite
# ---------------------------------------------------------------------------
class TestRealValidationCLI:
    def test_cli_validate_real_mode(self, real_db, nursing_cases, capsys):
        from cli import cmd_validate

        with tempfile.TemporaryDirectory() as tmp:
            args = argparse.Namespace(
                command="validate",
                mode="real",
                cases_dir=str(CASES_DIR),
                rules_file=str(RULES_REAL),
                rule_golden=str(RULES_GOLDEN),
                output=tmp,
                case=None,
                program_id="nursing_2023",
                db_path=real_db,
                no_report=False,
                dry_run=False,
            )
            rc = cmd_validate(args)
            assert rc == 0

            bm_dir = Path(tmp) / "bm-real-nursing-v1"
            assert bm_dir.is_dir()
            assert (bm_dir / "manifest.json").exists()
            assert (bm_dir / "metrics.json").exists()
            assert (bm_dir / "report.md").exists()
            assert (bm_dir / "audit_snapshots").is_dir()
            assert (bm_dir / "evidence").is_dir()

            manifest = json.loads(
                (bm_dir / "manifest.json").read_text(encoding="utf-8")
            )
            assert manifest["benchmark_id"] == "bm-real-nursing-v1"
            assert manifest["mode"] == "real"

    def test_cli_real_mode_fails_without_db(self, nursing_cases):
        from cli import cmd_validate

        with tempfile.TemporaryDirectory() as tmp:
            args = argparse.Namespace(
                command="validate",
                mode="real",
                cases_dir=str(CASES_DIR),
                rules_file=str(RULES_REAL),
                rule_golden=str(RULES_GOLDEN),
                output=tmp,
                case=None,
                program_id="nursing_2023",
                db_path=str(Path(tmp) / "missing.sqlite"),
                no_report=False,
                dry_run=False,
            )
            rc = cmd_validate(args)
            assert rc == 1
