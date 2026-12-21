# Phase 4.17 Learning Notes: CPU Performance Optimization & Safe Caching

**Audience:** Junior-to-mid engineers maintaining the AI retrieval stack on CPU hardware (`Intel Core i5-7200U`, 2 physical cores, 8 GB RAM).

---

## 1. Why Profile First Instead of Guessing?

Developers often assume the neural network is the whole bottleneck and immediately jump to invasive changes like model quantization or Redis infrastructure.

When we profiled a real 100-item combined request (`experiments/profile_matching.py`) on disposable PostgreSQL 16 **before editing any code**, the actual bottlenecks were surprising:

| Stage (100-Item Combined Search) | Measured Baseline Time | Root Cause |
| --- | ---: | --- |
| Live checksum & vector validation (`checksum_validation_ms`) | `180.72 ms` | Multi-table ORM hydration + pure-Python scalar IEEE-754 loop (`512` floats/row) + full-byte derivative file reads + redundant unit-norm recheck |
| Post-inference revalidation (`revalidation_ms`) | `109.72 ms` | Duplicate `select_candidates()` ORM/Prefetch pass |
| TF-IDF index fitting (`keyword_fit_ms`) | `99.79 ms` | Re-fitting word (1–2) & char (3–5) scikit-learn `TfidfVectorizer`s from scratch on every search |
| Query upload double-decode (`input_validation` + `image_prep`) | `72.37 ms` | Full JPEG/PNG decode + EXIF transposition running twice per API upload |
| Actual OpenCLIP CPU inference (`text` + `image` forward) | `191.04 ms` | Neural forward passes on 2 physical CPU cores |

More than **65%** of warm request latency sat outside OpenCLIP inference itself!

---

## 2. Cold Start vs. Warm Requests & CPU Thread Contention

### Cold Initialization (`~7.14 s`)
In a fresh process (`profile_cold_start_breakdown`), `63.2%` (`4,506.98 ms`) is spent importing PyTorch and Transformers, and `24.1%` (`1,722.28 ms`) is spent running mandatory SHA-256 integrity checks across the `581 MB` model directory. Only `~379 ms` is spent constructing the tokenizer and weights, and `~144 ms` running the first text + image forwards.
- Because cold loading happens **once per worker process** (with lazy singleton `get_shared_encoder()` and optional opt-in `MATCHING_PREWARM_ON_STARTUP=1`, keeping core Django `.venv` free of ML imports by default), optimizing warm requests gives far larger user impact without inflating memory on disabled environments.

### Physical Cores vs. Hyper-Threading (`1` vs `2` vs `4` Threads)
Our `i5-7200U` reports `4` logical CPUs via Hyper-Threading, but has **2 physical cores**:
- `1 thread`: text p50 `144.53 ms`, image p50 `238.60 ms`
- **`2 threads` (optimal):** text p50 **`89.41 ms`** (p95 `136.01 ms`), image p50 **`155.04 ms`** (p95 `182.10 ms`)
- `4 threads`: text p50 rises to `114.46 ms` (p95 `218.10 ms`), image p50 rises to `229.97 ms` (p95 `264.67 ms`)

Adding threads past the physical core count causes OpenMP thread synchronization overhead and L2/L3 cache thrashing on shared AVX2 execution units. Leaving `DEFAULT_MAX_THREADS = 2` is demonstrably optimal.

---

## 3. Caching Safely Without Breaking Security

An in-process cache in a security-sensitive system is dangerous if it can serve **stale**, **withdrawn**, or **cross-tenant** data:

1. **Key by exact snapshot fingerprint (`corpus_fingerprint`):** Our bounded LRU `KeywordIndex` cache (`MAX_KEYWORD_INDEX_CACHE = 8` in `backend/matching/keywords.py`) computes its key *after* live PostgreSQL `select_candidates()` runs and filters by authorized actor scope, dates, and locations. Any unpublish, description edit, category rename, photo revocation, or filter change changes `corpus_fingerprint(snapshot)` immediately -> guaranteed cache miss.
2. **Keep caches strictly bounded (`OrderedDict` LRU + `RLock`):** Maximum `8` entries prevents unbounded RAM growth on `8 GB` hardware, while `RLock` ensures concurrent requests never corrupt LRU pointers.
3. **Key configuration/recipe caches by resolved path + file content SHA-256:** Both `load_threshold_policy()` and `ModelRecipe.from_json_file()` recompute SHA-256 on the JSON file so edited configs reload immediately without server restarts or manual cache purges.
4. **Never cache or weaken live security checks:** Live derivative SHA-256 verification (`hashlib.file_digest` on approved storage files) still reads the actual derivative bytes on every search to defeat same-size disk tampering and TOCTOU swaps.

---

## 4. Why Vectorized NumPy + `values_list` Beat ORM Hydration

For `300` gallery items, hydrating full Django ORM `FoundItem`, `ItemImage`, and `ItemEmbedding` model instances (with deferred `model_version` fields and nested `Prefetch`) plus looping over `300 × 512 = 153,600` floats in pure-Python `struct.pack/unpack` loops added hundreds of milliseconds of Python object overhead.
- Switching retrieval reads to flat `.values_list(...)` tuples and `slots=True` dataclasses (`ReadyEmbeddingRecord`), validating `(N, 512)` norms in vectorized NumPy (`_validate_vectors_numpy_batch`), and using Python 3.12 C-level `hashlib.file_digest` dropped **300-image combined median latency by `30.8%` (`1,812.40 ms -> 1,254.32 ms`)** and **23-item pilot p95 latencies by `23%–50%`** with **`0.000000` change in ranking scores**.

---

## 5. Why Precision Reduction (Dynamic INT8) Was Tested & Rejected

When we benchmarked `torch.ao.quantization.quantize_dynamic(..., {nn.Linear}, qint8)` vs pinned `FP32`:
- Cosine agreement against pinned `FP32` dropped as low as **`0.8503` (text)** and **`0.8340` (image)** — unacceptable drift against `ArrayField` PostgreSQL gallery embeddings already stored in `FP32`!
- Even worse on an 8 GB RAM machine, quantized weight packing surged peak process RSS from **`929.14 MiB` to `1,671.49 MiB` (+80% memory)**.

Measurement proved that retaining **FP32** with `2` CPU threads is safer, smaller in RAM, and quality-preserving.
