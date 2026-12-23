#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FRONTEND_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
PROJECT_ROOT="$(cd "$FRONTEND_DIR/.." && pwd)"

if [[ ! -d "$PROJECT_ROOT/.venv-ai" ]]; then
  echo "Missing .venv-ai runtime. Run bash experiments/setup_ai.sh first." >&2
  exit 1
fi

if [[ -f "$PROJECT_ROOT/.env" ]]; then
  set -a
  source "$PROJECT_ROOT/.env"
  set +a
fi

# Strictly isolated test settings — never point E2E at persistent port 55432 or matchmaker DB.
export POSTGRES_HOST="127.0.0.1"
export POSTGRES_PORT="55444"
export POSTGRES_DB="matchmaker_test"
export POSTGRES_USER="matchmaker_test"
export POSTGRES_PASSWORD="${POSTGRES_PASSWORD:-matchmaker-e2e-test-pass}"
export DJANGO_SECRET_KEY="${DJANGO_SECRET_KEY:-matchmaker-e2e-ephemeral-secret-key-local-only}"
export DJANGO_DEBUG="1"

export DJANGO_PORT="${E2E_DJANGO_PORT:-18002}"
export VITE_PORT="${E2E_VITE_PORT:-15174}"
export PLAYWRIGHT_BASE_URL="http://127.0.0.1:${VITE_PORT}"
export AUTH_RECOVERY_ORIGIN="$PLAYWRIGHT_BASE_URL"

export MATCHING_API_ENABLED="1"
export MATCHING_ALLOW_PROVISIONAL_POLICY="1"
export MATCHING_ALLOW_SINGLE_PROCESS_LIMITS="1"
export OMP_NUM_THREADS="${OMP_NUM_THREADS:-2}"
export MKL_NUM_THREADS="${MKL_NUM_THREADS:-2}"

RUNTIME_TMP="$(mktemp -d /tmp/matchmaker-playwright-e2e-XXXXXX)"
export PRIVATE_ITEM_IMAGE_ROOT="${RUNTIME_TMP}/item-images"
export PRIVATE_CLAIM_EVIDENCE_ROOT="${RUNTIME_TMP}/claim-evidence"
export MATCHING_QUERY_TEMP_ROOT="${RUNTIME_TMP}/matching-tmp"
export AUTH_LOCAL_MAIL_DIR="${RUNTIME_TMP}/mailbox"
export E2E_SYNTHETIC_ASSETS_DIR="${RUNTIME_TMP}/assets"
export PLAYWRIGHT_E2E_MANIFEST="${RUNTIME_TMP}/e2e-manifest.json"
export E2E_TEST_PASSWORD="${E2E_TEST_PASSWORD:-E2EPass!2026}"

mkdir -p "$PRIVATE_ITEM_IMAGE_ROOT" "$PRIVATE_CLAIM_EVIDENCE_ROOT" "$MATCHING_QUERY_TEMP_ROOT" "$E2E_SYNTHETIC_ASSETS_DIR"
mkdir -m 0700 "$AUTH_LOCAL_MAIL_DIR"

CONTAINER_NAME="matchmaker-playwright-e2e-db"
DJANGO_PID=""
VITE_PID=""

cleanup() {
  local exit_code=$?
  set +e
  if [[ -n "$VITE_PID" ]] && kill -0 "$VITE_PID" 2>/dev/null; then
    kill "$VITE_PID" 2>/dev/null || true
    wait "$VITE_PID" 2>/dev/null || true
  fi
  if [[ -n "$DJANGO_PID" ]] && kill -0 "$DJANGO_PID" 2>/dev/null; then
    kill "$DJANGO_PID" 2>/dev/null || true
    wait "$DJANGO_PID" 2>/dev/null || true
  fi
  docker rm -f "$CONTAINER_NAME" >/dev/null 2>&1 || true
  rm -rf "$RUNTIME_TMP" >/dev/null 2>&1 || true
  exit "$exit_code"
}
trap cleanup EXIT

echo "Starting isolated PostgreSQL 16 test container ($CONTAINER_NAME on $POSTGRES_HOST:$POSTGRES_PORT)..."
docker rm -f "$CONTAINER_NAME" >/dev/null 2>&1 || true
docker run -d \
  --name "$CONTAINER_NAME" \
  --tmpfs /var/lib/postgresql/data:rw \
  -e POSTGRES_DB="$POSTGRES_DB" \
  -e POSTGRES_USER="$POSTGRES_USER" \
  -e POSTGRES_PASSWORD="$POSTGRES_PASSWORD" \
  -p "${POSTGRES_HOST}:${POSTGRES_PORT}:5432" \
  postgres:16 >/dev/null

for _ in $(seq 1 30); do
  if docker exec "$CONTAINER_NAME" pg_isready -U "$POSTGRES_USER" -d "$POSTGRES_DB" >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

cd "$PROJECT_ROOT"
.venv-ai/bin/python - <<'PY'
import os, sys
sys.path.insert(0, os.getcwd())
sys.path.insert(0, os.path.join(os.getcwd(), "backend"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
import django
django.setup()
from experiments.db_safety import assert_disposable_test_database
info = assert_disposable_test_database(
    expected_host="127.0.0.1",
    expected_port=os.environ["POSTGRES_PORT"],
    expected_db=os.environ["POSTGRES_DB"],
    expected_user=os.environ["POSTGRES_USER"],
)
print("Verified isolated DB identity:", info)
PY

.venv-ai/bin/python backend/manage.py migrate --noinput
.venv-ai/bin/python backend/manage.py seed_local_demo_data --confirm-local-demo >/dev/null
.venv-ai/bin/python "$SCRIPT_DIR/setup_e2e_fixtures.py"

.venv-ai/bin/python backend/manage.py runserver "127.0.0.1:${DJANGO_PORT}" --noreload \
  >"${RUNTIME_TMP}/django.log" 2>&1 &
DJANGO_PID=$!

cd "$FRONTEND_DIR"
./node_modules/.bin/vite --host 127.0.0.1 --port "$VITE_PORT" --strictPort \
  >"${RUNTIME_TMP}/vite.log" 2>&1 &
VITE_PID=$!

for _ in $(seq 1 40); do
  if env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY -u all_proxy -u ALL_PROXY \
      curl -sf "${PLAYWRIGHT_BASE_URL}/api/health/" >/dev/null 2>&1; then
    break
  fi
  sleep 0.5
done

env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY -u all_proxy -u ALL_PROXY \
  curl -sf "${PLAYWRIGHT_BASE_URL}/api/health/" >/dev/null

echo "Running Playwright Chromium E2E suite against $PLAYWRIGHT_BASE_URL ..."
env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY -u all_proxy -u ALL_PROXY \
  ./node_modules/.bin/playwright test "$@"
