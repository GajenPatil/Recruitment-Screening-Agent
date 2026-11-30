FROM python:3.13-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    XDG_CACHE_HOME=/app/.cache \
    HF_HOME=/app/.cache/huggingface

WORKDIR /app
RUN addgroup --system app && adduser --system --ingroup app app
COPY pyproject.toml README.md ./
# Install dependencies from a minimal package skeleton so application source
# edits do not invalidate the expensive ML dependency layers.
COPY backend/recruitment_agent/__init__.py ./backend/recruitment_agent/__init__.py
# The demo runs inference on CPU. Installing PyTorch from its CPU wheel index
# prevents pip from pulling multiple gigabytes of unused CUDA libraries.
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu
# CrewAI currently pins MCP 1.x, while this application exposes an MCP 2.x
# server. The production workflow uses the native bounded agent orchestrator;
# keep the optional CrewAI adapter out of this image to avoid that conflict.
RUN pip install --no-cache-dir ".[ingestion,rag,mcp]"
COPY backend ./backend
COPY docker/docker-entrypoint.sh ./
RUN mkdir -p /app/uploads /app/.cache && \
    chown -R app:app /app/uploads /app/.cache && \
    chmod +x /app/docker-entrypoint.sh
USER app
EXPOSE 8000
ENTRYPOINT ["/app/docker-entrypoint.sh"]
