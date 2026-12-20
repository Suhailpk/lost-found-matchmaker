# Current task

**Phase 4.13 — Hybrid & combined multimodal matching implemented on `feature/ai-matching-engine` (independent personal-photo multi-view calibration pending owner confirmation).**

- [Phase 4.13 technical report](ai/PHASE_4_13_HYBRID_COMBINED_MATCHING.md)
- [Phase 4.13 learning guide](learning/PHASE_4_13_EXPLANATION.md)
- [Matching & ranking strategy](ai/MATCHING_AND_RANKING.md)
- [Privacy & security](ai/PRIVACY_AND_SECURITY.md)
- [Notebook](../experiments/notebooks/10_hybrid_combined_matching.ipynb)

Implemented single-pass multimodal fusion in [backend/matching/hybrid.py](../backend/matching/hybrid.py) (`v4.13.0`, combining `tfidf`, `clip_text_image`, and `clip_image_image` across Modes A/B/C/D with fixed `calibrated_piecewise` normalization, `fixed_mode_denominator` weighted fusion, `rrf_k=60`, `max` multi-photo aggregation, `HybridPublicSuggestion` separation, and `12` PG16 DB queries/search). Completed Phase 4.12 review fixes (`validate_temp_root`, per-query `0o700`/`0o600` dirs, `reconcile_stale_query_temp_dirs`, strengthened `check_evaluation_pair_independence`, `audit_personal_dataset_permissions`, and live PG identity verification in `experiments/db_safety.py`) plus thread-safety locks around `DualEncoder._tokenizer` and `PIL.Image.MAX_IMAGE_PIXELS`.

Verified PG16 calibration on `10` approved external items: Mode A `rrf_k=60` reached **`27/28` (`0.9643`) Top-1 / `28/28` Top-3 / `0.9821` MRR@3** (`neg_max 0.0328`, `167.92 ms` mean), synthetic `300`-item combined hybrid scaled in `1,148.76 ms` mean (`1,253.55 ms` p95), executed [10_hybrid_combined_matching.ipynb](../experiments/notebooks/10_hybrid_combined_matching.ipynb) (`15.42s`, `4` code cells, `1` chart, `0` errors; outputs cleared in Git), and passed **`344/344` tests** (`289` Django PG16 backend + `40` AI/ML + `15` dataset).

**Dataset status:** `audit_personal_dataset_permissions()` confirms `0` approved / `24` `pending` / `0` denied / `0` quarantined across `6` personal groups (`15` calibration, `9` heldout); independent personal-photo calibration stays `pending_owner_confirmation` (`ready_for_final_evaluation = false`).

Next milestone is **4.14 — Ranking and threshold calibration**, awaiting start (do not start yet).
