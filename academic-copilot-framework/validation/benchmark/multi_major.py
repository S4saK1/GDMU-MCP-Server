"""
Multi-major Benchmark (Epic 3)

Discovers every major under packages/ade/data/plans, runs its 10 CANONICAL
golden cases through the real pipeline, and evaluates 100 synthesized
transcripts per major (500 total).

Output:
  validation/benchmarks/multi_major_benchmark.md
  validation/benchmarks/multi_major_metrics.json

Deterministic: synthetic transcripts are generated without random/uuid.
Usage:
    python -m benchmark.multi_major
"""

from __future__ import annotations
import json
import sys
from pathlib import Path


_FILE = Path(__file__).resolve()
_VALIDATION_ROOT = _FILE.parent.parent
_PROJECT_ROOT = _VALIDATION_ROOT.parent
_ADE_ROOT = _PROJECT_ROOT / "packages" / "ade"

for p in [str(_VALIDATION_ROOT), str(_ADE_ROOT), str(_PROJECT_ROOT)]:
    if p not in sys.path:
        sys.path.insert(0, p)


PLANS_ROOT = _ADE_ROOT / "data" / "plans"
SEEDS_ROOT = _ADE_ROOT / "knowledge" / "ontology" / "data"
CASES_ROOT = _VALIDATION_ROOT / "cases"
SYNTH_PER_MAJOR = 100
OUTPUT_DIR = _VALIDATION_ROOT / "benchmarks"

# plan dir -> logical major id
MAJOR_DIRS = {
    "gdmru": "nursing",
    "clinical": "clinical",
    "med_test": "med_test",
    "med_image": "med_image",
    "stomatology": "stomatology",
}


def discover_majors() -> list:
    """Return per-major config: {major, plan_path, seed_path, cases_dir}."""
    majors = []
    for plan_dir in sorted(PLANS_ROOT.iterdir()):
        if not plan_dir.is_dir():
            continue
        major = MAJOR_DIRS.get(plan_dir.name)
        if major is None:
            continue
        plan_files = sorted(plan_dir.glob("*.json"))
        if not plan_files:
            continue
        seed_path = SEEDS_ROOT / f"{major}_seed.json"
        majors.append(
            {
                "major": major,
                "plan_path": plan_files[0],
                "seed_path": seed_path if seed_path.exists() else None,
                "cases_dir": CASES_ROOT / major,
            }
        )
    return majors


def _load_plan(plan_path: Path) -> dict:
    return json.loads(plan_path.read_text(encoding="utf-8"))


def _resolve_program(repo, plan: dict):
    return repo.find_by_major(
        plan.get("school", {}).get("code", "gdmru"),
        plan.get("major", {}).get("name", ""),
        str(plan.get("grade", "2023")),
    )


def _make_synthetic_transcript(major: str, repository, index: int):
    """Deterministic transcript from the ontology course pool."""
    from student.models import CourseRecord, TranscriptSnapshot

    pool = []
    for name in repository.canonical_names():
        canonical = repository.get_canonical(name)
        course_type = "必修"
        if canonical.group == "实践教学":
            course_type = "实践"
        elif canonical.group == "选修课程":
            course_type = "选修"
        pool.append(
            {
                "name": name,
                "credits": canonical.credits,
                "type": course_type,
            }
        )
    for alias in repository.alias_names():
        pool.append({"name": alias, "credits": 2.0, "type": "选修"})
    n = len(pool)
    courses = []
    perfect = index % 3 == 0  # 1/3 of synthesized students graduate
    for j, c in enumerate(pool):
        if perfect:
            credits = c["credits"]
            passed = True
        else:
            # Deterministic variant: every 4th course drops 0.5 credit or fails.
            credits = c["credits"]
            passed = True
            if (index + j) % 4 == 0:
                credits = max(0.5, credits - 0.5)
            if (index + j) % 7 == 0:
                passed = False
        courses.append(
            CourseRecord(
                course_name=c["name"],
                credits=credits,
                grade=70.0 + (index + j) % 30,
                course_type=c["type"],
                is_passed=passed,
            )
        )
    return TranscriptSnapshot(
        student_id=f"{major.upper()}{index:04d}", courses=courses
    )


def _run_case(case, repo, service, rules_path, program_id):
    """Real pipeline for one golden case: decision + audit."""
    from adapter.transcript_adapter import TranscriptAdapter
    from audit.pipeline import run_audit
    from decision.pipeline import run_decision

    transcript = TranscriptAdapter().from_dict(case.raw_transcript)
    decision = run_decision(
        transcript,
        program_id,
        repo,
        str(rules_path),
        matcher_service=service,
    )
    audit = run_audit(decision, program_id, case.student_id)
    return decision, audit


def run_major(major_cfg: dict) -> dict:
    """Run canonical benchmark + synthetic batch for one major."""
    from audit.trace import RuleTracer
    from golden.dataset import GoldenDataset
    from knowledge.ontology.repository import OntologyRepository
    from knowledge.repository import KnowledgeRepository
    from decision.services.matcher_service import OntologyMatcherService

    plan = _load_plan(major_cfg["plan_path"])
    repository = OntologyRepository.from_compiled_json(
        major_cfg["plan_path"], major_cfg["seed_path"]
    )
    service = OntologyMatcherService(repository)
    repo = KnowledgeRepository(str(_PROJECT_ROOT / "data" / "ade.sqlite"))
    rules_candidates = [
        major_cfg["cases_dir"] / f"{major_cfg['major']}_rules_real.json",
        major_cfg["cases_dir"] / f"{major_cfg['major']}_2023_rules_real.json",
    ]
    rules_path = next(
        (p for p in rules_candidates if p.exists()), rules_candidates[0]
    )
    cases = GoldenDataset(major_cfg["cases_dir"]).load()
    program_ctx = _resolve_program(repo, plan)
    if program_ctx is None:
        raise ValueError(
            f"program not found for {major_cfg['major']} "
            f"({plan.get('major', {}).get('name', '')})"
        )
    program_id = program_ctx.program_id

    # Canonical benchmark (10 cases per major)
    tracer = RuleTracer()
    traces = []
    decisions = []
    for case in cases:
        decision, audit = _run_case(
            case, repo, service, rules_path, program_id
        )
        decisions.append(decision)
        traces.extend(
            tracer.trace_decision(decision, case_id=case.case_id)
        )

    rule_acc = 0.0
    if traces:
        from comparator.comparator import AuditComparator, compute_aggregate
        comparator = AuditComparator()
        comparisons = []
        for case, decision in zip(cases, decisions):
            comparisons.append(comparator.compare_v2(
                type(
                    "PR",
                    (),
                    {
                        "decision_result": decision,
                        "transcript_snapshot": None,
                    },
                )(),
                case,
            ))
        rule_acc = compute_aggregate(comparisons).rule_accuracy

    # Synthetic batch: 100 transcripts per major (500 total across 5).
    passed = 0
    total_credits_sum = 0.0
    for i in range(SYNTH_PER_MAJOR):
        transcript = _make_synthetic_transcript(
            major_cfg["major"], repository, i
        )
        match_result = service.resolve(transcript, None)
        decision = _run_synthetic_decision(
            transcript, match_result, repo, rules_path
        )
        if decision.status == "PASS":
            passed += 1
        total_credits_sum += transcript.total_credits_earned

    return {
        "major": major_cfg["major"],
        "major_name": plan.get("major", {}).get("name", ""),
        "canonical_cases": len(cases),
        "canonical_rule_accuracy": round(rule_acc, 4),
        "synthetic_transcripts": SYNTH_PER_MAJOR,
        "synthetic_pass_rate": round(passed / SYNTH_PER_MAJOR, 4),
        "avg_credits": round(total_credits_sum / SYNTH_PER_MAJOR, 2),
    }


def _run_synthetic_decision(transcript, match_result, repo, rules_path):
    from decision.engine import RuleEngine
    from decision.models import DecisionContext
    from rule.compiler import RuleCompiler
    from rule.models import RuleBundle

    bundle = RuleCompiler().compile_from_json(rules_path, "synth")
    ctx = DecisionContext(
        student_id=transcript.student_id,
        program_id="synth",
        transcript=transcript,
        training_program=None,  # type: ignore
        rules=bundle,
        match_result=match_result,
    )
    return RuleEngine().evaluate(ctx)


def render_markdown(results: list) -> str:
    lines = [
        "# ADE Multi-major Benchmark (Epic 3)",
        "",
        f"Majors: {len(results)} | Canonical cases per major: "
        f"{results[0]['canonical_cases'] if results else 0} "
        f"| Synthetic transcripts per major: "
        f"{results[0]['synthetic_transcripts'] if results else 0}",
        "",
        "| Major | Name | Canonical | Rule Acc | Synthetic | Pass Rate | Avg Credits |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in results:
        lines.append(
            f"| {r['major']} | {r['major_name']} | {r['canonical_cases']} "
            f"| {r['canonical_rule_accuracy']:.1%} "
            f"| {r['synthetic_transcripts']} "
            f"| {r['synthetic_pass_rate']:.1%} "
            f"| {r['avg_credits']} |"
        )
    total_canonical = sum(r["canonical_cases"] for r in results)
    total_synthetic = sum(r["synthetic_transcripts"] for r in results)
    lines += [
        "",
        f"**Totals**: {total_canonical} CANONICAL cases, "
        f"{total_synthetic} synthetic transcripts.",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    majors = discover_majors()
    if len(majors) < 5:
        print(f"WARNING: expected >= 5 majors, found {len(majors)}")
    results = [run_major(cfg) for cfg in majors]

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUTPUT_DIR / "multi_major_benchmark.md").write_text(
        render_markdown(results), encoding="utf-8"
    )
    (OUTPUT_DIR / "multi_major_metrics.json").write_text(
        json.dumps(
            {
                "majors": results,
                "total_canonical": sum(r["canonical_cases"] for r in results),
                "total_synthetic": sum(
                    r["synthetic_transcripts"] for r in results
                ),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print(f"Multi-major benchmark: {len(majors)} majors")
    for r in results:
        print(
            f"  {r['major']:<12s} rule_acc={r['canonical_rule_accuracy']:.1%} "
            f"pass_rate={r['synthetic_pass_rate']:.1%} "
            f"avg_credits={r['avg_credits']}"
        )
    print("Saved:", OUTPUT_DIR / "multi_major_benchmark.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
