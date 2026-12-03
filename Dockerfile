FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DATA_DIR=/app/data \
    DATABASE_PATH=/app/data/agent_seo.db \
    CRAWL_PROVIDER=http \
    SEARCH_PROVIDER=auto

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md ./
COPY apps ./apps
COPY packages ./packages

RUN pip install --upgrade pip \
    && pip install \
      "fastapi>=0.115.0" \
      "uvicorn[standard]>=0.32.0" \
      "httpx>=0.27.0" \
      "pydantic>=2.8.0" \
      "pydantic-settings>=2.4.0" \
      "beautifulsoup4>=4.12.0" \
      "lxml>=5.2.0" \
      "typer>=0.12.0" \
      "rich>=13.7.0" \
      "python-dotenv>=1.0.1" \
    && pip install -e . --no-deps

RUN mkdir -p /app/data/runs

EXPOSE 8000

CMD ["uvicorn", "apps.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
