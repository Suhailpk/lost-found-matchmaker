# Phase 5.3 — Responsive Layouts, Navigation and Public Landing Page Report

## 1. Milestone Summary

- **Phase:** `5.3 — Responsive Layouts, Navigation and Public Landing Page`
- **Branch:** `feature/frontend-development` (from Phase 5.2 baseline `7aae002b6577a2440c5d08e730dee079d0b51035`)
- **Status / Verdict:** **`READY WITH DOCUMENTED LIMITATIONS`** (React Router v7 nested layout architecture, fail-closed auth/capability contract, `PublicShell`, `OwnerShell`, `StaffShell`, complete `matchmaker.` Stitch public landing page, Vite `/item-images` proxy verified against real Django permissions, dev-only previews/diagnostics excluded from production builds, 30 frontend tests + 374 backend/dataset/AI tests passing, and zero horizontal overflow across `320px–1600px`; authentication/role APIs belong to Phase 5.4 and original Stitch photography rights remain unconfirmed pending owner review).

---

## 2. Routing Architecture & Dependency Review

- **Installed Package:** `react-router-dom@7.18.8` (`MIT` license, `engines.node >= 20.0.0`, `react >= 18`, zero security advisories in `npm audit`).
- **Structure ([AppRoutes.tsx](../../frontend/src/routing/AppRoutes.tsx), [routeConfig.ts](../../frontend/src/routing/routeConfig.ts)):**
  - Single unified SPA route tree across desktop and mobile (`22` canonical route templates matching [ROUTE_MAP.md](ROUTE_MAP.md)):
    - Public/Guest: `/`, `/sign-in`.
    - Owner/Account (`OwnerShell` + `ProtectedRoute`): `/account`, `/owner`, `/owner/reports/new`, `/owner/reports`, `/owner/reports/:reportId`, `/search`, `/search/match/:itemId`, `/owner/claims`, `/owner/claims/new`, `/owner/claims/:claimId`, `/owner/handover/:handoverId`, `/owner/recovery`.
    - Staff (`StaffShell` + explicit `:orgId` UUID validation + `ProtectedRoute`): `/staff/:orgId`, `/staff/:orgId/inventory`, `/staff/:orgId/inventory/new`, `/staff/:orgId/inventory/:itemId`, `/staff/:orgId/claims`, `/staff/:orgId/claims/:claimId`, `/staff/:orgId/handovers`, `/staff/:orgId/handovers/:handoverId/release` (plus `/staff` missing-org gate).
    - Error/404 handling: [RouteErrorBoundary.tsx](../../frontend/src/routing/RouteErrorBoundary.tsx) and `*` [NotFoundPage.tsx](../../frontend/src/pages/NotFoundPage.tsx).
  - Accessibility lifecycle ([RouteEffects.tsx](../../frontend/src/routing/RouteEffects.tsx)): updates `document.title`, announces client-side navigation in a polite `aria-live` region, and manages scroll/hash restoration.

---

## 3. Fail-Closed Auth & Capability Contract

Implemented in [sessionContract.ts](../../frontend/src/auth/sessionContract.ts) and [ProtectedRoute.tsx](../../frontend/src/routing/ProtectedRoute.tsx):

- **States represented:** `unknown`, `guest`, `authenticated_unresolved` (`/api/health/` `signed_in: true` without verified user/capabilities), `authenticated` (verified identity + explicit `organizations`), and `unavailable`.
- **Fail-closed guarantees:**
  - `GET /api/health/` proves database readiness and basic session cookie presence only—it **never** grants `/owner` or `/staff/:orgId` access (`evaluateRouteAccess` returns `"forbidden"` for `"authenticated_unresolved"`).
  - Staff routes validate canonical UUID syntax (`isValidUuid`) and verified organization capability membership; invalid or unauthorized `:orgId` routes fail closed cleanly.
  - Zero fake credentials, role flags, or client storage authentication shortcuts exist. Phase 5.4 remains the approved milestone for Django auth/capability endpoints (`FE-G01` / `AUTH-001`).

---

## 4. Public Landing Page & Stitch Visual Comparison

Implemented [PublicLandingPage.tsx](../../frontend/src/pages/PublicLandingPage.tsx) and [PublicShell.tsx](../../frontend/src/layouts/PublicShell.tsx) aligned directly with `public_landing_desktop` and `public_landing_mobile`:

- **Composition & Identity:** `72px` desktop / `60px` mobile Warm Canvas sticky header with `BrandMark`, desktop section links (`How it works`, `Search modes`, `Trust & privacy`), mobile `Drawer` menu (with Escape + trigger focus restoration), asymmetrical 12-column hero (`"Lost something? Let's find it together."`), multilingual search card (`e.g. Brass wristwatch with olive strap, or കറുത്ത വാലറ്റ്` redirecting safely to `/sign-in?next=%2Fsearch` **without passing search text in URL query strings**), 3 recovery workflow steps (`STEP 01`–`03`), 3 search mode cards, Muted Sage (`#DCE4D7`) Trust & Privacy banner, and public footer.
- **Offline Independence & Content Honesty:** Renders completely cleanly even if Django (`8002`) is offline, fabricates zero recovery counts, match percentages, or testimonials.
- **Visual Comparison Notes & Image Provenance (`Section 8`):**
  - Audited all `99` PNG files in `frontend/.stitch-reference/stitch_lost_found_matchmaker_ui_ux/` (`9` unique SHA-256 hashes). `public_landing_desktop/images/image_1.png` (`1200×896` RGB PNG, SHA-256 prefix `c1332973b5ca`, `1,530,216` bytes, `APP1` metadata) depicts a leather wallet, watch, glasses, and green water bottle bearing `"KEEGO"` third-party branding, with no license or photographer attribution metadata.
  - Because upstream stock/AI licensing is unconfirmed (`KNOWN_ISSUES.md`), `image_1.png` was **not** copied into committed assets. Instead, the hero frame uses an original bespoke archival vector still-life illustration ([ArchiveStillLifeFigure.tsx](../../frontend/src/components/brand/ArchiveStillLifeFigure.tsx)) matching the exact four belongings, palette, lighting, `4:3` ratio, and `"CURATED ARCHIVE"` / `"Every lost thing deserves a way home."` caption without external copyright risk or layout shift.

---

## 5. Responsive Shells (`OwnerShell` & `StaffShell`) & Dev Isolation

- **`OwnerShell`** ([OwnerShell.tsx](../../frontend/src/layouts/OwnerShell.tsx)): `72px` desktop header (`Overview`, `AI Search`, `My Reports`, `Claims`, `Report lost item`), `60px` mobile header + Drawer + fixed `64px` 4-item bottom nav (`Home`, `Search`, `Reports`, `Account`) with `env(safe-area-inset-bottom)` and scroll padding.
- **`StaffShell`** ([StaffShell.tsx](../../frontend/src/layouts/StaffShell.tsx)): `260px` left archive sidebar (brand mark, explicit organization context, 5 routes including `Handover Tasks`) + `64px` desktop header; below `1024px`, adapts cleanly into a `60px` compact header + Drawer + fixed `64px` 4-item bottom nav (`Desk`, `Catalog`, `Intake`, `Claims`).
- **Legacy `style.css` Removal & Dev Isolation:** Removed `frontend/src/style.css` cleanly and gated dev-only routes inside `import.meta.env.DEV` ternaries in `AppRoutes.tsx` and `main.tsx` (`/?gallery=1`, `/__dev/diagnostics`, `/__dev/preview/owner`, `/__dev/preview/staff`). Production `vite build` omits all dev modules (`DEV_TOOLS_EXCLUDED_FROM_PROD_BUNDLE`).

---

## 6. Vite `/item-images` Proxy Verification

Updated [vite.config.ts](../../frontend/vite.config.ts) to proxy `/item-images` -> `http://127.0.0.1:8002` alongside `/api`, `/admin`, and `/static`, then tested live through `http://127.0.0.1:5174` against an isolated Django server + disposable PostgreSQL 16 (`55444`) and temporary private media root:

| Check via `http://127.0.0.1:5174` | Observed Result |
| --- | --- |
| `GET /item-images/public/<revision>/<photo>/` (guest, published) | `200 image/jpeg`, `633` bytes, `Cache-Control: max-age=0, no-cache, no-store, must-revalidate, private` |
| `GET /item-images/found/<org>/<photo>/original/` & `/item-images/lost/<id>/original/` (guest) | `404` / `404` (private originals never exposed) |
| Cross-role isolation via session cookies (`owner` requesting found original; `staff` requesting lost original) | `404` / `404` |
| Scoped authorized session cookie forwarding (`staff` -> found original; `owner` -> lost original) | `200` / `200` (exact PNG byte parity) |
| `POST /api/v1/staff/<org>/images/<photo>/revoke/` followed by `GET /item-images/public/.../` | `204` -> subsequent proxy read immediately `404` |
| Missing random UUID `/item-images/public/<uuid>/<uuid>/` | `404` |

---

## 7. Verification Summary

- **Frontend Typecheck, Unit/A11y Tests & Prod Build (after final edits):**
  - `npm run typecheck`: **Passed (`0` errors)**.
  - `npm test` (`vitest run`): **6 test files, 30 tests passed (`0` failed, `0` skipped)**, including `8` new Phase 5.3 specs (`tests/routing-and-landing.test.tsx`) and `0` `axe-core` WCAG A/AA violations across landing, owner preview, and staff preview.
  - `npm run build`: **Passed** (`3.02s`, `dist/index.html` `1.01 kB`, `index-*.css` `58.52 kB`, `index-*.js` `324.32 kB`, `DEV_TOOLS_EXCLUDED_FROM_PROD_BUNDLE`).
  - `npm audit`: **`0` vulnerabilities**.
- **Live Browser Responsive Checks (`320`, `375`, `390`, `768`, `1024`, `1440`, `1600` px):**
  - `PublicLandingPage` (`320`–`1600px`), `OwnerShell` preview (`320`, `390`, `1440px`), and `StaffShell` preview (`320`, `390`, `1440px`) all passed with **`overflowCount = 0` and `bodyXAfterWheel = 0`** after compacting `< 420px` header pills/controls caught in `320x700` shell checks.
  - Ignored visual review screenshots saved locally under `frontend/.local-review/phase_5_3/` (`11` PNG captures).
- **Backend, Dataset & AI Regression (Fresh Disposable PG16 `55444`):**
  - `manage.py check` & `makemigrations --check --dry-run`: **Passed (`0` issues / no changes)**.
  - Django backend: **310 / 310 passed** (`67.137s`).
  - Dataset suite: **15 / 15 passed** (`0.928s`).
  - AI integration (`test_*ml.py`): **41 / 41 passed** (`95.913s`).
  - Pretrained model (`test_pretrained_model.py`): **8 / 8 passed** (`9.945s`).
  - Combined backend/dataset/AI total: **374 / 374 passed (`0` failed, `0` skipped)**; `pip check` clean on `.venv` & `.venv-ai`.
