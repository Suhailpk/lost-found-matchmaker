# Phase 4.11 — Multilingual Text-to-Image Matching Report

**Date:** 2026-12-20
**Branch:** `feature/ai-matching-engine`
**Base Commit:** `73562e340952f1c52d9ca6b174ebf48f5dd0463a`

---

## 1. Executive Summary

Phase 4.11 first investigated and resolved the mandatory Phase 4.10 source-checksum freshness (Finding A) and missing-file retry/backoff (Finding B) review findings in [backend/matching/embeddings.py](../../backend/matching/embeddings.py), then implemented reusable cosine similarity scoring ([backend/matching/similarity.py](../../backend/matching/similarity.py)) and authorization-safe multilingual text-to-image retrieval ([backend/matching/text_image.py](../../backend/matching/text_image.py)) backed by PostgreSQL 16 `ItemEmbedding` vectors and the frozen MIT-licensed OpenCLIP ViT-B/32 recipe (`clip-vit-b32-laion2b-fp32`).

On the identical `10`-item, `32`-query (`28` positive + `4` negative) approved `licensed_external` calibration cohort running end-to-end against PostgreSQL 16:
- **`clip_alternatives` (CLIP + Phase 4.5 lexical alternatives):** **`25/28` (`0.8929`) Top-1** (Wilson 95% CI `[0.7280, 0.9629]`), **`27/28` (`0.9643`) Top-3**, **`0.9286` MRR@3**, raising Malayalam Top-1 from `1/6` (`0.1667`) to `4/6` (`0.6667`, `5/6` Top-3) and reaching `5/5` Manglish, `4/4` Mixed, `3/3` Short/Typo, and `9/10` (`10/10` Top-3) English.
- **`tfidf_combined` (Phase 4.7 on identical `PublicationReview` catalog):** **`26/28` (`0.9286`) Top-1**, **`28/28` (`1.0000`) Top-3**, **`0.9643` MRR@3** (showing TF-IDF's advantage when curated Malayalam/English labels contain exact attributes, motivating Phase 4.13 hybrid fusion).
- **Warm CPU latency:** `178.24 ms` mean (`170.73 ms` median, `241.63 ms` p95, `12` DB queries/search) for `clip_alternatives` on `10` items; synthetic PostgreSQL retrieval scales cleanly to **`300` gallery vectors** in **`631.01 ms`** (`11.63 ms` DB retrieval, `104.39 ms` similarity+FP32 cast, `306.35 ms` live file checksum validation, `12` DB queries constant).

---

## 2. Phase 4.10 Review Findings & Confirmed Fixes

### Finding A: Source Checksum Freshness (`confirmed & fixed`)
- **Finding:** `get_valid_ready_embeddings()` and `reconcile_embeddings()` verified SQL `public_images()`, `publication_revision`, and `preview_token`, but did not hash the live `public_derivative` bytes against `ItemEmbedding.input_digest` when storage files changed or disappeared silently without rotating metadata.
- **Fix ([embeddings.py](../../backend/matching/embeddings.py)):**
  - Added `verify_ready_embedding_source(embedding)` and `get_fresh_ready_embeddings(model_version, *, image_ids=..., verify_checksums=True)` to validate vectors (`float32`/finite/L2) and verify live bounded derivative SHA-256 against `input_digest` strictly for the authorized candidate `image_ids` (never scanning unrelated files).
  - Updated `reconcile_embeddings(..., verify_checksums=True)` to transition silent digest mismatches or deleted derivatives to `STALE` (`vector=None`, `failure_code="stale_digest"` / `"missing_derivative"`).

### Finding B: Missing-File Retry Behavior (`confirmed & fixed`)
- **Finding:** In `prepare_pending_embedding()`, `_read_derivative_bytes(image)` executed before checking `existing.status`, `retry_after` backoff, and `MAX_RETRY_ATTEMPTS`, causing repeated missing-file runs to bypass backoff, exceed `attempts = 5` indefinitely, and reuse `"0" * 64` placeholders.
- **Fix ([embeddings.py](../../backend/matching/embeddings.py)):**
  - Checked in-flight `PENDING` locks BEFORE reading storage.
  - Enforced `attempts >= MAX_RETRY_ATTEMPTS` (`"max_retries_exhausted"`) and active `retry_after > now` (`"backoff_active"`) inside the missing-file handler when `(publication_revision, preview_token)` did not change, without incrementing `attempts` or resetting timers.
  - Defined explicit `MISSING_INPUT_DIGEST = "0" * 64` so missing-file placeholders never block genuine approved file recovery (which resets `attempts = 1` cleanly when real bytes or new revision/token appear).

### Additional Integrity Review (`confirmed & fixed`)
- Added `validate_embeddings_compatible()` (pure Python stdlib, usable without NumPy in `.venv`) and wired `vectors_as_float32()` to reject mixed `model_version_id` rows even when dimensions match (`512` == `512`).
- Confirmed SQL array guards (`array_ndims IS NOT DISTINCT FROM 1`, `array_lower IS NOT DISTINCT FROM 1`), `DisputeHold` trigger lock ordering, and hold-aware purge ordering remain intact.
- Regression coverage added in [test_embeddings_db.py](../../backend/matching/test_embeddings_db.py) (`9/9` tests passing on PostgreSQL 16).

---

## 3. Cosine Similarity & Retrieval Architecture

### 3.1 `backend/matching/similarity.py` (`v4.11.0`)
- **Recipe Guard:** `assert_recipes_compatible()` verifies `code`, `model_name`, `model_revision`, `dimensions`, `numeric_dtype`, `normalization`, plus `artifact_digest`/`preprocessing_version` when present.
- **Validation & Scoring:** `validate_unit_vector()`, `validate_unit_matrix()`, `cosine_similarity_pair()`, `cosine_similarity_vector_vs_matrix()`, `cosine_similarity_matrix()`, and `pool_query_variant_scores()` compute `float64`-accumulated dot products over validated `float32` unit vectors, preserving negative cosines in `[-1, 1]` and allowing only `1e-5` floating-point overshoot clipping. No softmax, logit scaling, min-max scaling, or fabricated similarities are applied.
- **Core `.venv` Isolation:** NumPy is lazy-imported only inside numerical functions; recipe compatibility checks stay pure stdlib, and missing NumPy raises `MissingNumPyError`.

### 3.2 `backend/matching/text_image.py` (`v4.11.0`)
- **Pipeline (`search_text_to_image`):**
  1. `select_candidates(actor, filters, report_id=report_id)` authorizes actor, report ownership/state, locations, dates, active organizations, and current `LISTED` items.
  2. `build_query_variants()` applies Phase 4.5 preprocessing (`v4.5.1`), deduplicating up to `3` bounded NFC variants.
  3. `verify_model_version_compatible()` validates registered `EmbeddingModelVersion` against `experiments/selected_model_recipe.json`.
  4. Empty candidate scopes short-circuit immediately (`status="empty_candidates"`).
  5. Bounded `ItemImage` -> `get_fresh_ready_embeddings()` retrieves only authorized ready vectors with live SHA-256 verification; candidates without previews or usable embeddings return typed `status="no_image_signals"` with full missing/failed/stale diagnostics (never fabricated zeros).
  6. `get_shared_encoder().encode_text()` runs outside all DB locks (`<= 2` CPU threads, `local_files_only=True`, tracking `was_truncated`).
  7. `cosine_similarity_matrix()` + `pool_query_variant_scores()` (`max` across variants) + item-level aggregation (`max` default, `mean`/`top2_mean` configurable for calibration comparison).
  8. Final `revalidate_candidates()` + winning-source SHA-256 recheck excludes any item modified/revoked/unpublished during inference.
  9. Deterministic sort: `(-score, str(item_public_id), str(winning_image_public_id))`.
- **Internal Output Only:** `TextImageSearchResult` returns public UUIDs, winning approved image ID/token/digest, raw cosine, recipe identity, diagnostics, and timings—never storage paths, originals, vectors, or REST serialization. Zero query text or vectors are written to PostgreSQL or `AuditLog`.

---

## 4. Calibration Benchmarks & Baseline Comparison

### 4.1 Model & Parity Verification (`10` Calibration Items on PG16)
- **Model Recipe:** `laion/CLIP-ViT-B-32-laion2B-s34B-b79K` (`rev 1a25a446712ba5ee05982a381eed697ef9b435cf`, `clip-vit-b32-laion2b-fp32`, `512`-D FP32 L2, `224×224`, `77` max tokens, MIT).
- **Numerical Parity:**
  - PG16 stored vector vs fresh re-encoding of stored approved `preview`: **`0.0` max abs diff**.
  - PG16 preview embedding vs Phase 4.9 raw-sanitized `.npz`: mean cosine **`0.995723`**, min **`0.989015`** (expected compression delta from Phase 3 `sanitized_preview()` JPEG re-encoding, reinforcing why `input_digest` hashes the stored preview).
  - Single-pair vs vector-matrix vs batched-matrix similarity: **`0.0` max abs diff**.

### 4.2 Phase 4.8 Calibration Cohort (`28` Positive + `4` Negative Queries across `10` Items)

| Method (PG16 Identical Snapshot) | Top-1 (`N+=28`) | Top-1 95% Wilson CI | Top-3 (`N+=28`) | MRR@3 | Pos Top-1 Mean [Min..Max] | Neg Max (`N-=4`) |
| --- | ---: | --- | ---: | ---: | --- | --- |
| `clip_direct` (PG16 preview) | `22/28` (`0.7857`) | `[0.6046, 0.8979]` | `23/28` (`0.8214`) | `0.8036` | `0.2501` `[0.1943..0.3376]` | `0.1797` `[0.1702..0.1915]` |
| `clip_alternatives` (PG16 + P4.5) | `25/28` (`0.8929`) | `[0.7280, 0.9629]` | `27/28` (`0.9643`) | `0.9286` | `0.2685` `[0.2014..0.3376]` | `0.1802` `[0.1719..0.1915]` |
| `tfidf_combined` (`0.5w + 0.5c`) | `26/28` (`0.9286`) | `[0.7735, 0.9802]` | `28/28` (`1.0000`) | `0.9643` | `0.3424` `[0.0661..0.5953]` | `0.0246` `[0.0176..0.0316]` |
| `tfidf_char` (`3–5`) | `26/28` (`0.9286`) | `[0.7735, 0.9802]` | `28/28` (`1.0000`) | `0.9643` | `0.4046` `[0.1323..0.6785]` | `0.0491` `[0.0352..0.0631]` |
| `tfidf_word` (`1–2`) | `23/28` (`0.8214`) | `[0.6441, 0.9212]` | `26/28` (`0.9286`) | `0.8690` | `0.2816` `[0.0000..0.6045]` | `0.0000` |
| `literal_nfc` / `literal_raw` | `0/28` (`0.0000`) | `[0.0000, 0.1206]` | `0/28` (`0.0000`) | `0.0000` | `0.0000` | `0.0000` |

**Per-Language Top-1 / Top-3 / MRR@3 Breakdown (`N+=28`):**

| Language (`N+`) | `clip_direct` | `clip_alternatives` | `tfidf_combined` |
| --- | --- | --- | --- |
| `en` (`10`) | `10/10` · `10/10` · `1.0000` | `9/10` · `10/10` · `0.9500` | `10/10` · `10/10` · `1.0000` |
| `ml` (`6`) | `1/6` · `1/6` · `0.1667` | `4/6` · `5/6` · `0.7500` | `5/6` · `6/6` · `0.9167` |
| `manglish` (`5`) | `4/5` · `5/5` · `0.9000` | `5/5` · `5/5` · `1.0000` | `4/5` · `5/5` · `0.9000` |
| `mixed` (`4`) | `4/4` · `4/4` · `1.0000` | `4/4` · `4/4` · `1.0000` | `4/4` · `4/4` · `1.0000` |
| `short_typo` (`3`) | `3/3` · `3/3` · `1.0000` | `3/3` · `3/3` · `1.0000` | `3/3` · `3/3` · `1.0000` |

**Original `dataset/v01` Calibration External Text Subset (`3` queries):** `clip_direct`, `clip_alternatives`, and `tfidf_combined` all achieved `3/3` Top-1 (`1.0000` MRR@3) vs `1/3` (`0.3333`) for `literal_nfc`/`literal_raw`.

### 4.3 Observations, Confusion & Negative Analysis
- **Variant pooling trade-off:** Adding Phase 4.5 alternatives lifted `ml` Top-1 from `1/6` to `4/6` (`clip_alternatives` Top-1 `25/28` > Phase 4.8 `24/28`), while trading `1` English Top-1 rank (`matte black wireless earbuds charging case` ranked #2 behind `ext-itm-0017` power bank with `0.266` cosine).
- **Same-category & white-object visual confusion:** Remaining `clip_alternatives` Top-1 misses were `"വെള്ള പവർ ബാങ്ക്"` (`ext-itm-0016` white power bank ranked #4 at `0.2014`) and `"ബ്രൗൺ ക്യാൻവാസ് ബാഗ്"` (`ext-itm-0001` ranked #2 behind `ext-itm-0002` roll-top backpack at `0.2804`).
- **Negative-query separation (`N-=4`):** `clip_alternatives` negative max cosines `[0.1719, 0.1915, 0.1776, 0.1796]` (`mean 0.1802`) sit close below positive minimum `0.2014` (`0.0099` margin on 4 samples), reinforcing that raw cosine is **not** a calibrated threshold or proof of ownership.
- **Multi-image aggregation:** Verified on a synthetic 2-image item (`ext-itm-0010` + distractor shot) that `max` (`0.2383`) exceeds `mean` (`0.2113`) while preserving `10` distinct result slots (`matched_image_count=2`). Items with more photos can gain extra matching opportunities under pure `max`, motivating comparison in Phase 4.13–4.14.

---

## 5. CPU Latency & PostgreSQL Scaling

- **Model Cold Load:** `7,733.08 ms` (one-time per process via `get_shared_encoder()`, isolated from warm retrieval).
- **Peak Process RSS:** `967.93 MB` (`3,059 MiB` system available RAM, `6.8 GiB` free disk on `/`).
- **Warm Retrieval Breakdown (`10` items, `12` DB queries/search):**

| Pipeline Stage | `clip_direct` Mean / P95 (`ms`) | `clip_alternatives` Mean / P95 (`ms`) |
| --- | ---: | ---: |
| `candidate_filter_ms` | `20.17` / `29.68` | `19.52` / `23.74` |
| `preprocessing_ms` | `0.21` / `0.40` | `0.20` / `0.36` |
| `text_encoding_ms` | `37.90` / `72.31` | `87.75` / `143.28` |
| `db_retrieval_ms` | `2.99` / `4.28` | `2.97` / `3.95` |
| `checksum_validation_ms` | `32.67` / `42.04` | `31.89` / `42.42` |
| `similarity_scoring_ms` | `3.98` / `7.30` | `4.12` / `7.49` |
| `revalidation_ms` | `29.57` / `42.38` | `29.56` / `40.68` |
| **`total_ms` (Warm End-to-End)** | **`129.63` / `173.07`** | **`178.24` / `241.63`** |

- **Synthetic PG16 Retrieval Scale (`30` / `100` / `300` dense 512-D vectors, `12` DB queries constant):**
  - `30` vectors: `107.27 ms` (`2.97 ms` DB, `42.63 ms` checksums, `9.80 ms` scoring)
  - `100` vectors: `258.19 ms` (`6.60 ms` DB, `123.08 ms` checksums, `35.47 ms` scoring)
  - `300` vectors: `631.01 ms` (`11.63 ms` DB, `306.35 ms` checksums, `104.39 ms` scoring)

---

## 6. Verification & Phase 4.12 Readiness

- **Notebook Execution:** [08_text_to_image_matching.ipynb](../../experiments/notebooks/08_text_to_image_matching.ipynb) executed cleanly (`23.01s`, `5/5` code cells, `2` chart outputs, `0` errors) on disposable PG16 (`55444`); executed archive saved to gitignored `experiments/private_outputs/`; tracked notebook cleared.
- **Automated Tests:** Full Django backend suite (`281/281` incl. `9` `test_embeddings_db.py` and `3` `test_text_image_django.py`), AI/ML tests (`33/33` incl. `4` `test_text_image_ml.py`), dataset tests (`15/15`) — **`329/329` passing**, plus clean `manage.py check`, `makemigrations --check --dry-run`, and `pip check` in both `.venv` and `.venv-ai`.
- **Dataset & Readiness Status:** `dataset/v01` remains pilot-ready (`ready_for_final_evaluation = false` pending owner approval of `24` personal photos). Core similarity utilities (`similarity.py`), DB embedding freshness guarantees (`embeddings.py`), and shared `DualEncoder` vision encoding (`encoders.py`) are ready for **Phase 4.12 — Image-to-Image Matching**.
