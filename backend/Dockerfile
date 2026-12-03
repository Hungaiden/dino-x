FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    libgl1 \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir uv

WORKDIR /app

# Copy package definition and install dependencies first for layer caching
COPY pyproject.toml ./
COPY app ./app
RUN uv pip install --system --no-cache .

COPY alembic.ini ./
COPY alembic ./alembic

RUN mkdir -p /app/.cache/fastembed
ENV FASTEMBED_CACHE_PATH=/app/.cache/fastembed

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --start-period=20s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8000/health || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
