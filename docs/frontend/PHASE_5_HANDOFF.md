# Phase 5 Frontend Handoff — Lost & Found Matchmaker

- **Handoff Target:** Phase 5 — Frontend Development & End-to-End Integration
- **Recommended Starting Branch:** `feature/frontend-development` (to be branched from integrated `develop` once explicitly authorized — **do not create or start without owner authorization**)
- **Integrated `develop` Baseline:** PR `#3` merge commit `96a3a16c1a2114ab04d5252d2d705f1aeaa67280` (plus post-merge verification record) integrating all Phase 3 domain APIs + Phase 4 AI matching APIs behind `/api/v1/` and `/item-images/`.

---

## 1. Verified Frontend Starting State (`frontend/`)

- **Current Code:** Single connection-check diagnostic page in [frontend/src/main.tsx](../../frontend/src/main.tsx) calling `GET /api/health/` (`status`, `signed_in`, manual retry button).
- **Installed Packages ([frontend/package.json](../../frontend/package.json)):** `react ^19.3.1`, `react-dom ^19.3.1`, `typescript ^5.9.3`, `vite ^7.3.8` (`tsc --noEmit && vite build` passes cleanly; `0` npm audit vulnerabilities across `71` dependencies).
- **Dev Server & Proxy ([frontend/vite.config.ts](../../frontend/vite.config.ts)):** Runs on `http://127.0.0.1:5174`, proxying `/api`, `/admin`, and `/static` -> `http://127.0.0.1:8002`. *(Note: `/item-images/` proxy must also be configured in Vite when rendering authenticated preview/private images during Phase 5 local dev!)*
- **Planned Stack Yet to Install/Configure:** Tailwind CSS, `shadcn/ui`, `Motion`, client-side router, and frontend unit/integration/E2E test tooling (no test or lint script is currently defined in `package.json`).

---

## 2. Backend API Inventory & Contract Boundaries

### 2.1 Authentication & CSRF Gap to Address First
- `GET /api/health/` (`AllowAny`) returns `{"database": "ready", "signed_in": <bool>}`.
- `GET /api/v1/csrf/` returns masked CSRF token and sets `csrftoken` cookie (`SessionAuthentication` + `CsrfViewMiddleware`).
- **Critical Gap (`PHASE_3_10_API_ADMIN.md`):** Phase 3/4 intentionally added **no sign-in, registration, logout, or `/me` JSON API endpoints** (`backend/accounts/` currently provides `User` model + Django admin only). Phase 5 must establish the approved session sign-in / registration / current-user API endpoints before browser login UIs can replace `/admin/` login.

### 2.2 Existing `/api/v1/` Routes
- **Organizations & Sites:** `/api/v1/organizations/`, `/api/v1/csrf/`, `/api/v1/organizations/<uuid>/manage/catalog|locations|memberships|assignments|audit/`
- **Owner Reports & Catalog:** `/api/v1/categories/`, `/api/v1/catalog/`, `/api/v1/catalog/<uuid>/`, `/api/v1/locations/intake/`, `/api/v1/locations/lost/`, `/api/v1/owner/organizations/<uuid>/found-reports/`, `/api/v1/owner/lost-reports/...` (reports, locations, images, open/close state)
- **Staff Intake, Publication & Custody:** `/api/v1/staff/<uuid>/assigned-locations|found-reports|items|images|publication-reviews|publication/...`
- **Claims, Verification & Handover:** `/api/v1/owner/claims/...`, `/api/v1/owner/pickups/`, `/api/v1/staff/<uuid>/claims/...` (verification start/approve/reject, evidence, schedule-pickup), `/api/v1/staff/<uuid>/pickups/<uuid>/<op>/`
- **AI Multimodal Search ([MATCHING_API_CONTRACT.md](../ai/MATCHING_API_CONTRACT.md)):**
  - `POST /api/v1/matching/search/`
  - Explicit `mode`: `"text"` (JSON `query_text` <= 512 chars), `"image"` (`multipart/form-data` single JPEG/PNG `query_image` <= 8 MiB / 8.25 MiB body), `"combined"` (both), or `lost_report_id` (derived from owner open report; cannot mix with ad hoc `query_text`/`query_image`).
  - Scope filters: `location_ids` (non-empty for ad hoc; explicit `expanded: true` required to widen saved report scope), optional `category_id`, `found_from`, `found_until`, `include_unknown_dates`.
  - Responses (`Cache-Control: no-store, private`): either `status: "matched"` (`<= 3` distinct `public_item_data`-safe results with `requires_staff_verification: true`, `threshold_calibrated: false`, `policy_version`) or `status: "no_match"` (`message: "No close match."`). Typed errors: `400`, `403`, `404`, `405`, `413`, `415`, `429` (with `Retry-After`), `503` (`matching_unavailable`).
- **Protected Image Routes:** `/item-images/public/<publication_revision>/<image_id>/`, `/item-images/lost/<image_id>/original/`, `/item-images/found/<org_id>/<image_id>/<variant>/`.

---

## 3. Required Phase 5 Work Areas & Strict Guardrails

### Planned Phase 5 Scope
1. Tailwind CSS, `shadcn/ui`, Motion setup, responsive design system, routing, and Vite `/item-images` proxy rule.
2. Session authentication UX (`login`, `register`, `logout`, current-user role/organization context) & transparent `X-CSRFToken` attachment.
3. Role-based navigation: Owner dashboard (lost reports, text/image/combined & saved-report matching with location/date/expansion filters, max-3 result cards + `"No close match."` state, claim submission & tracking, pickups) and Staff/Admin dashboard (found-item intake/transfer, photo preview/approval, publication review queue, claim evidence verification, pickup scheduling & handover completion).
4. Multilingual UI/placeholder support (English, Malayalam Unicode NFC, Manglish), explicit loading/rate-limit (`429 Retry-After`)/unavailable (`503`) states, WCAG accessibility, mobile responsiveness, component/integration tests, and browser E2E verification.

### Non-Negotiable Frontend Security & Product Constraints
- **Never** display raw embeddings, similarity scores, fake confidence percentages, internal PKs, storage paths, `preview_token`s, or private intake/claimant notes.
- **Never** store or cache owner query images or search history in `localStorage`/`IndexedDB`.
- **Never** bypass Django session auth or CSRF, invent client-side threshold overrides, imply visual similarity proves ownership, or auto-submit/auto-approve claims — every match card must clearly communicate `requires_staff_verification: true` and route claims through the existing human verification flow.
- When demonstrating AI locally in Phase 5, launch the backend via `.venv-ai` (`bash experiments/start_matching_backend.sh`), keeping core `.venv` startup ML-free.

## Phase 5.1 checkpoint

The owner authorized Phase 5.1 after PR #3 merged. The branch now derives from synchronized develop b08997d. Use [frontend architecture](FRONTEND_ARCHITECTURE.md), [Stitch audit](STITCH_DESIGN_AUDIT.md), [API integration matrix](API_INTEGRATION_MATRIX.md) and [implementation plan](FRONTEND_IMPLEMENTATION_PLAN.md) as the current Phase 5 reference. The historical handoff above remains evidence of the Phase 4 state. Next milestone requires authorization.
