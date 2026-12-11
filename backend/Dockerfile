FROM python:3.13-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt requirements-dev.txt requirements-embedding.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

FROM base AS local
RUN python -m pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch==2.15.0 \
    && python -m pip install --no-cache-dir -r requirements-embedding.txt -r requirements-dev.txt
COPY . .

FROM base AS production
COPY . .
CMD ["sh", "-c", "\
    echo 'Starting database migrations (120s deadline)' >&2; \
    timeout --kill-after=5s 120s python -m alembic upgrade head || { \
        status=$?; \
        echo \"Database migrations failed (exit $status, 124 means timeout). Uvicorn was not started.\" >&2; \
        exit \"$status\"; \
    }; \
    echo 'Database migrations completed. Starting Uvicorn.' >&2; \
    exec python -m uvicorn app.main:app --host 0.0.0.0 --port 8000"]
