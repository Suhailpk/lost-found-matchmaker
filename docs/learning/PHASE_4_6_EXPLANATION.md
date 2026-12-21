# Phase 4.6 Learning Guide — Location and Date Candidate Filtering

## 1. Why Candidate Filtering Runs Before AI Ranking

In a real lost-and-found platform, you must **never** score unauthorized, reserved, returned, or wrong-location items and filter them out afterward—that wastes CPU and risks leaking restricted listings. Instead, **candidate filtering** runs first in PostgreSQL so only eligible, public-safe items reach the AI ranker.

## 2. Django ORM Queries: AND vs. OR (`Q` Objects)

- **Chained `.filter(...)` = `AND`:** Every `.filter()` condition must hold true together (e.g., `status='listed'` AND `custody_location IN selected_locations` AND `category = selected_category`).
- **`Q(...) | Q(...)` = `OR`:** Used when items can satisfy either branch—most importantly when combining a date window with unknown dates: `(found_on >= from AND found_on <= until) OR found_on IS NULL`.
- **Avoiding N+1 queries:** `select_related()` joins single-row relations (`category`, `custody_location`, `publication_review`) in SQL, while `prefetch_related(Prefetch(...))` loads all approved `ItemImage` previews in **one** extra query regardless of whether there are 30 or 300 items.

## 3. SQL `NULL` Semantics for Unknown Discovery Dates

In SQL three-valued logic, comparing `NULL >= '2026-12-01'` evaluates to `UNKNOWN`, not `TRUE`! So PostgreSQL automatically drops items with unknown `found_on` (`NULL`) whenever you filter a date range.
- **Without date bounds:** Users want to see all items at a location, so `include_unknown_dates` defaults to `True`.
- **With date bounds:** Users asked for a specific timeframe, so `include_unknown_dates` defaults to `False` unless they explicitly opt in (`include_unknown_dates=True`).
- We **never** substitute `created_at` or `received_at` for `found_on`, because an item found last month might be entered into the database today!

## 4. Custody Location vs. Discovery Location

Found items store both where someone thinks it was picked up (`found_location`) and where staff currently hold it (`custody_location`). Filtering uses **`custody_location`** consistently with the Phase 3 public catalog and transfer workflow, while keeping private `found_location_hint` details hidden.

## 5. Explicit Expansion vs. Implicit Widening

If a narrow search returns `0` items, the system **never** silently widens locations or dates behind the user's back—that would violate user expectations and privacy boundaries. Instead, users submit an explicit expanded-search request (`expanded=True`), and every expanded location must still pass organization opt-in and active-site checks.

## 6. Revalidation Before Result Delivery

Between selecting candidates and finishing AI scoring, an item could be claimed/reserved, unpublished, or have an approved photo revoked. `revalidate_candidates` re-checks actor status, publication revisions, and image preview tokens, dropping any changed item before returning results.

---

## Interview Questions & Practical Answers

1. **Q: Why filter on `custody_location` and `public_found_items()` before running TF-IDF or CLIP?**  
   **A:** It enforces multi-tenant authorization, publication review, and claim-reservation rules at the database level so restricted items never enter scoring, reduces candidate set size for CPU efficiency, and guarantees zero unauthorized exposure.

2. **Q: Why does `WHERE found_on >= '2026-12-01'` exclude rows where `found_on IS NULL`, and how should search handle it?**  
   **A:** In SQL, comparisons with `NULL` evaluate to `UNKNOWN` (filtered out by `WHERE`). Our policy excludes `NULL` dates by default when the user specifies a date range, includes them when no date range is given, and exposes an explicit `include_unknown_dates` toggle rather than substituting `created_at`.

3. **Q: How do you avoid exposing whether a restricted or inactive location UUID exists?**  
   **A:** Validate all requested location UUIDs against `eligible_lost_report_locations()` and raise the exact same generic validation error whether a UUID is nonexistent, inactive, or belongs to an organization with `public_catalog_enabled=False`.
