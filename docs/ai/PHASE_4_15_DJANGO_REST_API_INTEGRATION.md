# Phase 4.15 — Django REST API Integration Report

- **Phase Status:** Implemented and verified for authenticated local/pilot execution (`DEBUG=1`); fail-closed in production (`DEBUG=0`) until Phase 4.16 frozen threshold sign-off, shared multi-worker rate-limit/concurrency backing, and owner confirmation of operational limits and personal photograph rights (`24` personal photos remain `pending`).
- **Branch / Base Commit:** `feature/ai-matching-engine` (built on Phase 4.14 commit `20141cc7f8a16413c5950956469a17c8b5170540`).
- **Endpoint Added:** `POST /api/v1/matching/search/` (`matching:matching-search`), mounted under `backend/config/api_urls.py`.
- **Database Migrations Added:** `0` (`makemigrations --check --dry-run` verified cleanly; `21` models / `30` public tables preserved).

---

## 1. Architecture & Request Execution Order

Every request to `POST /api/v1/matching/search/` flows through strict ordered layers:

1. **Middleware Pre-CSRF Upload Spooling (`matching.upload_security.MatchingUploadSecurityMiddleware`)**
   - Positioned immediately before `django.middleware.csrf.CsrfViewMiddleware` in `MIDDLEWARE` so CSRF `request.POST` inspection never spills multipart query images into `/tmp`.
   - Enforces `MATCHING_MAX_MULTIPART_BYTES` (`8.25 MiB`) against `Content-Length` before body parsing and configures `BoundedPrivateUploadHandler` cleanly.
   - Spools multipart files exclusively inside `0o700` per-request temporary directories and `0o600` files under `MATCHING_QUERY_TEMP_ROOT` (`backend/private/matching-tmp/`), with guaranteed `try/finally` deletion on return or error.
2. **Authentication, CSRF & Media Type Gates (`matching.api.MatchingSearchView`)**
   - Reuses DRF `SessionAuthentication` + `IsAuthenticated` + JSON/Multipart parsers + `@never_cache`.
   - Only `POST` is permitted (`GET`/`PUT`/`PATCH`/`DELETE` -> `405`).
   - Enforces `Cache-Control: no-store, private`, `Pragma: no-cache`, and `X-Content-Type-Options: nosniff` on every success and error response.
   - Unsupported media types -> `415 unsupported_media_type`.
3. **Runtime & Environment Policy Gates (`matching.search_service._validate_policy_and_runtime`)**
   - Rejects disabled service (`MATCHING_API_ENABLED`), disallowed single-process dev limits in production (`MATCHING_ALLOW_SINGLE_PROCESS_LIMITS`), and unapproved provisional thresholds in production (`MATCHING_ALLOW_PROVISIONAL_POLICY`) with `503 matching_unavailable`.
   - Verifies threshold config (`thresholds_v4_14.json`, `policy_version="4.14.0"`, `is_provisional=true`) and runtime availability (`.venv` starts cleanly without ML imports and returns `503` cleanly when `matching` ML runtimes are absent).
4. **Strict Request Schema & Active-User Check**
   - Verifies authenticated user (`actor.is_authenticated` and `is_active=True` in DB -> `403` otherwise).
   - Enforces allowlisted fields only (`mode`, `query_text`, `query_image`, `lost_report_id`, `location_ids`, `category_id`, `found_from`, `found_until`, `include_unknown_dates`, `expanded`). Any client thresholds, weights, model overrides, or extra keys return `400 invalid_query`.
   - Enforces disjoint query sources: ad hoc (`query_text`/`query_image` with required non-empty `location_ids`) vs open owner `lost_report_id` (derived via `own_lost_reports()` and `owner_images()`; non-owned or missing reports uniformly return `404 lost_report_not_found`, closed reports return `400 invalid_scope`).
5. **Throttling & Bounded Concurrency Admission (`matching.admission`)**
   - `SlidingWindowRateLimiter` checks per-account (`5 / 60s`) and per-IP (`20 / 60s` using `REMOTE_ADDR` when `MATCHING_TRUSTED_PROXY_COUNT=0`) *before* image decode, DB candidate scan, or CLIP inference (`429 search_rate_limited`, `Retry-After`).
   - `InferenceAdmissionGate` bounds active CPU inference (`1` slot, `0.0s` immediate rejection -> `429 inference_capacity_exceeded`, `Retry-After`) so worker memory is never exhausted by queued inference requests.
6. **Input Validation & Ranked Retrieval (`matching.ranking.search_ranked`)**
   - Validates `query_text` (<= `512` chars, NFC/control-character safe, Malayalam combining marks & joiners preserved via `preprocess_text()`).
   - Validates `query_image` bytes (<= `8 MiB`, JPEG/PNG magic bytes only, `<= 12M` px, `<= 6,000 px` edge, single-frame, EXIF stripped) using `validate_and_decode_rgb()` and ephemeral memory/temp handling.
   - Calls `ranking.search_ranked()` with `suggestion_limit=None` over candidate IDs (`hybrid.search_hybrid()` hardened so >1,000 eligible candidates still map cleanly).
7. **Live Revalidation & Strict Output Projection (`matching.search_service._project_safe_results`)**
   - Re-queries `inv_scope.public_found_items()` + `inv_scope.public_images()` after ranking so concurrently unpublished, claimed, withdrawn, or revoked items are excluded immediately before response serialization.
   - Projects matched candidates (`1–3` distinct items) using an allowlist matching `public_item_data`: `item_id`, `description_en`, `description_ml`, `category`, `location.label`, and `previews` (`/item-images/public/<revision>/<image_id>/`), alongside `effective_filters`, `notices`, `requires_staff_verification: true`, `threshold_calibrated: false`, and `policy_version: "4.14.0"`.
   - Returns `status: "no_match"`, `message: "No close match."`, `result_count: 0`, `results: []` cleanly (`200 OK`) when below Phase 4.14 thresholds or gated.
   - Zero query text, uploaded image bytes, filenames, vectors, similarity scores, `preview_token`s, raw storage paths, or `AuditLog` entries are persisted or returned.

---

## 2. Phase 4.14 Compatibility Fixes & Startup Runtime Separation

- **Projection Lookup Fix (`backend/matching/hybrid.py`, `backend/matching/ranking.py`):** Added optional `suggestion_limit: int | None = DEFAULT_TOP_K` on `hybrid.search_hybrid()` and passed `suggestion_limit=None` from `ranking.search_ranked()`, ensuring candidate sets exceeding 1,000 eligible items remain projected accurately without affecting top-3 final API output; corrected `threshold_calibrated` to derive from `not policy.is_provisional`.
- **Two-Environment Compatibility:**
  - `.venv` (core Django): `django.setup()` imports `0` ML modules (`torch`, `transformers`, `sklearn`, `numpy` not loaded); returns `503 matching_unavailable` gracefully if matching search is called without ML packages installed.
  - `.venv-ai` (single-worker matching backend via `experiments/start_matching_backend.sh`): runs Django on `127.0.0.1:8002` with `MATCHING_API_ENABLED=1`, `OMP_NUM_THREADS=2`, `OPENBLAS_NUM_THREADS=2`, `MKL_NUM_THREADS=2`, `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`.
- **Stale Temp Directory Reconciliation (`matching.management.commands.cleanup_matching_temp_files`):** Safely scans `MATCHING_QUERY_TEMP_ROOT` (`backend/private/matching-tmp/`), skips symlinks and paths outside validated root, and cleans `lf_query_dir_*` directories older than `MATCHING_TEMP_TTL_SECONDS` (`1800s`), supporting `--dry-run`.

---

## 3. Verification & Benchmark Results

All checks ran after final Phase 4.15 implementation edits against an isolated disposable PostgreSQL 16 container (`lfm-disposable-pg16`, port `55444`, database `matchmaker_test`), leaving the persistent development database (`55432`) and unrelated containers untouched:

### Automated Test & Runtime Checks
- `.venv` pip check: `No broken requirements found.`
- `.venv-ai` pip check: `No broken requirements found.`
- `.venv` ML-free Django startup check: `ML_MODULES_IN_CORE_STARTUP: []` (verified clean)
- `manage.py check`: `System check identified no issues (0 silenced).`
- `manage.py makemigrations --check --dry-run`: `No changes detected`
- `.venv-ai` `manage.py cleanup_matching_temp_files --dry-run`: `eligible_stale_dirs: 0`, `error_codes: []`
- **Django Backend Suite (`.venv`):** `301 / 301` passed in `100.749s` (`296` existing + `5` in `matching.test_api_django`: auth/CSRF/HTTP-method/media-type/fail-closed `503`, validation/streaming `413`/`400` + `0o700`/`0o600` spool check, owner-scoped report privacy + concurrency unpublish race + `POST /api/v1/owner/claims/` flow, per-account/IP throttling & XFF spoof resistance, and `TransactionTestCase` concurrency `429` + slot release + `cleanup_matching_temp_files`).
- **Dataset Suite (`.venv`):** `15 / 15` passed in `0.974s`.
- **AI/ML Suite (`.venv-ai`):** `43 / 43` passed in `81.654s` (`42` existing + `1` in `experiments.test_api_ml`: live PostgreSQL 16 + OpenCLIP `text`/`image`/`combined`/`lost_report_id` search, `/item-images/public/<rev>/<id>/` `200`, tamper/unpublish `404` exclusion, restricted org isolation, `24` pending personal photos, zero persistence).
- **Combined Total:** **`359 / 359`** passing tests across all suites (`0` failed, `0` skipped).
- **Host Resources Measured Post-Run:** `3,222 MiB` available RAM (`7,802 MiB` total), `6.1 GiB` available disk (`94%` used on `/`).

### End-to-End API Smoke Benchmark (`experiments/benchmark_api_smoke.py` on PG16 `55444`, 10 approved OpenCLIP items)

| Measurement | Result | Notes |
| --- | --- | --- |
| Cold API text call (`POST /api/v1/matching/search/`) | `226.47 ms` (`CaptureQueriesContext`: `0` queries) | Executed after embedding refresh preloaded shared encoder; warm requests captured `17` queries |
| Warm Text mode (`n=5`) | Median `229.85 ms`, Mean `241.48 ms`, p95/Max `278.98 ms` | `17` DB queries/request |
| Warm Image mode (`n=5`, multipart JPEG) | Median `233.74 ms`, Mean `235.51 ms`, p95/Max `244.34 ms` | `17` DB queries/request |
| Warm Combined mode (`n=5`, multipart text+JPEG) | Median `322.97 ms`, Mean `321.70 ms`, p95/Max `334.01 ms` | `17` DB queries/request |
| Throttled rejection (`429 search_rate_limited`) | `5.11 ms` | Rejected before decode/DB scan/CLIP inference |
| Peak process RSS | `946.21 MiB` | Within `8 GB` CPU-only laptop budget |
| Temp spool leftovers | `0` | Verified zero orphaned `lf_query_dir_*` entries |

---

## 4. Endpoint Verification Table

| Scenario | Verified Status & Behavior | Source Test |
| --- | --- | --- |
| `POST /api/v1/matching/search/` anonymous / inactive user | `403`, `Cache-Control: no-store, private` | `matching.test_api_django` |
| Missing or invalid `X-CSRFToken` on `POST` | `403` before view inference | `matching.test_api_django` |
| Unsupported HTTP method (`GET` etc.) | `405` | `matching.test_api_django` |
| Unsupported `Content-Type` (`text/plain`) | `415 unsupported_media_type` | `matching.test_api_django` |
| Production `DEBUG=0` w/ provisional policy or single-process limits | `503 matching_unavailable` (fail-closed) | `matching.test_api_django` |
| Core `.venv` missing ML dependencies | `503 matching_unavailable` (clean startup) | `matching.test_api_django` |
| Unexpected fields (`threshold`, `weights`, `model_code`), mode=`auto`, >512 chars, SVG, empty, 2 files | `400` (`invalid_query`, `unsupported_mode`, `invalid_image`) | `matching.test_api_django` |
| Multipart `Content-Length > 8.25 MiB` or streamed upload `> 8 MiB` | `413 upload_too_large`; `0` `/tmp` spill; `0o700`/`0o600` spool deleted | `matching.test_api_django` |
| Cross-user / missing / restricted `lost_report_id` | Uniform `404 lost_report_not_found`; closed report `400 invalid_scope` | `matching.test_api_django`, `experiments.test_api_ml` |
| Real OpenCLIP `text` / `image` / `combined` / `lost_report_id` match | `200 matched`, `1-3` items, valid `/item-images/public/<rev>/<id>/` (`200`), zero scores/tokens, zero DB persistence | `experiments.test_api_ml` |
| Concurrent unpublish / tamper during/after ranking | Unpublished/tampered item excluded (`no_match` / `404` preview) | `matching.test_api_django`, `experiments.test_api_ml` |
| Below-threshold / non-matching query | `200` `status: "no_match"`, `"No close match."`, `results: []` | `matching.test_api_django`, `experiments.test_api_ml` |
| Matched result handed to existing claim creation | `POST /api/v1/owner/claims/` succeeds (`201`), requires human verification | `matching.test_api_django` |
| Quota (`5/min/account` or IP) & XFF spoof | `429 search_rate_limited` + `Retry-After`; XFF ignored when `MATCHING_TRUSTED_PROXY_COUNT=0` | `matching.test_api_django` |
| Concurrent slot overflow (`1` slot, `0.0s` queue) & exception release | Second thread gets `429 inference_capacity_exceeded` + slot cleanly freed after error | `matching.test_api_django` |

---

## 5. Owner Confirmations & Production Prerequisites

1. **Operational Policy Confirmation (`docs/DECISIONS.md` / `TD-038`, Approved `2026-12-21`):** `MATCHING_MAX_QUERY_TEXT_CHARS=512`, `MATCHING_MAX_UPLOAD_BYTES=8 MiB`, `MATCHING_MAX_MULTIPART_BYTES=8.25 MiB`, `MATCHING_RATE_LIMIT_PER_ACCOUNT=5/60s`, `MATCHING_RATE_LIMIT_PER_IP=20/60s`, `MATCHING_MAX_CONCURRENT_INFERENCE=1` (`0.0s` immediate rejection), `MATCHING_REQUEST_DEADLINE_SECONDS=30.0s`, and `MATCHING_TEMP_TTL_SECONDS=1800s` are approved by the project owner for local MVP and controlled pilot testing.
2. **Dataset Ownership/Privacy Confirmation (`docs/DECISIONS.md` / `TD-039`, Approved `2026-12-21`):** All `24` privacy-safe personal photograph derivatives (`15` calibration, `9` held-out with held-out isolation preserved) are approved for local evaluation (`7` quarantined external images remain excluded; personal photos remain uncommitted/gitignored).
3. **Production Deployment Prerequisites (`DEBUG=0`, Fail-Closed Preserved):**
   - Complete Phase 4.16 final evaluation and owner-approved non-provisional threshold freeze (`is_provisional=false`).
   - Replace single-process in-memory throttling/concurrency checks with shared Redis/distributed limiters before enabling `MATCHING_ALLOW_SINGLE_PROCESS_LIMITS` or scaling workers.
   - Configure upstream proxy body size (`client_max_body_size 9m`), request timeout (`>= 30s`), trusted proxy headers if proxied (`MATCHING_TRUSTED_PROXY_COUNT`), and periodic `manage.py cleanup_matching_temp_files` cron/systemd timer.
