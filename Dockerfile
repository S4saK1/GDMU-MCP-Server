# syntax=docker/dockerfile:1
# GDmu MCP Server — Docker image
#
# Usage:
#   docker build -t gdmu-mcp .
#   docker run -v ./jw_session.json:/app/jw_session.json gdmu-mcp
#
# Note: runtime requires gdmu-agent. Once published to PyPI, install with the
# `agent` extra (`pip install -e ".[playwright,agent]"`); until then, mount or
# pre-install gdmu_reverse source into the image.

# ── Stage 1: base ────────────────────────────────────────────────────────
FROM python:3.11-slim AS base

WORKDIR /app

# Install system deps for Playwright (Chromium)
RUN apt-get update && apt-get install -y --no-install-recommends \
    libnss3 libnspr4 libatk1.0-0 libatk-bridge2.0-0 \
    libcups2 libdrm2 libdbus-1-3 libxkbcommon0 \
    libxcomposite1 libxdamage1 libxfixes3 libxrandr2 \
    libgbm1 libpango-1.0-0 libcairo2 \
    && rm -rf /var/lib/apt/lists/*

# ── Stage 2: install dependencies ────────────────────────────────────────
FROM base AS builder

COPY pyproject.toml requirements.txt ./
RUN pip install --no-cache-dir -e ".[playwright]"

# ── Stage 3: runtime ─────────────────────────────────────────────────────
FROM base AS runtime

COPY --from=builder /usr/local/lib/python3.11/site-packages /usr/local/lib/python3.11/site-packages
COPY --from=builder /usr/local/bin /usr/local/bin

# Install Playwright Chromium in runtime
RUN python -m playwright install chromium --with-deps

# Copy application code
COPY . .

# Default env config
ENV GDMU_COOKIE_PATH=/app/jw_session.json
ENV GDMU_DEBUG=0

# Expose stdio (MCP uses stdio, not TCP — kept for documentation)
EXPOSE 0

# Health check: verify Python module loads
HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
    CMD python -c "import gdmu_mcp; print('ok')" || exit 1

ENTRYPOINT ["python", "server.py"]
