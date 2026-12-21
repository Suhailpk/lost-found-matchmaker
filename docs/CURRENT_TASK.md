# Current Task

## Active Milestone Status

- **Completed:** Phase 4.15 — Django REST API Integration (`POST /api/v1/matching/search/`) on branch `feature/ai-matching-engine`.
- **Verification Snapshot:**
  - `301 / 301` Django backend tests passed (`.venv`, including `5` `matching.test_api_django` tests).
  - `15 / 15` Dataset validation/collection tests passed (`.venv`).
  - `43 / 43` AI/ML integration tests passed (`.venv-ai`, including live PostgreSQL 16 + OpenCLIP `experiments/test_api_ml.py`).
  - Total: `359 / 359` passing tests, `0` skipped, `0` Django migrations added.
- **Pending Owner Decisions / Unconfirmed Items:**
  - Owner confirmation of operational pilot defaults (`512` chars, `8 MiB` upload, `5/min/account`, `20/min/IP`, `1` concurrent slot / immediate `429`, `30s` deadline, `1800s` temp TTL) tracked in [DECISIONS.md](DECISIONS.md) (`TD-038`) and [KNOWN_ISSUES.md](KNOWN_ISSUES.md) (`OP-001 / AI-006`).
  - Personal photograph local-evaluation rights & privacy review: **Owner-approved** (`24/24` privacy-safe derivatives across `6` groups: `15` calibration, `9` held-out with held-out isolation preserved; `7` quarantined external images remain excluded; personal photos remain gitignored/uncommitted; see `TD-039`).
  - Production guards (`MATCHING_ALLOW_PROVISIONAL_POLICY`, `MATCHING_ALLOW_SINGLE_PROCESS_LIMITS`) remain fail-closed (`503 matching_unavailable`) when `DEBUG=0`.

## Next Milestone

- **Phase 4.16 — End-to-End Evaluation, Threshold Freeze Readiness & Verification Report** (do not start until explicitly requested; requires owner confirmations above before final non-provisional threshold freeze and held-out evaluation).
