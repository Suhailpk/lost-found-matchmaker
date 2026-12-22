# Phase 5.7 — Search Results Detail and Item Comparison

**Verdict — READY WITH DOCUMENTED LIMITATIONS.** Authenticated search result refinement, ranked candidate comparison, live public catalog re-verification (`/search/match/:itemId`), accessible multi-photo public gallery with enlargement modal, side-by-side query comparison, unavailable/`404`/revoked-image handling, and explicit claim entry (`/owner/claims/new?item=<uuid>`) are implemented and verified without modifying Phase 4 models, frozen thresholds, or backend authorization contracts. Claim submission & verification remain Phase 5.9, and staff catalog/handover workflows remain Phases 5.8–5.10.

## Scope & Implementation Summary

- **Live Public Catalog Client ([catalogApi.ts](../../frontend/src/api/catalogApi.ts)):**
  - Enforces client UUID validation before calling `GET /api/v1/catalog/{item}/` (`credentials: "same-origin"`, `cache: "no-store"`), resolving public projection (`public_id`, `description_en`, `description_ml`, `category`, `location.label`, `previews`).
  - Centralizes `isValidPublicPreviewUrl()` (`/^\/item-images\/public\/<uuid>\/<uuid>\/$/i`) shared by both [catalogApi.ts](../../frontend/src/api/catalogApi.ts) and [matchingApi.ts](../../frontend/src/api/matchingApi.ts), blocking unauthorized, external, malformed, or private photo paths.
  - Maps `404` / invalid IDs to exact neutral `ITEM_UNAVAILABLE_MESSAGE` (`"This item is no longer available in the public archive."`) without leaking underlying status (`reserved`, `returned`, `unpublished`, `org disabled`).
- **In-Memory Authenticated Search Session ([SearchSessionContext.tsx](../../frontend/src/features/search/SearchSessionContext.tsx), [AppRoutes.tsx](../../frontend/src/routing/AppRoutes.tsx)):**
  - Mounted above `<Routes>` keyed cleanly by verified session user (`username` retained across `"unknown"` route-change re-checks, resetting immediately to `"__guest__"` on `"guest"`, `"expired"`, `"unavailable"`, `"authenticated_unresolved"`, or user switch).
  - Keeps query text, transient `File`, saved report snapshot, ranked results (`<= 3`), candidate compare checkboxes, live catalog overrides, and `404` invalidations strictly in React memory (`0` Web Storage, `0` sensitive URL params). Returning from `/search/match/:itemId` via `"Back to possible matches"` restores results without re-submitting `POST /api/v1/matching/search/`.
- **Enhanced Search Results, Gallery & Item Comparison:**
  - [SearchResultsSection.tsx](../../frontend/src/features/search/SearchResultsSection.tsx): Displays factual backend position labels (`Result X of N`), active query summary, quick refine/clear actions, inline `"Compare candidates"` drawer toggle, and real-time sync with `unavailableItemIds` and `liveCatalogById` when a candidate's public status or photos change.
  - [PublicImageGallery.tsx](../../frontend/src/features/search/PublicImageGallery.tsx): Renders primary `4:3` preview with missing/revoked fallback (`ImageFallback` + warning alert), keyboard-navigable (`ArrowLeft`/`ArrowRight`/`Home`/`End`) thumbnail strip, and accessible enlarged preview `Dialog` (`size="lg"`).
  - [CandidateComparisonPanel.tsx](../../frontend/src/features/search/CandidateComparisonPanel.tsx): Select/deselect up to `3` returned candidates in exact backend rank order side by side with zero frontend re-ranking or fabricated confidence scores.
  - [MatchDetailPage.tsx](../../frontend/src/pages/MatchDetailPage.tsx) (`/search/match/:itemId`): Runs fail-closed live catalog check (`AbortController` + generation guard), side-by-side comparison against text/photo/combined/saved-report context (showing explicit `"Comparison context unavailable"` on hard reload or direct link), human ownership-verification guidance, and explicit `"Start ownership claim"` CTA routing to `/owner/claims/new?item=<uuid>` without creating automatic claims.
  - [WorkspacePlaceholderPage.tsx](../../frontend/src/pages/WorkspacePlaceholderPage.tsx) & [AppRoutes.tsx](../../frontend/src/routing/AppRoutes.tsx): Updated `/owner/claims*` placeholders to Phase `5.9` and surfaced explicit non-claim-created status when arriving with `?item=<uuid>`.

## Verification

| Check | Result |
| --- | --- |
| `npm run typecheck` (`tsc --noEmit` + `tsconfig.test.json`) | Passed (`0` errors) |
| `npm test -- --run` (Vitest + RTL + `user-event` + `axe-core`) | Passed (**`56/56`** across `10` test files incl. [match-detail-comparison.test.tsx](../../frontend/tests/match-detail-comparison.test.tsx), `0` failed, `0` skipped, `0` WCAG violations) |
| `npm run build` (`vite build`) | Passed (`141` modules transformed in `3.55s`) |
| `npm audit --omit=dev --json` | Passed (`0` vulnerabilities across `14` prod deps) |
| `pip check` (`.venv` & `.venv-ai`) | Passed (`No broken requirements found`) |
| Django `check` & `makemigrations --check --dry-run` | Passed (`System check identified no issues`, `No changes detected`) |
| Full Django `manage.py test --noinput` (disposable PG16 `55444`) | **`331/331`** passed (`0` failed/skipped) |
| Dataset `unittest` (`test_prepare_dataset`, `test_dataset_collection`, `test_phase_4_3`) | **`15/15`** passed (`1.316s`) |
| AI ML integration `unittest discover -s experiments -p 'test_*ml.py'` | **`41/41`** passed (`122.943s`) |
| Pretrained model `unittest experiments/test_pretrained_model.py` | **`8/8`** passed (`13.454s`) |
| Total automated test suite | **`451/451`** passed (`395` backend/dataset/AI + `56` frontend) |
| Live Chromium E2E on OpenCLIP backend (`55444`) | Verified unauthenticated `/search` redirect, EN text (`black matte`), photo upload, combined search + inline compare, live `/search/match/:itemId`, `Photo 1/2` thumbnail switch & zoom dialog, `"Back to possible matches"` (`0` extra `POST /matching/search/`), explicit `/owner/claims/new?item=...` (`0` claim POSTs), hard reload `"Comparison context unavailable"`, `404`/malformed unavailable views (`0` claim actions), `0px` horizontal overflow (`320`–`1920px`), `0` console errors, logout cleanup |
| Restored dev `127.0.0.1:5174` + `.venv-ai` Django `8002` + PG16 (`55432`) | `/api/health/` HTTP `200` (`database: ready`); owner-populated synthetic demo catalog (`count: 6`) intact |

## Remaining Limitations & Follow-Up

- `/owner/claims/new?item=<uuid>` routes to the Phase `5.9` placeholder (making missing claim submission explicit rather than presenting a fake confirmation); full claim & evidence workflows are scheduled for Phase `5.9`.
- Staff found-item catalog, publication moderation, and custody transfer/handover workflows remain Phases `5.8`–`5.10`; persistent `55432` currently holds owner-seeded synthetic demo data (`Demo Campus Archive`, `count: 6`).
- Phase 4 model-card intended-use limits, `is_provisional=true` thresholds, incomplete primary staged dataset (`5/30`), and worker admission gates (`AI-003`, `AI-007`, `AI-010`, `OP-001`, `OP-002`) remain unchanged.
