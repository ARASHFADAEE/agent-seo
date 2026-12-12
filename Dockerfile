FROM mcr.microsoft.com/playwright/python:v1.66.0-jammy

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DATA_DIR=/app/data \
    DATABASE_PATH=/app/data/agent_seo.db \
    CRAWL_PROVIDER=http \
    SEARCH_PROVIDER=playwright \
    PLAYWRIGHT_ENABLED=true \
    PLAYWRIGHT_ENGINE=google \
    PLAYWRIGHT_HEADLESS=true \
    PLAYWRIGHT_MAX_CONCURRENCY=1 \
    PLAYWRIGHT_TIMEOUT_MS=45000 \
    PLAYWRIGHT_USER_DATA_DIR=/app/data/pw-profile

COPY pyproject.toml README.md ./
COPY apps ./apps
COPY packages ./packages
COPY requirements.txt ./

RUN pip install --upgrade pip \
    && pip install -r requirements.txt \
    && pip install -e . --no-deps

RUN mkdir -p /app/data/runs

EXPOSE 8000

CMD ["uvicorn", "apps.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
