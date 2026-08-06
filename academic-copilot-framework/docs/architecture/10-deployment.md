# 10 - Deployment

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
