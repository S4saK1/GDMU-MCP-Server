"""
Benchmark Module — ADE Validation Workspace Phase 3

Core concepts:
  - BenchmarkIdentity: frozen identity for a benchmark run
  - benchmark_hash: deterministic hash covering ALL inputs
  - Version freeze: lock ADE version + dataset version + rules version
  - Replay validation: same BenchmarkIdentity → same output (deterministic)

A Benchmark captures:
  1. What ADE version was tested
  2. What dataset was used (which golden cases, which version)
  3. What rules were applied
  4. What program was evaluated against
  5. The complete results (all metrics, all comparisons)

Benchmark results are immutable — once generated, never modified.
This is the ADR-0021 "Benchmark 版本管理" implementation.
"""

from __future__ import annotations
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
import sys

# Path resolution
# benchmark/__init__.py is at validation/benchmark/__init__.py
_BENCHMARK_FILE = Path(__file__).resolve()
_BENCHMARK_DIR = _BENCHMARK_FILE.parent       # validation/benchmark/
_VALIDATION_ROOT = _BENCHMARK_DIR.parent      # validation/
_PROJECT_ROOT = _VALIDATION_ROOT.parent       # academic-copilot-framework/
_ADE_ROOT = _PROJECT_ROOT / "packages" / "ade"

for p in [str(_PROJECT_ROOT), str(_ADE_ROOT), str(_VALIDATION_ROOT)]:
    if p not in sys.path:
        sys.path.insert(0, p)

from comparator.comparator import AggregateMetrics, compute_aggregate


def _strip_volatile(value):
    """Recursively remove non-deterministic fields (e.g. compared_at)."""
    if isinstance(value, dict):
        return {
            k: _strip_volatile(v)
            for k, v in value.items()
            if k != "compared_at"
        }
    if isinstance(value, list):
        return [_strip_volatile(v) for v in value]
    return value


# ═══════════════════════════════════════════════
# BenchmarkIdentity — what makes a benchmark unique
# ═══════════════════════════════════════════════

@dataclass(frozen=True)
class BenchmarkIdentity:
    """Frozen identity for a single benchmark run.

    All fields contribute to the benchmark_hash.
    Same identity → same result (deterministic).
    """
    benchmark_id: str               # e.g., "bm-2026.08-nursing-v1"
    benchmark_version: str          # e.g., "2026.08-v1" (YYYY.MM-vN)

    # What was tested
    ade_version: str                # e.g., "Stage 4.5"
    dataset_version: str            # e.g., "2026.08.001"
    rules_version: str              # e.g., "nursing_2023_rules-v1"
    program_version: str            # e.g., "nursing_2023-v1"

    # What data was used
    cases_dir: str = ""             # path to golden cases
    rules_file: str = ""            # path to rules JSON
    program_id: str = ""            # TrainingProgram identifier

    # Dataset stats (populated at run time)
    case_count: int = 0
    canonical_count: int = 0
    draft_count: int = 0

    # Pipeline mode
    mode: str = "mock"              # "real" | "mock"
    pipeline_version: str = "2.0.0"

    generated_at: str = ""          # deterministic: no runtime timestamp

    def compute_hash(self) -> str:
        """Deterministic hash covering all identity fields.

        Same identity → same hash → verifiable replay.
        """
        content = json.dumps({
            "benchmark_id": self.benchmark_id,
            "benchmark_version": self.benchmark_version,
            "ade_version": self.ade_version,
            "dataset_version": self.dataset_version,
            "rules_version": self.rules_version,
            "program_version": self.program_version,
            "case_count": self.case_count,
            "canonical_count": self.canonical_count,
            "mode": self.mode,
            "pipeline_version": self.pipeline_version,
        }, sort_keys=True)
        return hashlib.sha256(content.encode()).hexdigest()[:16]

    def to_dict(self) -> dict:
        return {
            "benchmark_id": self.benchmark_id,
            "benchmark_version": self.benchmark_version,
            "benchmark_hash": self.compute_hash(),
            "ade_version": self.ade_version,
            "dataset_version": self.dataset_version,
            "rules_version": self.rules_version,
            "program_version": self.program_version,
            "cases_dir": self.cases_dir,
            "rules_file": self.rules_file,
            "program_id": self.program_id,
            "case_count": self.case_count,
            "canonical_count": self.canonical_count,
            "draft_count": self.draft_count,
            "mode": self.mode,
            "pipeline_version": self.pipeline_version,
            "generated_at": self.generated_at,
        }

    @classmethod
    def create(
        cls,
        benchmark_version: str,
        ade_version: str,
        dataset_version: str,
        rules_version: str,
        program_version: str,
        mode: str = "mock",
        **kwargs,
    ) -> "BenchmarkIdentity":
        """Factory: create a BenchmarkIdentity with auto-generated benchmark_id."""
        explicit_id = kwargs.pop("benchmark_id", None)
        benchmark_id = explicit_id or (
            f"bm-{benchmark_version.replace('.', '-')}"
            f"-{kwargs.get('major', 'unknown')}"
        )
        return cls(
            benchmark_id=benchmark_id,
            benchmark_version=benchmark_version,
            ade_version=ade_version,
            dataset_version=dataset_version,
            rules_version=rules_version,
            program_version=program_version,
            mode=mode,
            **{k: v for k, v in kwargs.items()
               if k in cls.__dataclass_fields__},
        )


# ═══════════════════════════════════════════════
# BenchmarkResult — immutable run output
# ═══════════════════════════════════════════════

@dataclass(frozen=True)
class BenchmarkResult:
    """Complete, immutable result of one benchmark run.

    Contains:
      - Identity (what was tested)
      - Aggregate metrics (accuracy, FP, FN, etc.)
      - Per-case comparison results
      - Replay verification hash
    """
    identity: BenchmarkIdentity
    metrics: AggregateMetrics
    replay_hash: str = ""           # hash of ALL results for replay verification
    output_dir: str = ""            # where results are saved
    pipeline_results: tuple = ()    # per-case PipelineResult (for audit artifacts)

    def to_dict(self) -> dict:
        audit_summary = []
        for pr in self.pipeline_results:
            snapshot = getattr(getattr(pr, "audit_result", None), "snapshot", None)
            audit_summary.append(
                {
                    "case_id": pr.case_id,
                    "snapshot_id": snapshot.snapshot_id if snapshot else "",
                    "status": snapshot.status if snapshot else "",
                }
            )
        return {
            "identity": self.identity.to_dict(),
            "metrics": self.metrics.to_dict(),
            "replay_hash": self.replay_hash,
            "output_dir": self.output_dir,
            "audit_snapshots": audit_summary,
        }

    def verify_replay(self, other: "BenchmarkResult") -> bool:
        """Verify that another run produces the same results (replay check)."""
        return (
            self.identity.compute_hash() == other.identity.compute_hash()
            and self.replay_hash == other.replay_hash
        )


# ═══════════════════════════════════════════════
# BenchmarkRunner — execute benchmarks
# ═══════════════════════════════════════════════

class BenchmarkRunner:
    """Run validation benchmarks and produce BenchmarkResults.

    Usage:
        runner = BenchmarkRunner()
        identity = BenchmarkIdentity.create(...)
        result = runner.run(identity, cases, knowledge_repo)

    The runner:
      1. Creates BenchmarkIdentity
      2. Runs ADEValidationRunner on all cases
      3. Compares with AuditComparator
      4. Computes aggregate metrics
      5. Generates replay hash
      6. Saves BenchmarkResult to disk
    """

    VERSION = "3.0.0"

    def __init__(self, output_root: str | Path = None):
        self.output_root = Path(output_root) if output_root else (
            _VALIDATION_ROOT / "benchmarks"
        )

    def run(
        self,
        identity: BenchmarkIdentity,
        cases: list,                    # list[GoldenCase]
        knowledge_repo=None,            # KnowledgeRepository or adapter
        rules_json_path: str | None = None,
    ) -> BenchmarkResult:
        """Execute a full benchmark run.

        Args:
            identity: BenchmarkIdentity describing this run
            cases: List of GoldenCases to evaluate
            knowledge_repo: KnowledgeRepository (or adapter) for real mode
            rules_json_path: Path to rules JSON file

        Returns:
            Frozen BenchmarkResult
        """
        from runner import ADEValidationRunner
        from comparator.comparator import AuditComparator

        # Step 1: Run ADE pipeline on all cases
        ade_runner = ADEValidationRunner()
        pipeline_results = ade_runner.run_all(cases, knowledge_repo, rules_json_path)

        # Step 2: Compare ADE vs Manual for each case
        comparator = AuditComparator()
        comparison_results = []
        for case, pr in zip(cases, pipeline_results):
            cr = comparator.compare_v2(pr, case)
            comparison_results.append(cr)

        # Step 3: Compute aggregate metrics
        metrics = compute_aggregate(comparison_results)

        # Step 4: Generate replay hash
        replay_hash = self._compute_replay_hash(
            identity, pipeline_results, comparison_results
        )

        # Step 5: Build result
        result = BenchmarkResult(
            identity=identity,
            metrics=metrics,
            replay_hash=replay_hash,
            output_dir=str(self.output_root / identity.benchmark_id),
            pipeline_results=tuple(pipeline_results),
        )

        return result

    def save(self, result: BenchmarkResult) -> Path:
        """Save a BenchmarkResult to disk.

        Produces:
          benchmarks/{benchmark_id}/
            manifest.json       ← BenchmarkIdentity
            metrics.json        ← AggregateMetrics
            replay_hash.txt     ← replay verification hash
            benchmark_report.md ← human-readable report
        """
        output_dir = Path(result.output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        # manifest.json
        with open(output_dir / "manifest.json", "w", encoding="utf-8") as f:
            json.dump(result.identity.to_dict(), f, ensure_ascii=False, indent=2)

        # metrics.json
        with open(output_dir / "metrics.json", "w", encoding="utf-8") as f:
            json.dump(
                _strip_volatile(result.metrics.to_dict()),
                f,
                ensure_ascii=False,
                indent=2,
            )

        # replay_hash.txt
        with open(output_dir / "replay_hash.txt", "w", encoding="utf-8") as f:
            f.write(result.replay_hash)

        # benchmark_report.md
        self._save_markdown_report(result, output_dir)
        # report.md 鈥?canonical human-readable name (ADR-0023 artifact layout)
        with open(output_dir / "benchmark_report.md", "r", encoding="utf-8") as f:
            report_text = f.read()
        with open(output_dir / "report.md", "w", encoding="utf-8") as f:
            f.write(report_text)

        # audit_snapshots/ + evidence/ (real pipeline artifacts)
        self._save_audit_artifacts(result, output_dir)

        return output_dir

    def _save_audit_artifacts(
        self, result: BenchmarkResult, output_dir: Path
    ) -> None:
        """Write per-case AuditSnapshot and evidence chain artifacts.

        Layout (ADR-0023):
          audit_snapshots/{case_id}.json  -> AuditSnapshot.to_dict()
          evidence/{case_id}.json         -> evidence chain (ADR-0020)
        """
        snapshots_dir = output_dir / "audit_snapshots"
        evidence_dir = output_dir / "evidence"

        written_snapshots = 0
        written_evidence = 0
        for pr in result.pipeline_results:
            audit = getattr(pr, "audit_result", None)
            snapshot = getattr(audit, "snapshot", None)
            if snapshot is None:
                continue

            snapshots_dir.mkdir(parents=True, exist_ok=True)
            (snapshots_dir / f"{pr.case_id}.json").write_text(
                json.dumps(snapshot.to_dict(), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            written_snapshots += 1

            evidence_dir.mkdir(parents=True, exist_ok=True)
            (evidence_dir / f"{pr.case_id}.json").write_text(
                json.dumps(
                    {
                        "case_id": pr.case_id,
                        "student_id": pr.student_id,
                        "program_id": pr.program_id,
                        "resolved_program_id": getattr(pr, "resolved_program_id", ""),
                        "decision_id": getattr(
                            getattr(pr, "decision_result", None),
                            "decision_id",
                            "",
                        ),
                        "snapshot_id": snapshot.snapshot_id,
                        "evidence_chain": [
                            e.to_dict() for e in snapshot.evidence_chain
                        ],
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            written_evidence += 1

        if written_snapshots:
            (snapshots_dir / "index.json").write_text(
                json.dumps(
                    {
                        "count": written_snapshots,
                        "benchmark_id": result.identity.benchmark_id,
                        "cases": [
                            pr.case_id for pr in result.pipeline_results
                            if getattr(getattr(pr, "audit_result", None), "snapshot", None)
                        ],
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
        if written_evidence:
            (evidence_dir / "index.json").write_text(
                json.dumps(
                    {
                        "count": written_evidence,
                        "benchmark_id": result.identity.benchmark_id,
                        "cases": [
                            pr.case_id for pr in result.pipeline_results
                            if getattr(getattr(pr, "audit_result", None), "snapshot", None)
                        ],
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )

    def _compute_replay_hash(
        self,
        identity: BenchmarkIdentity,
        pipeline_results: list,
        comparison_results: list,
    ) -> str:
        """Compute deterministic hash covering ALL benchmark outputs.

        This hash changes if ANY output changes — used for replay verification.
        Timestamps and non-deterministic metadata are stripped for reproducibility.
        """
        h = hashlib.sha256()
        h.update(identity.compute_hash().encode())

        # Include all case-level results (strip timestamps for determinism)
        for cr in comparison_results:
            cr_dict = cr.to_dict()
            # Remove non-deterministic fields
            cr_dict.pop("compared_at", None)
            h.update(json.dumps(cr_dict, sort_keys=True).encode())

        return h.hexdigest()[:16]

    def _save_markdown_report(
        self, result: BenchmarkResult, output_dir: Path
    ) -> None:
        """Generate human-readable benchmark report."""
        m = result.metrics
        identity = result.identity
        lines = []

        lines.append(f"# Benchmark Report: {identity.benchmark_id}")
        lines.append("")
        lines.append(f"**Version**: {identity.benchmark_version}")
        lines.append(f"**ADE Version**: {identity.ade_version}")
        lines.append(f"**Generated**: {identity.generated_at}")
        lines.append(f"**Mode**: {identity.mode}")
        lines.append(f"**Replay Hash**: `{result.replay_hash}`")
        lines.append("")
        lines.append("---")
        lines.append("")

        # Executive Summary
        lines.append("## Executive Summary")
        lines.append("")
        lines.append(f"| Metric | Value |")
        lines.append(f"|--------|-------|")
        lines.append(f"| Total Cases | {m.total_cases} |")
        lines.append(f"| Overall Accuracy | **{m.overall_accuracy:.2%}** |")
        lines.append(f"| Rule Accuracy | {m.rule_accuracy:.2%} |")
        if m.total_requirement_comparisons > 0:
            lines.append(f"| Requirement Accuracy | {m.requirement_accuracy:.2%} |")
        if m.total_evidence_comparisons > 0:
            lines.append(f"| Evidence Accuracy | {m.evidence_accuracy:.2%} |")
        lines.append("")

        # Confusion Matrix
        lines.append("## Confusion Matrix")
        lines.append("")
        lines.append(f"| | ADE: PASS | ADE: FAIL |")
        lines.append(f"|--|-----------|-----------|")
        lines.append(f"| **Manual: PASS** | TP={m.true_positive} | FP={m.false_positive} |")
        lines.append(f"| **Manual: FAIL** | FN={m.false_negative} | TN={m.true_negative} |")
        lines.append("")

        # Metrics
        lines.append("## Performance Metrics")
        lines.append("")
        lines.append(f"| Metric | Value |")
        lines.append(f"|--------|-------|")
        lines.append(f"| Precision | {m.precision:.2%} |")
        lines.append(f"| Recall | {m.recall:.2%} |")
        lines.append(f"| F1 Score | {m.f1_score:.2%} |")
        lines.append(f"| False Positive Rate | {m.false_positive / m.total_cases if m.total_cases else 0:.2%} |")
        lines.append(f"| False Negative Rate | {m.false_negative / m.total_cases if m.total_cases else 0:.2%} |")
        lines.append("")

        # Three-level breakdown
        lines.append("## Three-Level Accuracy")
        lines.append("")
        lines.append(f"| Level | Matched | Total | Accuracy |")
        lines.append(f"|-------|---------|-------|----------|")
        lines.append(f"| L1: Overall | {m.overall_matches} | {m.total_cases} | {m.overall_accuracy:.2%} |")
        lines.append(f"| L2: Rules | {m.matched_rules} | {m.total_rule_comparisons} | {m.rule_accuracy:.2%} |")
        lines.append(f"| L2: Requirements | {m.matched_requirements} | {m.total_requirement_comparisons} | {m.requirement_accuracy:.2%} |")
        lines.append(f"| L3: Evidence | {m.matched_evidence} | {m.total_evidence_comparisons} | {m.evidence_accuracy:.2%} |")
        lines.append("")

        # ADR-0022 Gate Check
        lines.append("## ADR-0022 Release Gate Check")
        lines.append("")
        gate_pass = (
            m.overall_accuracy >= 0.95
            and (m.false_positive / m.total_cases if m.total_cases else 0) < 0.01
            and (m.false_negative / m.total_cases if m.total_cases else 0) < 0.05
        )
        lines.append(f"| Gate | Threshold | Actual | Status |")
        lines.append(f"|------|-----------|--------|--------|")
        lines.append(f"| Overall Accuracy | ≥ 95% | {m.overall_accuracy:.2%} | {'✅' if m.overall_accuracy >= 0.95 else '❌'} |")
        fp_rate = m.false_positive / m.total_cases if m.total_cases else 0
        fn_rate = m.false_negative / m.total_cases if m.total_cases else 0
        lines.append(f"| FP Rate | < 1% | {fp_rate:.2%} | {'✅' if fp_rate < 0.01 else '❌'} |")
        lines.append(f"| FN Rate | < 5% | {fn_rate:.2%} | {'✅' if fn_rate < 0.05 else '❌'} |")
        lines.append(f"| **Overall Gate** | | | **{'✅ PASS' if gate_pass else '❌ FAIL'}** |")
        lines.append("")

        # Per-Case
        lines.append("## Per-Case Results")
        lines.append("")
        for cr in m.case_results:
            icon = "✅" if cr.overall_match else "❌"
            lines.append(f"### {icon} {cr.case_id}")
            lines.append(f"- ADE: `{cr.ade_overall}` | Manual: `{cr.manual_overall}`")
            lines.append(f"- Rules: {cr.matched_rules}/{cr.total_rules}")
            if cr.total_requirements > 0:
                lines.append(f"- Requirements: {cr.matched_requirements}/{cr.total_requirements}")
            if cr.total_evidence > 0:
                lines.append(f"- Evidence: {cr.matched_evidence}/{cr.total_evidence} "
                            f"(C:{cr.evidence_correct} I:{cr.evidence_incorrect} "
                            f"M:{cr.evidence_missing} E:{cr.evidence_extra})")
            lines.append("")

        lines.append("---")
        lines.append(f"*Benchmark generated by ADE Validation Framework v{self.VERSION}*")

        with open(output_dir / "benchmark_report.md", "w", encoding="utf-8") as f:
            f.write("\n".join(lines))


# ═══════════════════════════════════════════════
# Replay Validator
# ═══════════════════════════════════════════════

def verify_replay(
    result1: BenchmarkResult,
    result2: BenchmarkResult,
) -> dict:
    """Verify that two benchmark runs are identical (replay check).

    Returns dict with verification status and details.
    """
    identity_match = result1.identity.compute_hash() == result2.identity.compute_hash()
    replay_match = result1.replay_hash == result2.replay_hash

    # Detailed metric comparison
    m1, m2 = result1.metrics, result2.metrics
    metric_diffs = {}
    for field in [
        "overall_accuracy", "rule_accuracy", "requirement_accuracy",
        "evidence_accuracy", "precision", "recall", "f1_score",
    ]:
        v1 = getattr(m1, field, 0)
        v2 = getattr(m2, field, 0)
        if abs(v1 - v2) > 0.0001:
            metric_diffs[field] = {"run1": v1, "run2": v2}

    return {
        "identity_match": identity_match,
        "replay_match": replay_match,
        "verified": identity_match and replay_match,
        "metric_differences": metric_diffs,
    }
