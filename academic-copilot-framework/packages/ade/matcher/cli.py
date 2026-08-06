"""
Matcher Benchmark CLI - ADE M4.4 (ADR-0025)

IO boundary (L2, ADR-0026): this CLI entry parses input files and writes
benchmark artifacts. The matcher domain logic (matcher.py / benchmark.py
computations) is pure and never accesses data directly.

Usage:
    python -m matcher.cli benchmark
    python -m matcher.cli benchmark --cases-dir validation/cases/nursing
    python -m matcher.cli benchmark --output validation/benchmarks

Outputs (default: validation/benchmarks/bm-matcher-nursing-v1/):
    matcher_metrics.json   Matcher Accuracy / Alias / Equivalent / Unmatched
    unmatched_report.json  per-course unmatched list
    matcher_report.md      report with the M4.4 hard-metrics page

And appends the hard-metrics page to bm-real-nursing-v1/report.md.
"""

from __future__ import annotations
import argparse
import json
import sys
from pathlib import Path


# Path resolution
_CLI_FILE = Path(__file__).resolve()
_ADE_ROOT = _CLI_FILE.parent.parent            # packages/ade
_PROJECT_ROOT = _ADE_ROOT.parent.parent        # academic-copilot-framework
_VALIDATION_ROOT = _PROJECT_ROOT / "validation"

for p in [str(_ADE_ROOT), str(_PROJECT_ROOT), str(_VALIDATION_ROOT)]:
    if p not in sys.path:
        sys.path.insert(0, p)


def _default_plan_path() -> Path:
    gdmru = _ADE_ROOT / "data" / "plans" / "gdmru"
    files = sorted(gdmru.glob("*.json"))
    return files[0] if files else gdmru


DEFAULT_PLAN = _default_plan_path()
DEFAULT_SEED = _ADE_ROOT / "knowledge" / "ontology" / "data" / "nursing_seed.json"
DEFAULT_CASES_DIR = _VALIDATION_ROOT / "cases" / "nursing"
DEFAULT_OUTPUT = _VALIDATION_ROOT / "benchmarks"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="matcher",
        description="ADE Academic Matcher benchmark",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    bench = sub.add_parser(
        "benchmark",
        help="Run matcher benchmark over golden nursing cases",
    )
    bench.add_argument("--plan", type=str, default=str(DEFAULT_PLAN))
    bench.add_argument("--seed", type=str, default=str(DEFAULT_SEED))
    bench.add_argument("--cases-dir", type=str, default=str(DEFAULT_CASES_DIR))
    bench.add_argument("--output", type=str, default=str(DEFAULT_OUTPUT))
    return parser


def _load_occurrences(cases_dir: Path) -> list[dict]:
    """Read golden case transcripts (benchmark input, not ontology data)."""
    occurrences: list[dict] = []
    for case_file in sorted(cases_dir.glob("case_*.json")):
        case = json.loads(case_file.read_text(encoding="utf-8"))
        case_id = case.get("case_id", case_file.stem)
        for course in case.get("transcript", {}).get("courses", []):
            occurrences.append(
                {
                    "case_id": case_id,
                    "course_name": course.get("course_name", ""),
                    "credits": float(course.get("credits", 0) or 0),
                }
            )
    return occurrences


def _read_rule_accuracy() -> float:
    """Read Rule Accuracy from the latest real benchmark (if available)."""
    candidates = [
        _VALIDATION_ROOT / "benchmarks" / "bm-real-nursing-v1" / "metrics.json",
        _VALIDATION_ROOT / "benchmarks" / "bm-2026-08-v1-nursing" / "metrics.json",
    ]
    for path in candidates:
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            rules = data.get("level_2_rules", {})
            return float(rules.get("accuracy", 0.0))
    return 0.0


def cmd_benchmark(args) -> int:
    from knowledge.ontology.repository import OntologyRepository

    from .benchmark import (
        MATCHER_BENCHMARK_ID,
        append_hard_metrics_to_report,
        compute_dependency_stats,
        compute_matcher_metrics,
        save_matcher_benchmark,
    )
    from .models import CourseOccurrence

    plan_path = Path(args.plan)
    if not plan_path.exists():
        print(f"ERROR: plan JSON not found: {plan_path}")
        return 1
    seed_path = Path(args.seed) if args.seed else None
    cases_dir = Path(args.cases_dir)
    if not cases_dir.is_dir():
        print(f"ERROR: cases dir not found: {cases_dir}")
        return 1

    # Ontology access goes exclusively through the repository.
    repository = OntologyRepository.from_compiled_json(plan_path, seed_path)
    occurrences = [
        CourseOccurrence(**occ) for occ in _load_occurrences(cases_dir)
    ]
    if not occurrences:
        print(f"ERROR: no course occurrences found under {cases_dir}")
        return 1

    metrics = compute_matcher_metrics(occurrences, repository)
    dependency_stats = compute_dependency_stats(occurrences, repository)
    rule_accuracy = _read_rule_accuracy()

    output_dir = save_matcher_benchmark(
        args.output, metrics, dependency_stats, rule_accuracy
    )

    real_report = (
        _VALIDATION_ROOT / "benchmarks" / "bm-real-nursing-v1" / "report.md"
    )
    appended = append_hard_metrics_to_report(
        real_report, metrics, rule_accuracy
    )

    print(f"Matcher Benchmark: {MATCHER_BENCHMARK_ID}")
    print(f"  Matcher Accuracy      : {metrics['matcher_accuracy']:.1%}")
    print(f"  Alias Match Rate      : {metrics['alias_match_rate']:.1%}")
    print(f"  Equivalent Match Rate : {metrics['equivalent_match_rate']:.1%}")
    print(f"  Alias Coverage        : {metrics['alias_coverage']:.1%}")
    print(f"  Equivalent Coverage   : {metrics['equivalent_coverage']:.1%}")
    print(f"  Unmatched Courses     : {metrics['unmatched_occurrences']}")
    print(f"  Non-exact Resolution  : {metrics['non_exact_resolution_rate']:.1%}")
    print(f"  Saved: {output_dir}")
    if appended:
        print(f"  Hard metrics appended: {real_report}")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "benchmark":
        return cmd_benchmark(args)
    return 1


if __name__ == "__main__":
    sys.exit(main())
