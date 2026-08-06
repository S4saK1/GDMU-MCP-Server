# Quick Start (5 minutes)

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
