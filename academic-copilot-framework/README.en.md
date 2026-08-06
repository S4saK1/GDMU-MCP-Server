# ADE - Academic Decision Engine

Deterministic, explainable, replayable graduation audit, risk analysis,
recovery planning, and what-if simulation.

## Highlights

- **Deterministic**: same inputs -> identical outputs; replay hashes and
  AuditSnapshots are byte-identical (ADR-0026)
- **Explainable**: five-layer evidence chain
  `Rule -> Requirement -> Matched Course -> Evidence -> Decision`
- **Academic Matcher**: ontology-driven course resolution
  (alias / equivalent / alternative / dependency)
- **Planner & Simulation**: RecoveryPlanner and WhatIfSimulator
- **Copilot**: natural language -> structured intent -> evidence answer
- **Multi-major**: nursing / clinical medicine / lab medicine /
  imaging / stomatology
- **Release engineering**: `ade doctor`, CI pipeline, Windows installer

## Quick Start (5 minutes)

```bash
cd packages/ade
python -m compiler.cli knowledge build --verify
python -m compiler.cli doctor

cd ../examples
python 01_basic_status.py
python 04_what_if.py
```

Open `playground/index.html` and `benchmark/index.html` in a browser.

## Documentation

- [Architecture Handbook](docs/architecture/01-overview.md)
- [API Reference](docs/api/README.md)
- [Quick Start](docs/QUICKSTART.md)
- [FAQ](docs/FAQ.md)
- [ADR Index](docs/adr/README.md)
- [Paper](paper/ADE.pdf)

## Tests

```bash
cd packages/ade && python -m pytest tests -q
cd validation && python -m pytest tests -q
```

## License

MIT
