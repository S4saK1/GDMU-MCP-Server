"""
Rule Coverage Analyzer - Epic 2

Classifies every rule over the real benchmark:

  - never hit        : rule never PASSed (or never evaluated)
  - low hit          : rule PASS rate below threshold (default 0.6)
  - insufficient     : rule decisions carry no matched-course evidence

Input: RuleTrace list (see audit/trace.py). Pure + deterministic.
Output: coverage/rule_coverage.json (data directory, not a Python package).

Usage:
    python -m rule_coverage.analyzer
"""

from __future__ import annotations
import json
import sys
from pathlib import Path


_FILE = Path(__file__).resolve()
_VALIDATION_ROOT = _FILE.parent.parent            # validation/
_PROJECT_ROOT = _VALIDATION_ROOT.parent           # academic-copilot-framework/
_ADE_ROOT = _PROJECT_ROOT / "packages" / "ade"

for p in [str(_VALIDATION_ROOT), str(_ADE_ROOT), str(_PROJECT_ROOT)]:
    if p not in sys.path:
        sys.path.insert(0, p)


LOW_HIT_RATE = 0.6
DEFAULT_OUTPUT = _VALIDATION_ROOT / "coverage" / "rule_coverage.json"


def _rule_name(trace) -> str:
    return trace.rule_name if hasattr(trace, "rule_name") else trace.get("rule", "")


def _status(trace) -> str:
    return trace.status if hasattr(trace, "status") else trace.get("status", "")


class RuleCoverageAnalyzer:
    """Aggregate RuleTrace list into per-rule coverage statistics."""

    VERSION = "1.0.0"
    low_hit_rate = LOW_HIT_RATE

    def analyze(self, traces: list) -> dict:
        """Pure: same traces -> identical coverage dict."""
        buckets: dict = {}
        for trace in traces:
            name = _rule_name(trace)
            entry = buckets.setdefault(
                name,
                {
                    "rule_name": name,
                    "evaluated": 0,
                    "passed": 0,
                    "failed": 0,
                    "skipped": 0,
                    "evidence_count": 0,
                    "evidence_with_matched_courses": 0,
                    "decisions": [],
                },
            )
            status = _status(trace)
            entry["evaluated"] += 1
            if status == "PASS":
                entry["passed"] += 1
            elif status == "FAIL":
                entry["failed"] += 1
            else:
                entry["skipped"] += 1

            evidence = (
                trace.evidence
                if hasattr(trace, "evidence")
                else trace.get("evidence", [])
            )
            entry["evidence_count"] += len(evidence)
            if any(
                (ev.get("value", {}) or {}).get("matched_courses")
                for ev in evidence
            ):
                entry["evidence_with_matched_courses"] += 1

            entry["decisions"].append(
                {
                    "case_id": (
                        trace.case_id if hasattr(trace, "case_id")
                        else trace.get("case_id", "")
                    ),
                    "status": status,
                    "actual": (
                        trace.actual if hasattr(trace, "actual")
                        else trace.get("actual")
                    ),
                    "expected": (
                        trace.expected if hasattr(trace, "expected")
                        else trace.get("expected")
                    ),
                    "matched_courses": list(
                        trace.matched_courses
                        if hasattr(trace, "matched_courses")
                        else trace.get("matched_courses", [])
                    ),
                }
            )

        rules = []
        for entry in sorted(buckets.values(), key=lambda e: e["rule_name"]):
            evaluated = entry["evaluated"]
            passed = entry["passed"]
            pass_rate = passed / evaluated if evaluated else 0.0
            entry["pass_rate"] = round(pass_rate, 4)
            entry["never_hit"] = passed == 0
            entry["low_hit"] = 0 < pass_rate < self.low_hit_rate
            entry["insufficient_evidence"] = (
                entry["evidence_with_matched_courses"] == 0
            )
            rules.append(entry)

        never_hit = [e["rule_name"] for e in rules if e["never_hit"]]
        low_hit = [e["rule_name"] for e in rules if e["low_hit"]]
        insufficient = [
            e["rule_name"] for e in rules if e["insufficient_evidence"]
        ]

        total_decisions = sum(e["evaluated"] for e in rules)
        total_passed = sum(e["passed"] for e in rules)

        return {
            "analyzer_version": self.VERSION,
            "dataset": "nursing_2023",
            "total_rules": len(rules),
            "total_decisions": total_decisions,
            # Pass rate of the engine's own verdicts (not golden agreement).
            "overall_pass_rate": (
                round(total_passed / total_decisions, 4)
                if total_decisions else 0.0
            ),
            "low_hit_rate_threshold": self.low_hit_rate,
            "rules": rules,
            "categories": {
                "never_hit": never_hit,
                "low_hit": low_hit,
                "insufficient_evidence": insufficient,
            },
        }


def _collect_traces(cases_dir: Path, rules_path: Path) -> tuple:
    """IO boundary: run the real pipeline and collect RuleTraces."""
    from audit.trace import RuleTracer
    from golden.dataset import GoldenDataset
    from knowledge.repository import KnowledgeRepository
    from runner import ADEValidationRunner

    db_candidates = [
        _PROJECT_ROOT / "data" / "ade.sqlite",
        _PROJECT_ROOT / "data" / "kb" / "ade.sqlite",
        _ADE_ROOT / "data" / "kb" / "ade.sqlite",
    ]
    db_path = next((p for p in db_candidates if p.exists()), None)
    if db_path is None:
        raise FileNotFoundError("knowledge DB not found; run ade knowledge build")

    cases = GoldenDataset(cases_dir).load()
    repo = KnowledgeRepository(str(db_path))
    runner = ADEValidationRunner()
    tracer = RuleTracer()
    traces = []
    for case in cases:
        result = runner.run_case(case, repo, str(rules_path))
        if not result.decision_success or result.decision_result is None:
            continue
        traces.extend(
            tracer.trace_decision(
                result.decision_result, case_id=case.case_id
            )
        )
    return tuple(traces)


def main() -> int:
    cases_dir = _VALIDATION_ROOT / "cases" / "nursing"
    rules_path = cases_dir / "nursing_2023_rules_real.json"

    traces = _collect_traces(cases_dir, rules_path)
    analyzer = RuleCoverageAnalyzer()
    coverage = analyzer.analyze(traces)

    DEFAULT_OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    DEFAULT_OUTPUT.write_text(
        json.dumps(coverage, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print(f"Rule Coverage: {DEFAULT_OUTPUT}")
    print(
        f"  rules={coverage['total_rules']} "
        f"decisions={coverage['total_decisions']} "
        f"pass_rate={coverage['overall_pass_rate']:.1%}"
    )
    for name in ("never_hit", "low_hit", "insufficient_evidence"):
        items = coverage["categories"][name]
        print(f"  {name}: {items if items else '(none)'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
