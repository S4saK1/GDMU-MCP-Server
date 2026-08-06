#!/usr/bin/env python3
"""
ADE Validate CLI — Benchmark runner entry point.

Usage:
    python -m validation.cli validate --mode mock
    python -m validation.cli validate --mode real
    python -m validation.cli validate --mode real --output benchmarks/
    python -m validation.cli validate --case nursing_case_001 --mode real

This is the Phase 3 entry point for ADE real data validation benchmarks.
"""

from __future__ import annotations
import argparse
import json
import sys
from pathlib import Path
from datetime import datetime

# Windows GBK consoles cannot encode checkmark/emoji output; force UTF-8.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# Path setup
# cli.py is at validation/cli.py
# _VALIDATION_ROOT = validation/ (for golden.*, adapter.*, comparator.*, etc.)
# _PROJECT_ROOT = academic-copilot-framework/ (for packages/ade)
_CLI_FILE = Path(__file__).resolve()
_VALIDATION_ROOT = _CLI_FILE.parent           # validation/
_PROJECT_ROOT = _CLI_FILE.parent.parent       # academic-copilot-framework/
_ADE_ROOT = _PROJECT_ROOT / "packages" / "ade"

for p in [str(_PROJECT_ROOT), str(_ADE_ROOT), str(_VALIDATION_ROOT)]:
    if p not in sys.path:
        sys.path.insert(0, p)


# ═══════════════════════════════════════════════
# CLI Interface
# ═══════════════════════════════════════════════

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="ADE Validate — Real Data Validation Benchmark Runner",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python -m validation.cli validate --mode mock
  python -m validation.cli validate --mode real
  python -m validation.cli validate --mode real --output benchmarks/
  python -m validation.cli validate --case nursing_case_001 --mode mock
  python -m validation.cli validate --mode real --rules-file custom_rules.json
        """,
    )

    subparsers = parser.add_subparsers(dest="command", help="Commands")

    # validate command
    validate_parser = subparsers.add_parser(
        "validate", help="Run validation benchmark"
    )
    validate_parser.add_argument(
        "--mode", type=str, default="mock",
        choices=["mock", "real", "auto"],
        help="Pipeline mode: mock (default), real (requires knowledge data), auto (try real, fallback mock)",
    )
    validate_parser.add_argument(
        "--cases-dir", type=str,
        default=str(_VALIDATION_ROOT / "cases" / "nursing"),
        help="Golden cases directory",
    )
    validate_parser.add_argument(
        "--rules-file", type=str,
        default=str(_ADE_ROOT / "tests" / "fixtures" / "nursing_2023_rules.json"),
        help="Rules JSON file",
    )
    validate_parser.add_argument(
        "--rule-golden", type=str,
        default=str(_VALIDATION_ROOT / "cases" / "nursing" / "nursing_2023_rule_golden.json"),
        help="Rule golden set JSON for per-rule comparison",
    )
    validate_parser.add_argument(
        "--output", type=str,
        default=str(_VALIDATION_ROOT / "benchmarks"),
        help="Output directory for benchmark results",
    )
    validate_parser.add_argument(
        "--case", type=str, default=None,
        help="Run a single case by ID",
    )
    validate_parser.add_argument(
        "--program-id", type=str, default="nursing_2023",
        help="TrainingProgram identifier",
    )
    validate_parser.add_argument(
        "--db", "--db-path", dest="db_path", type=str, default=None,
        help="Path to knowledge database (e.g. data/ade.sqlite). "
             "Auto-detected if not specified.",
    )
    validate_parser.add_argument(
        "--benchmark-id", type=str, default=None,
        help="Override benchmark directory id (default: bm-real-<major>-v1 in real mode)",
    )
    validate_parser.add_argument(
        "--no-report", action="store_true",
        help="Skip report generation",
    )
    validate_parser.add_argument(
        "--dry-run", action="store_true",
        help="Load and validate data without running benchmark",
    )

    # list command
    list_parser = subparsers.add_parser(
        "list", help="List available golden cases"
    )
    list_parser.add_argument(
        "--cases-dir", type=str,
        default=str(_VALIDATION_ROOT / "cases" / "nursing"),
        help="Golden cases directory",
    )

    return parser


# ═══════════════════════════════════════════════
# Command Handlers
# ═══════════════════════════════════════════════

def cmd_validate(args) -> int:
    """Run a validation benchmark."""
    print(f"\n{'='*60}")
    print(f"  ADE Validate — Benchmark Runner v3.0.0")
    print(f"  Mode: {args.mode} | Program: {args.program_id}")
    print(f"  Started: {datetime.now().isoformat()}")
    print(f"{'='*60}\n")

    # ── Load Cases ────────────────────────────
    from golden.dataset import GoldenDataset
    cases_dir = Path(args.cases_dir)
    if not cases_dir.exists():
        print(f"ERROR: Cases directory not found: {cases_dir}")
        return 1

    ds = GoldenDataset(cases_dir)
    cases = ds.load()
    if args.case:
        cases = [c for c in cases if c.case_id == args.case]
        if not cases:
            print(f"ERROR: Case not found: {args.case}")
            return 1

    print(f"[1/5] Loaded {len(cases)} golden case(s):")
    for c in cases:
        print(f"  {c.case_id}: {c.expected_overall} | "
              f"{c.review_status} | {len(c.raw_transcript.get('courses', []))} courses")

    if args.dry_run:
        print(f"\n  Dry run complete — cases loaded successfully.")
        return 0

    # ── Load Rules ────────────────────────────
    if args.mode in ("real", "auto"):
        _real_rules_default = (
            _VALIDATION_ROOT / "cases" / "nursing" / "nursing_2023_rules_real.json"
        )
        _fixture_default = (
            _ADE_ROOT / "tests" / "fixtures" / "nursing_2023_rules.json"
        )
        if (
            _real_rules_default.exists()
            and Path(args.rules_file).resolve() == _fixture_default.resolve()
        ):
            args.rules_file = str(_real_rules_default)
    rules_file = Path(args.rules_file)
    if not rules_file.exists():
        print(f"WARNING: Rules file not found: {rules_file}")
        print(f"  Will use minimal rules from program context.")
        rules_file = None

    # ── Load Rule Golden Set ─────────────────
    rule_golden = None
    rule_golden_path = Path(args.rule_golden)
    if rule_golden_path.exists():
        with open(rule_golden_path, "r", encoding="utf-8") as f:
            rule_golden = json.load(f)
        print(f"[2/5] Rule Golden Set loaded: "
              f"{len(rule_golden.get('rules', []))} rules, "
              f"{len(rule_golden.get('expected_results', {}))} expected results")

    # ── KnowledgeRepository Adapter ──────────
    knowledge_repo = None
    real_mode = args.mode in ("real", "auto")

    if real_mode:
        knowledge_repo = _resolve_knowledge_repo(args)
        if knowledge_repo:
            print(f"[3/5] Knowledge Repository: {knowledge_repo.mode} mode")
            print(f"      Pipeline: GoldenCase -> TranscriptAdapter -> "
                  f"KnowledgeRepository -> RuleRepository -> DecisionEngine "
                  f"-> AuditSnapshot -> Comparator")
            actual_mode = "real"
        elif args.mode == "real":
            print(f"ERROR: Cannot run in real mode without knowledge data.")
            print(f"  Try --mode mock or provide --db-path / setup SQLite DB.")
            return 1
        else:
            print(f"[3/5] Knowledge Repository not available — falling back to mock.")
            actual_mode = "mock"
    else:
        actual_mode = "mock"
        print(f"[3/5] Using mock pipeline mode.")

    # ── Create Benchmark Identity ─────────────
    from benchmark import BenchmarkIdentity
    if actual_mode == "real":
        benchmark_version = "real-v1"
        ade_version = "Stage 4.8"
        pipeline_version = "4.8.0"
        benchmark_id = getattr(args, "benchmark_id", None) or (
            f"bm-real-{args.program_id.split('_')[0]}-v1"
        )
    else:
        benchmark_version = "2026.08-v1"
        ade_version = "Stage 4.5"
        pipeline_version = "3.0.0"
        benchmark_id = None
    identity = BenchmarkIdentity.create(
        benchmark_version=benchmark_version,
        ade_version=ade_version,
        dataset_version="2026.08.001",
        rules_version="nursing_2023_rules-v1",
        program_version="nursing_2023-v1",
        mode=actual_mode,
        major="nursing",
        cases_dir=str(cases_dir),
        rules_file=str(rules_file) if rules_file else "",
        program_id=args.program_id,
        case_count=len(cases),
        canonical_count=sum(1 for c in cases if c.is_canonical),
        draft_count=sum(1 for c in cases if c.review_status == "DRAFT"),
        pipeline_version=pipeline_version,
        benchmark_id=benchmark_id,
    )
    print(f"[4/5] Benchmark Identity: {identity.benchmark_id}")
    print(f"  Hash: {identity.compute_hash()}")

    # ── Run Benchmark ─────────────────────────
    from benchmark import BenchmarkRunner
    runner = BenchmarkRunner(output_root=args.output)

    print(f"[5/5] Running benchmark...")
    result = runner.run(
        identity=identity,
        cases=cases,
        knowledge_repo=knowledge_repo,
        rules_json_path=str(rules_file) if rules_file else None,
    )

    # ── Save Results ──────────────────────────
    if not args.no_report:
        output_dir = runner.save(result)
        print(f"\n  Benchmark saved: {output_dir}")
        print(f"    manifest.json       — Benchmark identity")
        print(f"    metrics.json        — Aggregate metrics")
        print(f"    replay_hash.txt     — Replay verification")
        print(f"    benchmark_report.md — Human-readable report")
        print(f"    report.md           — Human-readable report (canonical)")
        if actual_mode == "real":
            print(f"    audit_snapshots/    — Per-case AuditSnapshot (ADR-0019)")
            print(f"    evidence/           — Per-case evidence chain (ADR-0020)")

    # ── Rule Golden Comparison ────────────────
    if rule_golden:
        _report_rule_golden_comparison(result, rule_golden)

    # ── Summary ───────────────────────────────
    _print_benchmark_summary(result)

    return 0


def cmd_list(args) -> int:
    """List available golden cases."""
    from golden.dataset import GoldenDataset
    cases_dir = Path(args.cases_dir)
    if not cases_dir.exists():
        print(f"ERROR: Cases directory not found: {cases_dir}")
        return 1

    ds = GoldenDataset(cases_dir)
    cases = ds.load()
    summary = ds.summary()

    print(f"\nGolden Dataset: {cases_dir}")
    print(f"  Total cases: {summary['total_cases']}")
    print(f"  By review status: {summary.get('by_review_status', {})}")
    print(f"  Expected PASS: {summary['expected_pass']}")
    print(f"  Expected FAIL: {summary['expected_fail']}")
    print()

    for c in cases:
        courses = len(c.raw_transcript.get("courses", []))
        print(f"  [{c.review_status}] {c.case_id}: {c.expected_overall} | "
              f"{courses} courses | {c.description[:50]}")
    print()
    return 0


# ═══════════════════════════════════════════════
# Helpers
# ═══════════════════════════════════════════════

def _resolve_db_path(db_arg: str | Path):
    """Resolve a DB path argument against CWD and known project roots."""
    p = Path(db_arg)
    if p.exists():
        return p
    if not p.is_absolute():
        for base in (Path.cwd(), _PROJECT_ROOT, _ADE_ROOT, _VALIDATION_ROOT):
            candidate = base / p
            if candidate.exists():
                return candidate
    return None


def _resolve_knowledge_repo(args):
    """Try to resolve a KnowledgeRepository for real mode.

    Priority:
      1. --db / --db-path (explicit SQLite DB) - fail fast if missing
      2. Auto-detect ade.sqlite in known locations
      3. Build from compiled JSON via registry
    """
    from adapter.knowledge_adapter import ValidationKnowledgeRepo

    # Option 1: Explicit DB path
    if args.db_path:
        db_path = _resolve_db_path(args.db_path)
        if db_path is None:
            print(f"ERROR: --db path not found: {args.db_path}")
            return None
        from knowledge.repository import KnowledgeRepository
        return ValidationKnowledgeRepo.from_real_repo(
            KnowledgeRepository(str(db_path))
        )

    # Option 2: Auto-detect SQLite DB
    db_candidates = [
        _PROJECT_ROOT / "data" / "ade.sqlite",
        _PROJECT_ROOT / "data" / "kb" / "ade.sqlite",
        _ADE_ROOT / "data" / "kb" / "ade.sqlite",
        _VALIDATION_ROOT / "data" / "kb" / "ade.sqlite",
    ]
    for db_path in db_candidates:
        if db_path.exists():
            from knowledge.repository import KnowledgeRepository
            return ValidationKnowledgeRepo.from_real_repo(
                KnowledgeRepository(str(db_path))
            )

    # Option 3: Build from compiled JSON + registry
    registry_path = _ADE_ROOT / "compiled" / "knowledge_registry.json"
    if registry_path.exists():
        try:
            return ValidationKnowledgeRepo.from_registry_json(registry_path)
        except Exception as e:
            print(f"WARNING: Could not build from registry: {e}")

    # Option 4: Direct JSON mapping for nursing
    compiled_json = (
        _ADE_ROOT / "data" / "plans" / "gdmru" / "护理学_2023_v1.json"
    )
    if compiled_json.exists():
        return ValidationKnowledgeRepo.from_compiled_json(
            _ADE_ROOT / "data" / "plans",
            {"nursing_2023": "gdmru/护理学_2023_v1.json"},
        )

    return None


def _report_rule_golden_comparison(result, rule_golden: dict):
    """Compare benchmark rule results with golden expectations."""
    expected = rule_golden.get("expected_results", {})
    if not expected:
        return

    print(f"\n  Rule Golden Set Comparison:")
    total_rules = 0
    matched_rules = 0

    for cr in result.metrics.case_results:
        case_expected = expected.get(cr.case_id)
        if not case_expected:
            continue

        case_rules = case_expected.get("rules", {})
        for rc in cr.rule_comparisons:
            expected_status = case_rules.get(rc.rule_name)
            if expected_status:
                total_rules += 1
                golden_match = rc.ade_status == expected_status
                if golden_match:
                    matched_rules += 1
                else:
                    print(f"    ❌ {cr.case_id}/{rc.rule_name}: "
                          f"ADE={rc.ade_status} Golden={expected_status}")

    if total_rules > 0:
        accuracy = matched_rules / total_rules
        print(f"  Rule Golden Accuracy: {matched_rules}/{total_rules} "
              f"({accuracy:.1%})")


def _print_benchmark_summary(result):
    """Print compact benchmark summary."""
    m = result.metrics
    identity = result.identity

    fp_rate = m.false_positive / m.total_cases if m.total_cases else 0
    fn_rate = m.false_negative / m.total_cases if m.total_cases else 0
    gate_pass = (
        m.overall_accuracy >= 0.95 and fp_rate < 0.01 and fn_rate < 0.05
    )

    print(f"\n{'='*60}")
    print(f"  Benchmark: {identity.benchmark_id}")
    print(f"  Replay Hash: {result.replay_hash}")
    print(f"{'='*60}")
    print(f"  Overall Accuracy:   {m.overall_accuracy:.1%}")
    print(f"  Rule Accuracy:      {m.rule_accuracy:.1%}")
    if m.total_requirement_comparisons > 0:
        print(f"  Requirement Acc:    {m.requirement_accuracy:.1%}")
    if m.total_evidence_comparisons > 0:
        print(f"  Evidence Accuracy:  {m.evidence_accuracy:.1%}")
    print(f"  ---")
    print(f"  Precision:          {m.precision:.2%}")
    print(f"  Recall:             {m.recall:.2%}")
    print(f"  F1 Score:           {m.f1_score:.2%}")
    print(f"  False Positives:    {m.false_positive}")
    print(f"  False Negatives:    {m.false_negative}")
    print(f"  ---")
    gate_icon = "✅ PASS" if gate_pass else "❌ FAIL"
    print(f"  ADR-0022 Gate:      {gate_icon}")
    print(f"{'='*60}\n")


# ═══════════════════════════════════════════════
# Main
# ═══════════════════════════════════════════════

def main():
    parser = build_parser()
    args = parser.parse_args()

    if args.command == "validate":
        return cmd_validate(args)
    elif args.command == "list":
        return cmd_list(args)
    else:
        parser.print_help()
        return 0


if __name__ == "__main__":
    sys.exit(main())
