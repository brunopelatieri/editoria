FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8110

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements-docker.txt /app/requirements.txt
RUN pip install --upgrade pip && pip install -r /app/requirements.txt

COPY . /app

EXPOSE 8110

HEALTHCHECK --interval=30s --timeout=8s --start-period=40s --retries=5 \
  CMD sh -c 'curl -fsS "http://127.0.0.1:${PORT:-8110}/content/health" | grep -q "\"ok\":true" || exit 1'

CMD ["sh", "-c", "exec uvicorn local_content_api:app --host 0.0.0.0 --port ${PORT:-8110}"]
