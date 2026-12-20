# Phase 4.9 Technical Report — Image Preprocessing and Embedding Generation

- **Status:** Completed with dataset limitations (`24` personal staged photographs remain pending owner privacy/rights confirmations)
- **Model & Recipe:** `laion/CLIP-ViT-B-32-laion2B-s34B-b79K` (rev `1a25a446712ba5ee05982a381eed697ef9b435cf`, MIT, `experiments/selected_model_recipe.json` `v4.8.0`, `clip-vit-b32-laion2b-fp32`, `512`-D FP32 L2 vectors)
- **Production Modules:**
  - [image_preprocessing.py](../../backend/matching/image_preprocessing.py) (`IMAGE_PREPROCESSING_VERSION = "4.9.0"`)
  - [encoders.py](../../backend/matching/encoders.py) (`ENCODERS_VERSION = "4.9.0"`)
- **Offline Gallery Generator:** [generate_gallery_embeddings.py](../../experiments/generate_gallery_embeddings.py)
- **Notebook:** [06_image_preprocessing_and_embeddings.ipynb](../../experiments/notebooks/06_image_preprocessing_and_embeddings.ipynb) (kernel `Lost & Found Matchmaker AI`, executed cleanly; committed outputs cleared)
- **Verification:** `6` core `.venv` unit tests + `7` `.venv-ai` ML/parity/gallery tests (`313` total passing tests across `269` Django PG16 + `29` AI/ML + `15` dataset)

---

## 1. Module Architecture & Error Contract

| Module | Responsibilities | Env / Lazy Boundary |
| --- | --- | --- |
| `backend/matching/image_preprocessing.py` | Bounded stream/path reads (`<= 8 MiB`, no symlinks/traversal), JPEG/PNG signature & structural verify, `<= 12M` pixel & `<= 6000 px` decompression-bomb guards, single-frame enforcement, `ImageOps.exif_transpose()`, white `(255, 255, 255)` alpha compositing, metadata stripping, bicubic aspect-preserving `224x224` crop & `(CLIP_MEAN, CLIP_STD)` normalization to `(3, 224, 224)` float32, and `ephemeral_query_image_file()` `0o700`/`0o600` cleanup. | Pure Pillow at import time; lazy-imports `numpy` (`MissingImageDependencyError` raised cleanly in `.venv`). |
| `backend/matching/encoders.py` | Offline CPU-only `DualEncoder` & thread-safe `get_shared_encoder()` (`num_threads <= 2`), SHA-256 verification of all `8` pinned files in `models/selected/clip-vit-b32-laion2b/`, `local_files_only=True`, `trust_remote_code=False`, `model.eval()`, `torch.inference_mode()`, `encode_image()`, `encode_image_batch()`, `encode_text()` (integrated with Phase 4.5 `v4.5.1` + `77`-token truncation flags), and `encode_ephemeral_query_image()`. | Lazy-imports `numpy`, `torch`, and `transformers` inside `ensure_loaded()` (`MissingMLDependencyError` raised cleanly in `.venv`). |
| `experiments/generate_gallery_embeddings.py` | Reads `dataset/v01/manifests/images.csv`, admits only approved/sanitized gallery rows, detects changed source SHA-256 checksums or recipes, deduplicates `(item_id, image_id)`, removes stale rows, and atomically writes `.npz` (`allow_pickle=False`) + private metadata manifest inside ignored `experiments/private_outputs/`. | Offline `.venv-ai` script; zero database persistence (deferred to Phase 4.10). |

### Embedding Contract
- Output shapes: `(512,)` (`encode_image`), `(K, 512)` (`encode_text` variants, `K <= 3`), and `(N, 512)` (`encode_image_batch`), `dtype=float32`.
- Uses projected CLIP embedding outputs (`model.get_image_features()` / `model.get_text_features()`), never unprojected backbone hidden states.
- Rejects NaN/Inf, zero norms (`<= 1e-12`), and post-L2 drift (`| ||v||_2 - 1.0 | > 1e-5`) explicitly without fabricating fallback vectors.

---

## 2. Numerical Parity Against Phase 4.8 & Hugging Face Reference

Verified in [test_embeddings_ml.py](../../experiments/test_embeddings_ml.py) and [06_image_preprocessing_and_embeddings.ipynb](../../experiments/notebooks/06_image_preprocessing_and_embeddings.ipynb):

| Parity Check | Comparison Target | Measured Max Abs Diff |
| --- | --- | ---: |
| Image Tensor `(3, 224, 224)` across sizes (`320x240`, `240x320`, `120x90`, `224x224`, `500x333`) | `transformers.AutoProcessor` (`CLIPImageProcessor`) | `4.768e-07` |
| Image Embedding `(512,)` (`ext-0010.jpg` + synthetic tests) | Phase 4.8 `ExperimentalDualEncoder` | `4.508e-07` (cosine `1.0000000`) |
| Text Embedding `(512,)` (`en`, `ml`, `manglish`, negative) | Phase 4.8 `ExperimentalDualEncoder` | `5.96e-08` to `1.71e-07` |
| Repeatability (same image twice) | `DualEncoder` vs `DualEncoder` | `0.00e+00` |
| Batch (`batch_size=3`) vs Single (`batch_size=1`) | `encode_image_batch` vs `encode_image` | `<= 1e-5` (`5.96e-08` in notebook) |

---

## 3. Offline Gallery Generation & Ephemeral Query Verification

Running `generate_gallery_embeddings.py` on `dataset/v01/manifests/images.csv` (`48` total image records):

- **Encoded Ready (`17`):** All `17` approved, privacy-reviewed, sanitized external gallery photographs (`10` calibration + `7` heldout external items), stored atomically in ignored `experiments/private_outputs/gallery_embeddings_clip_vit_b32.npz` (`shape=(17, 512)`, `dtype=float32`, unit norms `1.000000 / 1.000000`).
- **Skipped Unapproved (`31`):** `24` personally collected photos (`privacy_reviewed=pending`, `rights_status=pending`) and `7` quarantined external entries—kept untouched without modifying owner confirmations or partition assignments.
- **Failed (`0`):** `0` corrupted or missing approved gallery files; repeat run reused `17/17` (`reused_unchanged=17`, `newly_encoded=0`).
- **Ephemeral Query Cleanup:** Confirmed via automated tests in both `.venv` and `.venv-ai` that temporary query files are unlinked cleanly on valid runs, decoding rejections, and simulated `get_image_features` crashes (`list(temp_root.iterdir()) == []`).

---

## 4. CPU Performance & Resource Measurements (`DualEncoder`, `OMP_NUM_THREADS=2`, Batch=1)

Measured in an isolated single-encoder `.venv-ai` process across `10` approved external calibration images after warm-up:

| Stage / Metric | Mean | Median | P95 | Notes |
| --- | ---: | ---: | ---: | --- |
| Full cold load (imports + 8 SHA-256 checks + load) | `7,824.16 ms` | — | — | Once loaded, cached via `get_shared_encoder()` |
| Image decoding, EXIF, sanitize & `(3, 224, 224)` tensor | `26.12 ms` | `29.25 ms` | `41.81 ms` | Pure Pillow + NumPy |
| Image forward pass + L2 validation | `157.01 ms` | `164.18 ms` | `170.44 ms` | `CLIPModel.get_image_features` |
| **Combined Image Prep + Encode** | **`183.13 ms`** | **`184.41 ms`** | **`199.81 ms`** | Batch=1 CPU |
| Text encode (single text) | `28.35 ms` | `27.89 ms` | `34.53 ms` | Single tokenized sequence (`<= 77`) |
| Text encode (`3` Phase 4.5 bilingual variants) | `106.05 ms` | `106.17 ms` | `142.76 ms` | Batched variant pass |
| Single-encoder peak process RSS | **`911.47 MB`** | — | — | Lower than Phase 4.8 (`936.16 MB`) |
| Host headroom afterward | `3,061 MiB` avail RAM | `7.4 GiB` free disk | — | `.venv` `105 MiB`, `.venv-ai` `1.6 GiB` |

*(Isolated component latency only; end-to-end search SLA evaluation belongs to Phase 4.15–4.17.)*

---

## 5. Verification Summary & Phase 4.10 Prerequisites

- `.venv`: `pip check` clean, `manage.py check` (`0` issues), `manage.py makemigrations --check --dry-run` (`No changes detected`), `269/269` Django backend tests passed on disposable PostgreSQL 16 (incl. `6` new `test_image_preprocessing_django.py` tests), `15/15` dataset tests passed.
- `.venv-ai`: `pip check` clean, `29/29` AI/ML tests passed (`14` keyword + `8` Phase 4.8 model + `7` Phase 4.9 parity/gallery), `06_image_preprocessing_and_embeddings.ipynb` executed cleanly (`16s`).
- **Phase 4.10 Prerequisites Met:** Schema-ready immutable recipe identifiers, canonical SHA-256 `input_digest` computation over approved derivatives, `(512,)` FP32 L2-normalized vectors, and typed failure codes are ready to persist into `EmbeddingModelVersion` and `ItemEmbedding` during Phase 4.10.
