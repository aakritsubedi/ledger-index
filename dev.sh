#!/usr/bin/env bash

set -Eeuo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
API_URL="http://localhost:8000"
WEB_URL="http://localhost:3000"

cleanup() {
  trap - EXIT INT TERM
  kill "$api_pid" "$web_pid" 2>/dev/null || true
  wait "$api_pid" "$web_pid" 2>/dev/null || true
}

trap cleanup EXIT INT TERM

(
  cd "$ROOT_DIR/api"
  exec uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
) &
api_pid=$!

(
  cd "$ROOT_DIR/web"
  exec pnpm dev --hostname 0.0.0.0 --port 3000
) &
web_pid=$!

printf '\nFrontend: %s\nAPI:      %s\nAPI docs: %s/docs\n\n' \
  "$WEB_URL" "$API_URL" "$API_URL"

while kill -0 "$api_pid" 2>/dev/null && kill -0 "$web_pid" 2>/dev/null; do
  sleep 1
done
