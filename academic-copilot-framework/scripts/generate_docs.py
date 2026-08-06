"""
RC-1 Documentation generator.

Produces:
  docs/architecture/01-10*.md
  docs/diagrams/*.svg
  docs/QUICKSTART.md
  docs/FAQ.md
  docs/CONTRIBUTING.md
  docs/adr/README.md  (ADR index)
  README.zh-CN.md / README.en.md  (repo root)
  website/index.html  (GitHub Pages single page)

Run:  python scripts/generate_docs.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

_SCRIPT = Path(__file__).resolve()
_PROJECT_ROOT = _SCRIPT.parent.parent
_ADE_ROOT = _PROJECT_ROOT / "packages" / "ade"
_VALIDATION_ROOT = _PROJECT_ROOT / "validation"
_DOCS = _PROJECT_ROOT / "docs"


def _version_table() -> str:
    try:
        sys.path.insert(0, str(_ADE_ROOT))
        sys.path.insert(0, str(_ADE_ROOT.parent))
        from doctor import collect_versions
        versions = collect_versions()
    except Exception:
        versions = {}
    rows = "\n".join(f"| {k} | {v} |" for k, v in versions.items())
    return "| Component | Version |\n|---|---|\n" + rows


def _benchmark_stats() -> dict:
    try:
        p = _VALIDATION_ROOT / "benchmarks" / "bm-real-nursing-v1" / "metrics.json"
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


ARCH_DOCS = {
    "01-overview.md": """# 01 - System Overview

## 1. What is ADE?

ADE (Academic Decision Engine) is a deterministic engine for graduation
audit, risk analysis, academic recovery planning, and what-if simulation.
It turns training-program PDFs, compiled rules, and student transcripts
into explainable decisions backed by a five-layer evidence chain.

## 2. Positioning

ADE is **not** an LLM. Every decision is a pure computation over
`Repository -> Domain Object -> Rule -> Decision -> Audit`. Natural
language enters only through the Copilot intent layer, which maps a query
to a structured intent and parameters (ADR-0002, ADR-0030).

## 3. Layers

```text
Presentation      CLI / REST / MCP / SDK / Playground / Dashboard
Application       AcademicCopilotFacade (session-aware composition root)
Copilot           intent detection -> CopilotContext -> CopilotResponse
Planner           RecoveryPlanner (goal -> recovery plan -> actions)
Simulation        WhatIfSimulator (virtual transcript -> re-decision)
Audit             SnapshotBuilder -> AuditSnapshot + evidence chain
Decision          DecisionContext + RuleEngine -> DecisionResult
Matcher           AcademicMatcher (Normalize -> Alias -> ... -> Evidence)
Rule              RuleCompiler -> RuleBundle (CEL-like expressions)
Knowledge         KnowledgeRepository / OntologyRepository (single entry)
Compiler          PDF/DOCX -> AST -> IR -> plan JSON
```

## 4. Component versions

""" + _version_table() + """

## 5. Determinism

The core pipeline is deterministic (ADR-0026): same inputs -> identical
decision, replay hash, audit snapshot and benchmark artifact. No runtime
timestamps, UUIDs, or random values in the decision path.

## 6. Repositories

All data access flows through repositories:

- `KnowledgeRepository` (SQLite projection)
- `RuleRepository` (compiled rule bundles)
- `OntologyRepository` (course ontology)

Domain layers never read JSON or SQLite directly (see
`docs/audit/repository-boundary-audit.md`).
""",
    "02-decision-engine.md": """# 02 - Decision Engine

## 1. Contract

`DecisionContext` is the single frozen input (ADR-0017):

```python
DecisionContext(
    student_id, program_id,
    transcript,      # TranscriptSnapshot
    training_program,# ProgramContext
    rules,           # RuleBundle
    match_result,    # ProgramMatchResult (M4.5)
)
```

## 2. Pipeline

```text
Transcript + Program + Rules + MatchResult
    -> DecisionContext
    -> RuleEngine.evaluate()
    -> DecisionResult (status + rule_results + evidence)
```

## 3. RuleEngine

`RuleEngine` is a dispatcher only (ADR-0018). It delegates to evaluators
by rule category and never parses CEL text or course names:

- `CreditEvaluator`  - totalCredits / module credits
- `CourseEvaluator`  - module course-passed rules
- `ModuleEvaluator`  - module-level and certificate rules

## 4. MatchResult integration (M4.5)

Course resolution is owned by `MatcherService`. The engine consumes
`ProgramMatchResult` only; it never resolves aliases or course names.

## 5. Evidence

Every rule emits evidence with the five-layer chain
(Student Course -> Alias -> Canonical -> Requirement -> Rule).
""",
    "03-rule-engine.md": """# 03 - Rule Engine

## 1. Rule model

Rules are compiled once by `RuleCompiler` into frozen `CompiledRule`
objects (ADR-0016). Rule text uses a CEL-like expression subset:

```text
totalCredits >= 185
module["护理学"].credits >= 33
module["实习"].passed == true
certificate["第二课堂成绩单"].passed == true
```

## 2. RuleRepository

`RuleRepository` is the only rule entry point: compile -> register ->
query. The Rule Engine never parses rule files.

## 3. Rule bundle

`RuleBundle` groups rules for one program and is content-hashed
(`bundle_hash`) for deterministic context hashing.

## 4. Golden rule vocabulary

Rule names are aligned with the golden-case vocabulary so the comparator
can evaluate rule-level accuracy (ADR-0021).
""",
    "04-matcher.md": """# 04 - Academic Matcher

## 1. Purpose

The matcher resolves transcript course names to canonical courses using
the Academic Ontology (ADR-0024/0025). It is the only course-resolution
service the Decision Engine consumes.

## 2. Pipeline

```text
Normalize -> Alias -> Equivalent -> Dependency -> Alternative
    -> Match -> MatchEvidence
```

## 3. MatchEvidence

Every match outputs:

```json
{ "matched_by": "ALIAS", "confidence": 0.85,
  "canonical_course": "其他自选选修课程", "reason": "..." }
```

## 4. Ontology

`OntologyRepository` (knowledge/ontology) is the single entry point for
canonical courses, aliases, equivalents, dependencies and alternatives.
""",
    "05-audit.md": """# 05 - Audit

## 1. AuditSnapshot

One immutable snapshot per audit run (ADR-0019):

- snapshot_id (deterministic)
- coverage report (per-requirement completion)
- evidence chain (ADR-0020 five-layer provenance)
- risk level and factors
- status PASS / FAIL / INCOMPLETE

## 2. Replay & Diff

`ReplayEngine.diff(A, B)` answers "why did the decision change?":
added courses, credit delta, added rules, per-rule evidence changes.

## 3. Determinism

`created_at` is empty; snapshot JSON is byte-identical across runs
(ADR-0026).
""",
    "06-copilot.md": """# 06 - Academic Copilot

## 1. Role

The Copilot maps natural-language queries to structured intents and
answers with facts, evidence and actions (ADR-0030).

## 2. Flow

```text
Query text -> detect_intent -> CopilotQuery
    -> AcademicCopilot.answer(context) -> CopilotResponse
```

## 3. Intents

- STATUS  - current academic status
- RISK    - graduation risk
- PLAN    - recovery plan
- WHAT_IF - simulation

## 4. Production boundary

The Copilot is a deterministic wrapper over ADE; it never delegates
calculation to an LLM (ADR-0002, ADR-0031).
""",
    "07-api.md": """# 07 - API

## 1. Contracts

`api/schemas.py` defines framework-free frozen contracts:

- `ApiRequest`  - student_hash + query + intent + parameters (+ hash)
- `ApiResponse` - status + summary + facts + evidence + actions (+ hash)

## 2. Conversion

`api/contracts.py` converts JSON payloads to Copilot queries and maps
Copilot responses back to the unified response contract.

## 3. Hash & replay

Every request/response carries a content hash; identical requests produce
identical hashes, enabling replay verification.

See `docs/api/` for the full OpenAPI reference.
""",
    "08-mcp.md": """# 08 - MCP

## 1. MCP server

The repository root ships an MCP server (`gdmu_mcp/server.py`) exposing
course/grade/exam/graduation tools for the 正方 V-9.0 教务系统.

## 2. ADE MCP surface

ADE exposes copilot/planner/simulation capabilities through the same
contracts, so MCP clients can query academic decisions with natural
language.

## 3. Session model

`StudentSession` ties a student hash to a frozen context hash; any
context change invalidates the session (ADR-0031).
""",
    "09-sdk.md": """# 09 - SDK

## 1. Python SDK

The facade is the SDK entry point:

```python
from application.facade import AcademicCopilotFacade
facade = AcademicCopilotFacade(knowledge_repo, matcher_service)
session = facade.create_session(student_profile)
answer = facade.answer_session(session, student_profile, "我能毕业吗？")
```

## 2. Examples

See `examples/` for runnable scenarios (status, risk, plan, what-if,
MCP, REST, SDK, dashboard).

## 3. Plugins

See `plugins/` for the extension SDK (Notification / Rule / Planner /
Matcher plugins).
""",
    "10-deployment.md": """# 10 - Deployment

## 1. Knowledge build

```bash
ade knowledge build          # loader -> mapper -> writer -> builder
ade validate --mode real --db data/ade.sqlite
ade doctor                    # release health check
```

## 2. Docker

A `Dockerfile` is provided at the repository root; the container builds
the knowledge base and serves the API.

## 3. Windows installer

`installer/` provides a one-click setup (double-click -> API + Dashboard
-> browser) without Docker (see RC-5).

## 4. CI

`.github/workflows/ade-release.yml` runs
Compile -> Build -> Validation -> Benchmark -> Replay -> Report -> Release.
""",
}


DIAGRAMS = {
    "architecture.svg": """<svg xmlns="http://www.w3.org/2000/svg" width="900" height="640" font-family="monospace">
<text x="20" y="30" font-size="18" font-weight="bold">ADE Architecture</text>
<!-- layers -->
<g font-size="13">
  <rect x="20" y="50" width="860" height="60" rx="6" fill="#eef2ff" stroke="#4f6ef7"/>
  <text x="40" y="78" font-weight="bold">Presentation</text>
  <text x="40" y="98">CLI (ade) | REST | MCP | SDK | Playground | Dashboard | Benchmark</text>

  <rect x="20" y="130" width="860" height="60" rx="6" fill="#eefaf3" stroke="#2f9e63"/>
  <text x="40" y="158" font-weight="bold">Application</text>
  <text x="40" y="178">AcademicCopilotFacade - session-aware composition root</text>

  <rect x="20" y="210" width="860" height="100" rx="6" fill="#fdf6ec" stroke="#d98324"/>
  <text x="40" y="238" font-weight="bold">Copilot / Planner / Simulation</text>
  <text x="40" y="258">intent -> CopilotContext -> answer</text>
  <text x="40" y="276">RecoveryPlanner (goal -> plan) | WhatIfSimulator (virtual transcript)</text>
  <text x="40" y="294">RiskAnalyzer (graduation risk)</text>

  <rect x="20" y="330" width="860" height="80" rx="6" fill="#fdeef2" stroke="#d6336c"/>
  <text x="40" y="358" font-weight="bold">Decision / Audit / Matcher</text>
  <text x="40" y="378">DecisionContext + RuleEngine -> DecisionResult</text>
  <text x="40" y="396">SnapshotBuilder -> AuditSnapshot + evidence chain</text>
  <text x="40" y="414">AcademicMatcher -> ProgramMatchResult</text>

  <rect x="20" y="430" width="860" height="80" rx="6" fill="#eef6fd" stroke="#1b7bc7"/>
  <text x="40" y="458" font-weight="bold">Knowledge / Rule / Ontology (repositories)</text>
  <text x="40" y="478">KnowledgeRepository (SQLite) | RuleRepository (bundles)</text>
  <text x="40" y="496">OntologyRepository (canonical/alias/equivalent/alternative)</text>

  <rect x="20" y="530" width="860" height="80" rx="6" fill="#f2f2f5" stroke="#6c757d"/>
  <text x="40" y="558" font-weight="bold">Compiler</text>
  <text x="40" y="578">PDF/DOCX -> extract -> sections -> courses -> AST -> IR -> plan JSON</text>
</g>
</svg>""",
    "pipeline.svg": """<svg xmlns="http://www.w3.org/2000/svg" width="900" height="520" font-family="monospace">
<text x="20" y="30" font-size="18" font-weight="bold">ADE Pipeline</text>
<g font-size="13">
  <rect x="40" y="60" width="200" height="46" rx="6" fill="#eef2ff" stroke="#4f6ef7"/>
  <text x="60" y="88">GoldenCase / Transcript</text>
  <line x1="240" y1="83" x2="300" y2="83" stroke="#333" stroke-width="2" marker-end="url(#a)"/>
  <rect x="300" y="60" width="200" height="46" rx="6" fill="#eefaf3" stroke="#2f9e63"/>
  <text x="320" y="88">TranscriptAdapter</text>
  <line x1="500" y1="83" x2="560" y2="83" stroke="#333" stroke-width="2" marker-end="url(#a)"/>
  <rect x="560" y="60" width="200" height="46" rx="6" fill="#eef6fd" stroke="#1b7bc7"/>
  <text x="580" y="88">MatcherService</text>

  <line x1="660" y1="106" x2="660" y2="150" stroke="#333" stroke-width="2" marker-end="url(#a)"/>
  <rect x="560" y="150" width="200" height="46" rx="6" fill="#fdeef2" stroke="#d6336c"/>
  <text x="580" y="178">DecisionContext + RuleEngine</text>
  <line x1="660" y1="196" x2="660" y2="240" stroke="#333" stroke-width="2" marker-end="url(#a)"/>
  <rect x="560" y="240" width="200" height="46" rx="6" fill="#fdf6ec" stroke="#d98324"/>
  <text x="580" y="268">AuditSnapshot</text>
  <line x1="660" y1="286" x2="660" y2="330" stroke="#333" stroke-width="2" marker-end="url(#a)"/>
  <rect x="560" y="330" width="200" height="46" rx="6" fill="#eefaf3" stroke="#2f9e63"/>
  <text x="580" y="358">Comparator / Benchmark</text>

  <rect x="40" y="150" width="440" height="120" rx="6" fill="#f8f9fa" stroke="#adb5bd"/>
  <text x="60" y="178" font-weight="bold">Repositories (single entry)</text>
  <text x="60" y="200">KnowledgeRepository | RuleRepository | OntologyRepository</text>
  <text x="60" y="222">PDF -> Compiler -> plan JSON -> SQLite projection</text>
  <text x="60" y="244">rules JSON -> RuleCompiler -> RuleBundle</text>
</g>
<defs><marker id="a" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto"><path d="M0,0 L6,3 L0,6 Z" fill="#333"/></marker></defs>
</svg>""",
    "evidence-chain.svg": """<svg xmlns="http://www.w3.org/2000/svg" width="700" height="360" font-family="monospace">
<text x="20" y="30" font-size="18" font-weight="bold">Evidence Chain (five layers)</text>
<g font-size="13">
  <rect x="240" y="60" width="220" height="40" rx="6" fill="#fdeef2" stroke="#d6336c"/>
  <text x="260" y="86">Rule (实习学分)</text>
  <line x1="350" y1="100" x2="350" y2="130" stroke="#333" stroke-width="2" marker-end="url(#a)"/>
  <rect x="240" y="130" width="220" height="40" rx="6" fill="#fdf6ec" stroke="#d98324"/>
  <text x="260" y="156">Requirement (实习 >= 40)</text>
  <line x1="350" y1="170" x2="350" y2="200" stroke="#333" stroke-width="2" marker-end="url(#a)"/>
  <rect x="240" y="200" width="220" height="40" rx="6" fill="#eefaf3" stroke="#2f9e63"/>
  <text x="260" y="226">Matched Course (毕业实习)</text>
  <line x1="350" y1="240" x2="350" y2="270" stroke="#333" stroke-width="2" marker-end="url(#a)"/>
  <rect x="240" y="270" width="220" height="40" rx="6" fill="#eef6fd" stroke="#1b7bc7"/>
  <text x="260" y="296">Evidence (40.0 credits)</text>
</g>
<defs><marker id="a" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto"><path d="M0,0 L6,3 L0,6 Z" fill="#333"/></marker></defs>
</svg>""",
    "session-flow.svg": """<svg xmlns="http://www.w3.org/2000/svg" width="760" height="360" font-family="monospace">
<text x="20" y="30" font-size="18" font-weight="bold">Session Flow</text>
<g font-size="13">
  <rect x="30" y="70" width="180" height="44" rx="6" fill="#eef2ff" stroke="#4f6ef7"/>
  <text x="48" y="96">Student Login</text>
  <line x1="210" y1="92" x2="270" y2="92" stroke="#333" stroke-width="2" marker-end="url(#a)"/>
  <rect x="270" y="70" width="200" height="44" rx="6" fill="#eefaf3" stroke="#2f9e63"/>
  <text x="288" y="96">Create Session</text>
  <line x1="470" y1="92" x2="530" y2="92" stroke="#333" stroke-width="2" marker-end="url(#a)"/>
  <rect x="530" y="70" width="200" height="44" rx="6" fill="#fdf6ec" stroke="#d98324"/>
  <text x="548" y="96">Build CopilotContext</text>

  <line x1="630" y1="114" x2="630" y2="160" stroke="#333" stroke-width="2" marker-end="url(#a)"/>
  <rect x="530" y="160" width="200" height="44" rx="6" fill="#eef6fd" stroke="#1b7bc7"/>
  <text x="548" y="186">Query (intent)</text>
  <line x1="630" y1="204" x2="630" y2="250" stroke="#333" stroke-width="2" marker-end="url(#a)"/>
  <rect x="530" y="250" width="200" height="44" rx="6" fill="#fdeef2" stroke="#d6336c"/>
  <text x="548" y="276">Answer (facts+evidence)</text>

  <rect x="30" y="160" width="440" height="80" rx="6" fill="#f8f9fa" stroke="#adb5bd"/>
  <text x="48" y="188" font-weight="bold">StudentSession</text>
  <text x="48" y="210">student_hash + context_hash + snapshot_hash</text>
  <text x="48" y="230">context change -> session invalidated (ADR-0031)</text>
</g>
<defs><marker id="a" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto"><path d="M0,0 L6,3 L0,6 Z" fill="#333"/></marker></defs>
</svg>""",
    "planner-flow.svg": """<svg xmlns="http://www.w3.org/2000/svg" width="760" height="300" font-family="monospace">
<text x="20" y="30" font-size="18" font-weight="bold">Recovery Planner Flow</text>
<g font-size="13">
  <rect x="30" y="70" width="200" height="44" rx="6" fill="#eef2ff" stroke="#4f6ef7"/>
  <text x="48" y="96">RecoveryGoal</text>
  <line x1="230" y1="92" x2="290" y2="92" stroke="#333" stroke-width="2" marker-end="url(#a)"/>
  <rect x="290" y="70" width="210" height="44" rx="6" fill="#eefaf3" stroke="#2f9e63"/>
  <text x="308" y="96">RecoveryPlanner.generate</text>
  <line x1="500" y1="92" x2="560" y2="92" stroke="#333" stroke-width="2" marker-end="url(#a)"/>
  <rect x="560" y="70" width="170" height="44" rx="6" fill="#fdf6ec" stroke="#d98324"/>
  <text x="578" y="96">RecoveryPlan</text>
  <line x1="645" y1="114" x2="645" y2="160" stroke="#333" stroke-width="2" marker-end="url(#a)"/>
  <rect x="560" y="160" width="170" height="44" rx="6" fill="#fdeef2" stroke="#d6336c"/>
  <text x="578" y="186">Actions</text>

  <rect x="30" y="160" width="470" height="80" rx="6" fill="#f8f9fa" stroke="#adb5bd"/>
  <text x="48" y="188" font-weight="bold">Action types</text>
  <text x="48" y="210">RetakeCourseAction | AddCourseAction | ScheduleAction</text>
  <text x="48" y="230">each action -> SimulationOperation (what-if ready)</text>
</g>
<defs><marker id="a" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto"><path d="M0,0 L6,3 L0,6 Z" fill="#333"/></marker></defs>
</svg>""",
    "what-if-flow.svg": """<svg xmlns="http://www.w3.org/2000/svg" width="760" height="340" font-family="monospace">
<text x="20" y="30" font-size="18" font-weight="bold">What-if Simulation Flow</text>
<g font-size="13">
  <rect x="30" y="70" width="200" height="44" rx="6" fill="#eef2ff" stroke="#4f6ef7"/>
  <text x="48" y="96">SimulationScenario</text>
  <line x1="230" y1="92" x2="290" y2="92" stroke="#333" stroke-width="2" marker-end="url(#a)"/>
  <rect x="290" y="70" width="210" height="44" rx="6" fill="#eefaf3" stroke="#2f9e63"/>
  <text x="308" y="96">WhatIfSimulator</text>
  <line x1="500" y1="92" x2="560" y2="92" stroke="#333" stroke-width="2" marker-end="url(#a)"/>
  <rect x="560" y="70" width="170" height="44" rx="6" fill="#fdf6ec" stroke="#d98324"/>
  <text x="578" y="96">Virtual Transcript</text>
  <line x1="645" y1="114" x2="645" y2="160" stroke="#333" stroke-width="2" marker-end="url(#a)"/>
  <rect x="560" y="160" width="170" height="44" rx="6" fill="#fdeef2" stroke="#d6336c"/>
  <text x="578" y="186">Re-decision</text>
  <line x1="645" y1="204" x2="645" y2="250" stroke="#333" stroke-width="2" marker-end="url(#a)"/>
  <rect x="560" y="250" width="170" height="44" rx="6" fill="#eef6fd" stroke="#1b7bc7"/>
  <text x="578" y="276">SimulationResult</text>

  <rect x="30" y="160" width="470" height="80" rx="6" fill="#f8f9fa" stroke="#adb5bd"/>
  <text x="48" y="188" font-weight="bold">Operations</text>
  <text x="48" y="210">ADD_COURSE | DROP_COURSE | RETake/GRADE_CHANGE</text>
  <text x="48" y="230">ReplayEngine diff: A vs B -> added courses/credits/rules</text>
</g>
<defs><marker id="a" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto"><path d="M0,0 L6,3 L0,6 Z" fill="#333"/></marker></defs>
</svg>""",
}


ADR_INDEX = """# ADR Index

Architecture Decision Records (ADR) for ADE. All records are frozen;
changes require an RFC.

| # | Title | Core decision |
|---|-------|---------------|
| 0001 | Why CEL | rule expressions use a CEL-like subset |
| 0002 | LLM not calculate | decisions are deterministic, no LLM math |
| 0003 | Validation before analysis | validate data before any analysis |
| 0004 | Capability no LLM | capabilities are rule-driven |
| 0005 | ADE identity scope | program identity boundaries |
| 0006 | Compiler MVP | PDF -> AST -> IR -> JSON |
| 0007 | SQLite schema | knowledge projection schema |
| 0008 | Snapshot contract | immutable audit snapshots |
| 0009 | Compiler implementation contract | compiler guarantees |
| 0010 | Document extraction layer | parser isolation |
| 0011 | Program identity dedup | composite identity key |
| 0012 | KQA | knowledge quality assurance |
| 0013 | Program identity lifecycle | identity state machine |
| 0014 | KQA confidence policy | quality gates |
| 0015 | Knowledge DB persistence | repository is the only entry |
| 0016 | Compiled rule model | CompiledRule is executable unit |
| 0017 | Decision context contract | frozen DecisionContext |
| 0018 | Decision evaluation architecture | RuleEngine dispatches |
| 0019 | Audit snapshot contract | immutable AuditSnapshot |
| 0020 | Evidence provenance model | five-layer evidence chain |
| 0021 | Real data validation protocol | golden dataset + benchmark |
| 0022 | Real validation release gate | accuracy/FP/FN thresholds |
| 0023 | Production validation environment | real pipeline benchmark |
| 0024 | Academic ontology | canonical/alias/equivalent model |
| 0025 | Academic matching architecture | matcher pipeline + evidence |
| 0026 | Deterministic runtime | no runtime timestamps/random |
| 0027 | Student academic state model | student status/progress |
| 0028 | What-if simulation | virtual transcript re-decision |
| 0029 | Academic recovery planner | goal -> recovery plan |
| 0030 | Academic copilot interface | NL query -> intent |
| 0031 | Copilot production boundary | session-aware facade |

## Navigation

- [Architecture Handbook](../architecture/01-overview.md)
- [API Reference](../api/README.md)
- [Quick Start](../QUICKSTART.md)
- [FAQ](../FAQ.md)
"""


QUICKSTART = """# Quick Start (5 minutes)

## 1. Build the knowledge base

```bash
cd academic-copilot-framework/packages/ade
python -m compiler.cli knowledge build --verify
```

## 2. Run the real benchmark

```bash
cd academic-copilot-framework
python -m validation.cli validate --mode real --db data/ade.sqlite --output validation/benchmarks
```

## 3. Check health

```bash
cd academic-copilot-framework/packages/ade
python -m compiler.cli doctor
```

## 4. Try the SDK

```bash
python examples/01_basic_status.py
python examples/04_what_if.py
```

## 5. Open the dashboard

Open `benchmark/index.html` and `playground/index.html` in a browser.

## Demo dataset

`demo/students/alice.json` etc. are ready to load; no import step needed.
"""


FAQ = """# FAQ

## Is ADE an LLM?
No. Every decision is deterministic computation (ADR-0002). Natural
language is only mapped to intents by the Copilot layer.

## Why is Rule Accuracy not 100%?
Real transcripts may carry data gaps (e.g. certificate data absent in
v0.1) or golden expectations that contradict transcript facts. See the
coverage report (`validation/coverage/rule_coverage.json`).

## How do I add a major?
1. Add a curriculum JSON under `packages/ade/data/curriculum/`.
2. Run `scripts/generate_multi_major.py`.
3. Rebuild the knowledge base and run the benchmark.

## How is determinism guaranteed?
No runtime timestamps/UUIDs/random in the decision path (ADR-0026).
Replay hashes and snapshot JSON are byte-identical across runs.

## Where is the data stored?
SQLite projection at `data/ade.sqlite`; sources are compiled plan JSON.
All access goes through repositories.
"""


CONTRIBUTING = """# Contributing

1. Read the [Architecture Handbook](architecture/01-overview.md) and the
   [ADR index](adr/README.md) before changing core behavior.
2. Domain layers must stay pure and deterministic (ADR-0026).
3. Data access only through repositories
   (see [Repository Boundary Audit](audit/repository-boundary-audit.md)).
4. Add tests alongside any change; run:
   - `pytest tests` (from `packages/ade`)
   - `pytest tests` (from `validation`)
5. Run `python -m compiler.cli doctor` before release.
6. New ADRs are required for architecture decisions.
"""


WEBSITE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>ADE - Academic Decision Engine</title>
<style>
body{font-family:system-ui,Segoe UI,Roboto,sans-serif;max-width:960px;margin:0 auto;padding:24px;color:#1f2328;line-height:1.6}
h1,h2{border-bottom:2px solid #d0d7de;padding-bottom:6px}
nav a{margin-right:14px;color:#0969da;text-decoration:none}
table{border-collapse:collapse;width:100%}
td,th{border:1px solid #d0d7de;padding:6px 10px;text-align:left}
.badge{display:inline-block;background:#ddf4ff;border:1px solid #54aeff;border-radius:12px;padding:2px 10px;font-size:13px}
</style>
</head>
<body>
<h1>ADE - Academic Decision Engine</h1>
<p><span class="badge">Deterministic</span> <span class="badge">Explainable</span> <span class="badge">Replayable</span></p>
<nav><a href="#quickstart">Quick Start</a><a href="#architecture">Architecture</a><a href="#demo">Demo</a><a href="#benchmark">Benchmark</a><a href="#faq">FAQ</a></nav>

<h2 id="quickstart">Quick Start</h2>
<pre>cd academic-copilot-framework/packages/ade
python -m compiler.cli knowledge build --verify
python -m compiler.cli doctor</pre>

<h2 id="architecture">Architecture</h2>
<p>Compiler -&gt; Knowledge -&gt; Rule -&gt; Matcher -&gt; Decision -&gt; Audit -&gt; Copilot/Planner/Simulation.
Full handbook: <code>docs/architecture/01-overview.md</code>.</p>

<h2 id="demo">Demo</h2>
<p>Try <a href="../playground/index.html">Playground</a> and
<a href="../benchmark/index.html">Benchmark dashboard</a>. Demo students:
Alice (on track), Bob (at risk), Charlie (recovering).</p>

<h2 id="benchmark">Benchmark</h2>
<p>Rule Accuracy, Matcher, Risk, Planner, Replay, Performance and Coverage
are visualized in <code>benchmark/index.html</code>.</p>

<h2 id="faq">FAQ</h2>
<p>See <a href="../docs/FAQ.md">docs/FAQ.md</a>.</p>
</body>
</html>
"""


def write_all() -> int:
    arch_dir = _DOCS / "architecture"
    arch_dir.mkdir(parents=True, exist_ok=True)
    for name, body in ARCH_DOCS.items():
        (arch_dir / name).write_text(body, encoding="utf-8")

    diag_dir = _DOCS / "diagrams"
    diag_dir.mkdir(parents=True, exist_ok=True)
    for name, svg in DIAGRAMS.items():
        (diag_dir / name).write_text(svg, encoding="utf-8")

    adr_dir = _DOCS / "adr"
    (adr_dir / "README.md").write_text(ADR_INDEX, encoding="utf-8")
    (_DOCS / "QUICKSTART.md").write_text(QUICKSTART, encoding="utf-8")
    (_DOCS / "FAQ.md").write_text(FAQ, encoding="utf-8")
    (_DOCS / "CONTRIBUTING.md").write_text(CONTRIBUTING, encoding="utf-8")

    site_dir = _PROJECT_ROOT / "website"
    site_dir.mkdir(parents=True, exist_ok=True)
    (site_dir / "index.html").write_text(WEBSITE, encoding="utf-8")

    print(f"docs generated: {len(ARCH_DOCS)} architecture, "
          f"{len(DIAGRAMS)} diagrams, quickstart/faq/contributing/adr-index/website")
    return 0


if __name__ == "__main__":
    sys.exit(write_all())
