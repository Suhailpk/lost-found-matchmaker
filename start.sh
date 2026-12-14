#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
set -a
source .env
set +a
docker compose up -d --wait db
export DJANGO_DEBUG=1
DJANGO_PORT="${DJANGO_PORT:-8002}"
.venv/bin/python backend/manage.py runserver "127.0.0.1:${DJANGO_PORT}" --noreload &
pid=$!
trap 'kill "$pid" 2>/dev/null || true' EXIT
cd frontend
npm run dev
