#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if [ ! -d ".venv" ]; then
  echo "Virtualenv (.venv) not found. Create it first: python3.12 -m venv .venv && pip install -e ."
  exit 1
fi

cleanup() {
  if [ -n "${API_PID:-}" ]; then
    kill "$API_PID" 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM

echo "Starting FastAPI backend on http://127.0.0.1:8000 ..."
"$ROOT_DIR/.venv/bin/uvicorn" apps.api.main:app --host 127.0.0.1 --port 8000 --reload &
API_PID=$!

echo "Starting Vite frontend on http://127.0.0.1:5173 ..."
cd "$ROOT_DIR/apps/web"
npm run dev
