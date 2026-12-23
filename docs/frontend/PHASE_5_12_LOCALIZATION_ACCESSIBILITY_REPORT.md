# Phase 5.12 — Localization & Accessibility Report

**Date:** 2026-12-23
**Branch:** `feature/frontend-development` (from Phase 5.11 commit `370efb9`)
**Verdict:** **READY WITH DOCUMENTED LIMITATIONS** (awaiting owner review before Phase 5.13)

---

## 1. Executive Summary

Phase 5.12 delivers full bilingual English (`en`) and Malayalam (`ml`) UI support across every implemented public, owner, and staff route (`26` route templates and shared UI primitives) paired with systematic WCAG 2.2 AA accessibility, responsive reflow (`320px`–`1280px`), and Malayalam typography hardening.

- **Centralized i18n System:** `1,685` compile-time parity-checked translation keys (`EN_MESSAGES` = `1,685`, `ML_MESSAGES` = `1,685`) across `45` feature namespaces in `5` modules ([frontend/src/i18n/](../../frontend/src/i18n/)), enforcing non-empty text, placeholder parity, predictable English fallback, and missing-key diagnostics (`missingTranslationKeys`).
- **AI Search & Privacy Separation Preserved:** UI locale toggling only updates `<html lang>` and interface chrome. User query strings, lost descriptions, uploaded images, and `"No close match."` server signals pass untouched to Django `POST /api/v1/matching/search/`, and no query or personal report content enters Web Storage.
- **Responsive Reflow Bugs Caught & Resolved:** Live bilingual Chromium runs uncovered three header/nav overflow defects caused by longer Malayalam strings (`PublicShell <400px`, `OwnerShell 1024px–1359px`, and `StaffShell <400px`). All three were fixed cleanly (`0px` horizontal scroll verified at `320x720` and `1280x800`).
- **Automated Verification (`504 / 504`):** `92/92` sequential Vitest + `axe-core` tests (`15` files), `tsc`, `vite build` (`173` modules), `npm audit --omit=dev` (`0` vulnerabilities), `348/348` Django backend tests, `15/15` dataset tests, `8/8` pretrained-model tests, and `41/41` AI/ML integration tests passing cleanly.
- **Transparent Scope Limits:** Interactive native desktop screen-reader walkthroughs (Orca/NVDA) and third-party native Malayalam linguistic copy review remain unexecuted manual steps documented explicitly in Section 8.

---

## 2. Phase 5.11 Review & Baseline Continuity

Prior to extending the frontend:
- Synchronized from Phase 5.11 (`370efb9`, `491/491` tests) with existing notebook edits untouched.
- Retained existing Phase 5.11 route guards (`ProtectedRoute.tsx`), modal landmark fixes (`Drawer.tsx`, `Dialog.tsx`), unique pagination landmarks (`Pagination.tsx`), role-scoped `StaffShell` metadata, and Django Admin boundaries (`TD-054`).
- Extended the `I18nProvider` tree cleanly in [App.tsx](../../frontend/src/App.tsx) and [RouteEffects.tsx](../../frontend/src/routing/RouteEffects.tsx) without altering any Django API contracts, PostgreSQL schemas, or Phase 4 OpenCLIP/TF-IDF matching parameters.

---

## 3. Centralized i18n Architecture (`frontend/src/i18n/`)

| Module / Symbol | Purpose & Behavior | Source |
| --- | --- | --- |
| `types.ts` | Defines `Locale` (`"en" \| "ml"`), `DEFAULT_LOCALE`, `LOCALE_STORAGE_KEY` (`"matchmaker.locale"`), `normalizeLocale`, and `TranslationVars`. | [types.ts](../../frontend/src/i18n/types.ts) |
| `I18nContext.tsx` | Provides `I18nProvider` and `useI18n()` (`t`, `translateDynamicKey`, `tp` plural selector, `biText`, `formatDateTime`, `formatCalendarDate`, `formatShortDate`, `formatNumber`); syncs `<html lang>` + `dir="ltr"` via `useLayoutEffect`; records runtime gaps in `missingTranslationKeys`. | [I18nContext.tsx](../../frontend/src/i18n/I18nContext.tsx) |
| `formatters.ts` | `Intl.DateTimeFormat` and `Intl.NumberFormat` using `"en-US"` and `"ml-IN-u-nu-latn"` (Malayalam calendar/weekday words with scannable Latin digits), plus `interpolate` (`{{var}}`) and `localizedBiText`. | [formatters.ts](../../frontend/src/i18n/formatters.ts) |
| `domainHelpers.ts` | Maps API enums & models cleanly: `localizedDateRange`, `localizedReportStatusBadge`, `localizedClaimStatusBadge`, `localizedPickupStatusLabel`, `localizedPickupStatusBadge`, `localizedItemStatusBadge`, `localizedPublicationStatusBadge`, `localizedCategoryTitle`, `localizedCategoryById`, `localizedLocationById`, `localizedReportHeading`. | [domainHelpers.ts](../../frontend/src/i18n/domainHelpers.ts) |
| `LanguageSwitcher.tsx` | Accessible `role="group"` (`English` / `മലയാളം`) with `lang="en"` / `lang="ml"` attributes and `aria-pressed` state, mounted in desktop headers, mobile drawers, and `/account`. | [LanguageSwitcher.tsx](../../frontend/src/components/actions/LanguageSwitcher.tsx) |

### Namespace Key Distribution (`1,685` EN / `1,685` ML across `45` Namespaces)

| Locale File | Keys (`en` / `ml`) | Primary Coverage |
| --- | --- | --- |
| [common.ts](../../frontend/src/i18n/locales/common.ts) | `111` / `111` | `lang`, `nav`, `brand`, `action`, `common`, `dateRange`, `filter`, `upload`, `card`, `pagination`, `state`, `status.*` |
| [shellsAndAuth.ts](../../frontend/src/i18n/locales/shellsAndAuth.ts) | `229` / `229` | `route`, `public`, `landing`, `auth`, `guard`, `notFound`, `errorBoundary`, `role` |
| [ownerAndSearch.ts](../../frontend/src/i18n/locales/ownerAndSearch.ts) | `485` / `485` | `owner`, `reports`, `search`, `gallery`, `compare`, `matchDetail` |
| [claimsAndHandovers.ts](../../frontend/src/i18n/locales/claimsAndHandovers.ts) | `635` / `635` | `claimNew`, `claimsList`, `claimDetail`, `evidenceViewer`, `handover`, `recovery`, `staffClaims`, `staffClaimDetail`, `staffHandover`, `release` |
| [staff.ts](../../frontend/src/i18n/locales/staff.ts) | `225` / `225` | `staff`, `staffShared`, `staffDash`, `staffInv`, `staffIntake`, `staffItem`, `staffTransfer`, `staffPhoto`, `staffPub` |
| **Total** | **`1,685` / `1,685`** | `45` namespaces with automated EN↔ML key, non-empty, and `{{placeholder}}` parity verified in CI/Vitest. |

**Web Storage Boundary:** Rendering defaults to `"en"` with **zero `localStorage` writes** (`localStorage.length === 0` asserted in tests). Only explicitly toggling `LanguageSwitcher` writes `"en"` or `"ml"` to `matchmaker.locale`.

---

## 4. English–Malayalam UI Terminology Glossary

Consistent institutional vocabulary verified directly in `frontend/src/i18n/locales/*.ts`:

| Translation Key | English (`en`) | Malayalam (`ml`) |
| --- | --- | --- |
| `brand.wordmark` | `matchmaker.` | `matchmaker.` |
| `brand.archiveTag` | `ARCHIVE` | `ആർക്കൈവ്` |
| `brand.tagline` | `Every lost thing deserves a way home.` | `നഷ്ടപ്പെട്ട ഓരോ വസ്തുവിനും തിരികെ എത്താൻ ഒരു വഴിയുണ്ട്.` |
| `staff.headerFallback` | `STAFF ARCHIVE` | `സ്റ്റാഫ് ആർക്കൈവ്` |
| `staff.logFoundItem` | `Log found item` | `കണ്ടെത്തിയ വസ്തു ചേർക്കുക` |
| `staffHandover.title` | `Handover tasks` | `കൈമാറ്റ ചുമതലകൾ` |
| `status.claim.approved` | `Approved` | `അംഗീകരിച്ചു` |
| `status.claim.evidence_requested` | `Evidence requested` | `അധിക തെളിവ് ആവശ്യപ്പെട്ടു` |
| `status.claim.expired` | `Expired` | `കാലഹരണപ്പെട്ടു` |
| `status.claim.cancelled` | `Cancelled` | `റദ്ദാക്കി` |
| `search.categoryAll` | `All supported categories` | `എല്ലാ വിഭാഗങ്ങളും` |
| `search.addPhotoCombined` | `+ Add a reference photo (Combined mode)` | `+ റഫറൻസ് ഫോട്ടോ ചേർക്കുക (സംയുക്ത രീതി)` |
| `search.aiNoticeCopy` | `AI suggests possible matches. Authorized staff verify ownership before an item is returned.` | `AI സാധ്യമായ സാമ്യങ്ങൾ മാത്രമേ നിർദ്ദേശിക്കുന്നുള്ളൂ. വസ്തു തിരികെ നൽകുന്നതിന് മുമ്പ് അംഗീകൃത സ്റ്റാഫ് ഉടമസ്ഥാവകാശം സ്ഥിരീകരിക്കും.` |
| `claimNew.activeClaimTitle` | `Active claim already recorded` | `സജീവ അപേക്ഷ ഇതിനകം രേഖപ്പെടുത്തിയിട്ടുണ്ട്` |
| `claimDetail.addEvidenceHeading` | `Add supporting evidence` | `അധിക തെളിവ് ചേർക്കുക` |
| `release.actionsHeading` | `Required release confirmations` | `ആവശ്യമായ കൈമാറ്റ സ്ഥിരീകരണങ്ങൾ` |
| `staffClaims.activeCompeting` | `{{count}} active competing` | `{{count}} സജീവ മത്സര അപേക്ഷകൾ` |
| `staffPub.approveSensitiveBtn` | `Approve sensitive publication` | `സെൻസിറ്റീവ് പ്രസിദ്ധീകരണം അംഗീകരിക്കുക` |
| `guard.checkingEyebrow` | `Session Verification` | `സെഷൻ പരിശോധന` |
| `state.errorDefaultTitle` | `We could not load this section` | `ഈ ഭാഗം ലോഡ് ചെയ്യാനായില്ല` |

---

## 5. Multilingual Typography, Malayalam Script & Search Separation

1. **Self-Hosted Font Pipeline ([typography.css](../../frontend/src/styles/typography.css)):** Imports `@fontsource/fraunces`, `@fontsource/manrope`, `@fontsource/ibm-plex-mono`, and `@fontsource/noto-sans-malayalam` (`400`, `500`, `600`, `700`).
2. **No Clipping of Conjuncts or Vowel Signs:** `:lang(ml)` headings and reading rules override Latin tracking (`letter-spacing: 0 !important`), disable `text-transform: uppercase` (`text-transform: none !important`), and expand vertical rhythm (`--leading-ml-heading`, `--leading-ml-reading`).
3. **Date/Number Audit:** Static grep audit across `pages/`, `features/`, `routing/`, `layouts/`, `components/`, `i18n/`, and `auth/` confirmed zero raw `.toLocaleDateString()` or `.toLocaleString()` calls outside [formatters.ts](../../frontend/src/i18n/formatters.ts).
4. **Search & Matching Integrity:** Changing `locale` dynamically from `en` to `ml` or `ml` to `en` preserves unsaved IME composition input (`"തവിട്ട് wallet"`), selected file uploads (`File` object), and route parameters while sending the identical untransformed payload to `/api/v1/matching/search/` (verified in `localization-and-accessibility.test.tsx`).

---

## 6. WCAG 2.2 AA Contrast, Focus, Semantics & Live Chromium Layout Verification

### Computed Token Contrast Ratios (WCAG 2.2 AA)

| Foreground Token | Background Token | Contrast Ratio | WCAG Criterion |
| --- | --- | --- | --- |
| `graphite (#242925)` | `archive_white (#FFFFFF)` | **14.8:1** | AA / AAA text (`>= 4.5:1`) |
| `graphite (#242925)` | `surface_low (#FAF8F3)` | **13.94:1** | AA / AAA text |
| `graphite (#242925)` | `warm_canvas (#F5F2E9)` | **13.22:1** | AA / AAA text |
| `on_surface_variant (#434843)` | `surface_low (#FAF8F3)` | **8.81:1** | AA / AAA text |
| `on_surface_variant (#434843)` | `warm_canvas (#F5F2E9)` | **8.35:1** | AA / AAA text |
| `on_surface_variant (#434843)` | `surface_high (#EAE6DA)` | **7.49:1** | AA / AAA text |
| `forest_ink (#1D4035)` | `warm_canvas (#F5F2E9)` | **10.21:1** | AA / AAA text |
| `forest_ink (#1D4035)` | `muted_sage (#DCE4D7)` | **8.78:1** | AA / AAA text |
| `on_primary (#FFFFFF)` | `primary_hover (#13362C)` | **13.19:1** | AA / AAA button |
| `on_primary (#FFFFFF)` | `forest_ink (#1D4035)` | **11.43:1** | AA / AAA button |
| `on_primary (#FFFFFF)` | `secondary (#426559)` | **6.49:1** | AA button |
| `tertiary (#94492C)` | `warm_canvas (#F5F2E9)` | **5.77:1** | AA text/link |
| `error (#B42318)` | `warm_canvas (#F5F2E9)` | **5.87:1** | AA text/error |
| `on_error (#FFFFFF)` | `error (#B42318)` | **6.57:1** | AA destructive button |
| `on_success_bg (#002118)` | `success_bg (#D2F9E9)` | **15.01:1** | AA status badge |
| `on_info_bg (#161D1A)` | `info_bg (#E0F2FE)` | **14.94:1** | AA status badge |
| `on_warning_bg (#591D03)` | `warning_bg (#FEF3C7)` | **11.77:1** | AA status badge |
| `on_error_bg (#690005)` | `error_bg (#FFEDEA)` | **11.58:1** | AA status badge |
| `on_terracotta_bg (#591D03)` | `terracotta_bg (#FFEDE7)` | **11.56:1** | AA status badge |
| `placeholder (#666B66)` | `archive_white (#FFFFFF)` | **5.44:1** | AA placeholder (`>= 4.5:1`) |
| `outline (#737873)` | `archive_white (#FFFFFF)` | **4.5:1** | AA UI control border (`>= 3:1`) |
| `outline (#737873)` | `warm_canvas (#F5F2E9)` | **4.02:1** | AA UI control border (`>= 3:1`) |

### Focus, Scroll Margin, Keyboard & Responsive Layout Hardening

- **Sticky Chrome Clearance ([base.css](../../frontend/src/styles/base.css)):** Added `scroll-padding-top: 84px; scroll-padding-bottom: 84px` on `html` and `scroll-margin-top/bottom: 84px` on `:focus-visible`, ensuring focused form fields and buttons are never hidden under sticky headers or `64px` mobile bottom navigation bars.
- **Caught & Fixed Live Malayalam Responsive Overflow Regressions:**
  1. **PublicShell `<400px` ([PublicShell.module.css](../../frontend/src/layouts/PublicShell.module.css)):** Tightened narrow-mobile header spacing (`--space-xs`), compacted switcher sizing, and collapsed subtitle chrome cleanly at `@media (max-width: 399px)` (`0px` overflow at `320x720`).
  2. **OwnerShell `1024px–1359px` ([OwnerShell.module.css](../../frontend/src/layouts/OwnerShell.module.css)):** Prevented desktop Malayalam header nav links (`"സെർച്ച്"`, `"റിപ്പോർട്ടുകൾ"`, `"ഉടമസ്ഥ അപേക്ഷകൾ"`) from crowding or clipping `LanguageSwitcher` and account links (`0px` overflow at `1280x800`).
  3. **StaffShell `<400px` ([StaffShell.module.css](../../frontend/src/layouts/StaffShell.module.css)):** Initial fix left `16px` horizontal overflow at `320x720` (`320.97px` vs `305px` `clientWidth`) due to `"+ ചേർക്കുക"` width (`101.75px`). Fixed by placing `@media (max-width: 399px)` after base `.intakeCta` / `.intakeLabelShort` rules, hiding `.intakeLabelShort`, and styling `.intakeCta` as a `44x44` icon-only `+` target (`aria-label="കണ്ടെത്തിയ വസ്തു ചേർക്കുക"`). Live Chromium re-verification measured **`horizScrollPx: 0`**, `+45.78px` BrandMark clearance, `+4.0px` CTA-to-menu gap, and `+4.0px` right-edge margin with a cleanly opening drawer and visible `LanguageSwitcher`.

---

## 7. Automated & Live Verification Results (Post-Final-Edit)

All code checks below ran **after the final CSS edit** (and all Python/PostgreSQL/AI checks reflect unchanged Python/backend code):

| Check | Scope & Environment | Result |
| --- | --- | --- |
| Frontend typecheck | `cd frontend && npm run typecheck` (`src/` + `tests/`) | **Passed (`0` errors)** |
| Frontend unit & `axe-core` suite | `vitest run --run --fileParallelism=false` (`15` files, incl. `13` cases in [localization-and-accessibility.test.tsx](../../frontend/tests/localization-and-accessibility.test.tsx): dictionary/placeholder parity, `missingTranslationKeys`, zero idle `localStorage`, EN/ML date/number/`biText`, IME search payload invariance, EN+ML `axe-core` across `8` routes) | **`92 / 92` passed (`93.61s`)**, `0` WCAG violations (`color-contrast` verified numerically & in live Chromium) |
| Production build | `tsc --noEmit && vite build` | **Passed (`173` modules, `4.27s`, zero warnings on dev-only gating)** |
| Frontend dependency audit | `npm audit --omit=dev --json` (`14` prod deps) | **`0` vulnerabilities** |
| Dependency checks (`pip check`) | `.venv/bin/pip check` & `.venv-ai/bin/pip check` | **`No broken requirements found.`** |
| Django system & migration checks | `manage.py check`; `makemigrations --check --dry-run` | **`0` issues, `No changes detected`** |
| Django backend suite | `backend/manage.py test` on disposable PG16 `55444` (`matchmaker_test`) | **`348 / 348` passed (`115.333s`)** |
| Dataset validation suite | `test_prepare_dataset.py`, `test_dataset_collection.py`, `test_phase_4_3.py` | **`15 / 15` passed (`1.146s`)** |
| Pretrained model suite | `.venv-ai` `test_pretrained_model.py` | **`8 / 8` passed (`12.705s`)** |
| AI/ML integration suite | `.venv-ai` `discover -s experiments -p "test_*_ml.py"` on disposable PG16 `55444` | **`41 / 41` passed (`99.708s`)** |
| **Total automated suite** | `92 + 348 + 15 + 8 + 41` | **`504 / 504` passed (`0` failed, `0` skipped)** |
| Live Chromium E2E (EN + ML) | Live authenticated `127.0.0.1:5174` + `8002` (seed DB `55444` cleaned afterward): landing reload persistence, Noto Sans Malayalam/Fraunces `.woff2` HTTP `200`, Malayalam AI search (`POST /api/v1/matching/search/` `200` -> `ITM-C7F617`), owner claims/recovery, staff overview/inventory/claims/handovers, `320x720` & `1280x800` reflow + `StaffShell` drawer | **Passed (`0px` overflow, `0` console errors, `0` HTTP `>=400` responses)** |

---

## 8. Documented Limitations & Manual Verification Disclosures

1. **Manual Desktop Screen-Reader Walkthrough Not Performed:** While `/usr/bin/orca` and `/usr/bin/speech-dispatcher` exist on the host (`espeak-ng` absent from `$PATH`), an interactive spoken-audio walkthrough with Orca or NVDA was **not** executed during this session and must be checked manually before public release. Accessibility verification in Phase 5.12 rests on `axe-core` HTML/ARIA checks across EN and ML routes, computed WCAG 2.2 AA contrast verification, `:focus-visible` / `scroll-margin` rules, and live Chromium layout inspection.
2. **Native Malayalam Copy Review:** Dictionaries (`1,685` keys) use consistent institutional terminology with automated parity validation, but await human native-speaker idiomatic proofreading before production rollout.
3. **Production Deployment Gates Preserved:** Phase 4 AI evaluation readiness (`AI-003`/`AI-007`/`AI-010`), single-process AI rate-limit scope (`OP-001`), external Stitch hero raster licensing (`FE-A01`), email verification (`AUTH-002`), and host retention/cookie gates (`KI-013`/`KI-014`) remain unchanged and clearly disclosed.
