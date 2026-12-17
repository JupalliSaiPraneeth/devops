#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
TMP_DIR="$(mktemp -d)"
trap 'kill ${UVICORN_PID:-0} ${VITE_PID:-0} 2>/dev/null || true; rm -rf "$TMP_DIR"' EXIT

export DATABASE_URL="sqlite:///$TMP_DIR/e2e.db"
export CONFIG_REPO_DIR="$TMP_DIR/configs"

cd "$ROOT_DIR/backend"
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8012 --log-level warning > "$TMP_DIR/uvicorn.log" 2>&1 &
UVICORN_PID=$!

for _ in $(seq 1 30); do
  if curl -sf http://127.0.0.1:8012/health >/dev/null 2>&1; then
    break
  fi
  sleep 0.3
done

cd "$ROOT_DIR/frontend"
VITE_PORT=5174 VITE_PROXY_TARGET="http://127.0.0.1:8012" npm run dev -- --host 127.0.0.1 --port 5174 > "$TMP_DIR/vite.log" 2>&1 &
VITE_PID=$!

for _ in $(seq 1 30); do
  if curl -sf http://127.0.0.1:5174 >/dev/null 2>&1; then
    break
  fi
  sleep 0.3
done

E2E_BASE_URL="http://127.0.0.1:5174" npx playwright test --reporter=list
