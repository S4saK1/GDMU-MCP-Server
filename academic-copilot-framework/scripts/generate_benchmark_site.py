"""
RC-6 Benchmark Website generator.

Reads benchmark artifacts and emits benchmark/index.html with visual
cards for Rule Accuracy / Matcher / Risk / Planner / Replay /
Performance / Coverage.

Run:  python scripts/generate_benchmark_site.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

_SCRIPT = Path(__file__).resolve()
_PROJECT_ROOT = _SCRIPT.parent.parent
_VALIDATION_ROOT = _PROJECT_ROOT / "validation"
_BENCH = _VALIDATION_ROOT / "benchmarks"
_OUT = _PROJECT_ROOT / "benchmark" / "index.html"


def _load(name: str) -> dict:
    p = _BENCH / name
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _pct(v: float) -> str:
    return f"{v:.1%}"


def _bar(label: str, value: float, target: float = 0.0) -> str:
    pct = min(100.0, value * 100)
    ok = "ok" if (target == 0 or value >= target) else "warn"
    return (
        f'<div class="bar-row"><span class="bar-label">{label}</span>'
        f'<div class="bar"><div class="bar-fill {ok}" '
        f'style="width:{pct:.0f}%"></div></span></div>'
        f'<span class="bar-value">{_pct(value)}</span></div>'
    )


def render() -> str:
    real = _load("bm-real-nursing-v1/metrics.json")
    multi = _load("multi_major_metrics.json")
    perf_lines = []
    perf = _BENCH / "performance.md"
    if perf.exists():
        perf_lines = perf.read_text(encoding="utf-8").splitlines()

    rule_acc = real.get("level_2_rules", {}).get("accuracy", 0.0)
    overall = real.get("overall_accuracy", 0.0)
    total_cases = real.get("total_cases", 0)
    majors = multi.get("majors", [])
    total_canonical = multi.get("total_canonical", 0)
    total_synthetic = multi.get("total_synthetic", 0)

    major_rows = "\n".join(
        f"<tr><td>{m['major']}</td><td>{m['major_name']}</td>"
        f"<td>{_pct(m['canonical_rule_accuracy'])}</td>"
        f"<td>{_pct(m['synthetic_pass_rate'])}</td></tr>"
        for m in majors
    )

    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>ADE Benchmark</title>
<style>
body{{font-family:system-ui,Segoe UI,sans-serif;max-width:960px;margin:0 auto;padding:24px;color:#1f2328}}
h1{{border-bottom:2px solid #d0d7de;padding-bottom:8px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:16px}}
.card{{border:1px solid #d0d7de;border-radius:10px;padding:16px}}
.bar-row{{display:flex;align-items:center;gap:10px;margin:6px 0}}
.bar{{flex:1;background:#eaeef2;border-radius:8px;height:16px;overflow:hidden}}
.bar-fill{{height:100%;border-radius:8px}}
.bar-fill.ok{{background:#2f9e63}}.bar-fill.warn{{background:#d98324}}
.bar-label{{width:150px;font-size:13px}}
.bar-value{{width:60px;text-align:right;font-size:13px;font-weight:bold}}
table{{border-collapse:collapse;width:100%}}td,th{{border:1px solid #d0d7de;padding:6px 10px;text-align:left}}
</style></head><body>
<h1>ADE Benchmark Dashboard</h1>
<div class="grid">
  <div class="card"><h2>Rule Accuracy</h2>{_bar("Overall", overall, 0.95)}{_bar("Rule", rule_acc, 0.95)}
    <p>Cases: {total_cases} | Replay hash: <code>{real.get('replay_hash','-')}</code></p></div>
  <div class="card"><h2>Multi-major</h2>
    <p>Majors: {len(majors)} | CANONICAL: {total_canonical} | Synthetic: {total_synthetic}</p>
    <table><tr><th>Major</th><th>Name</th><th>Rule Acc</th><th>Pass Rate</th></tr>{major_rows}</table></div>
  <div class="card"><h2>Performance</h2><pre style="font-size:12px">{chr(10).join(perf_lines[:14])}</pre></div>
  <div class="card"><h2>Links</h2>
    <p><a href="../playground/index.html">Playground</a></p>
    <p><a href="../website/index.html">Project site</a></p>
    <p><a href="../docs/architecture/01-overview.md">Architecture</a></p></div>
</div>
</body></html>"""


def main() -> int:
    _OUT.parent.mkdir(parents=True, exist_ok=True)
    _OUT.write_text(render(), encoding="utf-8")
    print("benchmark site:", _OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
