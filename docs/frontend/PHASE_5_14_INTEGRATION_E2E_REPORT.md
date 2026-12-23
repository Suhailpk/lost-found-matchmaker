# Phase 5.14 — Integration and End-to-End Testing Report

## 1. Executive Summary & Readiness Verdict

- **Milestone:** Phase 5.14 — Integration and End-to-End Testing
- **Branch:** `feature/frontend-development` (from Phase 5.13 baseline `5989e72`)
- **Verdict:** **READY WITH DOCUMENTED LIMITATIONS** for **Phase 5.15 — Final Frontend Review and Git Integration** (awaiting explicit owner review).
- **Automated Verification Baseline:** **522 / 522** passing automated tests (`96` Vitest + RTL + `axe-core` tests across `16` files, `9` real isolated Chromium Playwright E2E tests across `4` specs, `353` Django backend tests including `5` new multi-actor concurrency & security integration tests, `15` dataset tests, `8` pretrained OpenCLIP model tests, and `41` AI/ML integration tests), zero failed, zero skipped, plus clean `tsc` (`src/`, `tests/`, `e2e/`), `vite build` (`173` modules, `5.41s`, max chunk `344.70 kB`, `0` warnings), `npm audit --omit=dev` (`0` vulnerabilities), `pip check`, `manage.py check`, and `makemigrations --check --dry-run`.
- **Genuine Integration Defects Discovered & Fixed:** Running live multi-actor browser tests against PostgreSQL 16 + OpenCLIP surfaced **4 genuine application/accessibility defects** missed by isolated mocked unit tests, all fixed cleanly and re-verified across the full 522-test suite.

---

## 2. Isolated End-to-End Environment & Architecture

To test real React + Vite + Django + PostgreSQL 16 + OpenCLIP behavior without altering persistent development state (`55432` database, `8002` backend, `5174` frontend, or `.env`):

1. **Tooling Footprint Check:** Installed `@playwright/test@1.66.1` (`Apache-2.0`, `0` production npm vulnerabilities) using `PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1` and configured [playwright.config.ts](../../frontend/playwright.config.ts) to launch system Google Chrome (`159.0.8154.58` at `/usr/bin/google-chrome`), conserving ~2.4 GB on a constrained SSD (`2.3 GiB` free on `/`, `3,209 MiB` available RAM).
2. **Ephemeral Infrastructure ([run_isolated_e2e.sh](../../frontend/e2e/run_isolated_e2e.sh)):**
   - Spins up a disposable `postgres:16` tmpfs container (`matchmaker-playwright-e2e-db`) on `127.0.0.1:55444` (`matchmaker_test`), verified pre-flight via `experiments/db_safety.py`.
   - Allocates unique `/tmp/matchmaker-playwright-e2e-XXXXXX` roots for `PRIVATE_ITEM_IMAGE_ROOT`, `PRIVATE_CLAIM_EVIDENCE_ROOT`, `MATCHING_QUERY_TEMP_ROOT`, synthetic media fixtures, and `0700` `AUTH_LOCAL_MAIL_DIR`.
   - Runs all `52` Django migrations, seeds synthetic catalog items + OpenCLIP embeddings (`seed_local_demo_data --confirm-local-demo`), provisions role/org/location actors + valid EXIF JPEG / invalid PNG / disguised JPG / oversized assets via [setup_e2e_fixtures.py](../../frontend/e2e/setup_e2e_fixtures.py), starts Django on `:18002` and Vite on `:15174`, executes `playwright test` sequentially (`workers: 1`), and destroys container + temp files via `trap cleanup EXIT`.
3. **Real vs. Mocked Separation:**
   - **8 / 9 Playwright tests** execute end-to-end against real Vite, real Django, real PostgreSQL 16 row locks/triggers, real CPU OpenCLIP inference, and the real `0700` local recovery mailbox.
   - **1 / 9 Playwright test** (`Failure Simulation (Mocked Fault Injection)` in [owner-search-and-failure.spec.ts](../../frontend/e2e/owner-search-and-failure.spec.ts)) explicitly intercepts `/api/v1/matching/search/` with `page.route` solely to inject deterministic HTTP `429 Retry-After: 18`, HTTP `503 Service Unavailable`, and delayed cancellation (`AbortController`) responses.

---

## 3. Defects Discovered and Resolved in Phase 5.14

| ID | Discovery Source | Severity | Defect Summary | Resolution & Verification |
| --- | --- | --- | --- | --- |
| **DEF-514-01** | Live Playwright EN↔ML toggle during `OwnerReportNewPage` unsaved form test | **High** | Including translation function `t` in data-loading `useCallback` dependencies caused switching UI language (`English` ↔ `മലയാളം`) to re-fire `loadFormOptions` (`setLoading(true)`), unmounting `<LostReportForm />` and destroying unsaved text and uploaded files. Same `[t]` loader pattern existed in `OwnerReportDetailPage`, `OwnerReportsListPage`, `OwnerDashboardPage`, `OwnerClaimNewPage`, `OwnerClaimsListPage`, `OwnerRecoveryHistoryPage`, `SearchWorkspacePage`, `MatchDetailPage`, `staffShared.tsx` (`useLoad`), `StaffClaimsPage`, `StaffHandoversPage`, and `PhotographPanel`. | Stabilized error translation lookups with `tRef = useRef(t)` (`tRef.current = t`) and removed `t` from async loader `useCallback` arrays across all 13 files ([OwnerReportNewPage.tsx](../../frontend/src/pages/OwnerReportNewPage.tsx), [staffShared.tsx](../../frontend/src/features/staff/staffShared.tsx), etc.). Verified live by Playwright unsaved bilingual form + file persistence across EN↔ML toggles. |
| **DEF-514-02** | Live Playwright `StaffItemDetailPage` custody transfer & photo moderation E2E | **High** | `staffShared.tsx` `useLoad.reload()` cleared `setData(null)` and set `loading=true` even when refreshing an already-mounted item (`CustodyTransferPanel`, `PhotographPanel`, `PublicationPanel`), unmounting panels and erasing `Custody transferred to ...` feedback banners; meanwhile `PhotographPanel` and `PublicationPanel` relied on that unintended unmount to refresh their own sub-resource queries (`listImages` / `getPublication`). | Preserved mounted `data` in [staffShared.tsx](../../frontend/src/features/staff/staffShared.tsx) during same-loader `reload()` background refreshes (`isSameLoader && dataRef.current !== null`), and explicitly refreshed local + parent queries via `Promise.all([state.reload(), onChanged()])` in [PhotographPanel.tsx](../../frontend/src/features/staff/PhotographPanel.tsx) (`upload`, `perform`, `PreviewApproval`) and [PublicationPanel.tsx](../../frontend/src/features/staff/PublicationPanel.tsx). Verified full intake → photo preview/approval → transfer → dual-admin publish E2E. |
| **DEF-514-03** | Live Playwright `axe-core` scan on `/staff/:orgId` in Malayalam (`മലയാളം`) | **Medium (WCAG 2.5.3)** | `axe-core` flagged `label-content-name-mismatch` (`4` serious nodes) in Malayalam `Pagination` Prev/Next buttons because visible labels (`"മുമ്പത്തേത്"`, `"അടുത്തത്"`) did not appear verbatim as substrings inside `aria-label` (`"മുമ്പത്തെ പേജ്"`, `"അടുത്ത പേജ്"`). | Updated Malayalam `pagination.previousAria` (`"മുമ്പത്തേത് (മുമ്പത്തെ പേജ്)"`) and `pagination.nextAria` (`"അടുത്തത് (അടുത്ത പേജ്)"`) in [common.ts](../../frontend/src/i18n/locales/common.ts) so visible text always leads the accessible name. Re-verified `0` `axe-core` violations across all EN & ML routes. |
| **DEF-514-04** | Backend Phase 5.14 test verification on [test_phase514_e2e_integration.py](../../backend/config/test_phase514_e2e_integration.py) | **Low (Test Hygiene)** | Initial backend integration module used stale enum/action names (`FoundItemStatus`, `Action.CUSTODY_TRANSFERRED`), `/api/v1/csrf/`, and treated `ClaimFixtures.use_storage()` as returning a `Path` instead of setting `self.root`. Also corrected E2E spec locators, expected `400`/`403`/`404` resource console filtering in [helpers.ts](../../frontend/e2e/helpers.ts), multi-account rate-limit budget reuse (`createSignedInContext`), and dual-reviewer `publication_admin_required=True` assertion cleanly. | Fixed [test_phase514_e2e_integration.py](../../backend/config/test_phase514_e2e_integration.py) (`FoundItem.Status.HELD`, `Action.FOUND_ITEM_CUSTODY_TRANSFERRED`, `/api/v1/auth/csrf/`, `self.root`); re-ran `353/353` Django + `9/9` Playwright E2E cleanly with zero skipped assertions. |

---

## 4. End-to-End Test Results Breakdown

### 4.1 Real Playwright Chromium E2E Suite (`npm run test:e2e`)

| Spec File | Test Case | Runtime Mode | Result & Duration |
| --- | --- | --- | --- |
| [auth-and-permissions.spec.ts](../../frontend/e2e/auth-and-permissions.spec.ts) | Public landing EN/ML reload persistence, `?next=` redirect, registration validation, login/profile/password-change/forgot-password/`0700` single-use reset token replay block | Live stack | **Passed** (`26.4s`) |
| [auth-and-permissions.spec.ts](../../frontend/e2e/auth-and-permissions.spec.ts) | Guest `403`, owner UI/API `404` & `403` missing-CSRF denial, cross-location & cross-org `404`, unassigned `org_admin` empty staff queue / `404` write block & `/admin/` access, platform audit `200` | Live stack | **Passed** (`27.1s`) |
| [owner-search-and-failure.spec.ts](../../frontend/e2e/owner-search-and-failure.spec.ts) | Bilingual EN/ML/Manglish lost-report creation, unsaved input + file preservation across EN↔ML toggles, edit save, foreign owner `404` isolation | Live stack | **Passed** (`19.3s`) |
| [owner-search-and-failure.spec.ts](../../frontend/e2e/owner-search-and-failure.spec.ts) | Mixed EN/ML text search (`<=3` results, no match `%`), identical payload EN/ML UI parity, exact `"No close match."`, photo invalid-file guard & upload search, combined hybrid search, saved open report search, disguised/corrupt/empty/traversal media rejection & zero `/tmp` spool leaks | Live stack (Real OpenCLIP) | **Passed** (`43.7s`) |
| [owner-search-and-failure.spec.ts](../../frontend/e2e/owner-search-and-failure.spec.ts) | Honest recovery UI for `429 Retry-After: 18`, `503 Service Unavailable`, and user `AbortController` search cancellation | **Mocked fault injection (`page.route`)** | **Passed** (`4.5s`) |
| [responsive-a11y-perf.spec.ts](../../frontend/e2e/responsive-a11y-perf.spec.ts) | `7` viewport widths (`320`, `375`, `390`, `768`, `1024`, `1280`, `1440px`) across EN & ML (`0px` horizontal overflow), `14` `axe-core` WCAG scans (`0` violations), Web Storage privacy audit (`localStorage` empty at idle, `sessionStorage` empty, only `matchmaker.locale` on explicit toggle), cold load timing (`<15s`) | Live stack | **Passed** (`22.5s`) |
| [responsive-a11y-perf.spec.ts](../../frontend/e2e/responsive-a11y-perf.spec.ts) | `prefers-reduced-motion: reduce` CSS animation suppression (`animationName: none`, `animationDuration: 0s`) | Live stack | **Passed** (`1.5s`) |
| [staff-claims-recovery.spec.ts](../../frontend/e2e/staff-claims-recovery.spec.ts) | Staff held intake (with private serial/notes), inventory Table/Gallery check, EXIF JPEG photo upload/prepare/preview/approve, held custody transfer (`north-courtyard` → `library-desk`), `staff1` publication request → separation-of-duty block → independent `adminAssigned` approval, CLI `refresh_embeddings`, owner catalog privacy check & live AI search discovery | Live stack (Real OpenCLIP) | **Passed** (`33.2s`) |
| [staff-claims-recovery.spec.ts](../../frontend/e2e/staff-claims-recovery.spec.ts) | Owner claim + PNG evidence, competing claimant isolation (`404` foreign claim & evidence), staff start review & request evidence, owner follow-up evidence, staff approve & reserve, pickup scheduling, reschedule race-safe completion, release checkbox guard (`disabled` until checked), atomic release completion (`Returned`/`Fulfilled`), `"Together again."` / `"വീണ്ടും ഒത്തുചേർന്നു."`, post-return `"No close match."` exclusion | Live stack (Real OpenCLIP) | **Passed** (`32.3s`) |

### 4.2 Complete Cross-Layer Verification Summary

| Suite | Command | Outcome | Duration |
| --- | --- | --- | --- |
| Frontend TypeScript checks | `npm run typecheck` (`src/`, `tests/`, `e2e/`) | **0 errors** | Included |
| Frontend Unit, Component, I18n & RTL `axe-core` | `npm test -- --run --fileParallelism=false` | **96 / 96 passed** (`16` files, `0` skipped) | `159.81s` |
| Isolated Chromium Playwright E2E | `npm run test:e2e` | **9 / 9 passed** (`4` files, `0` failed, `0` skipped) | `3.5m` (`210s`) |
| Production Frontend Bundle | `npm run build` (`vite build`) | **173 modules, `0` warnings**, peak chunk `344.70 kB` (`66.84 kB` gz) | `5.41s` |
| Frontend Prod Vulnerability Audit | `npm audit --omit=dev --json` | **0 vulnerabilities** (`14` prod deps) | `<2s` |
| Backend Django Regression + 5.14 Concurrency | `.venv/bin/python manage.py test --noinput` (PG16 `55444`) | **353 / 353 passed** (`0` errors, `0` skipped) | `138.44s` |
| Dataset Validation Tests | `.venv/bin/python -m unittest ...` | **15 / 15 passed** | `1.00s` |
| Pretrained Model Adapter Tests | `.venv-ai/bin/python -m unittest experiments/test_pretrained_model.py` | **8 / 8 passed** | `9.55s` |
| AI/ML PG16 + OpenCLIP Integration Tests | `.venv-ai/bin/python -m unittest discover -s experiments -p "test_*ml.py"` | **41 / 41 passed** | `168.90s` |
| Environment & Migration Hygiene | `.venv`/`.venv-ai` `pip check`, `manage.py check`, `makemigrations --check --dry-run` | **All clean (`0` issues / `0` changes)** | `<5s` |
| **Total Automated Suite** | **Combined Phase 1–5 Verification** | **522 / 522 passed, 0 failed, 0 skipped** | — |

*(Note: Direct UI interaction with persistent localhost `:5174`/`:8002`/`:55432` was avoided during E2E execution to protect existing user/demo state; existing persistent Docker PostgreSQL `55432` remained untouched, and both temporary PG16 `55444` test containers were removed cleanly via `trap cleanup EXIT`. Frozen Phase 4 policy checksums verified unchanged: `thresholds_v4_14.json` `cb6bae8a9ce26b03aa0236671473448f89455e8e2fb259fc120c35d17c1df731`, `thresholds_v4_16.json` `a2b9d4c99c9d47d19916d83e2cf3f00454e83fcbf32609384`.)*

---

## 5. Requirement Traceability Matrix (Phases 1–5)

| Area / Requirement | Verification Artifact(s) | Status |
| --- | --- | --- |
| Guest landing, `?next=` guard, registration escalation denial, local `0700` single-use recovery, profile/password change | [auth-and-permissions.spec.ts](../../frontend/e2e/auth-and-permissions.spec.ts), `accounts/test_auth_api.py` | Verified |
| Role/org/location/platform RBAC & CSRF fail-closed enforcement | [auth-and-permissions.spec.ts](../../frontend/e2e/auth-and-permissions.spec.ts), `config/test_phase514_e2e_integration.py` | Verified |
| Bilingual EN/ML/Manglish lost-item report create/edit, unsaved locale-toggle state preservation, owner isolation | [owner-search-and-failure.spec.ts](../../frontend/e2e/owner-search-and-failure.spec.ts), `inventory/test_lost_reports.py` | Verified |
| AI multimodal search (text, image, combined, open saved report), max-3 limit, `"No close match."`, invalid media & `/tmp` spool cleanup | [owner-search-and-failure.spec.ts](../../frontend/e2e/owner-search-and-failure.spec.ts), [test_phase514_e2e_integration.py](../../backend/config/test_phase514_e2e_integration.py), `experiments/test_api_ml.py` | Verified |
| Fault recovery (`429 Retry-After`, `503`, `AbortController` search cancel) | [owner-search-and-failure.spec.ts](../../frontend/e2e/owner-search-and-failure.spec.ts) (Mocked fault injection) | Verified (Mocked HTTP faults) |
| Staff intake, private verification isolation, EXIF preview moderation, custody transfer, dual-admin sensitive publish & CLI embedding refresh | [staff-claims-recovery.spec.ts](../../frontend/e2e/staff-claims-recovery.spec.ts), `test_phase514_e2e_integration.py` | Verified |
| Competing claim isolation, verification review, follow-up evidence, approval/reservation, pickup scheduling/reschedule/release, `"Together again."` & search exclusion | [staff-claims-recovery.spec.ts](../../frontend/e2e/staff-claims-recovery.spec.ts), [test_phase514_e2e_integration.py](../../backend/config/test_phase514_e2e_integration.py), `claims/test_phase510_api.py` | Verified |
| HTTP thread concurrency under PostgreSQL row locks (`transfer`, `schedule-pickup`, `cancel`, `matching/search`) | [test_phase514_e2e_integration.py](../../backend/config/test_phase514_e2e_integration.py), `claims/test_phase59_api.py`, `claims/test_phase510_api.py` | Verified |
| EN & ML WCAG `axe-core` (`0` violations), 7-width (`320`–`1440px`) `0px` overflow, `prefers-reduced-motion: reduce`, Web Storage privacy | [responsive-a11y-perf.spec.ts](../../frontend/e2e/responsive-a11y-perf.spec.ts), [localization-and-accessibility.test.tsx](../../frontend/tests/localization-and-accessibility.test.tsx) | Verified (automated) |
| Desktop Orca spoken walkthrough & native Malayalam copy review | Host `/usr/bin/orca` `46.1` & `/usr/bin/speech-dispatcher` confirmed present; interactive desktop walkthrough not executed headless | Pending manual review |

---

## 6. Known Remaining Limitations (Unchanged Safety Gates)

1. **AI Evaluation & Dataset Completeness (`AI-003`, `AI-007`, `AI-010`):** Dataset remains pilot-only (`5/30` primary staged items, `2/4` absent-item false acceptance diagnostic in Phase 4.16, LAION OpenCLIP model card intended for research); thresholds `v4.14`/`v4.16` remain provisional and unaltered.
2. **Manual AT & Native Copy Review:** While automated EN+ML `axe-core` and responsive reflow pass across 14 route/language combinations, interactive spoken Orca/NVDA testing and native Malayalam linguistic sign-off remain documented manual steps ahead of Phase 5.15.
3. **Production Deployment Gates (`OP-001`/`OP-002`, `AUTH-002`, `KI-013`/`KI-014`, `FE-A01`):** Process-local memory rate limits (`5/min/account` login/search, `20/min/IP` matching, single concurrent OpenCLIP inference slot), local-only password recovery mailbox, unverified registration emails, TLS/cookie production termination, and Stitch raster photography attribution (`public_landing_desktop`) remain documented prototype boundaries.
4. **Deferred Admin & Owner Found-Report UI (`FE-G08`, `FE-G09`):** Embedding generation stays an explicit CLI operation (`refresh_embeddings`) and full organization administration stays in Django Admin (`/admin/`).
