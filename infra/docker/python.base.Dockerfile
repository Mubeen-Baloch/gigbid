# Shared build stage for every Python service (api, worker, mcp-*, gigsim).
FROM python:3.12-slim AS base
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 UV_SYSTEM_PYTHON=1 PYTHONPATH=/app
RUN pip install --no-cache-dir uv==0.9.*
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv export --frozen --no-dev --no-hashes -o /tmp/req.txt && uv pip install --system -r /tmp/req.txt
COPY agent agent
COPY rag rag
COPY mcp_servers mcp_servers
COPY apps/api apps/api
COPY apps/__init__.py apps/__init__.py
COPY worker worker
COPY gigsim gigsim
COPY evals evals
COPY data data
COPY tests/contract/snapshots tests/contract/snapshots
RUN useradd -m gigbid && mkdir -p data/processed && chown -R gigbid data/processed
USER gigbid
