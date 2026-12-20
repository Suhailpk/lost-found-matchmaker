# Current task

**Phase 4.7 — Multilingual TF-IDF keyword retrieval baseline completed on `feature/ai-matching-engine`.**

- [TF-IDF keyword technical report](ai/PHASE_4_7_TFIDF_REPORT.md)
- [Phase 4.7 learning guide](learning/PHASE_4_7_EXPLANATION.md)
- [Retrieval and ranking strategy](ai/MATCHING_AND_RANKING.md)
- [Experiment notebook](../experiments/notebooks/04_tfidf_keyword_matching.ipynb)

Resolved the Phase 4.5 and 4.6 mandatory review items (`text_preprocessing.py` `v4.5.1` word-boundary phrase matching and accented Latin token preservation; saved-report date widening guard and full candidate field revalidation in `candidates.py`; test count fix in `PHASE_4_6_CANDIDATE_FILTERING.md`). Implemented `backend/matching/keywords.py` (`v4.7.0`) with lazy-loaded scikit-learn `TfidfVectorizer` (`word` 1–2, `char` 3–5, `smooth_idf=True`, `norm="l2"`), SHA-256 `corpus_fingerprint()` staleness protection, bounded variant `np.max` pooling, and deterministic `(-score, UUID)` ranking without requiring ML libraries in `.venv` or altering database schemas.

Executed all `13` cells of `04_tfidf_keyword_matching.ipynb` on kernel `Lost & Found Matchmaker AI` (`0` errors; outputs cleared in Git), passed `14/14` ML unit tests (`experiments/test_keywords_ml.py` in `.venv-ai`), `15/15` dataset tests (`.venv`), Django `check` and `makemigrations --check --dry-run`, and `263/263` full backend tests on disposable PostgreSQL 16 (`.venv`).

**Dataset status:** `dataset/v01` remains pilot-ready (`48` source photos, `23` active items, `35` queries) with `ready_for_final_evaluation = false` pending owner privacy/rights confirmations; Phase 4.7 evaluated strictly on synthetic bilingual fixtures (`combined` Top-1 `22/22`, MRR@3 `1.0000`, `6.068 ms` mean query at `300` items), while real-dataset calibration stays pending owner approval.

Next milestone is **4.8 — Pretrained model selection and benchmarking**, pending authorization.
