# 01 - System Overview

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

| Component | Version |
|---|---|
| ade | 0.1.0 |
| compiler | M3.6 |
| knowledge | migrations=2 |
| rule | 0.1.0 |
| decision | 1.0.0 |
| audit | 1.0.0 |
| matcher | 1.0.0 |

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
