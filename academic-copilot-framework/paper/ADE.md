# ADE: A Deterministic Academic Decision Engine with Explainable Evidence Chains

## Abstract

Academic decisions such as graduation audit, risk assessment, and
recovery planning must be deterministic, explainable, and replayable.
We present ADE, an Academic Decision Engine that compiles training
programs into a knowledge projection, resolves student transcripts
against a course ontology through an Academic Matcher, evaluates
graduation rules with a pure decision engine, and freezes every outcome
into an immutable AuditSnapshot with a five-layer evidence chain. ADE
reaches 95% rule accuracy on real nursing transcripts, extends to five
majors, and supports what-if simulation and recovery planning without
any LLM in the calculation path.

## 1. Background

Universities rely on graduation audits that are hard to reproduce and
explain. Existing systems store rules in code or spreadsheets, resolve
course names by keyword matching, and provide no audit trail. ADE
addresses three gaps:

1. **Determinism** - identical inputs must produce identical decisions.
2. **Explainability** - every decision must trace to rules, courses,
   and evidence.
3. **Replayability** - "why did the decision change?" must be answered
   by diffing immutable snapshots.

## 2. Architecture

ADE is layered (see `docs/diagrams/architecture.svg`):

```text
Presentation  CLI / REST / MCP / SDK / Playground / Dashboard
Application   AcademicCopilotFacade (session-aware composition root)
Copilot       intent detection -> CopilotContext -> CopilotResponse
Planner       RecoveryPlanner (goal -> plan -> actions)
Simulation    WhatIfSimulator (virtual transcript -> re-decision)
Audit         SnapshotBuilder -> AuditSnapshot + evidence chain
Decision      DecisionContext + RuleEngine -> DecisionResult
Matcher       AcademicMatcher (Normalize -> ... -> MatchEvidence)
Rule          RuleCompiler -> RuleBundle (CEL-like subset)
Knowledge     KnowledgeRepository / OntologyRepository
Compiler      PDF -> AST -> IR -> plan JSON
```

The core pipeline is deterministic (ADR-0026): no runtime timestamps,
UUIDs, or random values; hashes cover all decision inputs.

## 3. Compiler

The compiler extracts training-program PDFs into an IR and then into a
compiled plan JSON: extract -> detect sections -> parse courses -> AST
-> IR -> validate -> plan. The compiled plan is the source of truth for
the knowledge projection (ADR-0006, ADR-0009).

## 4. Knowledge and Rule Infrastructure

- `KnowledgeRepository` is the single SQLite entry point; all domain
  layers consume `ProgramContext`, never raw rows (ADR-0015).
- `RuleCompiler` turns a CEL-like expression subset into frozen
  `CompiledRule` objects; `RuleRepository` serves bundles (ADR-0016).
- `OntologyRepository` models canonical courses, aliases, equivalents,
  dependencies, and alternatives (ADR-0024).

## 5. Academic Matcher

Course resolution is a pure pipeline (ADR-0025):

```text
Normalize -> Alias -> Equivalent -> Dependency -> Alternative
    -> Match -> MatchEvidence
```

Every match emits `matched_by`, `confidence`, `canonical_course`, and a
reason. The Decision Engine consumes the resulting `ProgramMatchResult`
and never parses course names itself (M4.5).

## 6. Decision Engine

`DecisionContext` freezes transcript, program, rules, and match result
(ADR-0017). `RuleEngine` dispatches to domain evaluators (ADR-0018) and
returns a `DecisionResult` with per-rule evidence. Evaluators cover
credit totals, module credits, course-passed, and certificate rules.

## 7. Audit and Evidence Chain

`SnapshotBuilder` freezes each run into an `AuditSnapshot` (ADR-0019)
with a five-layer provenance chain (ADR-0020):

```text
Rule -> Requirement -> Matched Course -> Evidence -> Decision
```

`ReplayEngine.diff(A, B)` reports added courses, credit deltas, added
rules, and per-rule evidence changes - directly answering
"why didn't I graduate last year?".

## 8. Planner and What-if Simulation

- `WhatIfSimulator` applies deterministic operations (add/remove/update
  courses) to a virtual transcript and re-runs the decision pipeline
  (ADR-0028).
- `RecoveryPlanner` searches candidate actions that lead to PASS and
  ranks plans by frozen rules (ADR-0029).

## 9. Academic Copilot

The Copilot maps natural-language queries to structured intents and
answers with facts, evidence, and actions (ADR-0030). The session-aware
facade invalidates sessions when context changes (ADR-0031). No LLM
participates in calculation (ADR-0002).

## 10. Evaluation

| Metric | Value |
|---|---|
| Rule Accuracy (nursing, 10 CANONICAL) | 95% |
| Rule Accuracy (5 majors, 50 CANONICAL) | 95-100% |
| Matcher Accuracy | 100% |
| Alias Match Rate | 100% |
| Unmatched Courses | 0 |
| Synthetic transcripts | 500 |
| Performance (10,000 students) | build 99s / rule 4.6s / audit 5.9s |
| Replay determinism | byte-identical metrics + snapshots |

The remaining 5% rule gap comes from data-side limitations: certificate
data is absent (v0.1 assumes PASS) and two canonical transcripts carry
credit totals below the 185 threshold while the golden label expects
PASS.

## 11. Threats and Limitations

- **Data quality**: compiled plans for non-nursing majors are curated
  curriculum data; the frozen compiler only reliably parses the nursing
  layout.
- **Certificate rules**: v0.1 treats certificates as PASS by default.
- **Module mapping**: rule module names are aligned manually with the
  ontology; automatic alignment is future work.
- **Synthetic data**: 40 of 50 canonical cases are generated; human
  review is required before production use.

## 12. Future Work

- Course matcher upgrades (M4.4+): fuzzy matching, embeddings-free
  graph resolution.
- Certificate and second-classroom data integration.
- Automatic rule-to-module alignment from compiled plans.
- Multi-language report generation and GitHub Pages release site.
- Windows installer distribution and plugin marketplace.

## References

- ADR-0001..0031 in `docs/adr/` (frozen architecture decision records).
- Architecture Handbook: `docs/architecture/`.
- API Reference: `docs/api/`.
- Benchmark: `validation/benchmarks/`, `benchmark/index.html`.
- Playground: `playground/index.html`.
