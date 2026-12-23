# Phase 5.6 — AI-Powered Multimodal Search

**Verdict — READY WITH DOCUMENTED LIMITATIONS.** Authenticated multimodal search (`/search`) is implemented across English, Malayalam, Manglish, transient photo upload (`JPEG`/`PNG`), combined hybrid retrieval, and saved open `LostReport` anchors using live `POST /api/v1/matching/search/` and the pinned Phase 4.8/4.14 OpenCLIP + TF-IDF pipeline. An idempotent local demo-data CLI (`seed_local_demo_data`) resolves empty catalog/category/location startup cleanly on explicit developer invocation without touching evaluation datasets or persistent `55432` data automatically. Phase 5.7 (match detail & claim link), 5.8–5.10 (staff inventory/claims/handover), and full independent AI evaluation/production deployment remain gated ahead.

## Scope & Implementation Summary

- **Idempotent Local Demo Seeding ([seed_local_demo_data.py](../../backend/inventory/management/commands/seed_local_demo_data.py), [tests_demo_seed.py](../../backend/inventory/tests_demo_seed.py)):**
  - Enforces `DEBUG=1` (or explicit `--allow-non-debug` in automated tests) and `--confirm-local-demo` before writing any records.
  - Creates 8 active EN/ML categories (`wallets`, `bags`, `umbrellas`, `bottles`, `earphones`, `watches`, `chargers`, `keys`), fictional `"Demo Campus Archive"` (`slug="demo-campus-archive"`) with public catalog enabled, 3 active locations (`Central Library Desk`, `North Courtyard Desk`, `Student Union Booth`), unusable-password staff/admin/operator accounts, 6 synthetic Pillow-drawn PNG found items approved through separation-of-duty (`publication.request_publication` + `publication.publish`), and real OpenCLIP embeddings (`register_model_version` + `refresh_embeddings_for_model(..., num_threads=2)`), without mixing any evaluation/personal photos or fabricating claims/recoveries.
  - Persistent local PostgreSQL (`55432`) remains intentionally unseeded until approved and run by the owner:
    ```bash
    set -a && source .env && set +a && DJANGO_DEBUG=1 .venv-ai/bin/python backend/manage.py seed_local_demo_data --confirm-local-demo
    ```
- **Same-Origin Typed Matching API Client ([matchingApi.ts](../../frontend/src/api/matchingApi.ts)):**
  - Enforces `credentials: "same-origin"`, `cache: "no-store"`, and fresh CSRF tokens (`GET /api/v1/auth/csrf/`) across JSON (`text` and saved open `lost_report_id` queries) and multipart `FormData` (`image` and `combined` queries with repeated `location_ids` keys).
  - Never mixes `lost_report_id` with ad hoc query inputs, enforces runtime response schema validation (`max 3` cards, `/item-images/public/` previews only, exact `"No close match."`, `requires_staff_verification`), and preserves actionable error mapping (`400`, `403`, `404`, `413`, `415`, `429` with `Retry-After`, `503`, `500`).
- **Multimodal Search Workspace & Components:**
  - [SearchWorkspacePage.tsx](../../frontend/src/pages/SearchWorkspacePage.tsx), [searchUtils.ts](../../frontend/src/features/search/searchUtils.ts), [SearchLoadingPanel.tsx](../../frontend/src/features/search/SearchLoadingPanel.tsx), [SearchResultsSection.tsx](../../frontend/src/features/search/SearchResultsSection.tsx), and [search.module.css](../../frontend/src/features/search/search.module.css) replace the `/search` placeholder in [AppRoutes.tsx](../../frontend/src/routing/AppRoutes.tsx) while preserving `?mode=text|image|combined` and `?source=report[&report=<uuid>]` shortcuts from [OwnerReportsListPage.tsx](../../frontend/src/pages/OwnerReportsListPage.tsx) and [OwnerReportDetailPage.tsx](../../frontend/src/pages/OwnerReportDetailPage.tsx).
  - Enforces non-sensitive URL parameters (zero query text or file data in the URL), zero `localStorage`/`sessionStorage` persistence, `AbortController` + generation counter cancellation, explicit `expanded` widening, date bounds + `include_unknown_dates`, `open`-only saved-report selection (with warning banners when directly linking non-open reports), hidden similarity/confidence percentages, exact `"No close match."`, and mandatory staff ownership verification guidance.
- **Phase 5.5 Draft Guidance & Shared Accessibility/Reflow Fixes:**
  - Aligned empty category/location warnings in [LostReportForm.tsx](../../frontend/src/features/owner/LostReportForm.tsx) so `Save as draft` stays available when categories exist even with `0` locations while `Submit lost-item report` requires `>= 1` eligible location.
  - Updated [ImageUpload.tsx](../../frontend/src/components/images/ImageUpload.tsx) (`<span>` -> `<label htmlFor={inputId}>`) for `axe-core` semantic association and [Images.module.css](../../frontend/src/components/images/Images.module.css) `.previewCard` flex wrapping so `"Replace photo"` never clips in Combined mode at narrow desktop/tablet widths (`1015px`).

## Verification

| Check | Result |
| --- | --- |
| `npm run typecheck` (`tsc --noEmit` + `tsconfig.test.json`) | Passed (`0` errors) |
| `npm test -- --run` (Vitest + RTL + `user-event` + `axe-core`) | Passed (**`53/53`** across `9` test files, `0` failed, `0` skipped, `0` WCAG violations) |
| `npm run build` (`vite build`) | Passed (`3.06s`, `136` modules transformed) |
| `npm audit --omit=dev --json` | Passed (`0` vulnerabilities) |
| Django `check` & `makemigrations --check --dry-run` | Passed (`System check identified no issues`, `No changes detected`) |
| Full Django `manage.py test --noinput` (disposable PG16 `55444`) | **`331/331`** passed (`0` failed/skipped, incl. `tests_demo_seed.py`) |
| Dataset `unittest` (`test_prepare_dataset`, `test_dataset_collection`, `test_phase_4_3`) | **`15/15`** passed |
| AI ML integration `unittest discover -s experiments -p 'test_*ml.py'` | **`41/41`** passed |
| Pretrained model `unittest experiments/test_pretrained_model.py` | **`8/8`** passed |
| Total verified automated checks | **`448/448`** passed (`395` backend/dataset/AI + `53` frontend) |
| `pip check` (`.venv` & `.venv-ai`) | Passed (`No broken requirements found`) |
| OpenCLIP `seed_local_demo_data` + idempotency on disposable PG16 (`55444`) | Pass #1: `6` eligible / `6` encoded / `0` failed; Pass #2: `6` already ready / `0` duplicates |
| Live Chromium E2E on OpenCLIP backend (`55444`) | Verified unauthenticated redirect, EN/ML text, photo upload, combined hybrid, exact `"No close match."`, open-only report dropdown & saved-report match, `429` rate limit UI, `404` foreign report isolation, logout cleanup, `0px` horizontal overflow (`320`–`1920px`), `1015px` `.previewCard` fix |
| Restored dev `127.0.0.1:5174` + `.venv-ai` Django `8002` + PG16 (`55432`) | `/api/health/` HTTP `200` (`database: ready`, `signed_in: false`) |

## Remaining Limitations & Follow-Up

- Persistent local PG16 (`55432`) remains unseeded until owner approval/execution; ordinary `.venv` backend leaves `/api/v1/matching/search/` returning `503 matching_unavailable` cleanly handled in UI, while `bash experiments/start_matching_backend.sh` (or `.venv-ai`) enables live OpenCLIP inference.
- Search result detail routes (`/search/match/:itemId`), staff claim review, and handover workflows remain Phase 5.7–5.10 milestones; Phase 4 model card research/English intended-use limits and `is_provisional=true` thresholds remain unchanged (`AI-003`, `AI-007`, `AI-010`, `OP-001`, `OP-002`).
- Headless webview Playwright policy prevents `page.evaluate` direct reads of `localStorage`; empty Web Storage (`localStorage.length === 0`, `sessionStorage.length === 0`) is verified directly via Vitest alongside clean browser reload/logout state resets.
