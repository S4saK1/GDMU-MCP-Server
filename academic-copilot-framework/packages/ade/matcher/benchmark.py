"""
Matcher Benchmark - ADE M4.4 (ADR-0025)

Runs the Academic Matcher over golden-case transcripts and produces:
  - Matcher Accuracy
  - Alias Match Rate
  - Equivalent Match Rate
  - Unmatched Report

Plus the M4.4 hard-metrics page (Rule Accuracy / Matcher Accuracy /
Alias / Equivalent / Unmatched) used by the benchmark report.

Pure functions only; JSON IO happens in the CLI, not here.
"""

from __future__ import annotations
import json
from collections import Counter
from pathlib import Path

from knowledge.ontology.normalizer import normalize_course_name
from knowledge.ontology.repository import OntologyRepository

from .matcher import AcademicMatcher
from .models import (
    STAGE_ALIAS,
    STAGE_ALTERNATIVE,
    STAGE_CANONICAL,
    STAGE_EQUIVALENT,
    CourseOccurrence,
)


MATCHER_BENCHMARK_ID = "bm-matcher-nursing-v1"

HARD_METRICS_TARGETS = {
    "rule_accuracy": 0.95,
    "matcher_accuracy": 0.98,
    "alias_match_rate": 0.95,
    "equivalent_match_rate": 0.95,
    "unmatched_courses": 0,  # "趋于 0"
}


def compute_matcher_metrics(
    occurrences: list[CourseOccurrence],
    repository: OntologyRepository,
) -> dict:
    """Compute matcher metrics for a transcript course occurrence list."""
    matcher = AcademicMatcher()
    by_stage: Counter[str] = Counter()
    unmatched: list[dict] = []
    matched = 0
    raw_exact = 0
    total = len(occurrences)
    alias_triggered = 0
    alias_success = 0
    equivalent_triggered = 0
    equivalent_success = 0

    for occ in occurrences:
        result = matcher.match(occ.course_name, repository)
        normalized = result.normalized
        if repository.find_alias(normalized) is not None:
            alias_triggered += 1
            if result.matched_by == STAGE_ALIAS:
                alias_success += 1
        if repository.find_equivalent(normalized) is not None:
            equivalent_triggered += 1
            if result.matched_by == STAGE_EQUIVALENT:
                equivalent_success += 1
        if result.matched:
            matched += 1
            by_stage[result.evidence.matched_by] += 1
            if repository.has_raw_name(occ.course_name):
                raw_exact += 1
        else:
            unmatched.append(
                {
                    "case_id": occ.case_id,
                    "course_name": occ.course_name,
                    "credits": occ.credits,
                    "normalized": result.normalized,
                    "reason": result.evidence.reason,
                }
            )

    non_exact = total - raw_exact

    def rate(count: int) -> float:
        return round(count / non_exact, 4) if non_exact else 0.0

    resolved = (
        by_stage[STAGE_ALIAS]
        + by_stage[STAGE_EQUIVALENT]
        + by_stage[STAGE_ALTERNATIVE]
    )

    return {
        "benchmark_id": MATCHER_BENCHMARK_ID,
        "matcher_version": matcher.VERSION,
        "total_occurrences": total,
        "matched_occurrences": matched,
        "unmatched_occurrences": len(unmatched),
        "matcher_accuracy": round(matched / total, 4) if total else 0.0,
        "exact_match_occurrences": by_stage[STAGE_CANONICAL],
        "alias_matched_occurrences": by_stage[STAGE_ALIAS],
        "equivalent_matched_occurrences": by_stage[STAGE_EQUIVALENT],
        "alternative_matched_occurrences": by_stage[STAGE_ALTERNATIVE],
        "non_exact_occurrences": non_exact,
        "alias_triggered": alias_triggered,
        "alias_success": alias_success,
        "equivalent_triggered": equivalent_triggered,
        "equivalent_success": equivalent_success,
        # Match Rate = resolution success rate when the rule fires.
        "alias_match_rate": (
            round(alias_success / alias_triggered, 4)
            if alias_triggered else 0.0
        ),
        "equivalent_match_rate": (
            round(equivalent_success / equivalent_triggered, 4)
            if equivalent_triggered else 0.0
        ),
        # Coverage = how much of the non-exact workload each mechanism resolves.
        "alias_coverage": rate(by_stage[STAGE_ALIAS]),
        "equivalent_coverage": rate(by_stage[STAGE_EQUIVALENT]),
        "alternative_match_rate": rate(by_stage[STAGE_ALTERNATIVE]),
        "non_exact_resolution_rate": (
            round(resolved / non_exact, 4) if non_exact else 1.0
        ),
        "unmatched_courses": unmatched,
        "ontology_stats": repository.stats(),
    }


def compute_dependency_stats(
    occurrences: list[CourseOccurrence],
    repository: OntologyRepository,
) -> dict:
    """Check prerequisite satisfaction per transcript case (diagnostic)."""
    matcher = AcademicMatcher()
    by_case: dict[str, list[CourseOccurrence]] = {}
    for occ in occurrences:
        by_case.setdefault(occ.case_id, []).append(occ)

    satisfied = 0
    total = 0
    missing: list[dict] = []
    for case_id, occs in by_case.items():
        normalized_names = {
            normalize_course_name(o.course_name) for o in occs
        }
        for occ in occs:
            result = matcher.match(occ.course_name, repository)
            if not result.matched:
                continue
            for dep in result.dependencies:
                total += 1
                prereq = normalize_course_name(dep.prerequisite)
                if prereq in normalized_names:
                    satisfied += 1
                else:
                    missing.append(
                        {
                            "case_id": case_id,
                            "course": occ.course_name,
                            "prerequisite": dep.prerequisite,
                            "reason": dep.reason,
                        }
                    )

    return {
        "dependency_checks": total,
        "dependency_satisfied": satisfied,
        "dependency_satisfaction_rate": (
            round(satisfied / total, 4) if total else 1.0
        ),
        "missing_prerequisites": missing,
    }


def render_hard_metrics(metrics: dict, rule_accuracy: float) -> str:
    """Render the M4.4 hard-metrics page (指标 / 当前 / 目标 / 状态)."""
    targets = HARD_METRICS_TARGETS
    rows = [
        ("Rule Accuracy", rule_accuracy, targets["rule_accuracy"], False),
        ("Matcher Accuracy", metrics["matcher_accuracy"], targets["matcher_accuracy"], False),
        ("Alias Match Rate", metrics["alias_match_rate"], targets["alias_match_rate"], False),
        ("Equivalent Match Rate", metrics["equivalent_match_rate"], targets["equivalent_match_rate"], False),
        ("Unmatched Courses", metrics["unmatched_occurrences"], targets["unmatched_courses"], True),
    ]

    lines = [
        "## Hard Metrics (M4.4)",
        "",
        "| 指标 | 当前 | 目标 | 状态 |",
        "|---|---|---|---|",
    ]
    for name, actual, target, invert in rows:
        passed = (actual <= target) if invert else (actual >= target)
        status = "✅ PASS" if passed else "❌ FAIL"
        if target == 0:
            current = str(actual)
            target_str = "趋于 0"
        else:
            current = f"{actual:.1%}"
            target_str = f"≥ {target:.0%}"
        lines.append(f"| {name} | {current} | {target_str} | {status} |")
    return "\n".join(lines)


def render_matcher_report(
    metrics: dict,
    dependency_stats: dict,
    rule_accuracy: float,
) -> str:
    """Full matcher benchmark markdown report."""
    lines = [
        "# Matcher Benchmark: bm-matcher-nursing-v1",
        "",
        f"**Matcher Version**: {metrics['matcher_version']}",
        f"**Cases**: 5 nursing golden cases",
        "",
        "---",
        "",
        render_hard_metrics(metrics, rule_accuracy),
        "",
        "---",
        "",
        "## Matcher Detail",
        "",
        "| Stage | Occurrences |",
        "|---|---|",
        f"| Canonical (normalized exact) | {metrics['exact_match_occurrences']} |",
        f"| Alias | {metrics['alias_matched_occurrences']} |",
        f"| Equivalent | {metrics['equivalent_matched_occurrences']} |",
        f"| Alternative | {metrics['alternative_matched_occurrences']} |",
        f"| **Matched** | **{metrics['matched_occurrences']} / {metrics['total_occurrences']}** |",
        f"| **Unmatched** | **{metrics['unmatched_occurrences']}** |",
        "",
        f"- Non-exact occurrences (need resolution): {metrics['non_exact_occurrences']}",
        f"- Non-exact resolution rate: {metrics['non_exact_resolution_rate']:.1%}",
        f"- Alias Match Rate (rule success): {metrics['alias_match_rate']:.1%} "
        f"({metrics['alias_success']}/{metrics['alias_triggered']})",
        f"- Alias Coverage (of non-exact): {metrics['alias_coverage']:.1%}",
        f"- Equivalent Match Rate (rule success): {metrics['equivalent_match_rate']:.1%} "
        f"({metrics['equivalent_success']}/{metrics['equivalent_triggered']})",
        f"- Equivalent Coverage (of non-exact): {metrics['equivalent_coverage']:.1%}",
        "",
        "## Dependency Check",
        "",
        f"- Checks: {dependency_stats['dependency_checks']}",
        f"- Satisfied: {dependency_stats['dependency_satisfied']}",
        f"- Satisfaction rate: {dependency_stats['dependency_satisfaction_rate']:.1%}",
        "",
        "## Unmatched Report",
        "",
    ]
    unmatched = metrics["unmatched_courses"]
    if unmatched:
        lines.append("| Case | Course | Credits | Reason |")
        lines.append("|---|---|---|---|")
        for u in unmatched:
            lines.append(
                f"| {u['case_id']} | {u['course_name']} | "
                f"{u['credits']} | {u['reason']} |"
            )
    else:
        lines.append("_No unmatched courses._")
    lines.append("")
    lines.append("---")
    lines.append("*Generated by ADE Academic Matcher benchmark (ADR-0025)*")
    return "\n".join(lines)


def save_matcher_benchmark(
    output_root: str | Path,
    metrics: dict,
    dependency_stats: dict,
    rule_accuracy: float,
) -> Path:
    """Persist matcher benchmark artifacts (deterministic JSON + report)."""
    output_dir = Path(output_root) / MATCHER_BENCHMARK_ID
    output_dir.mkdir(parents=True, exist_ok=True)

    payload = {
        **metrics,
        "rule_accuracy": rule_accuracy,
        "dependency_stats": dependency_stats,
        "targets": HARD_METRICS_TARGETS,
    }

    (output_dir / "matcher_metrics.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (output_dir / "unmatched_report.json").write_text(
        json.dumps(
            {
                "benchmark_id": MATCHER_BENCHMARK_ID,
                "unmatched_count": len(metrics["unmatched_courses"]),
                "unmatched_courses": metrics["unmatched_courses"],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (output_dir / "matcher_report.md").write_text(
        render_matcher_report(metrics, dependency_stats, rule_accuracy),
        encoding="utf-8",
    )
    return output_dir


def append_hard_metrics_to_report(
    report_path: str | Path,
    metrics: dict,
    rule_accuracy: float,
) -> bool:
    """Append the hard-metrics page to an existing benchmark report."""
    path = Path(report_path)
    if not path.exists():
        return False
    text = path.read_text(encoding="utf-8")
    marker = "## Hard Metrics (M4.4)"
    page = render_hard_metrics(metrics, rule_accuracy)
    if marker in text:
        # Replace every existing hard-metrics block: truncate at the marker
        # and drop the separator line that introduced the old block.
        before = text.partition(marker)[0].rstrip()
        if before.endswith("---"):
            before = before[:-3].rstrip()
        text = f"{before}\n\n---\n\n{page}\n"
    else:
        text = text.rstrip() + "\n\n---\n\n" + page + "\n"
    path.write_text(text, encoding="utf-8")
    return True
