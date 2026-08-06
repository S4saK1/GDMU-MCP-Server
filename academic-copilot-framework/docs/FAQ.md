# FAQ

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
