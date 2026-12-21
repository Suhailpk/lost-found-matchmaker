# Proposed AI architecture

Keep the modular Django monolith and PostgreSQL 16. The `matching` app currently contains only the generated scaffold and is already installed. Experiments live separately. The production matching service consumes approved inventory through existing query boundaries. It returns a narrow public projection and never performs claim state transitions.

## Existing components to reuse

| Component | Reuse and boundary |
| --- | --- |
| FoundItem, Category | Stable public UUID, current category and custody site, optional found_on date. Intake text and exact discovery hints stay private. |
| PublicationReview | Published reviewed English/Malayalam descriptions, approximate location label, revision and preview token set. |
| ItemImage | Public UUID, approved sanitized derivative and preview_token. Original remains restricted. Deletion requests immediately hide images. |
| Organization, Location | Active and opt-in organization, active custody site and permitted selected locations. |
| LostReport, LostReportLocation | Owner scope, open status, bilingual text, date and selected locations. Staff receive no access through the matching path. |
| Claim | Existing claim submission rechecks item eligibility. Approval reserves an item, removing its public availability. |
| DisputeHold | Reuse `operations.holds.item_held` and `report_held` for source-derived cleanup. Holds preserve data, with visibility still controlled by publication and authorization. |
| [inventory.authorization](../../backend/inventory/authorization.py) | `public_found_items()` and `own_lost_reports(actor)`. Lazy querysets with current state checks. |
| [inventory.image_access](../../backend/inventory/image_access.py) | `public_images()` joins public eligible items, approved image tokens, public visibility, nonempty derivative and absence of deletion request. |
| [inventory.lost_reports](../../backend/inventory/lost_reports.py) | `eligible_lost_report_locations()` and owner-selected location workflow. |
| [operations.search](../../backend/operations/search.py) | `catalog_keyword_candidates` already compares reviewed fields with optional NFC normalization. Use as baseline. |
| [inventory.api](../../backend/inventory/api.py) and [image views](../../backend/inventory/image_views.py) | Public item projection and revision-bound preview route. Use safe existing fields and fresh derivative URLs. |

## Inventory processing

```mermaid
flowchart TD
    A["Staff approves publication"] --> B["Read current eligible inventory"]
    B --> C["Reviewed bilingual labels and category"]
    B --> D["Approved sanitized derivative"]
    C --> E["Refresh word and character TF-IDF index"]
    D --> F["Decode and apply model preprocessing"]
    F --> G["Generate normalized image vector"]
    G --> H["Versioned embedding row"]
    H --> I["Exact candidate score"]
    E --> I
    J["Revision, approval, tenant or retention change"] --> K["Hide stale data immediately at read time"]
    K --> L["Reconcile and refresh eligible sources"]
    L --> B
```

Refresh after successful publication commits and via an idempotent bounded management command. Do no CPU inference while holding a publication or custody transaction. Use revision, token, source checksum and model recipe as evidence of freshness. Commands reconcile current data even if an optional post-commit signal was missed. Do not treat the audit table as a durable task queue. [Embedding lifecycle](EMBEDDING_DESIGN.md)

## Search workflow

```mermaid
flowchart TD
    A["Authenticated search"] --> B["Validate permitted locations and dates"]
    B --> C["Select current public candidates"]
    C --> D["Text input"]
    C --> E["Private image input"]
    D --> F["NFC, language variants and local translation"]
    F --> G["TF-IDF and text encoder"]
    E --> H["Validate, strip metadata and preprocess"]
    H --> I["Temporary image vector and cleanup"]
    G --> J["Compare eligible candidate features"]
    I --> J
    J --> K["Aggregate photos per item and calibrate scores"]
    K --> L["Reject below threshold and rank"]
    L --> M["Recheck all scope and revisions"]
    M --> N{"Any qualifying distinct items?"}
    N -->|Yes| O["Up to three safe public items"]
    N -->|No| P["No close match."]
    O --> Q["User may initiate existing claim"]
    Q --> R["Human evidence verification and release"]
```

Image input and text input are optional alternatives. Combined search processes both when explicitly supplied. Cleanup always runs, including validation and inference errors. An invalid request, unavailable model or interrupted service uses an error response. [Privacy](PRIVACY_AND_SECURITY.md) · [Ranking](MATCHING_AND_RANKING.md).

## Candidate selection

**Approved boundaries.** Begin from `public_found_items()`: listed, active opt-in organization, active custody location and category, current published review matching category/site/public label, sensitivity eligibility. Images begin from `public_images()`. Use only reviewed text and sanitized previews.

**Implemented filter contract (Phase 4.6, `backend/matching/candidates.py`).** Accept one or more public location UUIDs (nonempty), validate them against current participating active locations (`eligible_lost_report_locations()`), and filter on **custody_location**. One selected location may belong to each of several organizations. A saved report starts from the active owner and open report (`own_lost_reports`), intersects submitted selection with its still-eligible linked locations, and validates an explicit expansion (`expanded=True`) if the owner supplies additional eligible sites. Direct ad hoc search can select any current public-eligible site. Staff roles grant no additional match scope. Invalid, unknown or restricted identifiers share a generic invalid-scope response (`InvalidCandidateScopeError`). If an existing report selection became unavailable, exclude it and notify the owner generically, preserving saved links. See [Phase 4.6 report](PHASE_4_6_CANDIDATE_FILTERING.md).

Use inclusive optional `found_from` and `found_until` dates against `FoundItem.found_on`. Reject malformed, reversed and future dates. Do not substitute receipt time for discovery. Proposed default with a date filter is to exclude unknown dates unless `include_unknown_dates=true`; without date restrictions unknown dates are included. Show effective filtering and a separate explicit unknown-date toggle. Lost dates may be suggested as an initial found-date range, with the user choosing any wider interval. An expanded search is a new explicit request with revised location/date options, and never bypasses the base scope. No automatic relaxation on an empty result. Optional category as a user filter, with no inferred category treated as a mandatory filter.

Score only the permitted snapshot and re-run candidate scope immediately before response, including selected location/date filters, fresh actor, owner/open status, public review revision and matching image tokens. Drop changed candidates and changed features rather than leaking stale scores or results. Do not silently broaden the search. If a race leaves fewer than three, return fewer or refill only from independently scored, still-eligible candidates. The final check covers search-time state and cannot retract bytes already delivered. The preview route and claim command remain guarded when later requested. Existing image routes and claim services independently recheck eligibility when invoked.

## Proposed module layout

Keep this small and add files only when the corresponding milestone needs them.

```text
backend/matching/
  preprocessing.py       # normalize text and prepare query images
  candidates.py          # ORM eligibility and safe candidate snapshots
  keywords.py            # TF-IDF, index lifecycle
  encoders.py            # paired image and text encoders
  embeddings.py          # versioned persistence and refresh
  ranking.py             # candidate scoring, fusion and rejection
  services.py            # orchestrate searches, privacy cleanup
  models.py              # two planned embedding models
  api.py                 # authenticated DRF adapter
  urls.py
  management/commands/   # bounded index/embedding maintenance
  tests/                 # pure unit, PostgreSQL/API and concurrency cases
experiments/
  notebooks/             # notebook sources, cleared outputs
  evaluation/            # offline runner, metrics, plots with safe aggregates
  templates/             # empty manifest/query schema and example shapes
dataset/                 # ignored local photos and private answer key
```

Proposed interfaces are ordinary functions and small encoder objects. `select_candidates(actor, filters, report_id=None)` returns only safe immutable snapshots. `normalize_query(text)` returns original-safe and normalized alternatives with preprocessing version. `fit_keywords(snapshot)` builds vocabulary and sparse vectors, `score_keywords(query, index)` returns per-item scores. `encode_image(rgb)` and `encode_text(text)` return one finite normalized vector in the same recipe space. `refresh_embeddings(model_version, limit)` works on eligible images and commits guarded results. `rank_candidates(snapshot, signals, calibration)` returns ephemeral item scores. `search(actor, inputs, filters)` coordinates, cleans and filters again. No external service, message broker or generic plugin abstraction initially.

Offline code reads only the staged manifest and approved pictures, exports aggregate experiment results, and later imports tested pure scoring/preprocessing logic. Django services manage authorization and storage. Avoid copying ORM logic into notebooks used by the app. Put test fixtures into isolated PostgreSQL and temporary storage.

> **Phase 4.8 Selected Encoder Contract:** `experiments/selected_model_recipe.json` (`v4.8.0`) pins MIT-licensed `laion/CLIP-ViT-B-32-laion2B-s34B-b79K` (`1a25a446712ba5ee05982a381eed697ef9b435cf`, `512`-D FP32 L2 vectors, `224x224` input, `77` max text tokens), verified via [pretrained_adapter.py](../../experiments/pretrained_adapter.py) (`local_files_only=True`, SHA-256 pre-load checks) ahead of Phase 4.9 production `encoders.py` integration. See [Phase 4.8 report](PHASE_4_8_MODEL_SELECTION_REPORT.md).

> **Phase 4.9 Preprocessing & Encoder Integration:** Reusable `image_preprocessing.py` (`v4.9.0`) and `encoders.py` (`v4.9.0`) in `backend/matching/` implement the pinned `224x224` bicubic + `(mean, std)` transform (`4.768e-07` parity vs `AutoProcessor`), lazy thread-safe `DualEncoder` (`911.47 MB` single-process peak RSS), `try/finally` ephemeral query cleanup, and offline atomic `.npz` gallery generation (`17` approved external gallery images). See [Phase 4.9 report](PHASE_4_9_IMAGE_PREPROCESSING_AND_EMBEDDINGS.md).

> **Phase 4.10 Embedding Database Persistence:** Implemented owner-approved `EmbeddingModelVersion` and `ItemEmbedding` (`backend/matching/models.py`, `matching/0001`–`0003`), PostgreSQL `ArrayField(FloatField)` storage (`4,116 B` mean dense `pg_column_size`), lock-free two-phase inference/reconciliation in [embeddings.py](../../backend/matching/embeddings.py), hold-aware retention purge in [image_services.py](../../backend/inventory/image_services.py), and idempotent [refresh_embeddings.py](../../backend/matching/management/commands/refresh_embeddings.py). Registered `clip-vit-b32-laion2b-fp32` (`id=1`) on local PostgreSQL `55432`. See [Phase 4.10 report](PHASE_4_10_EMBEDDING_DATABASE_INTEGRATION.md).

> **Phase 4.11 Text-to-Image Retrieval:** Added [similarity.py](../../backend/matching/similarity.py) (`v4.11.0`) and [text_image.py](../../backend/matching/text_image.py) (`v4.11.0`) plus bounded live derivative SHA-256 freshness (`get_fresh_ready_embeddings()`) and bounded missing-file retry fixes in `embeddings.py`. Achieves `25/28` (`0.8929`) Top-1 / `27/28` (`0.9643`) Top-3 / `0.9286` MRR@3 (`178.24 ms` warm mean, `12` PG queries) on the `10`-item `32`-query calibration cohort. See [Phase 4.11 report](PHASE_4_11_TEXT_TO_IMAGE_MATCHING.md).

> **Phase 4.12 Image-to-Image Retrieval:** Added [image_image.py](../../backend/matching/image_image.py) (`v4.12.0`, pathless `bytes | BinaryIO` uploads, mandatory `verify_checksums=True`, `0o700`/`0o600` ephemeral temp lifecycle cleanup, per-photo live SHA-256 revalidation, and duplicate-source evaluation guards `check_evaluation_pair_independence()`) plus `artifact_dir` encoder cache-key isolation in [encoders.py](../../backend/matching/encoders.py). Warm PG16 retrieval measures `288.80 ms` mean (`859.51 MB` RSS, `12` PG queries); real multi-view evaluation stays pending owner photo confirmation. See [Phase 4.12 report](PHASE_4_12_IMAGE_TO_IMAGE_MATCHING.md).

## Illustrative API proposal for 4.15

`POST /api/v1/matching/search/` using session authentication and CSRF. JSON is for text or saved report input; image and combined requests use multipart with one file field `image` and a validated JSON metadata part. Restrict method and content types, enforce exactly valid mode inputs, reject unknown fields. Saved report text/locations are server-derived, with explicit overrides as described above. Optional `report_id` uses an owner-scoped open report, never trusts client-supplied owner identity. Explicit ad hoc text overrides saved text only when requested; 4.15 must settle validation and precedence.

Illustrative text query, UUIDs refer to staged fixtures only:

```json
{
  "mode": "text",
  "text": "Chuvanna zip ulla karutha bag",
  "location_ids": ["11111111-1111-4111-8111-111111111111"],
  "found_from": "2026-12-01",
  "found_until": "2026-12-15",
  "include_unknown_dates": false,
  "expanded": false
}
```

Image metadata uses mode `image`, omits text and supplies a multipart image. Combined mode supplies both text and image. A possible response showing the existing item allowlist (illustrative only):

```json
{
  "results": [{
    "public_id": "22222222-2222-4222-8222-222222222222",
    "category": {"public_id": "33333333-3333-4333-8333-333333333333", "name_en": "Backpack", "name_ml": "ബാഗ്"},
    "description_en": "Black backpack",
    "description_ml": "കറുത്ത ബാഗ്",
    "location": {"label": "Central station"},
    "previews": []
  }],
  "message": null,
  "effective_filters": {
    "location_ids": ["11111111-1111-4111-8111-111111111111"],
    "found_from": "2026-12-01",
    "found_until": "2026-12-15",
    "include_unknown_dates": false,
    "expanded": false
  }
}
```

The item in this illustration follows the existing `public_item_data` projection. The future response also includes effective filters (only already permitted IDs and chosen dates). A no-match success has `{"results": [], "message": "No close match."}`. Response never includes scores, internal IDs, evidence, storage keys or private candidate fields. Use generic 400 for invalid input, 403 for authentication/CSRF failure, 429 for resource limits and 503 for unavailable inference. Reuse existing claim initiation after an explicit user action.

> **Phase 4.15 Implemented REST Integration:** Implemented **`POST /api/v1/matching/search/`** ([matching/urls.py](../../backend/matching/urls.py), [matching/api.py](../../backend/matching/api.py), [matching/search_service.py](../../backend/matching/search_service.py), [matching/upload_security.py](../../backend/matching/upload_security.py), [matching/admission.py](../../backend/matching/admission.py), and `cleanup_matching_temp_files`). Supports JSON (`mode="text"` or `lost_report_id`) and `multipart/form-data` (`mode="image"` or `"combined"` with `query_image`), rejects mixed `lost_report_id` + ad hoc inputs cleanly, enforces `MatchingUploadSecurityMiddleware` ahead of `CsrfViewMiddleware`, keeps core `.venv` free of ML imports at startup (`503 matching_unavailable`), provides `.venv-ai` launch script `experiments/start_matching_backend.sh`, and projects `public_item_data`-aligned results pointing directly to `/item-images/public/<revision>/<image_id>/` and existing `POST /api/v1/owner/claims/`. See [Matching API Contract](MATCHING_API_CONTRACT.md).
>
> **Phase 4.17 Runtime Optimizations (`DEFAULT_MAX_THREADS=2`):** Added thread-safe bounded `KeywordIndex` LRU cache (`MAX_KEYWORD_INDEX_CACHE=8` keyed by `corpus_fingerprint`) in `keywords.py`, lightweight `values_list` / `ReadyEmbeddingRecord` SQL projections in `candidates.py` & `embeddings.py`, vectorized `(N, 512)` NumPy norm checks, C-level `hashlib.file_digest` live derivative verification, SHA-256-keyed `ThresholdPolicy` / `ModelRecipe` caches, single-pass query RGB forwarding in `search_service.py`, and opt-in `MATCHING_PREWARM_ON_STARTUP=1` (`0` default). Kept `.venv` ML-free, FP32 baseline intact, and DB schema unchanged (`0` migrations). See [Phase 4.17 report](PHASE_4_17_PERFORMANCE_OPTIMIZATION.md).
