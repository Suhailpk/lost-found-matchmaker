# Phase 4.17 — Performance Optimization Report

- **Project:** Lost & Found Matchmaker
- **Branch:** `feature/ai-matching-engine` (base Phase 4.16 commit `493123b72093b547c62cccd1b674d443c1d00e58`)
- **Policy & Evaluation State:** Preserved frozen pilot policy `thresholds_v4_16.json` (`v4.16.0`, `is_provisional=true`, `ready_for_final_evaluation=false`, SHA-256 `a2b9d4c99c9d47d19916d83e2cf3f00454e9b6efcc1f54b74e83fcbf32609384`) unchanged.

---

## 1. Audited Hardware & System Resources

- **CPU:** `Intel(R) Core(TM) i5-7200U CPU @ 2.50GHz` (`2` physical cores / `4` logical CPUs, `400–3100 MHz`, CPU-only inference)
- **RAM / Swap:** `7,802 MiB` total RAM (`3,446 MiB` available pre-run), `5,721 MiB` swap (`2,868 MiB` free)
- **Disk (`/dev/sda4`):** `95G` total, `84G` used, `5.9G` available
- **Disk Footprints:** `.venv` `105M` (ML-free), `.venv-ai` `1.7G`, `models/selected/clip-vit-b32-laion2b/` `581M`, `dataset/v01/` `88M`
- **Database Environment:** Isolated disposable PostgreSQL 16 (`127.0.0.1:55444`, database `matchmaker_test`, verified via `experiments/db_safety.py`). Persistent development database (`55432`) and unrelated containers (`fumus_*`, `jobagent_*`) untouched.

---

## 2. Baseline Profiling Findings (Before Editing Code)

Running `experiments/profile_matching.py` (`experiments/private_outputs/phase_4_17_profile_baseline.json`) exposed four concrete non-neural bottlenecks in warm requests alongside cold-start composition and CPU thread behavior:

### 2.1 Cold Initialization Breakdown (`7,135.58 ms`, `922.12 MiB` RSS)
- `ml_imports_ms` (`torch` / `transformers` import): `4,506.98 ms` (`63.2%`)
- `artifact_sha256_verify_ms` (mandatory verification of 581 MB artifacts): `1,722.28 ms` (`24.1%`)
- `django_setup_ms`: `499.36 ms`
- `tokenizer_load_ms` + `model_load_eval_ms`: `150.87 + 228.29 = 379.16 ms`
- `first_text_forward_ms` + `first_image_forward_ms`: `27.80 + 116.51 = 144.31 ms`

### 2.2 CPU Thread Comparison (`n=12` Warm Subprocess Runs)

| Threads | Cold Load (ms) | Text p50 (ms) | Text p95 (ms) | Image p50 (ms) | Image p95 (ms) | Combined Est (ms) | Peak RSS (MiB) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `1` | `5,231.12` | `144.53` | `219.21` | `238.60` | `258.41` | `383.13` | `951.12` |
| **`2` (Optimal)** | **`5,089.27`** | **`89.41`** | **`136.01`** | **`155.04`** | **`182.10`** | **`244.45`** | **`951.25`** |
| `4` (Hyper-Threaded) | `5,093.25` | `114.46` | `218.10` | `229.97` | `264.67` | `344.44` | `950.62` |

`2` threads matches the `2` physical cores and avoids HT cache thrashing; `DEFAULT_MAX_THREADS = 2` was retained.

### 2.3 Top 100-Item Combined Request Bottlenecks
1. **Checksum & Vector Validation (`checksum_validation_ms = 180.72–190.38 ms`):** Multi-table ORM hydration (`select_related`), pure-Python `struct.pack/unpack` loops over `512` floats per row, full derivative byte reads (`_read_derivative_bytes`), and redundant `vectors_as_float32()` validation.
2. **Revalidation & Candidate Query Overhead (`revalidation_ms = 109.72–124.75 ms`, `candidate_filter_ms = 29.02–42.09 ms`):** Full ORM model hydration + nested `Prefetch` executed twice per search.
3. **TF-IDF Index Refitting (`keyword_fit_ms = 92.82–99.79 ms`):** Re-fitting word (1–2) and char (3–5) `TfidfVectorizer`s on every text/combined search despite unchanged gallery snapshots.
4. **Duplicate Query Image Decode (`input_validation_ms + image_preprocessing_ms = 72.37 ms`):** Running full PIL `validate_and_decode_rgb()` inside `search_service.py` and again inside `DualEncoder.encode_image()`.

---

## 3. Implemented Optimizations (Quality-Identical)

1. **Bounded Thread-Safe `KeywordIndex` LRU Cache ([backend/matching/keywords.py](../../backend/matching/keywords.py), [hybrid.py](../../backend/matching/hybrid.py)):**
   - Added `get_or_fit_keywords()`, `clear_keyword_index_cache()`, and `get_keyword_index_cache_stats()` (`MAX_KEYWORD_INDEX_CACHE = 8`, `OrderedDict` + `RLock`).
   - Keyed strictly on `(corpus_fingerprint(snapshot), word_ngram_range, char_ngram_range)` computed *after* live PostgreSQL `select_candidates()` authorization and date/location scoping — auto-invalidating on any unpublish, description/category edit, photo revocation, or filter change. Never caches query strings.
2. **Lightweight SQL Projections & Consolidated Retrieval Queries ([candidates.py](../../backend/matching/candidates.py), [embeddings.py](../../backend/matching/embeddings.py), [hybrid.py](../../backend/matching/hybrid.py)):**
   - Replaced heavy ORM model hydration + `Prefetch` in `select_candidates()` with two flat `.values_list(...)` queries preserving exact filter, exclusion, and deterministic ordering semantics.
   - Added `ReadyEmbeddingRecord` (`slots=True`) flat `.values_list(...)` loading in `get_fresh_ready_embeddings()` and consolidated `ItemEmbedding` status lookup in `hybrid.py` (`17 -> 16` DB queries in matched modes, `15 -> 14` in no-match; `16 -> 14` at 100 items in `api_image_100` / `api_combined_100`).
3. **Vectorized NumPy Validation & Zero-Copy C-Level Live SHA-256 ([embeddings.py](../../backend/matching/embeddings.py), [encoders.py](../../backend/matching/encoders.py)):**
   - Added `_validate_vectors_numpy_batch()` to verify `(N, 512)` FP32 finiteness and L2 unit norms in vectorized NumPy when available (with stdlib fallback preserved for ML-free `.venv`), and `already_validated=True` in `vectors_as_float32()`.
   - Replaced full-byte derivative copies with C-level `hashlib.file_digest(fh, "sha256")` inside `_verify_derivative_file_sha256()` (and `compute_file_sha256()`), keeping live SHA-256 checks active at both Step 6 and Step 8.
4. **Single-Pass Query Image Decode ([search_service.py](../../backend/matching/search_service.py), [ranking.py](../../backend/matching/ranking.py), [hybrid.py](../../backend/matching/hybrid.py)):**
   - Retained full upload/format/dimension validation before acquiring `InferenceAdmissionGate`, kept isolated `0o700`/`0o600` temp file spooling + `finally` cleanup (`0` leftovers), and forwarded the EXIF-stripped clean RGB `Image` directly into `transform_rgb_to_clip_tensor()` once per request.
5. **SHA-256 Metadata Caches & Optional Pre-Warming ([ranking.py](../../backend/matching/ranking.py), [encoders.py](../../backend/matching/encoders.py)):**
   - Bounded `MAX_POLICY_CACHE = 8` and `MAX_RECIPE_CACHE = 8` keyed by resolved path + file SHA-256 so JSON edits invalidate immediately.
   - Added opt-in `prewarm_shared_encoder_if_enabled()` (`MATCHING_PREWARM_ON_STARTUP=1`, default `0` to keep Django startup ML-free).

---

## 4. Before-vs-After Controlled Benchmark Results (`experiments/evaluation_results/phase_4_17_performance_summary.json`)

### 4.1 23-Item Pilot Warm API Latency (`n=20` per mode, `threads=2`)

| Mode | Before p50 (ms) | After p50 (ms) | p50 Reduction | Before p95 (ms) | After p95 (ms) | p95 Reduction | DB Queries (Before -> After) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Text | `325.96` | **`220.77`** | **`-32.27%`** | `545.14` | **`296.35`** | **`-45.64%`** | `17 -> 16` |
| Image | `403.25` | **`287.61`** | **`-28.68%`** | `443.22` | **`339.83`** | **`-23.33%`** | `17 -> 16` |
| Combined | `565.83` | **`397.66`** | **`-29.72%`** | `651.79` | **`492.19`** | **`-24.49%`** | `17 -> 16` |
| No-Match | `237.71` | **`142.52`** | **`-40.04%`** | `358.69` | **`177.76`** | **`-50.44%`** | `15 -> 14` |

### 4.2 Gallery Scaling (`30` / `100` / `300` Images, `n=10` per mode)

| Gallery Size (Items / Images) | Mode | Before p50 (ms) | After p50 (ms) | p50 Reduction | After p95 (ms) | Target Ceiling |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| `30` (`29` items) | Text | `350.56` | `271.29` | `-22.61%` | `344.37` | `<= 3,000 ms` |
| `30` (`29` items) | Combined | `629.96` | `495.98` | `-21.27%` | `589.14` | `<= 3,000 ms` |
| `100` (`85` items) | Text | `666.75` | `424.46` | `-36.34%` | `467.45` | `<= 3,000 ms` |
| `100` (`85` items) | Image | `726.84` | `460.15` | `-36.69%` | `502.07` | `<= 3,000 ms` |
| `100` (`85` items) | Combined | `861.02` | `600.09` | `-30.30%` | `615.81` | `<= 3,000 ms` |
| `300` (`245` items) | Text | `1,394.82` | **`1,038.30`** | **`-25.56%`** | `1,110.17` | `<= 3,000 ms` |
| `300` (`245` items) | Image | `1,293.44` | **`1,164.26`** | **`-9.99%`** | `1,268.79` | `<= 3,000 ms` |
| `300` (`245` items) | Combined | `1,812.40` | **`1,254.32`** | **`-30.79%`** | **`1,502.32`** | `<= 3,000 ms` |
| `300` (`245` items) | No-Match | `1,338.02` | **`981.56`** | **`-26.64%`** | `1,146.43` | `<= 3,000 ms` |

- **300-Image Stage Improvements (Combined `total_ms`: `1,564.03 ms -> 1,117.87 ms`):** `keyword_fit_ms` fell `210.68 -> 6.40 ms` (`-97.0%`), `candidate_filter_ms` `54.98 -> 24.65 ms`, `input_validation + image_preprocessing` `75.69 -> 45.61 ms`, `checksum_validation_ms` `535.39 -> 450.13 ms`, and `revalidation_ms` `355.69 -> 322.70 ms`.
- **Cold Start:** Unchanged at `7,030.33 ms -> 7,041.27 ms` median (`582.80 -> 582.43 MiB` child RSS), since cold worker initialization is dominated by `torch`/`transformers` import and mandatory SHA-256 weight verification.
- **Memory Footprint & Leak Check:** Sequential 80-request pilot RSS remained flat (`987.13 MiB -> 991.64 MiB`), and overall benchmark peak RSS dropped slightly (`1,023.01 MiB -> 1,002.72 MiB`).

### 4.3 Precision Reduction Study (`experiments/benchmark_precision.py`)

| Precision Mode | Text Median (ms) | Image Median (ms) | Cosine Agreement vs FP32 (Min / Mean) | Peak RSS (MiB) | Decision |
| --- | ---: | ---: | --- | ---: | --- |
| **Pinned FP32** | `38.65` | `243.81` | `1.0000` (Reference) | **`929.14`** | **Retained** |
| Dynamic INT8 (`qint8`) | `14.27` | `73.64` | Text `0.8503 / 0.8953`, Img `0.8340 / 0.9241` | `1,671.49` | Rejected (`+80%` RSS & vector drift against stored PG FP32 vectors) |

---

## 5. Quality, Security & Regression Parity Verification

- **Exact Quality Parity:** `6 / 6` calibration parity probes (`text_en`, `text_ml`, `text_manglish`, `image_bottle`, `combined_bottle`, `no_match_text`) returned identical `status`, identical ranked `items`, identical `accepted` decisions, and **`0.000000` max absolute fused score delta**, with `0` temporary spool leftovers.
- **Environment & Schema Checks:** `.venv` ML-free Django startup (`0` ML imports verified), `manage.py check` clean, `makemigrations --check --dry-run` clean (`0` schema migrations), `pip check` clean in both `.venv` and `.venv-ai`.
- **Full Regression Suite (`372 / 372` passing, `0` failed, `0` skipped):**
  - `308 / 308` Django backend tests passed (`.venv`, incl. `7` new `matching.test_optimization_django` tests).
  - `15 / 15` Dataset tests passed (`.venv`).
  - `49 / 49` AI/ML tests passed (`.venv-ai`, incl. `test_optimization_ml.py`).
- **Artifacts & Figures:** Executed `experiments/notebooks/13_performance_optimization.ipynb` cleanly (`11` cells, `0` errors; outputs cleared in Git) and generated `4` charts under `experiments/figures/`:
  - `phase_4_17_latency_comparison.png`
  - `phase_4_17_scaling_comparison.png`
  - `phase_4_17_memory_comparison.png`
  - `phase_4_17_bottleneck_and_threads.png`
