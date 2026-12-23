# End-to-End (E2E) Testing Guide

This guide explains how to reproduce the Phase 5.14 isolated Playwright + PostgreSQL 16 end-to-end suite locally without modifying persistent development data on port `55432`, `8002`, or `5174`.

## Prerequisites

- Docker running locally with permission for the current user
- `.venv` and `.venv-ai` virtual environments initialized (`bash experiments/setup_ai.sh`)
- Pinned OpenCLIP artifacts present offline (`experiments/selected_model_recipe.json`)
- Frontend npm dependencies installed (`cd frontend && npm ci`)
- Google Chrome available at `/usr/bin/google-chrome` (used directly via [playwright.config.ts](../../frontend/playwright.config.ts); no duplicate Chromium binary download required)

## 1. Run Full Isolated Playwright E2E Suite

From `frontend/`:

```bash
npm run typecheck
npm run test:e2e
```

What [run_isolated_e2e.sh](../../frontend/e2e/run_isolated_e2e.sh) does automatically:

1. Creates a temporary runtime directory under `/tmp/matchmaker-playwright-e2e-*` (including `0700` `AUTH_LOCAL_MAIL_DIR` and synthetic test assets from [setup_e2e_fixtures.py](../../frontend/e2e/setup_e2e_fixtures.py)).
2. Launches a disposable `postgres:16` tmpfs container (`matchmaker-playwright-e2e-db`) on **`127.0.0.1:55444`** (`matchmaker_test`).
3. Verifies database isolation via `experiments/db_safety.py`, applies migrations, runs `seed_local_demo_data --confirm-local-demo`, and creates test actors (`owner1`, `owner2`, `staff1`, `staff2`, `adminAssigned`, `adminUnassigned`, `otherStaff`, `platformOp`).
4. Starts an isolated Django server on **`127.0.0.1:18002`** and Vite dev server on **`127.0.0.1:15174`**.
5. Executes all 4 E2E specs sequentially (`workers: 1`):
   - [auth-and-permissions.spec.ts](../../frontend/e2e/auth-and-permissions.spec.ts)
   - [owner-search-and-failure.spec.ts](../../frontend/e2e/owner-search-and-failure.spec.ts)
   - [responsive-a11y-perf.spec.ts](../../frontend/e2e/responsive-a11y-perf.spec.ts)
   - [staff-claims-recovery.spec.ts](../../frontend/e2e/staff-claims-recovery.spec.ts)
6. Tears down Vite, Django, the disposable database container, and all `/tmp` media roots on exit.

## 2. Run Backend Concurrency & Full Python Suites

Using a disposable PG16 `55444` container (`POSTGRES_PORT=55444`, `POSTGRES_DB=matchmaker_test`):

```bash
# Backend Django + Phase 5.14 concurrency/security tests (353 tests)
(cd backend && ../.venv/bin/python manage.py test --noinput)

# Dataset tests (15 tests)
.venv/bin/python -m unittest experiments/test_prepare_dataset.py experiments/test_dataset_collection.py experiments/test_phase_4_3.py

# Pretrained model tests (8 tests)
.venv-ai/bin/python -m unittest experiments/test_pretrained_model.py

# AI/ML PG16 + OpenCLIP integration tests (41 tests, requires manage.py migrate on disposable DB)
.venv/bin/python backend/manage.py migrate --noinput
.venv-ai/bin/python -m unittest discover -s experiments -p "test_*ml.py"
```

## 3. Run Frontend Unit/Component Tests & Production Build

From `frontend/`:

```bash
npm run typecheck
npm test -- --run --fileParallelism=false
npm run build
npm audit --omit=dev --json
```
