"""
CHANGELOG generator - Task 1.

Builds CHANGELOG.md from the ADR index: each ADR is grouped into a
release milestone by ADR number range.

Run:  python scripts/generate_changelog.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

_SCRIPT = Path(__file__).resolve()
_PROJECT_ROOT = _SCRIPT.parent.parent
_ADR_DIR = _PROJECT_ROOT / "docs" / "adr"
_OUT = _PROJECT_ROOT / "CHANGELOG.md"


# milestone -> (ADR number range, summary)
MILESTONES = [
    ("v1.0.0-rc1", (27, 31),
     ("Release-candidate: architecture handbook, API reference, examples, "
      "demo dataset, Windows installer, benchmark site, playground, plugin "
      "SDK, release site, and paper.")),
    ("v0.7.0", (26, 26),
     ("Epic 4 - Release engineering: ade doctor health checks, CI pipeline "
      "(compile/build/validation/benchmark/replay/report/release).")),
    ("v0.6.0", (0, 0),
     ("Epic 3 - Multi-major: 5 majors, 50 CANONICAL cases, 500 synthetic "
      "transcripts, multi-major benchmark.")),
    ("v0.5.0", (24, 25),
     ("M4.4/M4.5 - Academic ontology, academic matcher, rule integration, "
      "deterministic runtime.")),
    ("v0.4.0", (21, 23),
     ("Stage 4.5-4.8 - Validation protocol, release gate, production "
      "validation environment.")),
    ("v0.3.0", (18, 20),
     ("Stage 4 - Decision evaluation architecture, audit snapshot, "
      "evidence provenance.")),
    ("v0.2.0", (16, 17),
     ("Stage 3/3.5 - Compiled rule model, decision context contract.")),
    ("v0.1.0", (1, 15),
     ("Stage 1/2 - Compiler MVP, knowledge database persistence, program "
      "identity lifecycle.")),
]


def _adrs() -> list:
    adrs = []
    for f in sorted(_ADR_DIR.glob("ADR-*.md")):
        if "TEMPLATE" in f.name:
            continue
        text = f.read_text(encoding="utf-8")
        num = int(re.search(r"ADR-(\d+)", f.name).group(1))
        title = ""
        for line in text.splitlines():
            if line.startswith("# ADR-"):
                title = line.split(":", 1)[-1].strip()
                break
        date = ""
        for line in text.splitlines():
            if line.strip().startswith("- **Date**"):
                date = line.split("**Date**")[-1].strip(" :")
                break
        adrs.append((num, title, date))
    return adrs


def render() -> str:
    adrs = _adrs()
    lines = [
        "# Changelog",
        "",
        ("All notable changes to ADE, generated from Architecture Decision "
         "Records (docs/adr)."),
        "",
    ]
    for version, (lo, hi), summary in MILESTONES:
        included = [a for a in adrs if lo <= a[0] <= hi]
        lines.append(f"## [{version}]")
        lines.append("")
        lines.append(summary)
        lines.append("")
        if included:
            lines.append("### ADRs")
            lines.append("")
            for num, title, date in included:
                date_part = f" ({date})" if date else ""
                lines.append(f"- ADR-{num:04d}: {title}{date_part}")
            lines.append("")
        lines.append("---")
        lines.append("")
    return "\n".join(lines)


def main() -> int:
    _OUT.write_text(render(), encoding="utf-8")
    print("changelog:", _OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
