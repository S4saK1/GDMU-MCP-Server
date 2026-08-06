"""
Tests: Multi-major Benchmark (Epic 3)

Covers:
  - >= 5 majors discovered
  - >= 50 CANONICAL golden cases
  - 500 synthetic transcripts (100 per major)
  - per-major benchmark determinism
"""

from __future__ import annotations
import json
import sys
import tempfile
from pathlib import Path

# Path setup
_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
_VALIDATION_ROOT = Path(__file__).resolve().parent.parent
_ADE_ROOT = _PROJECT_ROOT / "packages" / "ade"

for p in [str(_VALIDATION_ROOT), str(_ADE_ROOT), str(_PROJECT_ROOT)]:
    if p not in sys.path:
        sys.path.insert(0, p)

import pytest


from benchmark.multi_major import (
    SYNTH_PER_MAJOR,
    discover_majors,
)


def test_discover_at_least_five_majors():
    majors = discover_majors()
    assert len(majors) >= 5
    names = {m["major"] for m in majors}
    assert {"nursing", "clinical", "med_test", "med_image", "stomatology"} <= names


def test_each_major_has_ten_canonical_cases():
    majors = discover_majors()
    for cfg in majors:
        cases = sorted(cfg["cases_dir"].glob("case_*.json"))
        assert len(cases) >= 10, f"{cfg['major']} has {len(cases)} cases"
        for case_file in cases:
            case = json.loads(case_file.read_text(encoding="utf-8"))
            assert case["review_status"] == "CANONICAL"


def test_total_canonical_cases_at_least_50():
    majors = discover_majors()
    total = sum(
        len(list(cfg["cases_dir"].glob("case_*.json"))) for cfg in majors
    )
    assert total >= 50


def test_each_major_has_plan_seed_rules():
    majors = discover_majors()
    for cfg in majors:
        assert cfg["plan_path"].exists(), cfg["major"]
        assert cfg["seed_path"] is None or cfg["seed_path"].exists()
        rules = list(cfg["cases_dir"].glob("*_rules_real.json"))
        assert len(rules) >= 1, cfg["major"]


def test_synthetic_transcript_generation_deterministic():
    from knowledge.ontology.repository import OntologyRepository
    from benchmark.multi_major import _make_synthetic_transcript

    cfg = discover_majors()[0]
    repository = OntologyRepository.from_compiled_json(
        cfg["plan_path"], cfg["seed_path"]
    )
    t1 = _make_synthetic_transcript(cfg["major"], repository, 7)
    t2 = _make_synthetic_transcript(cfg["major"], repository, 7)
    assert t1.snapshot_hash() == t2.snapshot_hash()
    assert t1.course_count == t2.course_count


def test_500_synthetic_transcripts():
    majors = discover_majors()
    assert len(majors) * SYNTH_PER_MAJOR >= 500


def test_run_major_deterministic_and_metrics():
    from benchmark.multi_major import run_major

    cfg = next(c for c in discover_majors() if c["major"] == "clinical")
    r1 = run_major(cfg)
    r2 = run_major(cfg)
    assert r1 == r2
    assert r1["canonical_cases"] == 10
    assert r1["synthetic_transcripts"] == SYNTH_PER_MAJOR
    assert 0.0 <= r1["canonical_rule_accuracy"] <= 1.0
    assert r1["synthetic_pass_rate"] > 0.0


def test_main_writes_artifacts(monkeypatch):
    from benchmark import multi_major as module

    with tempfile.TemporaryDirectory() as tmp:
        monkeypatch.setattr(module, "OUTPUT_DIR", Path(tmp))
        rc = module.main()
        assert rc == 0
        md = (Path(tmp) / "multi_major_benchmark.md").read_text(
            encoding="utf-8"
        )
        assert "Multi-major" in md
        metrics = json.loads(
            (Path(tmp) / "multi_major_metrics.json").read_text(
                encoding="utf-8"
            )
        )
        assert metrics["total_canonical"] >= 50
        assert metrics["total_synthetic"] >= 500
