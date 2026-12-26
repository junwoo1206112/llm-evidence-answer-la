FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATABASE_PATH=/app/data/evidence_answer_lab.db \
    FIXTURES_DIR=/app/fixtures \
    ARTIFACTS_DIR=/app/artifacts \
    ALLOW_REMOTE_LLM=false

WORKDIR /app

RUN groupadd --system --gid 10001 appuser \
    && useradd --system --uid 10001 --gid appuser --create-home appuser

COPY pyproject.toml README.md ./
COPY app ./app
COPY fixtures ./fixtures
COPY scripts ./scripts
COPY tools/verify_fixture_report.py ./tools/verify_fixture_report.py

RUN pip install --no-cache-dir . \
    && mkdir -p /app/data /app/artifacts \
    && chown -R appuser:appuser /app

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"

CMD ["sh", "-c", "python scripts/seed_demo.py && exec uvicorn app.asgi:app --host 0.0.0.0 --port 8000"]
