# Contributing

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
