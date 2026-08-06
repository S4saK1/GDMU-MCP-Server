# ADR Index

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
