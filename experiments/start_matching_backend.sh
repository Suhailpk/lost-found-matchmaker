#!/usr/bin/env bash
set -euo pipefail
project_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_root"

if [[ ! -d .venv-ai ]]; then
  echo "Missing .venv-ai runtime. Run bash experiments/setup_ai.sh first." >&2
  exit 1
fi

requested_debug="${DJANGO_DEBUG-}"
set -a
if [[ -f .env ]]; then
  source .env
fi
set +a

export DJANGO_DEBUG="${requested_debug:-${DJANGO_DEBUG:-1}}"
if [[ "$DJANGO_DEBUG" != 1 ]]; then
  echo "The matching launcher is for local DEBUG=1 pilot use only." >&2
  exit 1
fi
export MATCHING_API_ENABLED="${MATCHING_API_ENABLED:-1}"
export MATCHING_ALLOW_PROVISIONAL_POLICY="${MATCHING_ALLOW_PROVISIONAL_POLICY:-1}"
export MATCHING_ALLOW_SINGLE_PROCESS_LIMITS="${MATCHING_ALLOW_SINGLE_PROCESS_LIMITS:-1}"
export OMP_NUM_THREADS="${OMP_NUM_THREADS:-2}"
export MKL_NUM_THREADS="${MKL_NUM_THREADS:-2}"
DJANGO_PORT="${DJANGO_PORT:-8002}"

# Reconcile any interrupted ephemeral matching spool directories before starting single-process server.
.venv-ai/bin/python backend/manage.py cleanup_matching_temp_files >/dev/null || true

exec .venv-ai/bin/python backend/manage.py runserver "127.0.0.1:${DJANGO_PORT}" --noreload
