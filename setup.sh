#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -f .env ]; then
  (umask 077; python3 - <<'PY' >.env
import secrets
for k in ("DJANGO_SECRET_KEY","POSTGRES_PASSWORD"):
    print(k+"="+secrets.token_hex(40))
PY
)
fi
set -a
source .env
set +a
docker compose up -d --wait db
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
.venv/bin/python backend/manage.py migrate
(cd backend && ../.venv/bin/python manage.py test)
(cd frontend && npm ci && npm run build)
echo "Ready. Run bash start.sh"
