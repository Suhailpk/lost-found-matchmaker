# Phase 5.5 — Owner Dashboard and Lost-Item Reporting

**Verdict — READY WITH DOCUMENTED LIMITATIONS.** Authenticated owner dashboard, lost-item report creation, multi-step draft recovery, bilingual report management, private reference image handling, and report lifecycle transitions (`open`, `withdraw`, `resolve`) are implemented and verified. Found-item reporting remains excluded without an approved design, and Phase 5.6+ features (AI search, match detail, full claim submission/details, handover scheduling) remain planned placeholders.

## Localhost Account Warning Investigation

- Observed the previous localhost warning (`"The account service is unreachable. You can retry when the backend is available."`) reproduced cleanly in `task-3787` logs: Vite on `127.0.0.1:5174` was running alone while `lost-found-matchmaker-db-1` had exited and Django (`127.0.0.1:8002`) was stopped, causing Vite proxy requests to `/api/v1/auth/me/` to return `ECONNREFUSED 127.0.0.1:8002` (HTTP 500).
- Also verified that running `curl` inside shells configured with `HTTP_PROXY` requires `--noproxy '*'` for `127.0.0.1`. Once PostgreSQL (`55432`) and Django (`8002`) run together alongside Vite (`5174`), `GET /api/health/` returns HTTP `200`, `GET /api/v1/auth/me/` returns HTTP `403` cleanly when anonymous (transitioning `AuthProvider` to `guest`), and `GET /api/v1/auth/csrf/` returns HTTP `200` with a CSRF token. Existing Phase 5.4 auth, CSRF, and origin checks required no weakening.

## Scope & Implementation Summary

- **Typed Same-Origin Owner Reports API Client ([ownerReportsApi.ts](../../frontend/src/api/ownerReportsApi.ts)):**
  - Enforces `credentials: "same-origin"` and `cache: "no-store"`, runtime schema validation (`UUID`, enums, strings, bounds), structured error mapping (`400`, `403`, `404`, `413`, `415`, `429` with `Retry-After`, `5xx`), and fresh masked CSRF token acquisition (`GET /api/v1/auth/csrf/`) prior to unsafe JSON and `FormData` multipart writes.
  - Paginates bounded multi-page fetches (`limit=100`, max 5 pages) for `/api/v1/categories/`, `/api/v1/locations/lost/`, `/api/v1/owner/lost-reports/`, `/api/v1/owner/lost-reports/{report}/images/`, `/api/v1/owner/claims/`, and `/api/v1/owner/pickups/`.
  - Implements duplicate-safe multi-step creation & recovery (`saveOrSubmitLostReport`: `create draft -> sync locations (PUT added/updated before DELETE removed) -> sequential photo upload -> open state transition`), preserving the persisted `reportId` and dropping already-uploaded files from queue callbacks so partial-failure retries never duplicate reports or photographs.
- **Owner Workspace Screens & Reusable Form:**
  - `/owner` ([OwnerDashboardPage.tsx](../../frontend/src/pages/OwnerDashboardPage.tsx)): Editorial welcome hero (`Welcome back, <name>`), primary search/report actions, text (`/search?mode=text`) and photo (`/search?mode=image`) search shortcuts, real report counts & recent active/draft cards, real `/owner/claims/` & `/owner/pickups/` summary (never fabricated counts), independent panel error tolerance, and staff verification notice.
  - `/owner/reports/new` ([OwnerReportNewPage.tsx](../../frontend/src/pages/OwnerReportNewPage.tsx)) & [LostReportForm.tsx](../../frontend/src/features/owner/LostReportForm.tsx): Category selection, English + Malayalam/Manglish (`lang="ml"`) descriptions up to `4000` chars (no silent truncation, no unsupported title or private verification note fields), multi-org active location selection with per-location `location_hint` (`<= 240` chars), local calendar date validation (`lost_from`, `lost_until`), private JPEG/PNG upload validation (`<= 8 MiB`, `6000px` edge, `12M` px, transient `URL.createObjectURL` cleanup), `"Save as draft"`, and `"Submit lost-item report"` / `"Save changes"`.
  - `/owner/reports` ([OwnerReportsListPage.tsx](../../frontend/src/pages/OwnerReportsListPage.tsx)): Newest-first list with status tabs (`All`, `Open`, `Draft`, `Resolved`, `Withdrawn`, and `Expired` when present), real counts, bilingual local keyword filter, pagination (`25`/`50`/`100` per page), and empty states.
  - `/owner/reports/:reportId` ([OwnerReportDetailPage.tsx](../../frontend/src/pages/OwnerReportDetailPage.tsx)): Fail-closed UUID check and `404` boundary for missing/foreign reports, private `/item-images/lost/<id>/original/` photo grid with confirmed deletion, full EN/ML details, selected locations/hints, authentic lifecycle timeline, inline edit mode (blocking removal of the last location on `open` reports), and `ConfirmationDialog`-guarded `open`, `withdraw`, and `resolve` transitions.
  - Client-side `RouterLinkButton` ([RouterLinkButton.tsx](../../frontend/src/features/owner/RouterLinkButton.tsx)) keeps SPA transitions intact while reusing exact `Button` tokens. `OwnerShell` uses verified user identity `key` in [AppRoutes.tsx](../../frontend/src/routing/AppRoutes.tsx) so account switching or session expiration clears mounted private owner state.
  - Responsive refinements ([owner.module.css](../../frontend/src/features/owner/owner.module.css), [Actions.module.css](../../frontend/src/components/actions/Actions.module.css)): Added `min-width: 0` grid containment, narrow-viewport button wrapping (`<480px`), and vertical `.formFooter` stacking (`<640px`) after live browser checks identified `320–390px` horizontal overflow.

## Verification

| Check | Result |
| --- | --- |
| `npm run typecheck` (`tsc --noEmit` + `tsconfig.test.json`) | Passed (`0` errors) |
| `npm test -- --run` (Vitest + RTL + `user-event` + `axe-core`) | Passed (`49/49` across `8` test files, `0` failed, `0` skipped, `0` WCAG violations on dashboard, create form, list, detail) |
| `npm run build` (`vite build`) | Passed |
| `npm audit --omit=dev --json` | Passed (`0` vulnerabilities) |
| Django checks & migration dry-run | Passed (`System check identified no issues`, `No changes detected`) |
| Full Django `manage.py test --noinput` (disposable PG16 `55444`) | `329/329` passed (`0` failed/skipped) |
| Dataset `unittest` (`test_prepare_dataset`, `test_dataset_collection`, `test_phase_4_3`) | `15/15` passed |
| AI ML integration `unittest discover -s experiments -p 'test_*ml.py'` | `41/41` passed |
| Pretrained model `unittest experiments/test_pretrained_model.py` | `8/8` passed |
| Total backend, dataset & AI regressions | **`393/393`** passed (`0` failed/skipped) |
| `pip check` (`.venv` & `.venv-ai`) | Passed (`No broken requirements found`) |
| Real Chromium E2E on isolated disposable PG16 (`55444`) | Passed sign-in -> dashboard -> bilingual + photo report creation -> `/item-images/lost/.../original/` `200` preview -> edit -> resolve -> foreign UUID `404` -> list filters/Malayalam search; `0` console errors / `0` HTTP `500` |
| Responsive viewport sweep (`320`, `375`, `390`, `768`, `1024`, `1440`, `1920` px) | Passed (`0px` overflow across `/owner`, `/owner/reports/new`, `/owner/reports`, and report detail; mobile nav active `<1024px`, hero CTA contained inside `320px` card) |
| Restored dev `127.0.0.1:5174` + `8002` + PG16 (`55432`) | `/api/health/` `200` (`database: ready`), `/api/v1/auth/me/` `403` (clean guest) |

## Remaining Limitations & Follow-Up

- Persistent local dev PostgreSQL (`55432`) currently contains zero seeded categories or participating organizations/locations by default; Phase 5.5 renders clear informative notices when unconfigured, while full workflows assume configured active categories and participating custody zones.
- No backend `?status=` or server-side search query exists on `owner/lost-reports/`; list filtering and status counts run client-side over bounded loaded pages (up to 500 entries).
- Live Chromium browser verification ran inside an isolated webview worker where `page.evaluate`/direct `localStorage` access is disabled; Web Storage emptiness (`localStorage.length === 0`, `sessionStorage.length === 0`) was verified in Vitest (`owner-reports.test.tsx`, `auth-workflows.test.tsx`) while cookie-session isolation and zero leaked report data were verified in both Vitest and Chromium.
- Phase 5.6 (AI multimodal search), Phase 5.7 (search result details & claim submission), Phase 5.8–5.10 (staff catalog & custody/handover), and Phase 5.12 (complete UI localization & full WCAG 2.2 AA audit) remain scheduled ahead.
