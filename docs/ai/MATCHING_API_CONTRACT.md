# Matching API Contract (v1 — Phase 4.15)

**Base Prefix:** `/api/v1/`
**Search Endpoint:** `POST /api/v1/matching/search/`
**Runtime Status:** Provisional Pilot Policy (`thresholds_v4_14.json`, `is_provisional = true`, `requires_staff_verification = true`, `threshold_calibrated = false`)

---

## 1. Authentication, Session, CSRF & Caching

- **Authentication:** Requires an active authenticated Django session (`IsAuthenticated` + active `User` verified in DB). Anonymous or inactive accounts receive HTTP **`403`** cleanly before image decoding or model loading. **No anonymous search**, **no GET search**, and **no JWT tokens** are used.
- **CSRF Enforcement:** All `POST` requests enforce Django `CsrfViewMiddleware` + DRF `SessionAuthentication`. Obtain a masked CSRF token via `GET /api/v1/csrf/` and send both the `sessionid` + `csrftoken` cookies and `X-CSRFToken: <token>` header. Missing or invalid tokens receive HTTP **`403`**.
- **Caching:** All search responses set `Cache-Control: no-store, private`, `Pragma: no-cache`, and `X-Content-Type-Options: nosniff`.
- **Supported Methods & Content Types:** Only `POST` (`OPTIONS` preflight); `GET`/`PUT`/`DELETE` return **`405`**. Accepts `application/json` (for `text` or `lost_report_id` queries) or `multipart/form-data` (for `image` or `combined` queries). Other media types return **`415 unsupported_media_type`**.

---

## 2. Operational Limits & Provisional Environment Controls

| Control Setting | Dev / Pilot Default | Enforcement Scope & Behavior | Owner Sign-off Status |
| --- | --- | --- | --- |
| `MATCHING_MAX_QUERY_TEXT_CHARS` | `512` chars | Enforced on ad hoc `query_text`; NFC + Malayalam combining marks preserved | **Approved for local MVP/pilot (`TD-038`)** |
| `MATCHING_MAX_UPLOAD_BYTES` | `8 MiB` (`8,388,608 B`) | Enforced while streaming inside `BoundedPrivateUploadHandler` (`413 upload_too_large`) | **Approved for local MVP/pilot (`TD-038`)** |
| `MATCHING_MAX_MULTIPART_BYTES` | `8.25 MiB` (`8,650,752 B`) | Enforced via `Content-Length` pre-check in middleware & view (`413 upload_too_large`) | **Approved for local MVP/pilot (`TD-038`)** |
| Max images / format / resolution | `1` file; JPEG or PNG; `<= 12M` px; `<= 6,000 px` edge; single-frame | Rejects SVG, GIF, WebP, archives, URLs, paths, multi-frame, corrupt bytes (`400 invalid_image`) | Mirrors approved Phase 3 image limits |
| `MATCHING_RATE_LIMIT_PER_ACCOUNT` | `5` / `60s` (`MATCHING_RATE_LIMIT_WINDOW_SECONDS`) | Keyed on authenticated `user.pk` before DB scope, decode, or inference (`429 search_rate_limited`, `Retry-After`) | **Approved for local MVP/pilot (`TD-038`)** |
| `MATCHING_RATE_LIMIT_PER_IP` | `20` / `60s` | Keyed on `REMOTE_ADDR` (`MATCHING_TRUSTED_PROXY_COUNT=0`; ignores untrusted `X-Forwarded-For`) | **Approved for local MVP/pilot (`TD-038`)** |
| `MATCHING_MAX_CONCURRENT_INFERENCE` / Queue | `1` concurrent / `0.0s` queue wait (immediate `429`) | Rejects overflow immediately (`429 inference_capacity_exceeded`, `Retry-After`) instead of holding worker RAM queues | **Approved for local MVP/pilot (`TD-038`)** |
| `MATCHING_REQUEST_DEADLINE_SECONDS` | `30.0s` | Request deadline guard (< 30-min spool TTL); Python thread timeout cannot kill active C++ op mid-call | **Approved for local MVP/pilot (`TD-038`)** |
| `MATCHING_TEMP_TTL_SECONDS` | `1800s` (`30 min`) | `cleanup_matching_temp_files` cleans orphaned `lf_query_dir_*` past TTL | **Approved for local MVP/pilot (`TD-038`)** |
| `MATCHING_ALLOW_PROVISIONAL_POLICY` | `1` in `DEBUG`, `0` otherwise | Production (`DEBUG=0`) refuses provisional thresholds (`503 matching_unavailable`) until final freeze | Enforced fail-closed |
| `MATCHING_ALLOW_SINGLE_PROCESS_LIMITS` | `1` in `DEBUG`, `0` otherwise | Production (`DEBUG=0`) refuses single-worker in-memory limits (`503 matching_unavailable`) | Enforced fail-closed |

> **Deployment Proxy Requirement:** Any reverse proxy (Nginx/Caddy/ALB) placed in front of Django must enforce a hard body limit (e.g., `client_max_body_size 9m;`), pass accurate client IP via trusted proxy headers only if `MATCHING_TRUSTED_PROXY_COUNT > 0`, and use request timeouts matching `MATCHING_REQUEST_DEADLINE_SECONDS`.

---

## 3. Request Contract (`POST /api/v1/matching/search/`)

Strict allowlisted fields only (any unexpected field—e.g. `threshold`, `weights`, `model_code`, `embeddings`, `organization_id`, `user_id`, `status`—returns **`400 invalid_query`**):

| Field | Type | Required / Rules |
| --- | --- | --- |
| `mode` | string (`"text"`, `"image"`, `"combined"`) | **Required.** Explicit mode (`"auto"` rejected with `400 unsupported_mode`). |
| `query_text` | string (<= `512` chars) | Required for ad hoc `text` and `combined`. Forbidden in `image` or when `lost_report_id` is sent. |
| `query_image` | multipart JPEG/PNG file | Required for ad hoc `image` and `combined` (`multipart/form-data`, 1 file max). Forbidden in `text`, in JSON, or when `lost_report_id` is sent. |
| `lost_report_id` | UUID string | Optional owner open `LostReport` UUID. Derives text and/or first active owner photo cleanly; cannot be combined with ad hoc `query_text` or `query_image` (`400 invalid_query`). |
| `location_ids` | list of UUID strings (or repeated multipart keys / JSON array string in `multipart/form-data`) | **Required** for ad hoc searches (non-empty); optional for `lost_report_id` (defaults to report's still-eligible linked locations; widening requires `expanded: true`). |
| `category_id` | UUID string or `null` | Optional active category filter (never inferred as mandatory from text). |
| `found_from`, `found_until` | `YYYY-MM-DD` string or `null` | Optional inclusive `FoundItem.found_on` bounds (`<= today`, `found_from <= found_until`). Widening a report's dates requires `expanded: true`. |
| `include_unknown_dates` | boolean or `null` | Defaults to `true` when both dates omitted, `false` when any date bound is active. Strictly JSON boolean (or `"true"`/`"false"` in multipart). |
| `expanded` | boolean (default `false`) | Must be explicitly `true` to search locations/dates outside the referenced `lost_report_id`'s base scope. |

---

## 4. Response Schemas (Strict Allowlist — HTTP 200 OK)

### Matched Response (`status: "matched"`, 1–3 distinct eligible items)
```json
{
  "status": "matched",
  "mode": "text",
  "message": null,
  "result_count": 1,
  "results": [
    {
      "item_id": "22222222-2222-4222-8222-222222222222",
      "description_en": "Black wireless earbuds",
      "description_ml": "കറുത്ത ഇയർബഡ്സ്",
      "category": {
        "public_id": "33333333-3333-4333-8333-333333333333",
        "name_en": "Electronics",
        "name_ml": "ഇലക്ട്രോണിക്സ്"
      },
      "location": {
        "label": "Campus Main Desk"
      },
      "previews": [
        "/item-images/public/44444444-4444-4444-8444-444444444444/55555555-5555-4555-8555-555555555555/"
      ]
    }
  ],
  "effective_filters": {
    "location_ids": ["11111111-1111-4111-8111-111111111111"],
    "category_id": null,
    "found_from": null,
    "found_until": null,
    "include_unknown_dates": true,
    "expanded": false,
    "report_id": null
  },
  "notices": [],
  "requires_staff_verification": true,
  "threshold_calibrated": false,
  "policy_version": "4.14.0"
}
```

### Explicit No-Match Response (`status: "no_match"`, HTTP 200 OK)
```json
{
  "status": "no_match",
  "mode": "text",
  "message": "No close match.",
  "result_count": 0,
  "results": [],
  "effective_filters": {
    "location_ids": ["11111111-1111-4111-8111-111111111111"],
    "category_id": null,
    "found_from": null,
    "found_until": null,
    "include_unknown_dates": true,
    "expanded": false,
    "report_id": null
  },
  "notices": [],
  "requires_staff_verification": true,
  "threshold_calibrated": false,
  "policy_version": "4.14.0"
}
```

**Excluded from all responses & logs:** Raw scores, normalized scores, fusion breakdowns, embedding vectors, internal PKs, storage paths, original photos, private `preview_token`s, private intake notes/serial numbers, and raw query text.

---

## 5. Error Codes & HTTP Status Reference

All errors follow `{"detail": "<generic safe message>", "code": "<stable_code>"}` with `Cache-Control: no-store, private`:

| HTTP Status | `code` Values | Trigger |
| --- | --- | --- |
| `400` | `unsupported_mode`, `invalid_query`, `invalid_image`, `invalid_scope` | Unknown/unexpected field, bad mode, >512 chars, non-JPEG/PNG, SVG, multi-image, source mixing, bad location/date/closed report |
| `403` | *(DRF auth/CSRF)*, `authentication_required`, `account_inactive` | Unauthenticated user, inactive account, missing or invalid `X-CSRFToken` |
| `404` | `lost_report_not_found` | Nonexistent or non-owned `lost_report_id` (uniformly masks private existence) |
| `405` | *(DRF method check)* | `GET`, `PUT`, `PATCH`, `DELETE` requests |
| `413` | `upload_too_large` | File > `8 MiB` or total multipart > `8.25 MiB` (checked via `Content-Length` and chunk streaming) |
| `415` | `unsupported_media_type` | `Content-Type` other than `application/json` or `multipart/form-data` |
| `429` | `search_rate_limited`, `inference_capacity_exceeded` | Quota (`5/min/account` or IP) or concurrency slot (`1`) exceeded; sets `Retry-After` |
| `503` | `matching_unavailable` | Feature disabled, provisional policy in production, single-process limits disallowed in production, missing ML runtime (`.venv`), or corrupt/incompatible threshold/model artifact |
| `500` | `internal_error` | Unexpected internal error (generic response only; zero tracebacks) |

---

## 6. Safe Preview URLs & Existing Claim Workflow

- Each returned `previews[i]` points to `/item-images/public/<publication_revision>/<image_public_id>/`, which re-verifies `public_images()` and active revision at download time (`404` once unpublished or revoked; bytes already downloaded cannot be recalled).
- Results **never** auto-create or auto-approve claims. If an owner identifies their item in `results`, the React client should navigate to existing **`POST /api/v1/owner/claims/`** with `{"found_item": "<item_id>", "lost_report": "<lost_report_id_optional>"}` followed by independent human evidence verification.

---

## 7. Local Startup & Reproducible `curl` Examples

Start the matching-enabled single-worker development server using `.venv-ai`:
```bash
bash experiments/start_matching_backend.sh
```
Check CSRF cookie + token using placeholders (`<COOKIE_JAR>`):
```bash
curl -s -c "<COOKIE_JAR>" -b "<COOKIE_JAR>" http://127.0.0.1:8002/api/v1/csrf/
```

1. **Authenticated Text Search:**
```bash
curl -i -b "<COOKIE_JAR>" -X POST http://127.0.0.1:8002/api/v1/matching/search/ \
  -H "Content-Type: application/json" \
  -H "X-CSRFToken: <CSRF_TOKEN>" \
  -d '{"mode":"text","query_text":"Black wireless earbuds കറുത്ത","location_ids":["<LOCATION_UUID>"]}'
```
2. **Authenticated Image Search:**
```bash
curl -i -b "<COOKIE_JAR>" -X POST http://127.0.0.1:8002/api/v1/matching/search/ \
  -H "X-CSRFToken: <CSRF_TOKEN>" \
  -F "mode=image" \
  -F "location_ids=<LOCATION_UUID>" \
  -F "query_image=@./sample.png;type=image/png"
```
3. **Authenticated Combined Search:**
```bash
curl -i -b "<COOKIE_JAR>" -X POST http://127.0.0.1:8002/api/v1/matching/search/ \
  -H "X-CSRFToken: <CSRF_TOKEN>" \
  -F "mode=combined" \
  -F "query_text=Brown leather wallet" \
  -F "location_ids=<LOCATION_UUID>" \
  -F "query_image=@./wallet.jpg;type=image/jpeg"
```
4. **Authorized Saved-Report Search:**
```bash
curl -i -b "<COOKIE_JAR>" -X POST http://127.0.0.1:8002/api/v1/matching/search/ \
  -H "Content-Type: application/json" \
  -H "X-CSRFToken: <CSRF_TOKEN>" \
  -d '{"mode":"combined","lost_report_id":"<LOST_REPORT_UUID>"}'
```
5. **Valid No-Match Search (`200 OK`, `"No close match."`):**
```bash
curl -i -b "<COOKIE_JAR>" -X POST http://127.0.0.1:8002/api/v1/matching/search/ \
  -H "Content-Type: application/json" \
  -H "X-CSRFToken: <CSRF_TOKEN>" \
  -d '{"mode":"text","query_text":"silver macbook charger","location_ids":["<LOCATION_UUID>"]}'
```
6. **Invalid Upload (`400 invalid_image` — SVG rejected):**
```bash
curl -i -b "<COOKIE_JAR>" -X POST http://127.0.0.1:8002/api/v1/matching/search/ \
  -H "X-CSRFToken: <CSRF_TOKEN>" \
  -F "mode=image" \
  -F "location_ids=<LOCATION_UUID>" \
  -F "query_image=@./bad.svg;type=image/svg+xml"
```
7. **Throttled Request (6th request within 60s -> `429 search_rate_limited` + `Retry-After`):**
```bash
for i in $(seq 1 6); do
  curl -s -o /dev/null -w "req=$i status=%{http_code}\n" -b "<COOKIE_JAR>" \
    -X POST http://127.0.0.1:8002/api/v1/matching/search/ \
    -H "Content-Type: application/json" \
    -H "X-CSRFToken: <CSRF_TOKEN>" \
    -d '{"mode":"text","query_text":"wallet","location_ids":["<LOCATION_UUID>"]}'
done
```

## Phase 4.18 review

Phase 4.18 confirms runtime v4.14.0 by default and explicit frozen v4.16.0 selection via MATCHING_THRESHOLD_CONFIG_PATH for the evaluated pilot. Deadline overruns return 503 with inference_capacity_exceeded even after native inference completes; the slot is held through inference. Actual and dry-run cleanup skip active local directory leases. The local launcher refuses DEBUG=0. See [final review](PHASE_4_18_FINAL_AI_READINESS_REVIEW.md).
