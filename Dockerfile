FROM python:3.11-slim AS builder

WORKDIR /tmp

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

FROM python:3.11-slim

WORKDIR /app

COPY --from=builder /usr/local/lib/python3.11/site-packages /usr/local/lib/python3.11/site-packages
COPY --from=builder /usr/local/bin /usr/local/bin

COPY src/ /app/src
COPY data/ /app/data
COPY config.toml /app/config.toml

ENV PYTHONPATH=/app
ENV CONFIG_PATH=/app/config.toml
ENV DB_PATH=/app/data/drift.db

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 CMD curl -f http://localhost:8000/health || exit 1

CMD ["python", "-m", "drift_gateway.cli.commands", "serve"]
