# Current task

**Phase 4.11 — Multilingual text-to-image matching completed on `feature/ai-matching-engine`.**

- [Phase 4.11 technical report](ai/PHASE_4_11_TEXT_TO_IMAGE_MATCHING.md)
- [Phase 4.11 learning guide](learning/PHASE_4_11_EXPLANATION.md)
- [Matching & ranking strategy](ai/MATCHING_AND_RANKING.md)
- [AI architecture](ai/AI_ARCHITECTURE.md)
- [Notebook](../experiments/notebooks/08_text_to_image_matching.ipynb)

Resolved the Phase 4.10 review findings in [embeddings.py](../backend/matching/embeddings.py): bounded live SHA-256 derivative freshness verification (`get_fresh_ready_embeddings()`, `verify_ready_embedding_source()`, and checksum-aware `reconcile_embeddings()`) without scanning unrelated files (Finding A), bounded backoff and `MAX_RETRY_ATTEMPTS=5` enforcement for missing-file failures with explicit `MISSING_INPUT_DIGEST` handling and clean source-replacement recovery (Finding B), plus `validate_embeddings_compatible()` recipe isolation.

Implemented lazy-NumPy cosine similarity utilities (`backend/matching/similarity.py`, `v4.11.0`) and authorization-safe text-to-image retrieval (`backend/matching/text_image.py`, `v4.11.0`) coordinating `select_candidates()`, `preprocess_text()` bounded `<= 3` query variants, `DualEncoder.encode_text()`, PostgreSQL `ItemEmbedding` lookup with live SHA-256 verification, variant max-pooling, distinct item-level aggregation (`max` default), and final `revalidate_candidates()`. On the identical `10`-item `32`-query (`28` positive + `4` negative) `licensed_external` PG16 calibration cohort: `clip_alternatives` achieved **`25/28` (`0.8929`) Top-1**, **`27/28` (`0.9643`) Top-3**, and **`0.9286` MRR@3** (`178.24 ms` warm mean, `12` DB queries/search) vs `22/28` Top-1 / `0.8036` MRR@3 for `clip_direct` and `26/28` Top-1 / `1.0000` Top-3 / `0.9643` MRR@3 for `tfidf_combined`. Executed [08_text_to_image_matching.ipynb](../experiments/notebooks/08_text_to_image_matching.ipynb) (`23.01s`, outputs cleared in Git) and verified **`329/329` tests** (`281` Django PG16 backend + `33` AI/ML + `15` dataset).

**Dataset status:** `dataset/v01` remains pilot-ready (`ready_for_final_evaluation = false` pending `24` owner personal-photo confirmations); no image-to-image matching, hybrid fusion, thresholds, REST search endpoints, or `pgvector` added.

Next milestone is **4.12 — Image-to-image matching**, awaiting start.
