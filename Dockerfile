# ── Stage 1: builder ─────────────────────────────────────────────────────────
# Install all Python dependencies into an isolated prefix so nothing
# leaks into the runtime image.
FROM python:3.12-slim AS builder

WORKDIR /app

# gcc + libffi-dev are required at build time by the `cryptography` package
# (a transitive dependency of python-jose).  They are NOT needed at runtime.
RUN apt-get update \
    && apt-get install -y --no-install-recommends gcc libffi-dev \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt


# ── Stage 2: runtime ─────────────────────────────────────────────────────────
# Lean image — no build tools, no package caches.
FROM python:3.12-slim AS runtime

WORKDIR /app

# Pull only the installed packages from the builder stage
COPY --from=builder /install /usr/local

# Application source (package directory)
COPY app/ ./app/

# Run as an unprivileged user (principle of least privilege)
RUN useradd --no-create-home --shell /bin/false appuser
USER appuser

EXPOSE 8000

# Single worker keeps the async Redis connection pool well-defined inside
# one process.  Scale horizontally with `docker compose up --scale api=N`.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
