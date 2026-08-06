# 05 - Audit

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
