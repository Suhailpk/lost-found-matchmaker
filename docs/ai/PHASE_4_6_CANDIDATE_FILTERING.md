# Phase 4.6 — Authorized Location & Date Candidate Filtering Report

**Module:** `backend/matching/candidates.py` (`select_candidates`, `revalidate_candidates`)  
**Tests:** `backend/matching/test_candidates.py` (`9` PostgreSQL 16 integration tests)  
**Notebook:** `experiments/notebooks/03_location_date_filtering.ipynb` (Kernel: `Lost & Found Matchmaker AI`)

---

## 1. Architecture & Authorization Reuse

`select_candidates(actor, filters, report_id=None)` performs zero database writes, exposes zero ORM models or private storage paths, and reuses Phase 3 read boundaries strictly:

- **Actor:** Requires an authenticated, DB-verified active user (`is_active=True`). Staff privileges never expand matching scope.
- **Public Inventory:** Queries `inventory.authorization.public_found_items()` (listed items, active opt-in organizations, active custody sites & categories, current published `PublicationReview` matching site/category/label, and sensitivity eligibility).
- **Previews:** Prefetches `inventory.image_access.public_images()` (`visibility=PUBLIC`, `deletion_requested_at IS NULL`, valid `preview_token` inside `publication_review.preview_tokens`, non-empty derivative). Items with an approved photo exception remain text-eligible with `previews=()` and `has_photo_exception=True`.
- **Saved Reports:** Uses `inventory.authorization.own_lost_reports(actor)` and `inventory.lost_reports.eligible_lost_report_locations()`. Rejects draft, closed, or foreign reports generically (`InvalidCandidateScopeError`), preserves stored `LostReportLocation` rows untouched when a previously selected site becomes inactive, and emits a generic notice.
- **Revalidation (`revalidate_candidates`):** Re-checks actor, report status, filters, `publication_revision`, and approved preview tokens before future result delivery, excluding any changed candidate.

---

## 2. Selected Location & Date Policies

### Location Policy
- One or more valid public `Location.public_id` UUIDs across one or more participating organizations, filtered strictly against `FoundItem.custody_location`.
- Duplicate UUIDs are deduplicated deterministically; empty, malformed, nonexistent, inactive, or opted-out location IDs fail with one generic `InvalidCandidateScopeError` (no existence disclosure).
- Optional `Category.public_id` filter (`is_active=True`); category is never inferred as mandatory from query text.
- Explicit search expansion (`expanded=True`) allows broader permitted locations/dates for a saved report while still enforcing full location and publication authorization. Zero matches never trigger automatic expansion.

### Date Policy (`FoundItem.found_on`)
- Inclusive `found_from` and `found_until` bounds against `FoundItem.found_on` (never substituting `created_at` or `received_at`).
- Rejects malformed, reversed (`found_from > found_until`), and future (`> timezone.localdate()`) dates.
- **No date bounds supplied:** `include_unknown_dates` defaults to **`True`** (unknown `found_on IS NULL` included unless `include_unknown_dates=False` is explicitly set).
- **Date bounds supplied:** `include_unknown_dates` defaults to **`False`** (unknown `found_on IS NULL` excluded unless `include_unknown_dates=True` is explicitly set).

---

## 3. PostgreSQL Performance & Verification

Measured on disposable PostgreSQL 16.16 using `CaptureQueriesContext` and `EXPLAIN ANALYZE` (`257/257` total backend tests passing, `15/15` dataset tests passing, `0` schema migrations added):

| Candidate Scale | Returned Items | SQL Queries | Wall Time (ms) | Notes |
| --- | ---: | ---: | ---: | --- |
| 30 candidates | 30 | 4 | 21.86 | Constant query count (no N+1) |
| 100 candidates | 100 | 4 | 29.09 | Constant query count (no N+1) |
| 300 candidates | 300 | 4 | 65.12 | `EXPLAIN ANALYZE` execution `22.413 ms`, no extra indexes needed |

---

## 4. Known Limitations & Pre-4.7 Review Notes

- Candidate filtering is independent of ranking (TF-IDF, embeddings, and REST search endpoints are deferred to Phases 4.7–4.15).
- **Pre-Phase 4.7 Phase 4.5 Review Concerns:** Before integrating Phase 4.5 preprocessing with Phase 4.7 TF-IDF scoring, review two targeted items: (1) ensuring contextual phrase mappings respect word boundaries rather than arbitrary substrings, and (2) handling accented Latin brand names or unknown words cleanly in Latin tokenization.
- Local dataset `dataset/v01` remains unchanged (`ready_for_pilot_experimentation = true`, `ready_for_final_evaluation = false` pending owner confirmations).
