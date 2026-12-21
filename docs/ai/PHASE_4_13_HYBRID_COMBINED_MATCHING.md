# Phase 4.13 — Hybrid & Combined Multimodal Matching Report

**Date:** 2026-12-20
**Branch:** `feature/ai-matching-engine`
**Base Commit:** `31d972759ac6fb67c57bf7dcd520edc144f97359` (Phase 4.12)

---

## 1. Executive Summary

Phase 4.13 implemented reusable, authorization-safe hybrid multimodal matching in [backend/matching/hybrid.py](../../backend/matching/hybrid.py) (`HYBRID_VERSION = "4.13.0"`, `NORMALIZATION_VERSION = "4.13.0"`), uniting **TF-IDF multilingual keyword retrieval** (`keywords.py`), **OpenCLIP text-to-image cosine retrieval** (`text_image.py`), and **OpenCLIP image-to-image cosine retrieval** (`image_image.py`) inside a single bounded PostgreSQL 16 query pass (`12` DB queries/search). It also resolved all **4 Phase 4.12 review findings** (temporary query-image isolation + stale dir reconciliation, strengthened independent image-pair provenance checks, mutually exclusive personal dataset permission accounting, and strict live disposable PostgreSQL identity verification via `experiments/db_safety.py`).

- **Completion Scope Separation:**
  - **Software Implementation:** Completed (`backend/matching/hybrid.py`, Phase 4.12 security/audit fixes, `test_hybrid_django.py`, `test_hybrid_ml.py`).
  - **Synthetic & External Calibration:** Completed on disposable PostgreSQL 16 (`10` approved `licensed_external` calibration items, `28` bilingual positive + `4` negative text queries, synthetic crop/rotate/brightness transforms, plus `30/100/300` scaling).
  - **Independent Personal Dataset Calibration & Privacy Approval:** **`pending_owner_confirmation`** (`0` approved, `24` pending across `6` physical groups: `15` calibration, `9` heldout; zero unapproved photos admitted).
  - **Final Production Readiness:** Deferred (`uncalibrated_ranked_suggestions`, `requires_staff_verification = True`; threshold calibration belongs to Phase 4.14 and untouched held-out testing to Phase 4.16).

---

## 2. Phase 4.12 Review Fixes Completed

1. **Isolated Query Temp Directories & Failure Diagnostics ([image_preprocessing.py](../../backend/matching/image_preprocessing.py)):**
   - Added `validate_temp_root()` rejecting traversal (`..`), symlinks anywhere in path hierarchy, non-directory targets, untrusted owners, and world-writable directories without sticky bit (`failure_code="unsafe_temp_root"`).
   - Hardened `ephemeral_query_image_file()` so **every** query creates its own dedicated `0o700` `lf_query_dir_*` child directory and `0o600` file, never modifying shared `temp_root` permissions. Cleanup errors log privacy-safe failure codes (`temp_file_unlink_failed`, `temp_dir_rmdir_failed`) via `matching.ephemeral` without path exposure, and propagate into `HybridDiagnostics` / `ImageImageDiagnostics`.
   - Added `reconcile_stale_query_temp_dirs(max_age_seconds=1800)` to safely remove orphaned query directories after unexpected process termination while skipping active leases or symlinks. (*Note:* cleanup cannot be guaranteed under `SIGKILL` or OS/power failure, hence stale reconciliation.)
2. **Strengthened Independent Image-Pair Validation ([image_image.py](../../backend/matching/image_image.py)):**
   - Extended `EvaluationPhotoRecord` and `check_evaluation_pair_independence()` to require full non-empty provenance (`image_id`, `item_id`, `original_capture_id`, `source_image_id`, valid 64-hex `source_sha256` & `sanitized_sha256`, `partition`, approved provenance flags, matching `item_id`/`partition`) while blocking synthetic augmentations, direct/indirect `ancestry_ids`, and cross-hash matches—never rejecting true independent captures merely for similar perceptual hashes.
3. **Mutually Exclusive Personal Permission Audit ([dataset_pipeline.py](../../experiments/dataset_pipeline.py)):**
   - Implemented `audit_personal_dataset_permissions()` separating every personal photo into mutually exclusive counts (`approved`, `pending`, `denied`, `quarantined`, `unreviewed`, `invalid_or_excluded`) instead of equating `non-pending` with `approved`.
4. **Live Disposable DB Verification ([db_safety.py](../../experiments/db_safety.py)):**
   - Implemented `assert_disposable_test_database()` inspecting environment variables, Django `DATABASES['default']`, `psycopg` connection info (`host`, `port`, `dbname`, `user`), and live server session `SELECT current_database(), current_user, inet_server_port()`, refusing `55432`/`matchmaker`/`5432`/`postgres`/production targets.

---

## 3. Personal Dataset Permission Status & Split Isolation

Verified by `audit_personal_dataset_permissions()` on [dataset/v01/manifests/](../../dataset/v01/manifests/) (`2026-12-20`):

| Group / Metric | Cohort | Partition | Total | Approved | Pending | Denied | Quarantined | Unreviewed | Invalid / Excluded |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `itm-0007` (water bottle) | `primary_staged` | `calibration` | 4 | 0 | 4 | 0 | 0 | 0 | 0 |
| `itm-0015` (wallet) | `primary_staged` | `calibration` | 3 | 0 | 3 | 0 | 0 | 0 | 0 |
| `itm-0018` (OnePlus earbuds) | `primary_staged` | `calibration` | 4 | 0 | 4 | 0 | 0 | 0 | 0 |
| `pilot-sandals-0001` (sandals) | `pilot_extension` | `calibration` | 4 | 0 | 4 | 0 | 0 | 0 | 0 |
| `itm-0011` (umbrella) | `primary_staged` | `heldout` (isolated) | 5 | 0 | 5 | 0 | 0 | 0 | 0 |
| `itm-0024` (wristwatch) | `primary_staged` | `heldout` (isolated) | 4 | 0 | 4 | 0 | 0 | 0 | 0 |
| **Total Personal Photos** | **6 items** | **15 cal / 9 heldout** | **24** | **0** | **24** | **0** | **0** | **0** | **0** |

All `24` sanitized derivatives have `0` EXIF/XMP metadata and `24/24` unique SHA-256 and `dhash` values. Held-out items (`itm-0011`, `itm-0024`, and the `7` approved external held-out items) remained strictly isolated and unread during all Phase 4.13 calibration runs. External `licensed_external` calibration items (`10` items, CC0/CC-BY/CC-BY-SA) retained their approved text-to-image/distractor/synthetic-transform roles cleanly.

### Consolidated Owner Approval Checklist (6 Items / 24 Photos Pending)
To unlock independent personal-photo calibration in `dataset/v01/manifests/owner_review_checklist.csv`, the project owner should confirm per group:
1. **`itm-0007` (`4` water bottle photos — calibration):** Confirm clear surface / no identifying labels or private background details.
2. **`itm-0015` (`3` wallet photos — calibration):** Confirm zero visible bank cards, IDs, or financial details.
3. **`itm-0018` (`4` earbuds photos — calibration):** Confirm no readable serial numbers or private desk contents.
4. **`pilot-sandals-0001` (`4` sandal photos — calibration):** Confirm `footwear` category inclusion and privacy clearance.
5. **`itm-0011` (`5` umbrella photos — held-out):** Confirm safe indoor surroundings before Phase 4.16 held-out evaluation.
6. **`itm-0024` (`4` wristwatch photos — held-out):** Confirm no faces or reflections in watch face/back before Phase 4.16.

---

## 4. Hybrid Matching Architecture & Mathematical Foundations

### 4.1 Query Modes & Single-Pass Execution
- **Mode A (`text`):** Combines `tfidf` (`keywords.py`) + `clip_text_image` (`text_image.py` / `DualEncoder`). Supports English, Malayalam, Manglish, and mixed-language text via `text_preprocessing.py` (`v4.5.1`).
- **Mode B (`image`):** Uses `clip_image_image` over verified PG16 `ItemEmbedding` rows only (zero fabricated text scores; photo-exception items excluded cleanly).
- **Mode C (`combined`):** Combines all three signals (`tfidf`, `clip_text_image`, `clip_image_image`) reusing one `select_candidates()` snapshot, one bounded PG16 `ItemEmbedding` + SHA-256 checksum fetch, and one `revalidate_candidates()` pass (`12` DB queries/search).
- **Mode D (Missing / Degraded Signals):** Distinguishes zero lexical overlap (`tfidf == 0.0`) from unavailable modalities (`None`, e.g., `photo_exception` candidates), validates query inputs (`empty_query`, `unsupported_language`, `oversized_input`, `invalid_source`), and supports explicit `encoder_failure_policy="error"` (default safe fail) vs `"degrade_to_lexical"` (with explicit `degraded_lexical_only=True` notice).

### 4.2 Why Score Normalization Is Required
Calibration measurements across the `10` approved external items (`28` pos + `4` neg) confirmed strong scale disparity across raw cosine distributions:
- **`tfidf`:** positives `min 0.0661`, `mean 0.3387`, `max 0.5953` vs negatives `max 0.0316`.
- **`clip_text_image`:** positives `min 0.1807`, `mean 0.2658`, `max 0.3376` vs negatives `max 0.1915`.
- **`clip_image_image` (synthetic transforms):** positives `min 0.7164`, `mean 0.9097`, `max 0.9948` vs geometric negatives `max 0.5357`.

`NormalizationConfig` (`method="calibrated_piecewise"`, `version="4.13.0"`) maps each raw signal via fixed calibration bounds (`tfidf: [0.00, 0.70]`, `clip_text_image: [0.15, 0.40]`, `clip_image_image: [0.35, 0.90]`) clipped to `[0.0, 1.0]`, avoiding per-query min-max scaling that would inflate weak absent-item searches to `1.0`. Identity (`identity`) and affine cosine (`(cos + 1) / 2`) remain selectable for comparison. None of these normalized scores are claimed as calibrated probabilities.

### 4.3 Weighted Fusion vs Reciprocal Rank Fusion (RRF)
- **Weighted Score Fusion (`compute_weighted_fusion`):**
  `final_score = sum(w_s * norm_s) / sum(active_mode_weights)` under `missing_signal_policy="fixed_mode_denominator"` (default). Keeping missing modalities in the denominator ensures a lexical-only (`photo_exception`) item scoring high on text does not overtake strong multi-signal evidence via naive weight renormalization (`1.0 / 0.25` boost). Starting experimental weights:
  - Text-only: `0.40 tfidf` / `0.60 clip_text_image` (compared with `0.50/0.50` and `0.60/0.40`).
  - Image-only: `1.00 clip_image_image`.
  - Combined: `0.25 tfidf` / `0.30 clip_text_image` / `0.45 clip_image_image` (compared with `1/3`, `0.50/0.25/0.25`, and `0.15/0.25/0.60`).
- **Reciprocal Rank Fusion (`compute_rrf_fusion`):**
  `rrf_score = sum(1 / (k + rank_s))` with 1-based per-signal ranks and default `k = 60` (`tfidf == 0.0` omitted so non-matching background zero scores earn no rank credit).
- **Multi-Image Aggregation & Tie-Breaking:** Supports `max` (default), `top2_mean`, and `mean`, returning strictly one ranked entry per distinct `item_public_id` sorted by `(-final_score, item_public_id, winning_image_public_id)`.

---

## 5. Calibration Results & Benchmark Summary (Disposable PG16 Port `55444`)

Measured by [benchmark_hybrid.py](../../experiments/benchmark_hybrid.py) against disposable PG16 (`matchmaker_test`, `cold_load_ms = 6295.28 ms`, `peak_process_rss_mb = 1010.02 MB`, `temp_spool_leftovers_count = 0`):

### 5.1 Mode A (`text`, `28` Bilingual Positive Queries + `4` Absent Queries, `10` External Items)

| Strategy | Top-1 (`28`) | Wilson 95% CI | Top-3 (`28`) | MRR@3 | `en` (`10`) | `ml` (`6`) | `manglish` (`5`) | `mixed` (`4`) | `typo` (`3`) | Neg Max | Mean ms |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `tfidf_baseline` | `26/28` (`0.9286`) | `[0.7735, 0.9802]` | `28/28` (`1.0000`) | `0.9643` | `10` | `5` | `4` | `4` | `3` | `0.0316` | `2.62` |
| `clip_ti_baseline` | `25/28` (`0.8929`) | `[0.7280, 0.9629]` | `27/28` (`0.9643`) | `0.9286` | `9` | `4` | `5` | `4` | `3` | `0.1915` | `161.42` |
| `hybrid_text_equal_cal` | `26/28` (`0.9286`) | `[0.7735, 0.9802]` | `28/28` (`1.0000`) | `0.9643` | `10` | `5` | `4` | `4` | `3` | `0.0956` | `182.25` |
| `hybrid_text_40_60_cal` | `25/28` (`0.8929`) | `[0.7280, 0.9629]` | `28/28` (`1.0000`) | `0.9464` | `10` | `4` | `4` | `4` | `3` | `0.1097` | `168.46` |
| `hybrid_text_60_40_cal` | `26/28` (`0.9286`) | `[0.7735, 0.9802]` | `28/28` (`1.0000`) | `0.9643` | `10` | `5` | `4` | `4` | `3` | `0.0815` | `165.55` |
| `hybrid_text_40_60_identity` | `26/28` (`0.9286`) | `[0.7735, 0.9802]` | `28/28` (`1.0000`) | `0.9643` | `10` | `5` | `4` | `4` | `3` | `0.1220` | `171.78` |
| `hybrid_text_40_60_affine` | `26/28` (`0.9286`) | `[0.7735, 0.9802]` | `28/28` (`1.0000`) | `0.9643` | `10` | `5` | `4` | `4` | `3` | `0.3645` | `165.75` |
| **`hybrid_text_rrf_60`** | **`27/28` (`0.9643`)** | **`[0.8229, 0.9937]`** | **`28/28` (`1.0000`)** | **`0.9821`** | **`10`** | **`5`** | **`5`** | **`4`** | **`3`** | **`0.0328`** | `167.92` |

On the `3` original `dataset/v01` external calibration text queries, `hybrid_text_40_60_cal` ranked `3/3` at Top-1 (`0.3473 ml`, `0.7035 en`, `0.6808 en`).

### 5.2 Mode B (`image`) & Mode C (`combined`) Synthetic Diagnostics (NOT Independent Multi-View Accuracy)
*(Real multi-view evaluation remains blocked by pending personal-photo permissions; below results pair bilingual queries with synthetic crop/rotate/brightness transforms on external calibration photos.)*
- **Mode B (`image_only` synthetic transforms, `28` pos + `4` neg):** `28/28` Top-1 (`1.0000`), `MRR@3 = 1.0000`, `negative_top1 max = 0.3377` (calibrated piecewise), mean latency `267.35 ms`.
- **Mode C (`combined`):**
  - `combined_default_25_30_45`: `28/28` Top-1, `1.0000` MRR@3, `neg_max = 0.1778`, `356.24 ms` mean.
  - `combined_equal_33_33_33`: `28/28` Top-1, `1.0000` MRR@3, `neg_max = 0.1421`, `356.20 ms` mean.
  - `combined_text_focused_50_25_25`: `27/28` (`0.9643`) Top-1, `0.9821` MRR@3, `neg_max = 0.1066`, `353.04 ms` mean.
  - `combined_image_focused_15_25_60`: `28/28` Top-1, `1.0000` MRR@3, `neg_max = 0.2231`, `360.21 ms` mean.
  - `combined_rrf_60`: `27/28` (`0.9643`) Top-1, `0.9821` MRR@3, `neg_max = 0.0484`, `353.97 ms` mean.

### 5.3 Hard-Negative, Special Diagnostics, Multi-Photo Aggregation & PG16 Scaling
- **Same-Category Power-Bank Hard Negative (`ext-itm-0017` vs `ext-itm-0016`):** Combined `0.7944` vs `0.5916` (clearer separation than raw `clip_image_image` alone: `0.9705` vs `0.7550`), Text `0.6231` vs `0.4838`.
- **Special Probes:** Incomplete text (`"black case"`) retrieved `ext-itm-0014` at #1 (`0.3348`); noisy query with irrelevant words preserved signal (`0.5479` / `0.3340`); contradictory text+image (`"light green plain paperback book"` + white power bank photo) surfaced both `ext-itm-0020` (`0.4551`, strong text `0.4406` / `0.3376`) and `ext-itm-0016` (`0.4462`, strong image `0.8934`), confirming visible contradictory cue preservation.
- **Multi-Image Fairness (`3`-photo item w/ 2 noisy extras vs `1`-photo competitor):** `max` scored `0.8514` vs `0.5679`; `top2_mean` `0.6063` vs `0.5679`; `mean` penalized the `3`-photo item (`0.4803` vs `0.5679`), justifying **`max` as initial default** (items with unrelated photos shouldn't drop below competitors, while deduplication prevents multiple slots).
- **PG16 Combined Hybrid Scaling (`12` DB queries constant across sizes!):**
  - `30` items: **`373.91 ms`** mean (`checksum 42.66 ms`, `text_enc 91.34 ms`, `img_enc 140.95 ms`).
  - `100` items: **`496.55 ms`** mean (`checksum 92.79 ms`, `revalidation 57.11 ms`).
  - `300` items: **`1,148.76 ms`** mean (`p95 = 1,253.55 ms`, well under the `<= 3 s` target; `checksum 343.23 ms`, `candidate_filter 141.15 ms`, `keyword_fit 82.47 ms`).

---

## 6. Selected Provisional Fusion Configuration

- **Provisional Mode A (`text`):** **Reciprocal Rank Fusion (`strategy="rrf"`, `rrf_k=60`)** achieved the strongest calibration separation (`27/28` Top-1, `28/28` Top-3, `0.9821` MRR@3, `neg_max 0.0328`) because RRF eliminates text-vs-CLIP score scale sensitivity without tuning continuous bounds; retain `weighted` (`calibrated_piecewise`, `0.50/0.50` or `0.40/0.60`) for continuous threshold experiments in Phase 4.14.
- **Provisional Mode B (`image`):** `clip_image_image` (`1.00`, `max` aggregation) — **provisional engineering default pending owner confirmation of multi-view personal photos**.
- **Provisional Mode C (`combined`):** `weighted` (`0.25 TF-IDF / 0.30 CLIP TI / 0.45 CLIP II`, `calibrated_piecewise`, `fixed_mode_denominator`, `max` photo aggregation) paired alongside `rrf` (`k=60`) for Phase 4.14 threshold calibration. Notice all recommendations are **provisional on pilot calibration data (`10` items / synthetic image transforms)** and must be validated once real personal multi-view pairs are approved.

---

## 7. Notebook, Verification & Phase 4.14 Readiness

- **Jupyter Notebook:** [10_hybrid_combined_matching.ipynb](../../experiments/notebooks/10_hybrid_combined_matching.ipynb) executed cleanly via `nbclient` on kernel `Lost & Found Matchmaker AI` (`4/4` code cells, `1` 4-panel comparative figure, `0` errors in **`15.42s`**); private executed output archived in ignored `experiments/private_outputs/` and tracked notebook cleared (`outputs=[]`, `execution_count=null`).
- **Automated Regression Suite:** **`344/344` passing (`0` failed, `0` skipped)** on disposable PostgreSQL 16 (`55444`), compared against the Phase 4.12 baseline (`334`):
  - Django backend (`backend/manage.py test -v 1`, `.venv`): **`289/289`** in `98.938s` (includes `5` new tests in [test_hybrid_django.py](../../backend/matching/test_hybrid_django.py)).
  - AI/ML integration tests (`.venv-ai`): **`40/40`** in `71.869s` (includes `5` new tests in [test_hybrid_ml.py](../../experiments/test_hybrid_ml.py)).
  - Dataset tests (`.venv`): **`15/15`** in `1.280s`.
  - Django `check` (`0` issues), `makemigrations --check --dry-run` (`No changes detected`), and `pip check` in both `.venv` & `.venv-ai` (`No broken requirements found`) all passed. Host resources post-run: `3,132 MiB` available RAM (`7,802 MiB` total), `5.5 GiB` available `/` SSD (`94%`).
- **Deferred to Phase 4.14 & Later:**
  - Per-mode rejection/confidence thresholds (`"No close match."`) and calibrated no-match operating points (Phase 4.14).
  - Independent personal multi-view calibration upon owner checklist approval (`24` photos across `6` items).
  - Authenticated DRF search REST endpoints and frontend UI (Phase 4.15) and untouched held-out evaluation (Phase 4.16).
  - Performance optimization if `300+` item `checksum_validation` (`343 ms`) or `keyword_fit` (`82 ms`) bottlenecks grow under concurrent load (Phase 4.17).
- **Concurrency Hardening Verified:** Protected `DualEncoder._tokenizer` calls (`PreTrainedTokenizerFast`) inside `self._infer_lock` in [encoders.py](../../backend/matching/encoders.py) (preventing concurrent `RuntimeError: Already borrowed`) and guarded global `Image.MAX_IMAGE_PIXELS` / `warnings.catch_warnings()` inside `_PIL_DECODE_LOCK` in [image_preprocessing.py](../../backend/matching/image_preprocessing.py).
