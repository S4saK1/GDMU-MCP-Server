"""
Tests: ade doctor - Release Health Check (Epic 4)
"""

from __future__ import annotations
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class TestDoctor:
    def test_versions_matrix(self):
        from doctor import collect_versions

        versions = collect_versions()
        for key in (
            "ade", "compiler", "knowledge", "rule",
            "decision", "audit", "matcher",
        ):
            assert key in versions, key
            assert versions[key], key

    def test_checks_structure(self):
        from doctor import run_checks

        checks = run_checks()
        names = {c["name"] for c in checks}
        assert {
            "SQLite", "Repository", "Projection Hash", "Ontology",
            "Rule Bundle", "Matcher", "Benchmark", "Replay",
        } <= names
        for c in checks:
            assert c["status"] in ("OK", "FAIL")
            assert "detail" in c

    def test_main_writes_report(self, monkeypatch):
        from doctor import main, HEALTH_REPORT

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "health_report.json"
            monkeypatch.setattr(
                "doctor.HEALTH_REPORT", target
            )
            rc = main()
            assert rc == 0
            assert target.exists()
            report = json.loads(target.read_text(encoding="utf-8"))
            assert report["overall"] == "PASS"
            assert len(report["checks"]) >= 8
            assert "versions" in report

    def test_render_contains_checks(self):
        from doctor import collect_versions, render, run_checks

        text = render(collect_versions(), run_checks())
        assert "Versions" in text
        assert "Health Checks" in text
        assert "SQLite" in text
        assert "Replay" in text
