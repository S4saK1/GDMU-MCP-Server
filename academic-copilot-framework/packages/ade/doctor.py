"""
ade doctor - Release Health Check (Epic 4)

Reports component versions, hashes, and the health of:
  SQLite / Repository / Projection / Ontology / Rule Bundle /
  Matcher / Benchmark (incl. replay verification).

IO boundary: this CLI reads the knowledge DB, plan/seed/rules JSON, and
benchmark artifacts; all checks are deterministic.

Usage:
    python -m doctor
    ade doctor
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

_FILE = Path(__file__).resolve()
_ADE_ROOT = _FILE.parent
_PROJECT_ROOT = _ADE_ROOT.parent.parent
_VALIDATION_ROOT = _PROJECT_ROOT / "validation"

for p in [
    str(_ADE_ROOT),
    str(_ADE_ROOT.parent),   # packages/ so `import ade` resolves
    str(_PROJECT_ROOT),
    str(_VALIDATION_ROOT),
]:
    if p not in sys.path:
        sys.path.insert(0, p)


HEALTH_REPORT = _VALIDATION_ROOT / "benchmarks" / "health_report.json"


def _db_path() -> Path:
    candidates = [
        _PROJECT_ROOT / "data" / "ade.sqlite",
        _PROJECT_ROOT / "data" / "kb" / "ade.sqlite",
        _ADE_ROOT / "data" / "kb" / "ade.sqlite",
    ]
    return next((p for p in candidates if p.exists()), candidates[0])


def _plan_paths() -> list:
    return sorted((_ADE_ROOT / "data" / "plans" / "gdmru").glob("*.json"))


def _seed_path() -> Path:
    return _ADE_ROOT / "knowledge" / "ontology" / "data" / "nursing_seed.json"


def _rules_path() -> Path:
    return _VALIDATION_ROOT / "cases" / "nursing" / "nursing_2023_rules_real.json"


def collect_versions() -> dict:
    """Component version matrix (n/a where the component has no version)."""
    import ade

    versions = {
        "ade": getattr(ade, "__version__", "n/a"),
        "compiler": getattr(ade, "__build__", "n/a"),
        "knowledge": "migrations",
        "rule": "0.1.0",
        "decision": "n/a",
        "audit": "n/a",
        "matcher": "n/a",
    }
    try:
        from matcher.matcher import AcademicMatcher
        versions["matcher"] = AcademicMatcher.VERSION
    except Exception:
        pass
    try:
        from audit.replay import ReplayEngine
        versions["audit"] = ReplayEngine.VERSION
    except Exception:
        pass
    try:
        from decision.services.matcher_service import OntologyMatcherService
        versions["decision"] = OntologyMatcherService.VERSION
    except Exception:
        pass
    try:
        db = _db_path()
        if db.exists():
            import sqlite3
            conn = sqlite3.connect(str(db))
            rows = conn.execute(
                "SELECT MAX(version) FROM _migrations"
            ).fetchone()
            conn.close()
            versions["knowledge"] = f"migrations={rows[0]}" if rows and rows[0] else "0"
    except Exception:
        pass
    return versions


def _check_sqlite() -> dict:
    db = _db_path()
    if not db.exists():
        return {"name": "SQLite", "status": "FAIL", "detail": f"db missing: {db}"}
    try:
        from knowledge.sqlite import migrate
        conn = migrate(str(db))
        tables = {
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        conn.close()
        expected = {
            "program_identity", "training_program", "artifact",
            "compiler_build", "quality_report", "promotion_event",
        }
        missing = expected - tables
        ok = not missing
        return {
            "name": "SQLite",
            "status": "OK" if ok else "FAIL",
            "detail": f"tables={len(tables)} missing={sorted(missing) or 'none'}",
        }
    except Exception as e:
        return {"name": "SQLite", "status": "FAIL", "detail": str(e)}


def _check_repository() -> dict:
    try:
        from knowledge.repository import KnowledgeRepository
        repo = KnowledgeRepository(str(_db_path()))
        programs = repo.list_programs()
        ok = len(programs) >= 1
        return {
            "name": "Repository",
            "status": "OK" if ok else "FAIL",
            "detail": f"programs={len(programs)}",
        }
    except Exception as e:
        return {"name": "Repository", "status": "FAIL", "detail": str(e)}


def _check_projection() -> dict:
    try:
        from knowledge.hash import projection_hash
        h = projection_hash(str(_db_path()))
        ok = len(h) == 64
        return {
            "name": "Projection Hash",
            "status": "OK" if ok else "FAIL",
            "detail": h[:16] + "...",
        }
    except Exception as e:
        return {"name": "Projection Hash", "status": "FAIL", "detail": str(e)}


def _check_ontology() -> dict:
    try:
        from knowledge.ontology.repository import OntologyRepository
        plans = _plan_paths()
        if not plans:
            return {"name": "Ontology", "status": "FAIL", "detail": "plan not found"}
        repo = OntologyRepository.from_compiled_json(
            plans[0], _seed_path() if _seed_path().exists() else None
        )
        stats = repo.stats()
        ok = stats["canonical_count"] >= 50
        return {
            "name": "Ontology",
            "status": "OK" if ok else "FAIL",
            "detail": f"canonical={stats['canonical_count']} "
                      f"alias={stats['alias_count']}",
        }
    except Exception as e:
        return {"name": "Ontology", "status": "FAIL", "detail": str(e)}


def _check_rule_bundle() -> dict:
    try:
        from rule.compiler import RuleCompiler
        rules = _rules_path()
        if not rules.exists():
            return {"name": "Rule Bundle", "status": "FAIL", "detail": "rules not found"}
        bundle = RuleCompiler().compile_from_json(rules, "doctor")
        ok = len(bundle) >= 10
        return {
            "name": "Rule Bundle",
            "status": "OK" if ok else "FAIL",
            "detail": f"rules={len(bundle)}",
        }
    except Exception as e:
        return {"name": "Rule Bundle", "status": "FAIL", "detail": str(e)}


def _check_matcher() -> dict:
    try:
        from knowledge.ontology.repository import OntologyRepository
        from matcher.matcher import AcademicMatcher, build_program_match
        from student.models import CourseRecord, TranscriptSnapshot

        plans = _plan_paths()
        repo = OntologyRepository.from_compiled_json(
            plans[0], _seed_path() if _seed_path().exists() else None
        )
        transcript = TranscriptSnapshot(
            student_id="D1",
            courses=[CourseRecord("内科护理学", credits=7.5, is_passed=True)],
        )
        result = build_program_match(transcript, repo, program_id="doctor")
        ok = result.total_credits == 7.5
        return {
            "name": "Matcher",
            "status": "OK" if ok else "FAIL",
            "detail": f"version={AcademicMatcher.VERSION}",
        }
    except Exception as e:
        return {"name": "Matcher", "status": "FAIL", "detail": str(e)}


def _check_benchmark() -> dict:
    bm = _VALIDATION_ROOT / "benchmarks" / "bm-real-nursing-v1"
    manifest = bm / "manifest.json"
    metrics = bm / "metrics.json"
    report = bm / "report.md"
    if not (manifest.exists() and metrics.exists() and report.exists()):
        return {
            "name": "Benchmark",
            "status": "FAIL",
            "detail": f"artifacts incomplete: {bm}",
        }
    try:
        data = json.loads(metrics.read_text(encoding="utf-8"))
        rule_acc = data["level_2_rules"]["accuracy"]
        return {
            "name": "Benchmark",
            "status": "OK",
            "detail": f"rule_accuracy={rule_acc:.1%} cases={data['total_cases']}",
        }
    except Exception as e:
        return {"name": "Benchmark", "status": "FAIL", "detail": str(e)}


def _check_replay() -> dict:
    """Re-run the real benchmark once and compare the replay hash."""
    bm = _VALIDATION_ROOT / "benchmarks" / "bm-real-nursing-v1"
    replay_file = bm / "replay_hash.txt"
    if not replay_file.exists():
        return {"name": "Replay", "status": "FAIL", "detail": "replay_hash.txt missing"}
    try:
        saved = replay_file.read_text(encoding="utf-8").strip()
        from benchmark import BenchmarkIdentity, BenchmarkRunner
        from golden.dataset import GoldenDataset
        from knowledge.repository import KnowledgeRepository

        cases = GoldenDataset(
            _VALIDATION_ROOT / "cases" / "nursing"
        ).load()
        # Identity must match validation/cli.py real mode exactly.
        identity = BenchmarkIdentity.create(
            benchmark_version="real-v1",
            ade_version="Stage 4.8",
            dataset_version="2026.08.001",
            rules_version="nursing_2023_rules-v1",
            program_version="nursing_2023-v1",
            mode="real",
            major="nursing",
            benchmark_id="bm-real-nursing-v1",
            pipeline_version="4.8.0",
            case_count=len(cases),
            canonical_count=len(cases),
        )
        repo = KnowledgeRepository(str(_db_path()))
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            result = BenchmarkRunner(output_root=tmp).run(
                identity, cases, repo,
                str(_VALIDATION_ROOT / "cases" / "nursing"
                    / "nursing_2023_rules_real.json"),
            )
            ok = result.replay_hash == saved
            return {
                "name": "Replay",
                "status": "OK" if ok else "FAIL",
                "detail": f"saved={saved} rerun={result.replay_hash}",
            }
    except Exception as e:
        return {"name": "Replay", "status": "FAIL", "detail": str(e)}


def run_checks() -> list:
    return [
        _check_sqlite(),
        _check_repository(),
        _check_projection(),
        _check_ontology(),
        _check_rule_bundle(),
        _check_matcher(),
        _check_benchmark(),
        _check_replay(),
    ]


def render(versions: dict, checks: list) -> str:
    lines = ["# ADE Health Report", ""]
    lines.append("## Versions")
    lines.append("")
    lines.append("| Component | Version |")
    lines.append("|---|---|")
    for name, version in versions.items():
        lines.append(f"| {name} | {version} |")
    lines += ["", "## Health Checks", ""]
    lines.append("| Check | Status | Detail |")
    lines.append("|---|---|---|")
    for c in checks:
        lines.append(f"| {c['name']} | {c['status']} | {c['detail']} |")
    all_ok = all(c["status"] == "OK" for c in checks)
    lines.append("")
    lines.append(f"**Overall**: {'PASS' if all_ok else 'FAIL'}")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    versions = collect_versions()
    checks = run_checks()
    report = {
        "versions": versions,
        "checks": checks,
        "overall": "PASS" if all(c["status"] == "OK" for c in checks) else "FAIL",
    }
    HEALTH_REPORT.parent.mkdir(parents=True, exist_ok=True)
    HEALTH_REPORT.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(render(versions, checks))
    print("Health report:", HEALTH_REPORT)
    return 0 if report["overall"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
