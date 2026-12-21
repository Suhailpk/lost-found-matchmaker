# Current task

**Phase 4.14 — Ranking & threshold calibration (software & provisional pilot calibration completed on `feature/ai-matching-engine`; independent personal-photo multi-view calibration remains pending owner confirmation).**

- [Phase 4.14 technical report](ai/PHASE_4_14_RANKING_THRESHOLD_CALIBRATION.md)
- [Phase 4.14 learning guide](learning/PHASE_4_14_EXPLANATION.md)
- [Threshold policy artifact](../backend/matching/config/thresholds_v4_14.json)
- [Matching & ranking strategy](ai/MATCHING_AND_RANKING.md)
- [Evaluation strategy](ai/EVALUATION_STRATEGY.md)
- [Notebook](../experiments/notebooks/11_ranking_threshold_calibration.ipynb)

Implemented calibrated ranking, underlying relevance gating, `<= 3` distinct item capping, and explicit `"No close match."` rejection in [backend/matching/ranking.py](../backend/matching/ranking.py) (`RANKING_VERSION = "4.14.0"`) backed by versioned provisional policy [thresholds_v4_14.json](../backend/matching/config/thresholds_v4_14.json) (`is_provisional = true`, `allow_degraded_acceptance = false`), fixed query-level missing-signal denominator handling in [hybrid.py](../backend/matching/hybrid.py), and added strict zero-denominator/cluster-bootstrap calibration metrics in [threshold_metrics.py](../experiments/threshold_metrics.py).

Verified PG16 (`55444`) threshold sweeps via [benchmark_threshold_calibration.py](../experiments/benchmark_threshold_calibration.py): replaced pure Mode A `rrf_k=60` (`95%` absent FPR at `0.030`) with Mode A `weighted` (`0.50 TF-IDF / 0.50 CLIP TI` at `t=0.20`), achieving **`26/28` (`0.9286`) Top-1, `28/28` (`1.0000`) Top-3, `0.9643` MRR@3, `0.9655` Precision, `1.0000` Recall, `0.9825` F1, `0/4` (`0%`) orig FPR, and `1/20` (`5%`) expanded FPR** (`184.62 ms` mean, `0.0` FRR), alongside synthetic-only Mode B (`t=0.55`, `min_raw=0.6525`, `28/28`, `0/8` FPR) and Mode C (`t=0.30`, `28/28`, `0/20` FPR). Executed [11_ranking_threshold_calibration.ipynb](../experiments/notebooks/11_ranking_threshold_calibration.ipynb) cleanly (`19.16s`, `4` code cells, `1` 6-panel chart, `0` errors; outputs cleared in Git) and passed **`353/353` tests** (`296` Django PG16 backend + `42` AI/ML + `15` dataset).

**Dataset status:** `audit_personal_dataset_permissions()` confirms `0` approved / `24` `pending` / `0` denied / `0` quarantined across `6` personal groups (`15` calibration, `9` heldout); `require_final_frozen=True` blocks premature held-out promotion (`ready_for_final_evaluation = false`).

Next milestone is **4.15 — Django REST API integration**, awaiting start (do not start yet).
