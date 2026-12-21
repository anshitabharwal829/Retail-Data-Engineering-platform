#!/usr/bin/env bash
# Starts the whole site on ONE port (default 8013):
#   /          React dashboard      /store/   Flask storefront
#   /docs      Swagger (API)        /api/*    analytics API
# Usage: ./run.sh            (SITE_PORT=9000 ./run.sh to change the port)
set -euo pipefail
cd "$(dirname "$0")"
PORT="${SITE_PORT:-8013}"
PY=".venv/bin/python"; [ -x "$PY" ] || PY="python3"

[ -f datasets/orders/orders.csv ] || { echo ">> generating datasets"; "$PY" -m datasets.generate_data --years 3 --start-year 2024; }
if [ ! -f frontend/dist/index.html ] || [ -n "$(find frontend/src frontend/index.html -newer frontend/dist/index.html -print -quit)" ]; then
  echo ">> building frontend"
  (cd frontend && { [ -d node_modules ] || npm install; } && npm run build)
fi
echo ">> site: http://localhost:$PORT   (store: /store/  api docs: /docs)"
exec "$PY" -m uvicorn backend.main:app --host 127.0.0.1 --port "$PORT"
