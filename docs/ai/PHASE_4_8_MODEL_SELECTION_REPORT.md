# Phase 4.8 Technical Report — Pretrained Model Selection & Benchmarking

- **Status:** Completed with dataset limitations (staged personal-photo evaluation remains pending owner privacy/rights confirmations)
- **Selected Model:** `laion/CLIP-ViT-B-32-laion2B-s34B-b79K` (pinned revision `1a25a446712ba5ee05982a381eed697ef9b435cf`)
- **License:** MIT (`model_card_url`: `https://huggingface.co/laion/CLIP-ViT-B-32-laion2B-s34B-b79K`)
- **Pinned Recipe:** `experiments/selected_model_recipe.json` (`recipe_version = "4.8.0"`, `code = "clip-vit-b32-laion2b-fp32"`)
- **Experimental Adapter:** `experiments/pretrained_adapter.py` (`ExperimentalDualEncoder`, CPU-only, `local_files_only=True`, `trust_remote_code=False`)
- **Notebook:** `experiments/notebooks/05_pretrained_model_benchmarking.ipynb` (kernel `Lost & Found Matchmaker AI`, executed cleanly; committed outputs cleared)
- **Verification:** `8` new model unit + real offline integration tests (`test_pretrained_model.py`), `14` ML keyword tests, `15` dataset tests, and `263` full Django backend tests on disposable PostgreSQL 16

---

## 1. Hardware & Resource Baseline

- **Host:** Dell Inspiron 15-3567, Ubuntu 24.04, Intel Core i5-7200U (`x86_64`, 2 physical cores / 4 threads, AVX2/FMA), `7,802 MiB` usable RAM, CPU-only (`torch.cuda.is_available() == False`).
- **Pre-download snapshot:** `2,712 MiB` available RAM, `9.3 GiB` free disk, `.venv-ai` `609 MiB`, `.venv` `105 MiB`.
- **Installed AI packages (`.venv-ai` only; `.venv` untouched at `105 MiB`):**
  - `torch==2.9.1+cpu` (`184.4 MB` wheel), `transformers==4.57.3`, `safetensors==0.8.0`, `huggingface-hub==0.36.2`, `tokenizers==0.22.2`, `sentencepiece==0.2.3`, preserving `numpy==2.2.6`, `scipy==1.15.3`, `scikit-learn==1.6.1`, `Pillow==13.0.0`, `jupyterlab==4.4.7`.
  - Updated `.venv-ai` footprint: `1.6 GiB`; `pip check` clean (`No broken requirements found`).
- **Post-selection disk & RAM:** Keeping only the winning `models/selected/clip-vit-b32-laion2b/` artifact (`608.78 MB` total, `605.16 MB` `model.safetensors`) and cleaning non-selected candidate caches left **`7.5 GiB` free SSD** and **`3,313 MiB` available RAM**.

---

## 2. Metadata Screening, Licensing & Sequential Selection

| Candidate | Architecture & Dim | Weights | License Verification | Screening / Selection Outcome |
| --- | --- | ---: | --- | --- |
| `apple/MobileCLIP-S0` | MCI0 + 4-layer text (`512`) | `215.93 MB` `.pt` | `apple-amlr` (non-commercial research only) | **Rejected at screening** — research-only weights without owner exception; pickle `.pt`. |
| `openai/clip-vit-base-patch32` | ViT-B/32 (`512`) | `605.25 MB` `.bin` | MIT code; research-scoped model card; no HF badge | **Rejected at screening** — lacks `safetensors`; OpenAI card excludes deployed use. |
| `sentence-transformers/clip-ViT-B-32-multilingual-v1` + `clip-ViT-B-32` | DistilBERT + ViT-B/32 (`512`) | `539 MB` + `605 MB` (`~1.14 GB`) | Apache-2.0 text / CLIP image | **Rejected at screening** — Malayalam omitted from alignment language list; two resident models exceed safe RAM margin (`2.5–4 GiB`). |
| `google/siglip2-base-patch32-256` | SigLIP 2 256k vocab (`768`) | `1,507.47 MB` `.safetensors` | `Apache-2.0` | **Rejected at screening** — `1.51 GB` weights / `~378M` params too heavy for 8 GB laptop RAM. |
| `wkcn/TinyCLIP-ViT-8M-16-Text-3M-YFCC15M` | Distilled CLIP (`512`, `23.4M` params) | `93.81 MB` `.safetensors` | `MIT` | **Benchmarked #1, Rejected** — weakest retrieval (`15/28 = 0.536` Top-1, `0.6726` MRR@3) and thin positive/negative separation (`0.4050` vs `0.3386`). |
| **`laion/CLIP-ViT-B-32-laion2B-s34B-b79K`** | **ViT-B/32 (`512`, `151.3M` params)** | **`605.16 MB` `.safetensors`** | **`MIT`** | **SELECTED** — highest retrieval (`24/28 = 0.857` Top-1, `0.9048` MRR@3), fast CPU (`126.0 ms` image / `22.8 ms` text), `936.16 MB` peak RSS, MIT + safetensors. |
| `google/siglip-base-patch16-224` | ViT-B/16 (`768`, `203.2M` params) | `812.67 MB` `.safetensors` | `Apache-2.0` | **Benchmarked #3, Rejected** — `2.76x` slower image (`347.99 ms`), `5.13x` slower text (`117.08 ms`), `1,107.62 MB` peak RSS, plus lower Top-1 (`23/28`). |

---

## 3. CPU Latency, Memory & Throughput Measurements (`OMP_NUM_THREADS=2`, Batch=1)

All measurements ran inside isolated offline subprocesses (`HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`) over the `10` approved external calibration images and `10` sample texts after `1` warm-up run:

| Model | Cold Load (ms) | Image Mean / Med / P95 (ms) | Text Mean / Med / P95 (ms) | Peak RSS (MB) | Repeatability Max Diff |
| --- | ---: | --- | --- | ---: | ---: |
| `wkcn/TinyCLIP-ViT-8M-16-Text-3M-YFCC15M` | `446.94` | `62.76` / `62.44` / `72.28` | `2.93` / `2.88` / `3.36` | `499.71` | `0.0` |
| **`laion/CLIP-ViT-B-32-laion2B-s34B-b79K`** | **`627.37`** | **`126.00` / `120.60` / `169.98`** | **`22.81` / `22.41` / `29.31`** | **`936.16`** | **`0.0`** |
| `google/siglip-base-patch16-224` | `447.03` | `347.99` / `332.23` / `434.31` | `117.08` / `115.11` / `130.47` | `1,107.62` | `0.0` |

- **Small-batch check on selected `laion/CLIP-ViT-B-32-laion2B-s34B-b79K`:** Batch size `4` encoded `4` images in `419.69 ms` (`104.92 ms/image`, `16.7%` faster per image than batch `1`).
- *(End-to-end 3-second application latency target applies only once full API request parsing, DB candidate filtering, and fusion run in Phase 4.15–4.17, not isolated encoder timings.)*

---

## 4. Retrieval Quality Comparison (`10` Approved External Calibration Items)

Cohort: `10` approved CC0/CC-BY/CC-BY-SA `licensed_external` calibration items (`ext-itm-0001`..`0024`), evaluated over `28` positive queries (`10 en`, `6 ml`, `5 manglish`, `4 mixed`, `3 short_typo`) and `4` absent/negative queries. Neural models scored **pure image pixels** without reading gallery descriptions; Phase 4.7 TF-IDF scored reviewed descriptions for reference. Held-out items and pending personal staged photos were untouched.

### Overall Comparison (`N+ = 28`, `N- = 4`)

| Method / Model | Variant Mode | Top-1 | Top-3 | MRR@3 | Mean Pos Top-1 Sim | Mean Neg Max Sim |
| --- | --- | --- | --- | ---: | ---: | ---: |
| `TinyCLIP-8M` (image pixels) | Direct | `11/28` (`0.393`) | `21/28` (`0.750`) | `0.5417` | `0.3665` | `0.3386` |
| `TinyCLIP-8M` (image pixels) | Phase 4.5 (`<=3` alts) | `15/28` (`0.536`) | `25/28` (`0.893`) | `0.6726` | `0.4050` | `0.3386` |
| `SigLIP-B/16` (image pixels) | Direct | `18/28` (`0.643`) | `25/28` (`0.893`) | `0.7619` | `0.0652` | `-0.0014` |
| `SigLIP-B/16` (image pixels) | Phase 4.5 (`<=3` alts) | `23/28` (`0.821`) | `27/28` (`0.964`) | `0.8929` | `0.0826` | `0.0064` |
| **`OpenCLIP ViT-B/32`** (image pixels) | Direct | `22/28` (`0.786`) | `24/28` (`0.857`) | `0.8214` | `0.2500` | `0.1823` |
| **`OpenCLIP ViT-B/32`** (image pixels) | **Phase 4.5 (`<=3` alts)** | **`24/28` (`0.857`)** | **`27/28` (`0.964`)** | **`0.9048`** | **`0.2676`** | **`0.1825`** |
| Phase 4.7 `TF-IDF Combined` (text only) | Phase 4.5 (`<=3` alts) | `25/28` (`0.893`) | `28/28` (`1.000`) | `0.9464` | `0.3135` | `0.0246` |

### Per-Language Top-1 / Top-3 Breakdown (`OpenCLIP ViT-B/32` vs `TF-IDF`)

| Language Cohort | `N+` | `OpenCLIP` Direct | `OpenCLIP` + Phase 4.5 Alts | Phase 4.7 `TF-IDF Combined` |
| --- | ---: | --- | --- | --- |
| English (`en`) | `10` | `10/10` (`MRR 1.0000`) | `9/10` / `10/10` (`0.9333`) | `10/10` (`1.0000`) |
| Malayalam (`ml`) | `6` | `1/6` (`0.2500`) | **`4/6` / `5/6` (`0.7500`)** | `5/6` / `6/6` (`0.9167`) |
| Manglish (`manglish`) | `5` | `4/5` / `5/5` (`0.9000`) | `4/5` / `5/5` (`0.9000`) | `4/5` / `5/5` (`0.9000`) |
| Mixed (`mixed`) | `4` | `4/4` (`1.0000`) | `4/4` (`1.0000`) | `3/4` / `4/4` (`0.8750`) |
| Short/typo (`short_typo`) | `3` | `3/3` (`1.0000`) | `3/3` (`1.0000`) | `3/3` (`1.0000`) |

### Image-to-Image Similarity Diagnostics (`OpenCLIP ViT-B/32`)
- **Synthetic crop + brightness perturbation** of `ext-itm-0001` vs `ext-itm-0001`: `0.9238` (sanity diagnostic only; not independent multi-view evidence).
- **Same-category different physical objects:** distinct backpacks (`ext-0001` vs `ext-0002`) `0.4589`; distinct power banks (`ext-0016` vs `ext-0017`) `0.7457`.
- **Cross-category objects:** backpack (`ext-0001`) vs keyring (`ext-0024`) `0.3688`.
- **Real staged multi-view image-to-image benchmark:** Explicitly **pending** owner rights and privacy confirmations for `dataset/v01` personal photos.

---

## 5. Pinned Artifacts & SHA-256 Verification (`models/selected/clip-vit-b32-laion2b/`)

- `model.safetensors` (`605,157,884` bytes): `74813fbcdc750f235c9784c367ca1394d2a5c25eb0aac92761752ac239db7cff` (matches Hugging Face LFS checksum identically).
- All tokenizer/config JSON/BPE hashes (`config.json`, `merges.txt`, `preprocessor_config.json`, `special_tokens_map.json`, `tokenizer.json`, `tokenizer_config.json`, `vocab.json`) are recorded in `experiments/selected_model_recipe.json` and checked automatically before loading offline.

---

## 6. Known Limitations & Phase 4.9 Prerequisites

1. **No native Malayalam training in OpenCLIP:** Direct Malayalam script scored `1/6` Top-1 (`0.2500` MRR); Phase 4.5 lexical alternatives raise it to `4/6` Top-1 (`0.7500` MRR), while Phase 4.7 TF-IDF achieves `5/6` Top-1 (`0.9167` MRR)—confirming Phase 4.13 hybrid fusion is required.
2. **Staged dataset & image-to-image pending:** `24` personal photographs remain unconfirmed (`ready_for_final_evaluation = false`).
3. **Phase 4.9 Prerequisites Met:** Frozen `selected_model_recipe.json`, verified `safetensors` weights & SHA-256 digests, offline `local_files_only=True` pattern, and `512`-D FP32 L2-normalized contract are ready for production `backend/matching/image_preprocessing.py` and `encoders.py` integration.
