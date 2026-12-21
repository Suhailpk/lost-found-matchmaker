# Phase 4.15 Learning Guide — Django REST API Integration

**Module Reference:** [backend/matching/api.py](../../backend/matching/api.py), [backend/matching/search_service.py](../../backend/matching/search_service.py), [backend/matching/upload_security.py](../../backend/matching/upload_security.py), [backend/matching/admission.py](../../backend/matching/admission.py), [cleanup_matching_temp_files.py](../../backend/matching/management/commands/cleanup_matching_temp_files.py)

---

## 1. Plain-English Explanation: Turning an Offline ML Engine Into a Safe Web Endpoint

Exposing an AI matcher on an HTTP endpoint introduces problems that never show up inside a Jupyter notebook:
1. **Multipart Spoofing & Pre-View Middleware:** If an attacker sends a 100 MB fake image to a Django endpoint, `CsrfViewMiddleware` can accidentally trigger Django's default `/tmp` file handler *before* the view even runs! That is why Phase 4.15 puts `MatchingUploadSecurityMiddleware` **ahead of `CsrfViewMiddleware`**, streaming uploads directly into isolated `0o700`/`0o600` directories under `backend/private/matching-tmp/` and aborting oversize streams mid-flight via `StopUpload`.
2. **Do Not Turn Crashes Into Fake `"No close match."`:** If the server runs inside core `.venv` without PyTorch, if `thresholds_v4_14.json` is provisional in production (`MATCHING_ALLOW_PROVISIONAL_POLICY=False`), or if the user hits a rate limit, silently returning `"No close match."` would lie to owners. Phase 4.15 maps each failure cleanly to `400`, `403`, `404`, `413`, `415`, `429`, `503`, or `500`.
3. **Never Trust Client Scores, IDs, or Headers:** Clients cannot send custom thresholds, fusion weights, candidate IDs, `organization_id`, filesystem paths, or spoofed `X-Forwarded-For` IPs (`MATCHING_TRUSTED_PROXY_COUNT=0` uses `REMOTE_ADDR`).
4. **Two Environments, Zero Bloat:** Core `.venv` (`105 MiB`) stays lightweight—all new API modules import cleanly without loading PyTorch or NumPy at Django startup, while `.venv-ai` runs `experiments/start_matching_backend.sh` when live AI matching is enabled.

---

## 2. Why Immediate Capacity Rejection Beats Deep Queuing on an 8 GB Laptop

With dual-core CPU OpenCLIP inference (`~185–370 ms` warm), stacking HTTP requests inside an in-memory waiting queue ties up WSGI worker threads, open sockets, and multipart upload buffers on our `7.8 GB` RAM laptop. Returning HTTP **`429 inference_capacity_exceeded` + `Retry-After: 2`** immediately when `MATCHING_MAX_CONCURRENT_INFERENCE=1` is occupied keeps memory flat and fails fast cleanly.

---

## 3. Security Walkthrough: What Happens Step-by-Step on `POST /api/v1/matching/search/`

1. **`MatchingUploadSecurityMiddleware`:** Rejects oversized `Content-Length > 8.25 MiB` (`413`), attaches `BoundedPrivateUploadHandler` into an isolated `0o700` dir (`lf_query_dir_*`, `0o600` `.part` files), caps `<= 1` `query_image` file, and deletes everything in `try/finally`.
2. **Session + CSRF (`CsrfViewMiddleware` + `IsAuthenticated`):** Rejects unauthenticated or missing/invalid `X-CSRFToken` requests (`403`).
3. **Strict Request Parsing (`_extract_search_request`):** Enforces explicit `mode in {"text", "image", "combined"}`, rejects unknown fields and source mixing (`lost_report_id` + ad hoc `query_text`/`query_image`).
4. **`search_service.py`:** Verifies provisional/production environment gates (`503`), consumes sliding-window `5/min/account` & `20/min/IP` buckets (`429`) *before* image pixel decoding or CLIP loading, validates `<= 512` chars & JPEG/PNG bounds, acquires the `1`-slot admission gate, runs `search_ranked()`, re-fetches `public_found_items()` + `public_images()` to block any sub-second unpublish race, projects allowlisted `public_item_data` (`previews` URLs only, zero scores/tokens), and emits `Cache-Control: no-store`.

---

## 4. Interview Q&A (10 Key Phase 4.15 Questions)

1. **Why did we need `MatchingUploadSecurityMiddleware` *before* `CsrfViewMiddleware`?**
   Django's `CsrfViewMiddleware._check_token()` reads `request.POST.get("csrfmiddlewaretoken")`, which calls `_load_post_and_files()` *before* the view function runs—bypassing view-level `upload_handlers` unless attached in middleware ahead of CSRF.
2. **Why record `handler.upload_error` and raise `StopUpload` instead of raising a custom exception inside `receive_data_chunk`?**
   Django wraps middleware calls in `convert_exception_to_response()`, which converts unhandled middleware exceptions into HTML `500`s. `StopUpload` is cleanly caught by `MultiPartParser` to halt reading without crashing, letting `APIView` return JSON `413` only after CSRF passes!
3. **Why return `404` instead of `403` for a cross-user `lost_report_id`?**
   Returning `403` on someone else's UUID confirms that a private lost report exists at that ID; uniform `404` (`own_lost_reports(actor)`) hides resource existence consistently with Phase 3.
4. **How do you prevent client-side abuse of thresholds or weights?**
   `MatchingSearchView` validates against a frozen field allowlist (`_ALLOWED_REQUEST_FIELDS`), ignoring/rejecting any client `threshold`, `weights`, `model_code`, or `embeddings` with `400`, while loading versioned `thresholds_v4_14.json` server-side.
5. **What protects production deployments from accidentally serving `thresholds_v4_14.json` (`is_provisional=true`)?**
   `MATCHING_ALLOW_PROVISIONAL_POLICY` defaults to `False` whenever `DJANGO_DEBUG=0`, causing `load_threshold_policy(require_final_frozen=True)` to fail with `503 matching_unavailable` instead of falling back to hardcoded thresholds.
6. **Why reject `MATCHING_ALLOW_SINGLE_PROCESS_LIMITS=False` in production (`DEBUG=0`)?**
   In-memory Python locks/deques cannot enforce rate limits or CPU concurrency across multiple Gunicorn/uWSGI workers or hosts; failing closed prevents unsafe production rollout until a shared backend is wired.
7. **How does the API stay lightweight in `.venv` while running full OpenCLIP in `.venv-ai`?**
   API views/services import no NumPy/PyTorch/scikit-learn at startup; lazy imports raise `MissingMLDependencyError` -> HTTP `503 matching_unavailable` in `.venv`, while non-AI routes (`/api/health/`, `/api/v1/catalog/`) keep working `200 OK`.
8. **Can an ad hoc search query create a `LostReport`, `ItemImage`, or `AuditLog` entry?**
   No. Ad hoc queries are read-only, never persisted to PostgreSQL or `AuditLog`, and response headers enforce `Cache-Control: no-store`.
9. **What happens if the server crashes mid-upload (`SIGKILL`)?**
   `finally` blocks cannot run after `SIGKILL`, so `manage.py cleanup_matching_temp_files` (run at startup in `start_matching_backend.sh` or via cron) safely removes abandoned `lf_query_dir_*` past `1800s` TTL without deleting active leases or symlinks.
10. **How does a matched suggestion lead to item recovery?**
    The frontend takes `results[i].item_id` (`FoundItem.public_id`) and initiates existing **`POST /api/v1/owner/claims/`**, where independent eligibility checks, evidence collection, and staff verification govern handover.
