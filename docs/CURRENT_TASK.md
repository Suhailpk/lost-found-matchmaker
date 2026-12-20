# Current task

**Phase 4.8 — Pretrained model selection and CPU benchmarking completed on `feature/ai-matching-engine` (with staged dataset privacy approvals still pending).**

- [Phase 4.8 selection report](ai/PHASE_4_8_MODEL_SELECTION_REPORT.md)
- [Phase 4.8 learning guide](learning/PHASE_4_8_EXPLANATION.md)
- [Frozen model recipe](../experiments/selected_model_recipe.json)
- [Benchmark notebook](../experiments/notebooks/05_pretrained_model_benchmarking.ipynb)

Screened shortlisted dual-encoder families for permissive licensing and laptop headroom, rejected research-only `apple/MobileCLIP-S0` (`apple-amlr`) and `openai/clip-vit-base-patch32`, installed CPU-only PyTorch (`2.9.1+cpu`) and Transformers (`4.57.3`) inside `.venv-ai` (`1.6 GiB`; `.venv` untouched at `105 MiB`), and sequentially benchmarked three permitted candidates (`wkcn/TinyCLIP-8M`, `laion/CLIP-ViT-B-32-laion2B-s34B-b79K`, `google/siglip-base-patch16-224`) in isolated offline CPU subprocesses.

Selected and pinned **`laion/CLIP-ViT-B-32-laion2B-s34B-b79K`** (`MIT`, commit `1a25a446712ba5ee05982a381eed697ef9b435cf`, `model.safetensors` `605.16 MB`, `512`-D FP32 L2-normalized vectors at `224x224`) in `experiments/selected_model_recipe.json` (`recipe_version = "4.8.0"`). On `10` approved external calibration items (`28` queries), pairing it with Phase 4.5 alternatives reached `24/28` (`0.857`) Top-1, `27/28` (`0.964`) Top-3, and `0.9048` MRR@3 (`126.00 ms` image / `22.81 ms` text CPU batch=1, `936.16 MB` peak RSS, `7.5 GiB` free disk). Executed `05_pretrained_model_benchmarking.ipynb` cleanly (`15s`; outputs cleared in Git), passed `22/22` ML/model tests in `.venv-ai`, `15/15` dataset tests, and `263/263` Django backend tests on disposable PostgreSQL 16.

**Dataset status:** `dataset/v01` remains pilot-ready (`ready_for_final_evaluation = false` pending `24` owner personal-photo confirmations); real staged multi-view image-to-image benchmarking remains pending owner approval.

Next milestone is **4.9 — Image preprocessing and embeddings**, ready to proceed.
