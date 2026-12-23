# Phase 5.6 Explanation — How Multimodal AI Search Connects Frontend to Django & OpenCLIP

## 1. Two Ways Requests Leave the Browser (`JSON` vs. `FormData`)

When you search on `/search`, [matchingApi.ts](../../frontend/src/api/matchingApi.ts) selects the safest request format allowed by the backend contract:

- **Text-only search & Saved-report search** send compact `JSON` (`Content-Type: application/json`) containing only allowlisted fields (`mode`, `query_text`, or `lost_report_id`) plus active filter constraints (`location_ids`, optional `category_id`, `found_from`, `found_until`, `include_unknown_dates`, `expanded`).
- **Photo-only search & Combined hybrid search** send `multipart/form-data` (`FormData`) carrying the transient `query_image` file alongside repeated `location_ids` keys and string booleans (`"true"`/`"false"`). Both paths always acquire a fresh CSRF token first (`GET /api/v1/auth/csrf/`), attach `X-CSRFToken`, enforce `credentials: "same-origin"`, and set `cache: "no-store"`.

## 2. Keeping Searches Private (No Web Storage, No Leaked URLs, Clean Cancellation)

- Uploaded photos stay strictly in React component memory as a transient `File` object and are displayed via a temporary `blob:` preview URL automatically revoked (`URL.revokeObjectURL`) when replaced, cleared, or when leaving `/search`.
- The browser address bar only records harmless mode/report markers (`/search?mode=text`, `/search?mode=image`, `/search?mode=combined`, or `/search?source=report&report=<uuid>`) — never query text, uploaded images, private hints, or user details.
- Every search submission creates an `AbortController` paired with a monotonically increasing request counter (`requestGenRef`), so clicking **Cancel wait** or firing a newer search ignores stale slow responses rather than flashing outdated results. (Note: cancelling the browser fetch cleanly drops the wait cleanly, while the backend finishes any already-running native OpenCLIP step inside its single-slot server guard.)

## 3. Honest Results, Exact `"No close match."` & Human Verification

- Even when the AI engine scores candidates numerically behind the scenes using our pinned Phase 4.8/4.14 OpenCLIP + TF-IDF calibration thresholds, the frontend intentionally hides similarity percentages and raw distances: ranking is only a candidate-shortlisting aid (`<= 3` items), never proof of ownership. Every match clearly displays `"Items listed below require staff ownership verification."`
- When no eligible catalog item passes the threshold—or an upload fails MIME/size/pixel bounds or the `5/min/account` rate limit fires—the UI renders the exact calm `"No close match."` state or actionable HTTP status notice (`400/403/404/413/415/429/503`) without inventing fallback cards.

## 4. Why Demo Seed Data Uses Synthetic Illustrations

During local development, the database starts empty without categories or locations. Instead of reusing private personal or evaluation photos, `seed_local_demo_data` generates 6 clean, rights-safe Pillow studio illustrations under a fictional `Demo Campus Archive` organization (`--confirm-local-demo` + `DEBUG=1` required), runs real OpenCLIP encoding via `.venv-ai`, and leaves the persistent local database untouched unless explicitly invoked by the developer.
