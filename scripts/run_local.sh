#!/usr/bin/env bash
# Run JobPilot natively (no Docker): backend on :8000, dashboard on :5173.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd -P)"
[[ -f "$ROOT/.env" ]] || { echo "Run scripts/setup_mac.sh first"; exit 1; }

cd "$ROOT/backend"
if [[ ! -d .venv ]]; then
  python3 -m venv .venv
  .venv/bin/pip install -q --upgrade pip
  .venv/bin/pip install -q -r requirements.txt
fi
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1 &
BACK=$!

cd "$ROOT/frontend"
[[ -d node_modules ]] || npm install --no-audit --no-fund
npm run build
npx vite preview --host 127.0.0.1 --port 5173 --strictPort &
FRONT=$!

trap 'kill $BACK $FRONT 2>/dev/null' INT TERM EXIT
echo "JobPilot running → http://localhost:5173  (Ctrl+C to stop)"
wait
