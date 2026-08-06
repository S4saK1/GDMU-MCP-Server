"""
Performance Benchmark - ADE (Task 3)

Measures the real pipeline over synthetic transcripts:

    100 / 1000 / 10000 students

Metrics:
    Build Time   build_program_match (matcher aggregation)
    Match Time   AcademicMatcher.match calls (all courses)
    Rule Time    RuleEngine.evaluate
    Audit Time   SnapshotBuilder.build
    Hash Time    context hash + snapshot hash + evidence chain
    Memory       tracemalloc peak (per batch)

Output: validation/benchmarks/performance.md

Deterministic input generation (no random/uuid/time in the data path);
timing uses time.perf_counter, which is a benchmark-tool-only exception
to the Deterministic Runtime rule (ADR-0026).

Usage:
    python -m benchmark.performance
"""

from __future__ import annotations
import json
import sys
import time
import tracemalloc
from pathlib import Path


# Path resolution
_FILE = Path(__file__).resolve()
_VALIDATION_ROOT = _FILE.parent.parent            # validation/
_PROJECT_ROOT = _VALIDATION_ROOT.parent           # academic-copilot-framework/
_ADE_ROOT = _PROJECT_ROOT / "packages" / "ade"

for p in [str(_VALIDATION_ROOT), str(_ADE_ROOT), str(_PROJECT_ROOT)]:
    if p not in sys.path:
        sys.path.insert(0, p)


STUDENT_COUNTS = (100, 1000, 10000)
COURSES_PER_STUDENT = 50
OUTPUT_PATH = _VALIDATION_ROOT / "benchmarks" / "performance.md"


def _course_pool(repository) -> list:
    """Deterministic canonical course pool from the ontology."""
    return sorted(repository.canonical_names())


def _make_transcript(student_index: int, pool: list):
    """Synthesize a deterministic transcript (no random)."""
    from student.models import CourseRecord, TranscriptSnapshot

    n = len(pool)
    courses = []
    for j in range(COURSES_PER_STUDENT):
        name = pool[(student_index * 7 + j * 13 + j * j) % n]
        credits = 2.0 + ((student_index + j) % 5) * 1.5
        courses.append(
            CourseRecord(
                course_name=name,
                credits=credits,
                grade=70.0 + (student_index + j) % 30,
                is_passed=True,
            )
        )
    return TranscriptSnapshot(student_id=f"S{student_index:05d}", courses=courses)


def _measure_batch(count: int, repository, rules) -> dict:
    from decision.engine import RuleEngine
    from matcher.matcher import AcademicMatcher, build_program_match
    from audit.pipeline import run_audit

    pool = _course_pool(repository)
    matcher = AcademicMatcher()
    engine = RuleEngine()

    t_build = 0.0
    t_match = 0.0
    t_rule = 0.0
    t_audit = 0.0
    t_hash = 0.0

    tracemalloc.start()
    for i in range(count):
        transcript = _make_transcript(i, pool)

        # Match Time: raw matcher calls
        t0 = time.perf_counter()
        for course in transcript.courses:
            matcher.match(course.course_name, repository)
        t_match += time.perf_counter() - t0

        # Build Time: ProgramMatchResult aggregation
        t0 = time.perf_counter()
        match_result = build_program_match(
            transcript, repository, program_id="perf"
        )
        t_build += time.perf_counter() - t0

        # Rule Time
        from decision.models import DecisionContext

        ctx = DecisionContext(
            student_id=transcript.student_id,
            program_id="perf",
            transcript=transcript,
            training_program=None,  # type: ignore
            rules=rules,
            match_result=match_result,
        )
        t0 = time.perf_counter()
        decision = engine.evaluate(ctx)
        t_rule += time.perf_counter() - t0

        # Hash Time: context + snapshot + evidence chain
        t0 = time.perf_counter()
        _ = ctx.context_hash
        audit = run_audit(decision, "perf", transcript.student_id)
        _ = audit.snapshot.snapshot_id
        _ = json.dumps(
            audit.snapshot.to_dict(), sort_keys=True, ensure_ascii=False
        )
        t_hash += time.perf_counter() - t0

        # Audit Time (exclusive of the hash block above)
        t0 = time.perf_counter()
        audit = run_audit(decision, "perf", transcript.student_id)
        t_audit += time.perf_counter() - t0

    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    return {
        "students": count,
        "courses": count * COURSES_PER_STUDENT,
        "build_time_s": round(t_build, 3),
        "match_time_s": round(t_match, 3),
        "rule_time_s": round(t_rule, 3),
        "audit_time_s": round(t_audit, 3),
        "hash_time_s": round(t_hash, 3),
        "peak_memory_mb": round(peak / (1024 * 1024), 2),
    }


def _render_markdown(results: list[dict]) -> str:
    lines = [
        "# ADE Performance Benchmark",
        "",
        "## Summary",
        "",
        "| Students | Courses | Build (s) | Match (s) | Rule (s) | "
        "Audit (s) | Hash (s) | Peak Mem (MB) |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        lines.append(
            f"| {r['students']} | {r['courses']} | {r['build_time_s']} "
            f"| {r['match_time_s']} | {r['rule_time_s']} "
            f"| {r['audit_time_s']} | {r['hash_time_s']} "
            f"| {r['peak_memory_mb']} |"
        )
    lines += [
        "",
        "## Notes",
        "",
        "- Synthetic transcripts: deterministic generation, 50 courses/student.",
        "- Pipeline: Matcher -> ProgramMatchResult -> RuleEngine -> AuditSnapshot.",
        "- Timings measured with `time.perf_counter` (benchmark tool only); "
        "deterministic runtime contract per ADR-0026.",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    from knowledge.ontology.repository import OntologyRepository
    from rule.compiler import RuleCompiler
    from rule.models import RuleBundle

    plan_files = sorted((_ADE_ROOT / "data" / "plans" / "gdmru").glob("*.json"))
    if not plan_files:
        print("ERROR: nursing plan not found")
        return 1
    seed = _ADE_ROOT / "knowledge" / "ontology" / "data" / "nursing_seed.json"
    repository = OntologyRepository.from_compiled_json(
        plan_files[0], seed if seed.exists() else None
    )
    rules = RuleBundle(
        program_id="perf",
        rules=[
            RuleCompiler().compile_rule(
                "totalCredits >= 60", "总学分要求", "perf"
            ),
            RuleCompiler().compile_rule(
                'module["通识教育课程"].credits >= 45', "通识公共课学分", "perf"
            ),
            RuleCompiler().compile_rule(
                'module["护理学"].credits >= 33', "专业课学分", "perf"
            ),
            RuleCompiler().compile_rule(
                'module["实习"].credits >= 40', "实习学分", "perf"
            ),
        ],
    )

    results = []
    for count in STUDENT_COUNTS:
        print(f"[perf] measuring {count} students ...")
        results.append(_measure_batch(count, repository, rules))

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(_render_markdown(results), encoding="utf-8")

    print("\nPerformance benchmark saved:", OUTPUT_PATH)
    for r in results:
        print(
            f"  {r['students']:>6} students | build {r['build_time_s']:>7}s "
            f"| match {r['match_time_s']:>7}s | rule {r['rule_time_s']:>6}s "
            f"| audit {r['audit_time_s']:>6}s | mem {r['peak_memory_mb']:>7}MB"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
