# Hardware and dependency plan

## Developer environment

Dell Inspiron 15-3567, Intel Core i5-7200U (two cores/four threads), 8 GB RAM, Ubuntu 24.04, Python 3.12.3, PostgreSQL 16, Django 5.2, React/Vite. Phase 4.1 read-only inspection showed 7.6 GiB usable RAM, about 2.0 GiB available with existing processes, 387 MiB used swap and 11 GB available on root filesystem. This is a snapshot and will vary. The constrained host cannot assume even a small model will fit alongside other workloads. [Model estimates](MODEL_RESEARCH.md#shortlist-and-rationale)

## Proposed environment strategy (4.4)

- Leave core backend dependencies and existing .venv unchanged during design. Create a separate ignored experiment virtual environment, using Python 3.12 if wheel resolution succeeds. Avoid installing a second full toolchain until free space is measured.
- Start CPU-only with NumPy, SciPy, scikit-learn, JupyterLab/ipykernel and plotting library (matplotlib) for TF-IDF and evaluation. Pillow already exists in the core backend. Later add CPU PyTorch from the official CPU wheel index, compatible Transformers and tokenizer support. Pin exact versions and hashes after resolving wheels. Test imports, numerical environment and offline model loading. Do not install CUDA dependencies or compile PyTorch from source on this laptop.
- Add Sentence Transformers only for its shortlisted pair, MobileCLIP-specific dependencies only if license/experiment warrants. Optional local transliteration and translation need separate compatibility and footprint measurements. Avoid exposing remote-code execution without reviewed pinned source. Follow [PyTorch installation guidance](https://pytorch.org/get-started/locally/) and model-card versions at the actual environment milestone.
- Maintain a separate optional AI dependency lock/add-on requirement file later, and keep Django startup/test discovery functional without it via lazy imports. At integration, the running Django environment may opt into validated dependencies or a single restricted local inference process if memory evidence supports it. Never load one copy per web worker by accident. Experiment environment and deploy environment are explicit.
- Dedicated ignored cache directory for pinned model artifacts and checksums. Download only required formats, use one checkpoint at a time, record disk usage before/after and remove only owned experiment cache when approved. Git ignores dataset, models, weights and common checkpoint formats. Notebook directory may be tracked for cleared source; keep private output/manifests in ignored roots. No package installation here.

## Budget and baseline measurement

| Resource | Planning estimate or recommendation |
| --- | --- |
| CPU | Batch 1 first, set intra-op threads to 1–2 and benchmark against 4, avoid oversubscription with NumPy/BLAS |
| RAM | Weight estimates in model research exclude runtime and OS. Monitor MemAvailable, per-process peak RSS, cold-load spike, swap and OOM. Target at least 1 GiB free headroom after load as a provisional development guard. |
| Disk | 605 MB initial CLIP weights plus tokenizer/config, CPU library wheels and installed environment could take several GiB. Reserve provisional 3–5 GB for one selected experiment and enough space for cache/temporary copies. Recheck exact wheel and model sizes before installation. |
| Image gallery vectors | ~0.6 MiB float32 for 300 512-dim vectors; array/database overhead separate. |
| Processing | Precompute inventory features once per approval and recipe. Avoid doing model load or embedding regeneration on every request. |
| Runtime | One lazy-loaded model process, CPU inference mode, no gradient arrays, small batch sizes. Warm p95 target ≤3 seconds is unverified. |

If insufficient headroom under ordinary use, stop the experiment and report resource need. Use one model/process at a time and avoid loading a translation model alongside the vision model without a memory measurement. Do not stop unrelated applications or existing services. Consider sequential encoding, smaller model, or approved Colab staged-only experiments. Colab performance is separate from local CPU evidence and no paid service is required.

## Optimization experiments for 4.17

Measure cold load, warm query and gallery encoding time at 30, 100 and 300 images using permitted staged/simulated gallery cardinalities (report when duplicates used for load only). Track throughput, peak RSS, swap, artifact and DB/index bytes. Compare exact NumPy matrix multiplication to other approaches before considering indexes. Optional quantization of a compatible model (FP32 versus int8) or ONNX Runtime may reduce resources, but create separate version with numerical parity and retrieval regression tests. Avoid assuming quantization speedups on older CPU. Use one inference process and bounded request concurrency. No external vector DB, Redis, Celery or GPU dependency without demonstrated need.

Completion gate for 4.4 is reproducible pins, CPU import and small numerical tensor smoke test, Jupyter kernel availability, core tests unaffected and recorded environment budget. All disk and memory estimates are unmeasured planning ranges.

## Phase 4.4 actual environment

The [environment and measured verification report](PHASE_4_4_ENVIRONMENT.md) records installed pins, 609 MiB footprint, timings, launch, security and tests. The estimates above remain planning assumptions for future model workloads.

## Phase 4.8 measured CPU runtime & disk update

- Added CPU-only PyTorch and Transformers (`torch==2.9.1+cpu`, `transformers==4.57.3`, `safetensors==0.8.0`, `huggingface-hub==0.36.2`, `tokenizers==0.22.2`, `sentencepiece==0.2.3`) into `.venv-ai` (`1.6 GiB` total), updating hash-pinned [requirements-ai.in](../../experiments/requirements-ai.in) and [requirements-ai.lock](../../experiments/requirements-ai.lock). Django `.venv` remained isolated (`105 MiB`, zero ML dependencies).
- Stored only the verified `laion/CLIP-ViT-B-32-laion2B-s34B-b79K` `safetensors` checkpoint (`608.78 MB`) in ignored `models/selected/clip-vit-b32-laion2b/`. Post-benchmark host headroom: `3,313 MiB` available RAM and `7.5 GiB` free disk. Measured `OMP_NUM_THREADS=2` CPU inference: `627.37 ms` cold load, `126.00 ms` batch=1 image (`104.92 ms/img` at batch=4), `22.81 ms` batch=1 text, `936.16 MB` peak process RSS. See [Phase 4.8 report](PHASE_4_8_MODEL_SELECTION_REPORT.md).

## Phase 4.9 reusable encoder measurements

- Using lazy `DualEncoder` (`backend/matching/encoders.py`, `num_threads=2`, SHA-256 pre-load check across all `8` pinned files, `AutoTokenizer` without redundant `CLIPImageProcessor`): `7,824.16 ms` full cold load (including Python `torch`/`transformers` import + SHA-256 verification), `26.12 ms` mean image preprocessing, `157.01 ms` mean image encoding (`183.13 ms` combined mean, `199.81 ms` p95), `28.35 ms` single-text encoding (`106.05 ms` for `3` Phase 4.5 bilingual variants), and `911.47 MB` peak process RSS (`3,061 MiB` system RAM available, `7.4 GiB` free disk). See [Phase 4.9 report](PHASE_4_9_IMAGE_PREPROCESSING_AND_EMBEDDINGS.md).

## Phase 4.18 review

Phase 4.18 reuses the two existing Python environments and offline pinned artifacts, with no package upgrade/download. Fresh dependency and benchmark evidence and resource constraints are recorded in the [final review](PHASE_4_18_FINAL_AI_READINESS_REVIEW.md).
