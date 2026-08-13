# RouteLab (tutorial2) on Cloud Run.
#
# Serves the same app.html you get from `uv run python server.py` locally — the whole
# UI needs the Python server anyway (OR-Tools, the Routes API key, the evolved
# heuristics), so we ship the server, not just the page.
#
# Build + run locally exactly as Cloud Run will:
#   docker build -t routelab .
#   docker run --rm -p 8080:8080 -e GOOGLE_MAP_API=... routelab
#
# Deploy:  ./tutorial2/deploy.sh          (or see tutorial2/README.md)

FROM python:3.12-slim

# uv, pinned, for an install reproduced exactly from uv.lock
COPY --from=ghcr.io/astral-sh/uv:0.11.19 /uv /usr/local/bin/uv

WORKDIR /app
ENV UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    UV_PROJECT_ENVIRONMENT=/app/.venv

# Dependencies first: this layer is cached until pyproject.toml / uv.lock change,
# so app edits rebuild in seconds rather than re-resolving ortools every time.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev

# The app. Includes run_results.json / openevolve_results.json when present, which is
# how the container gets the evolved heuristics — without them both evolved methods
# silently fall back to the seed. .dockerignore / .gcloudignore deliberately do NOT
# exclude them (note .gcloudignore must exist, or gcloud falls back to .gitignore,
# which does).
COPY tutorial2/ ./tutorial2/

# Cloud Run sets PORT itself and requires listening on 0.0.0.0.
ENV HOST=0.0.0.0 \
    PORT=8080 \
    PYTHONUNBUFFERED=1
EXPOSE 8080

WORKDIR /app/tutorial2
CMD ["/app/.venv/bin/python", "server.py"]
