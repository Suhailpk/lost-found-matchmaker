# Phase 5.15 — Final Frontend Review and Integration Readiness Report

## 1. Executive Summary & Verdicts

- **Milestone:** Phase 5.15 — Final Frontend Review and Git Integration (closing Phase 5 before pull request review on `develop`)
- **Repository & Branch:** `https://github.com/Suhailpk/lost-found-matchmaker` · `feature/frontend-development` targeting `develop`
- **Previous Baseline:** Phase 5.14 committed at `a370cda` (`14` commits ahead of `origin/develop` `b08997d`, `0` behind)
- **Automated Verification (Post-Final-Edit):** **522 / 522** passing automated tests (`96` Vitest + RTL + `axe-core` across `16` files, `9` isolated Chromium Playwright E2E tests across `4` specs, `353` Django backend tests on PG16 `55444`, `15` dataset tests, `8` pretrained OpenCLIP model tests, `41` AI/ML integration tests) plus `0` TypeScript errors, clean `vite build` (`173` modules, `7.89s`, `0` warnings, peak JS chunk `344.70 kB` / `66.84 kB` gzip), `0` production `npm audit` vulnerabilities, clean `.venv` / `.venv-ai` `pip check`, `manage.py check`, and `makemigrations --check --dry-run`.

| Evaluation Area | Independent Verdict | Grounding & Primary Caveats |
| --- | --- | --- |
| **1. Frontend implementation** | **READY WITH DOCUMENTED LIMITATIONS** | All 26 route templates implemented and verified cleanly; *Rediscover × The Archive* visual direction preserved; `ScopedStaffShell` i18n and handover refresh race fixed in 5.15; manual Orca walkthrough, native Malayalam copy review, and external Stitch stock photo clearance (`FE-A01`) remain pending. |
| **2. Backend integration** | **READY WITH DOCUMENTED LIMITATIONS** | All 59 versioned API routes + health + 4 guarded media paths contractually aligned; `353 / 353` Django PG16 tests (including 5 HTTP thread-concurrency & CSRF/media integration tests) pass; tenant/platform administration stays in Django Admin (`FE-G09`); production `DEBUG=0` proxy/store controls remain gated. |
| **3. AI matching integration** | **READY WITH DOCUMENTED LIMITATIONS** | Frozen Phase 4 AI policies (`thresholds_v4_14.json`, `thresholds_v4_16.json`, `selected_model_recipe.json`) and `backend/matching/` / `experiments/` code unmodified across `origin/develop..HEAD`; real CPU OpenCLIP text, image, combined, and saved-report search verified E2E; pilot-only calibration (`5/30` primary staged items, `2/4` absent-item FPR). |
| **4. Security and privacy** | **READY WITH DOCUMENTED LIMITATIONS** | Server-side RBAC/org/location/owner/CSRF/EXIF-strip/spool cleanup (`0` leaks) and `no-store` / zero-Web-Storage privacy verified; unverified registration emails, local `0700` recovery mailbox only (`AUTH-002`), process-local throttling (`OP-001`), and HTTPS cookie termination (`KI-014`) remain prototype gates. |
| **5. Accessibility** | **READY WITH DOCUMENTED LIMITATIONS** | Zero WCAG violations across 16 Vitest `axe-core` suites and 14 live Chromium `axe-core` scans (EN & ML), skip-link to `<main>`, `84px` `:focus-visible` scroll margin, WCAG 2.5.3 `Pagination` fix, 7-width reflow (`320`–`1440px`), CSS `prefers-reduced-motion`; `/usr/bin/orca` `46.1` desktop spoken walkthrough unexecuted. |
| **6. Localization** | **READY WITH DOCUMENTED LIMITATIONS** | `1,687` exact English (`en`) / Malayalam (`ml`) key parity across `45` namespaces, `{{var}}` placeholder safety, `ml-IN-u-nu-latn` formatting, `tRef` unsaved form state preservation across EN↔ML toggles, localized `ScopedStaffShell` role badge (`5.15`); native Malayalam linguistic sign-off pending. |
| **7. Performance** | **READY WITH DOCUMENTED LIMITATIONS** | Vite production build `7.89s` (`0` warnings, max chunk `344.70 kB`), Phase 5.13 DevTools trace `domInteractive` `80.5 ms` / `CLS 0.01`, Phase 4.18 pilot warm search p95 `<= 710.92 ms` (`397.66 ms` median in 4.17 23-item suite); `8s` cold OpenCLIP load and local laptop 2-thread CPU limits apply. |
| **8. Local prototype readiness** | **READY WITH DOCUMENTED LIMITATIONS** | Full end-to-end local multi-actor prototype works reliably on PG16 (`55432`) + `.venv-ai` Django (`8002`) + Vite (`5174`) or isolated disposable E2E (`55444`). |
| **9. Portfolio demonstration readiness** | **READY WITH DOCUMENTED LIMITATIONS** | Reproducible setup, synthetic demo seeding (`seed_local_demo_data`), full 522-test suite, bilingual archival UX, and documented engineering evidence suit portfolio demonstration cleanly when AI/prototype scope bounds are disclosed. |
| **10. Production deployment readiness** | **NOT READY** | Explicitly blocked by AI evaluation (`AI-003` `5/30` primary items, `AI-007` `2/4` FPR, `AI-010` LAION model card research/English terms), single-process throttles (`OP-001/002`), unverified/local auth delivery (`AUTH-002`), retention/HTTPS/role policies (`KI-006/013/014`), and Stitch photo clearance (`FE-A01`). |

---

## 2. Phase 5.14 Audit & Frozen Phase 4 Policy Integrity

### 2.1 Phase 5.14 Audit
- **Verified Clean Baseline:** Confirmed Phase 5.14 commit `a370cda` cleanly integrated [run_isolated_e2e.sh](../../frontend/e2e/run_isolated_e2e.sh), [setup_e2e_fixtures.py](../../frontend/e2e/setup_e2e_fixtures.py), [playwright.config.ts](../../frontend/playwright.config.ts), `9` Chromium E2E tests across `4` specs, [test_phase514_e2e_integration.py](../../backend/config/test_phase514_e2e_integration.py), `tRef` translation stabilization across `13` loader files, `useLoad.reload()` panel updates, and Malayalam `Pagination` WCAG 2.5.3 alignment.
- **Persistent State Protection:** Verified `lost-found-matchmaker-db-1` (PostgreSQL `55432`) remained healthy and untouched throughout all Phase 5.14 and 5.15 test runs; isolated Playwright E2E and full Django/AI verification ran strictly against disposable `postgres:16` tmpfs (`55444`) and cleaned up cleanly (`0` stray `55444` containers).

### 2.2 Frozen Phase 4 AI Artifacts Unchanged
- `git diff --stat origin/develop..HEAD -- backend/ experiments/` confirmed **`0` modifications** to `backend/matching/` and `experiments/` across the entire Phase 5 feature branch.
- Verified exact SHA-256 checksums post-final-edit:
  - `backend/matching/config/thresholds_v4_14.json`: `cb6bae8a9ce26b03aa0236671473448f89455e8e2fb259fc120c35d17c1df731`
  - `backend/matching/config/thresholds_v4_16.json`: `a2b9d4c99c9d47d19916d83e2cf3f00454e9b6efcc1f54b74e83fcbf32609384`
  - `experiments/selected_model_recipe.json`: `ff3f82ad1c6647641ef75c548ac4d075fd6014dd33d35f21c51f86813be7e39e`

---

## 3. Defects Identified & Fixed in Phase 5.15

Independent code and Playwright review in Phase 5.15 uncovered **2 subtle defects**, both fixed cleanly and verified across the full **522 / 522** post-edit suite:

1. **Defect #1 (`DEF-515-01` — Unlocalized role/fallback labels in `ScopedStaffShell`):**
   - **Location:** [AppRoutes.tsx](../../frontend/src/routing/AppRoutes.tsx) (`ScopedStaffShell`, lines `63–65` and `138`)
   - **Finding:** While route pages rendered bilingual Malayalam/English text via `useI18n()`, the `ScopedStaffShell` wrapper still passed hardcoded English strings `"Organization administrator"`, `"Assigned staff"`, and the bottom navigation `"Account"` fallback label.
   - **Resolution:** Bound `useI18n()` inside `ScopedStaffShell` to existing verified keys `t("role.org_admin")`, `t("role.assignedStaff")`, and `t("owner.mobile.account")`, and added a Malayalam runtime assertion in [responsive-a11y-perf.spec.ts](../../frontend/e2e/responsive-a11y-perf.spec.ts) confirming `"ചുമതലപ്പെടുത്തിയ സ്റ്റാഫ്"` renders inside `/staff/:orgId`.
2. **Defect #2 (`DEF-515-02` — Table refresh race condition in `StaffHandoversPage`):**
   - **Location:** [StaffHandoversPage.tsx](../../frontend/src/features/staff/StaffHandoversPage.tsx) (`handleConfirmSchedule`, `handleConfirmCancel`, `handleConfirmReschedule`)
   - **Finding:** All three mutation handlers updated `setBannerSuccess(...)` and closed the active modal *before* awaiting `loadHandovers(true)` (in [handleConfirmReschedule](../../frontend/src/features/staff/StaffHandoversPage.tsx), the old modal could even close and show `"Appointment rescheduled cleanly."` while the previous pickup row briefly remained displayed as `"Scheduled"`/`"Verify release"` before background refresh finished). Caught during E2E execution around cancelled pickup `PKP-B1D1D8`.
   - **Resolution:** Awaited `await loadHandovers(true)` *before* setting success banners and clearing modal/form state across all three handlers so the ledger reflects authoritative PostgreSQL state by the time success feedback appears, and tightened the E2E locator in [staff-claims-recovery.spec.ts](../../frontend/e2e/staff-claims-recovery.spec.ts) (`Open release verification`). Re-verified clean `9/9` Playwright E2E runs (`0` race flakiness).

---

## 4. End-to-End Scope & Traceability Matrix (Phases 5.1 – 5.15)

| Subphase / Feature Scope | Implemented Routes / Modules | Primary API Contracts | Verification Evidence |
| --- | --- | --- | --- |
| **5.1–5.2 Design System & Primitives** | `tokens.css`, `typography.css`, `base.css`, `designTokens.ts`, accessible `actions/`, `brand/`, `content/`, `feedback/`, `forms/`, `images/`, `overlays/`, dev `/?gallery=1` | N/A (`vite build` strips dev gallery) | `22 -> 96` Vitest + `axe-core`; `DESIGN_SYSTEM_SPEC.md`, `COMPONENT_CATALOGUE.md` |
| **5.3 Responsive Shells & Landing Page** | `/`, `/not-found`, `PublicShell`, `OwnerShell`, `StaffShell`, `ArchiveStillLifeFigure.tsx`, Vite `/item-images` proxy, dev `/__dev/*` | `/api/health/`, `/item-images/*` | Vitest RTL + live Chromium `320`–`1600px` (`0px` overflow) + `50ecf00e` review |
| **5.4 Authentication & Account Context** | `/sign-in`, `/register`, `/forgot-password`, `/account`, `/staff`, `AuthContext.tsx`, `ProtectedRoute.tsx` | `auth/csrf/`, `auth/register/`, `auth/login/`, `auth/logout/`, `auth/me/`, `auth/profile/`, `auth/password/*`, `organizations/` | `auth-workflows.test.tsx`, `auth-and-permissions.spec.ts`, `accounts/test_auth_api.py` |
| **5.5 Owner Dashboard & Lost Reporting** | `/owner`, `/owner/reports`, `/owner/reports/new`, `/owner/reports/:reportId`, `ownerReportsApi.ts`, `LostReportForm.tsx` | `categories/`, `locations/lost/`, `owner/lost-reports/*`, `/item-images/lost/{image}/original/` | `owner-reports.test.tsx`, `owner-search-and-failure.spec.ts`, `inventory/test_lost_reports.py` |
| **5.6 AI Multimodal Search Workspace** | `/search`, `matchingApi.ts`, `SearchWorkspacePage.tsx`, `SearchResultsSection.tsx`, `seed_local_demo_data` | `matching/search/` (`text`, `image`, `combined`, `lost_report_id`) | `search-workspace.test.tsx`, `owner-search-and-failure.spec.ts` (live OpenCLIP + fault mock), `tests_demo_seed.py`, `test_api_ml.py` |
| **5.7 Match Detail & Side-by-Side Comparison** | `/search/match/:itemId`, `catalogApi.ts`, `SearchSessionContext.tsx`, `PublicImageGallery.tsx`, `CandidateComparisonPanel.tsx` | `catalog/{item}/`, `/item-images/public/{rev}/{image}/` | `match-detail-comparison.test.tsx`, `owner-search-and-failure.spec.ts`, `staff-claims-recovery.spec.ts` |
| **5.8 Staff Inventory, Moderation & Publication** | `/staff/:orgId`, `/staff/:orgId/inventory`, `/staff/:orgId/inventory/new`, `/staff/:orgId/inventory/:itemId`, `staffInventoryApi.ts`, `PhotographPanel.tsx`, `PublicationPanel.tsx`, `FoundReportQueue.tsx` | `staff/{org}/assigned-locations/`, `staff/{org}/found-reports/*`, `staff/{org}/items/*`, `staff/{org}/images/*`, `staff/{org}/items/{item}/publication/*`, `/item-images/found/{org}/{image}/*` | `staff-inventory.test.tsx`, `staff-claims-recovery.spec.ts`, `test_phase58_staff_api.py` |
| **5.9 Claims & Ownership Verification** | `/owner/claims`, `/owner/claims/new`, `/owner/claims/:claimId`, `/staff/:orgId/claims`, `/staff/:orgId/claims/:claimId`, `claimsApi.ts`, `EvidenceAttachmentViewer.tsx` | `owner/claims/*`, `staff/{org}/claims/*` | `claims-verification.test.tsx`, `staff-claims-recovery.spec.ts`, `claims/test_phase59_api.py` |
| **5.10 Custody, Handover & Recovery** | `/staff/:orgId/handovers`, `/staff/:orgId/handovers/:handoverId/release`, `/owner/handover/:handoverId`, `/owner/recovery`, `pickupsApi.ts` | `staff/{org}/items/{item}/transfer/`, `owner/pickups/`, `staff/{org}/claims/{claim}/schedule-pickup/`, `staff/{org}/pickups/*` | `handover-and-recovery.test.tsx`, `staff-claims-recovery.spec.ts`, `claims/test_phase510_api.py` |
| **5.11 Administration & Deferred Audit** | Route guard recovery actions, unassigned-admin disclosure, `/admin/` retention for tenant/platform governance | `organizations/{org}/manage/*` & `platform/*` retained in Django Admin / REST (`FE-G09`) | `administration-and-remaining.test.tsx`, `auth-and-permissions.spec.ts`, `organizations/test_phase511_admin_api.py` |
| **5.12–5.13 Bilingual i18n, WCAG & CSS Motion** | `frontend/src/i18n/*` (`1,687` keys / `45` namespaces), `LanguageSwitcher.tsx`, CSS motion system (`MOTION_DESIGN_SYSTEM.md`), Vite `manualChunks` | `LocalePair` compile & runtime parity | `localization-and-accessibility.test.tsx`, `motion-and-refinement.test.tsx`, `responsive-a11y-perf.spec.ts` |
| **5.14–5.15 Isolated E2E & Final Integration Review** | `frontend/e2e/*`, `test_phase514_e2e_integration.py`, `ScopedStaffShell` i18n & handover race fix (`AppRoutes.tsx`, `StaffHandoversPage.tsx`) | Full end-to-end PG16 + OpenCLIP verification | `522 / 522` post-final-edit suite, `50ecf00e` live browser review, `PHASE_5_15_FINAL_FRONTEND_REVIEW.md` |

---

## 5. Security, Privacy, Assets & Dependency Licensing Audit

### 5.1 Security & Privacy Checklist
- **Authorization & Scoping:** Verified `403`/`404` fail-closed isolation across guest sessions, CSRF-missing requests, owner vs foreign owner lost reports/claims/evidence, location-restricted staff (`north-courtyard` vs `library-desk`), unassigned `org_admin` staff blocking with `/admin/` retention, and dual-reviewer sensitive publication (`publication_admin_required=True`).
- **Injection & DOM Safety:** Confirmed `0` occurrences of `dangerouslySetInnerHTML`, `innerHTML`, `eval()`, `new Function()`, `window.open`, or `target="_blank"` across `frontend/src/`.
- **Web Storage & URL Privacy:** Confirmed zero sensitive user data, JWTs, queries, report text, item names, or photo previews written to `localStorage` or `sessionStorage`; only explicit UI locale (`"en"` | `"ml"`) writes to `localStorage["matchmaker.locale"]` upon `LanguageSwitcher` action. Search query parameters exclude `query_text`, private URLs use `blob:` + `URL.revokeObjectURL`, and matching temp spools under `/tmp` clean up with `0` leaks.
- **Repository Secret & Tracking Hygiene:** Verified `git ls-files` contains zero `.env` secrets, `.venv*` environments, `node_modules`, Stitch ZIP/extraction directories, `dataset/` personal images, model weights, or Playwright trace/report artifacts. Pre-existing untracked/modified experiment notebooks (`experiments/notebooks/01_ai_environment_smoke_test.ipynb`, `experiments/notebooks/Untitled.ipynb`) remain preserved and unstaged.

### 5.2 Asset & Production Dependency Inventory
- **Static Assets:** Verified zero unreviewed external CDN requests or raw Stitch raster PNGs inside `frontend/src/` or `frontend/public/`. The landing visual uses the original inline vector [ArchiveStillLifeFigure.tsx](../../frontend/src/components/brand/ArchiveStillLifeFigure.tsx), isolating external Stitch photography licensing (`FE-A01`).
- **Production Frontend Dependencies (`7` direct / `14` resolved prod deps, `npm audit --omit=dev`: `0` vulnerabilities):**
  - `@fontsource/fraunces` (`^5.3.2`, **OFL-1.1**)
  - `@fontsource/ibm-plex-mono` (`^5.3.2`, **OFL-1.1**)
  - `@fontsource/manrope` (`^5.3.2`, **OFL-1.1**)
  - `@fontsource/noto-sans-malayalam` (`^5.3.1`, **OFL-1.1**)
  - `react` (`^19.3.1`, **MIT**)
  - `react-dom` (`^19.3.1`, **MIT**)
  - `react-router-dom` (`^7.18.8`, **MIT**)
- **Dev/Testing Tooling (`0` bundled into `dist/`):** `@playwright/test` (`^1.66.1`, Apache-2.0, `PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1` using system Chrome), `vitest` (`^4.1.12`), `vite` (`^7.3.8`), `typescript` (`^5.9.3`), `axe-core` (`^4.14.1`), `@testing-library/*`, `jsdom`.

---

## 6. Accessibility, Localization, Performance & Live Browser Evidence

- **Live Browser Verification (`browser` subagent `50ecf00e-3c43-46ac-85e0-9ac08be235da`):** Inspected `http://127.0.0.1:5174` (`GET /api/health/` -> `200 {"database": "ready", "signed_in": false}`), confirming `matchmaker.` *Rediscover × The Archive* branding, `#F5F2E9`/`#1D4035`/`#BA6747` tokens, EN/ML `/` layouts (`1440x900`, `1024x768`, `768x1024`, `375x812`, `320x720` — `0` overflowing elements), `"Skip to main content"` focus jump to `<main>`, `/sign-in`, and `/?gallery=1` (`0` console errors, `0` 5xx responses).
- **Accessibility & Localization Status:** Automated WCAG 2.2 AA (`16` Vitest `axe-core` files + `14` live Playwright EN/ML `axe-core` scans) reports `0` violations across `320`–`1440px`, reduced-motion CSS disables transitions cleanly, and `1,687` EN/ML keys pass parity checks. Manual spoken screen-reader testing (`/usr/bin/orca` `46.1` / `speech-dispatcher`) and native Malayalam proofreading were **not** claimed and stay tracked as open manual follow-ups.
- **Performance & Host Footprint:** Peak Vite JS chunk `i18n-locales` measures `344.70 kB` (`66.84 kB` gzip) out of `173` modules (`0` warnings); Phase 5.13 DevTools trace measured `domInteractive = 80.5 ms` and `CLS = 0.01`; Phase 4.18 pilot warm search p95 measured `572.37 ms` (text), `491.89 ms` (image), `710.92 ms` (combined), `346.29 ms` (no-match), with `988.03 MiB` RSS and `8,028.90 ms` cold OpenCLIP median load. Current host resources after verification: `2.3G` available on `/` (`88G/95G` used) and `3,371 MiB` available RAM.

---

## 7. Complete Post-Final-Edit Verification Results

All checks below ran cleanly *after* the final Phase 5.15 code and test edits (`AppRoutes.tsx`, `StaffHandoversPage.tsx`, `responsive-a11y-perf.spec.ts`, `staff-claims-recovery.spec.ts`), against disposable PostgreSQL 16 (`55444`) and offline CPU OpenCLIP:

| Verification Check | Exact Command / Scope | Observed Result | Duration |
| --- | --- | --- | --- |
| TypeScript check | `cd frontend && npm run typecheck` (`src/`, `tests/`, `e2e/`) | **0 errors** | Included |
| Frontend Vitest + RTL + `axe-core` | `npm test -- --run --fileParallelism=false` | **16 / 16 files, 96 / 96 passed** (`0` failed, `0` skipped) | `144.69s` |
| Isolated Playwright Chromium E2E | `npm run test:e2e` (`8` live stack + `1` explicitly mocked fault-injection `429`/`503`/abort) | **9 / 9 passed** (`4` specs, `0` failed, `0` skipped) | `3.7m` (`5m8s` wrapper) |
| Production bundle | `npm run build` (`vite build`) | **173 modules, `0` warnings** (`344.70 kB` max chunk) | `7.89s` |
| Production vulnerability audit | `npm audit --omit=dev --json` | **0 vulnerabilities** (`14` prod deps) | `<2s` |
| Python dependency integrity | `.venv/bin/python -m pip check` & `.venv-ai/bin/python -m pip check` | **No broken requirements found** (both envs) | `<3s` |
| Django system & migration check | `.venv/bin/python manage.py check` & `makemigrations --check --dry-run` | **0 issues / No changes detected** | `<3s` |
| Django backend regression + concurrency | `.venv/bin/python manage.py test --noinput` (PG16 `55444`) | **353 / 353 passed** (`0` failures, `0` skipped) | `181.434s` |
| Dataset validation suite | `.venv/bin/python -m unittest experiments/test_prepare_dataset.py experiments/test_dataset_collection.py experiments/test_phase_4_3.py` | **15 / 15 passed** | `1.614s` |
| Pretrained model adapter suite | `.venv-ai/bin/python -m unittest experiments/test_pretrained_model.py` | **8 / 8 passed** | `14.520s` |
| AI/ML PG16 + OpenCLIP integration suite | `.venv-ai/bin/python -m unittest discover -s experiments -p "test_*ml.py"` | **41 / 41 passed** | `95.169s` |
| **Combined Post-Final-Edit Suite** | **96 + 9 + 353 + 15 + 8 + 41** | **522 / 522 passed, 0 failed, 0 skipped** | — |

---

## 8. Unresolved Limitations & Prerequisites for Integration / Production

1. **Pending Human & Creative Sign-Offs (Non-Blocking for PR Review, Required Before Public Polish):**
   - Spoken desktop assistive-technology walkthrough (`orca` `46.1` + `speech-dispatcher`).
   - Native Malayalam copywriter review across `frontend/src/i18n/locales/*.ts`.
   - External photographer/brand attribution clearance or permanent replacement approval for Stitch landing photo `c1332973b5ca` (`FE-A01`).
2. **Production Deployment & Full AI Evaluation Blockers (Preserved Unchanged):**
   - Dataset expansion (`AI-003`: `5/30` primary staged objects), absent-item FPR calibration (`AI-007`: `2/4` diagnostic FPR), and LAION OpenCLIP model-card research/English scope (`AI-010`).
   - Shared multi-worker rate limiting & admission queue (`OP-001` / `OP-002`, pre-warmed worker pool to avoid `8s` cold init).
   - Verified account email registration, email recovery delivery, read/write email change (`AUTH-002`), HTTPS/cookie flags, retention cron (`KI-006/013/014`), and explicit UI design approval if tenant/platform admin panels migrate out of Django Admin (`FE-G09`) or background embedding workers replace CLI `refresh_embeddings` (`FE-G08`).

---

## 9. Local Setup, Demo & Verification Quick Reference

- **Normal persistent startup (`PG16 55432`, `Django 8002`, `Vite 5174`):**
  1. Ensure PG16 container is up (`docker compose up -d db`).
  2. Start matching-enabled backend (`bash experiments/start_matching_backend.sh`) and frontend (`cd frontend && npm run dev -- --host 127.0.0.1 --port 5174`).
  3. Seed idempotent synthetic demo data into an unseeded dev DB if desired: `.venv-ai/bin/python backend/manage.py seed_local_demo_data --confirm-local-demo`.
- **Full isolated Chromium E2E suite:** `cd frontend && npm run test:e2e` (uses disposable `55444` PG16 tmpfs + ephemeral `/tmp` media/mailbox + temporary `:18002`/`:15174`, cleaning everything automatically on exit; see [E2E_TESTING_GUIDE.md](E2E_TESTING_GUIDE.md)).
