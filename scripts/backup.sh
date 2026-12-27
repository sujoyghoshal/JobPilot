#!/usr/bin/env bash
# Manual database backup (works with Docker or native mode).
set -euo pipefail
cd "$(dirname "$0")/.."
if docker compose ps backend --status running >/dev/null 2>&1 && [[ -n "$(docker compose ps -q backend 2>/dev/null)" ]]; then
  docker compose exec backend python -m app.cli backup
else
  (cd backend && .venv/bin/python -m app.cli backup)
fi
