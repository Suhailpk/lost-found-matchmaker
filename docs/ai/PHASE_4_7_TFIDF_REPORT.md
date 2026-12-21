# Phase 4.7 Technical Report — Multilingual TF-IDF Keyword Baseline

- **Module:** `backend/matching/keywords.py` (`KEYWORDS_VERSION = "4.7.0"`), integrated with `backend/matching/text_preprocessing.py` (`PREPROCESSING_VERSION = "4.5.1"`) and `backend/matching/candidates.py`
- **Notebook:** `experiments/notebooks/04_tfidf_keyword_matching.ipynb` (kernel `Lost & Found Matchmaker AI`, `13` cells executed cleanly; cleared outputs committed)
- **Verification:** `14` ML unit tests (`experiments/test_keywords_ml.py` in `.venv-ai`), `5` PostgreSQL 16 authorization/integration tests (`backend/matching/test_keywords_django.py` in `.venv`), `263` full Django backend tests on PostgreSQL 16, `15` dataset pipeline tests

---

## 1. Pre-4.7 Mandatory Review Fixes

1. **Preprocessing (`v4.5.1`):**
   - Replaced unsafe substring `.replace()` in contextual Manglish phrase mapping with token-sequence boundary matching, preventing accidental partial substitutions inside unrelated words (`"notkarutha"` no longer maps `"karutha"`).
   - Extended `LATIN_LETTER_CLASS` (`A-Za-z\u00C0-\u00D6\u00D8-\u00F6\u00F8-\u024F`) so accented Latin brand names (`Hermès`, `Café`) remain unified tokens without splitting or stripping diacritics.
   - Kept unmapped fallback tokens using `.casefolded` to avoid duplicate query alternatives.
2. **Candidate Filtering (`backend/matching/candidates.py`):**
   - Guarded `_resolve_report_context()` so widening a saved `LostReport`'s date bounds without `expanded=True` raises `InvalidCandidateScopeError`, while empty strings/omitted bounds preserve existing report dates cleanly.
   - Strengthened `revalidate_candidates()` to check full candidate equality (`current != old_item`), ensuring mutations to `description_en`/`description_ml`, `category_name_en`/`category_name_ml`, `found_on`, custody location, `publication_revision`, or approved preview tokens invalidate stale candidate snapshots.
   - Corrected the Phase 4.6 test count typo (`9` -> `8` PostgreSQL 16 integration tests) in [PHASE_4_6_CANDIDATE_FILTERING.md](PHASE_4_6_CANDIDATE_FILTERING.md).

---

## 2. Architecture & Security Contract

| Concern | Implementation Detail |
| --- | --- |
| **Pure Stdlib / Lazy ML Boundary** | `build_candidate_corpus`, `corpus_fingerprint`, `verify_index_freshness`, `score_literal_baseline`, and `rank_keyword_candidates` use stdlib only. `numpy`, `scipy.sparse`, and `scikit-learn` lazy-import inside `fit_keywords` and `score_keywords`, raising `MissingMLDependencyError` cleanly when ML libs are absent from `.venv`. |
| **Corpus Contents (Strict Public Allowlist)** | One logical document per eligible physical item built solely from approved `description_en`, `description_ml`, `category_name_en`, and `category_name_ml`. Excludes `ItemPrivateDetail`, intake notes, `exact_location_hint`, claim evidence, and storage paths. |
| **Freshness & Fingerprint** | `corpus_fingerprint(snapshot)` hashes sorted `item_public_id`, `publication_revision`, category fields, descriptions, location, `found_on`, preview tokens, effective filters, and `KEYWORDS_VERSION` + `PREPROCESSING_VERSION` + `VOCABULARY_VERSION`. Stale snapshots raise `StaleKeywordIndexError`. |
| **TF-IDF Experimental Settings** | Word `TfidfVectorizer` (`ngram_range=(1, 2)`, `tokenizer=word_tokenizer_nfc`, `token_pattern=None`, `lowercase=False`, `strip_accents=None`, `smooth_idf=True`, `norm="l2"`) + Character `TfidfVectorizer` (`analyzer="char"`, `ngram_range=(3, 5)`, `preprocessor=char_preprocessor_nfc`, `lowercase=False`, `strip_accents=None`, `smooth_idf=True`, `norm="l2"`). Fitted on eligible gallery documents only. |
| **Variant & Score Handling** | Up to `3` bounded Phase 4.5 query alternatives are scored independently and max-pooled (`np.max`), preventing additive score inflation. Combined default uses `0.5 * word + 0.5 * char`, drops `score <= 0.0` / nonfinite values, and sorts deterministically by `(-score, str(item_public_id))`. |

---

## 3. Synthetic Bilingual Benchmark (`eval_tfidf_baseline.py`)

Evaluated on an **independent synthetic corpus** (`24` bilingual items across `12` lost-and-found categories; `22` positive queries covering `en`, `ml`, `manglish`, `mixed`, `typo_partial`; plus `6` negative/absent queries).

### Overall Method Comparison (`N+ = 22`, `N- = 6`)

| Method | Top-1 | Top-3 | MRR@3 | Positive Coverage | Zero-Signal+ | Neg > 0.0 Rate (Diagnostic) | Mean Pos Top-1 | Mean Neg Max | Mean Query Latency |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `literal_raw` | `4/22` (`0.1818`) | `4/22` (`0.1818`) | `0.1818` | `0.1818` | `18/22` | `0/6` (`0.0000`) | `0.1818` | `0.0000` | `0.370 ms` |
| `literal_nfc` | `4/22` (`0.1818`) | `4/22` (`0.1818`) | `0.1818` | `0.1818` | `18/22` | `0/6` (`0.0000`) | `0.1818` | `0.0000` | `0.594 ms` |
| `word` (1–2) | `20/22` (`0.9091`) | `20/22` (`0.9091`) | `0.9091` | `0.9091` | `2/22` | `2/6` (`0.3333`) | `0.4259` | `0.0619` | `2.421 ms` |
| `char` (3–5) | `22/22` (`1.0000`) | `22/22` (`1.0000`) | `1.0000` | `1.0000` | `0/22` | `6/6` (`1.0000`) | `0.4878` | `0.1165` | `2.430 ms` |
| `combined` (`0.5/0.5`) | `22/22` (`1.0000`) | `22/22` (`1.0000`) | `1.0000` | `1.0000` | `0/22` | `6/6` (`1.0000`) | `0.4569` | `0.0869` | `2.436 ms` |

### Per-Language Breakdown (`Top-1 / MRR@3`)

| Language Cohort | `N+` | `literal_raw` | `literal_nfc` | `word` | `char` | `combined` |
| --- | ---: | --- | --- | --- | --- | --- |
| English (`en`) | `6` | `1/6` (`0.1667`) | `1/6` (`0.1667`) | `6/6` (`1.0000`) | `6/6` (`1.0000`) | `6/6` (`1.0000`) |
| Malayalam (`ml`, incl. NFD) | `6` | `3/6` (`0.5000`) | `3/6` (`0.5000`) | `6/6` (`1.0000`) | `6/6` (`1.0000`) | `6/6` (`1.0000`) |
| Manglish (`manglish`) | `5` | `0/5` (`0.0000`) | `0/5` (`0.0000`) | `5/5` (`1.0000`) | `5/5` (`1.0000`) | `5/5` (`1.0000`) |
| Mixed script / accented (`mixed`) | `3` | `0/3` (`0.0000`) | `0/3` (`0.0000`) | `3/3` (`1.0000`) | `3/3` (`1.0000`) | `3/3` (`1.0000`) |
| Typos / misspelled (`typo_partial`) | `2` | `0/2` (`0.0000`) | `0/2` (`0.0000`) | `0/2` (`0.0000`) | `2/2` (`1.0000`) | `2/2` (`1.0000`) |

> **Real-Dataset Calibration Status:** Pending. `dataset/v01` (`48` source images, `23` active items, `35` evaluation queries) remains `ready_for_final_evaluation = false` because `24` personal photographs still have pending owner rights, privacy, and independent capture confirmations (`owner_review_checklist.csv`). Held-out partitions (`9` items, `14` queries) were neither inspected nor tuned against.

---

## 4. CPU-Only Scaling & Memory (`i5-7200U`, `8 GB RAM`, `.venv-ai`)

| Candidate Items (`N`) | `fit_keywords` (ms) | Word Matrix (`N x V_w`, `nnz`) | Char Matrix (`N x V_c`, `nnz`) | Sparse Bytes | Preprocess (ms) | Vectorize (ms) | Cosine Score (ms) | Total Query (ms) | Process Peak RSS |
| ---: | ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `30` | `21.08` | `(30, 650)`, `1,019` | `(30, 4,816)`, `9,333` | `121.55 KB` | `0.138` | `0.998` | `1.150` | `2.603` | `584.20 MB` |
| `100` | `51.71` | `(100, 999)`, `3,390` | `(100, 6,145)`, `31,032` | `404.17 KB` | `0.147` | `1.061` | `1.452` | `3.454` | `584.20 MB` |
| `300` | `188.92` | `(300, 1,999)`, `10,168` | `(300, 8,510)`, `93,686` | `1,219.39 KB` | `0.159` | `1.156` | `2.539` | `6.068` | `584.20 MB` |

*(Sparse CSR matrices stay under `1.22 MB` even at `300` items; process RSS reflects Python/NumPy/SciPy/scikit-learn shared libraries in `.venv-ai`, leaving Django `.venv` untouched.)*

---

## 5. Known Limitations & Phase 4.8+ Handoff

- **No calibrated rejection cutoff yet:** Character `(3, 5)` n-grams match minor 3-character fragments on unrelated queries (`neg_positive_score_rate = 1.0` when `score > 0.0`, though `mean_neg_max_score = 0.0869` vs `mean_pos_top_score = 0.4569` on `combined`). Phase 4.14 will calibrate operating rejection thresholds rather than returning unthresholded `score > 0.0` candidates.
- **No semantic synonyms or cross-modal understanding:** TF-IDF scores `"rucksack"` vs `"backpack"` as `0.0` on unigrams and cannot interpret attributes from photos (addressed in Phase 4.8+ multimodal embeddings).
- **Negation bag-of-words flattening:** Negation tokens are preserved in vocabulary (`not`, `അല്ല`), preventing stopword loss, but cosine dot products cannot evaluate clause polarity (`"red zip, not a red bag"`).
