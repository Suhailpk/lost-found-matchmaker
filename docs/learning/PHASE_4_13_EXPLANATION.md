# Phase 4.13 Learning Guide — Hybrid & Combined Multimodal Matching

**Module Reference:** `backend/matching/hybrid.py` (`v4.13.0`), `experiments/notebooks/10_hybrid_combined_matching.ipynb`

---

## 1. Plain-English Explanation: Why Combine 3 Signals?

Imagine someone lost a **"black Nike backpack with a red pocket"**:
- **TF-IDF (`keywords.py`)** excels when exact words, brands (`Nike`), or Malayalam/Manglish tokens (`karutha` / `കറുത്ത`) overlap cleanly—and takes `~2.6 ms`. It fails if the user describes synonyms (`"dark rucksack"` vs `"black backpack"`) or uploads only a photo.
- **CLIP Text-to-Image (`text_image.py`)** bridges languages and synonyms directly to gallery pixels (`25/28` Top-1 across English/Malayalam/Manglish), even when the finder wrote a short catalog note.
- **CLIP Image-to-Image (`image_image.py`)** matches purely visually from an owner's photo upload (`0.74–0.99`), even with zero text.

By combining all three inside `search_hybrid()`, **each signal catches the blind spots of the others**—reaching **`27/28` (`96.4%`) Top-1** and **`28/28` (`100%`) Top-3** in Mode A RRF calibration (`167.9 ms` mean)!

---

## 2. Why Can't We Add Raw Cosine Scores Directly?

In our calibration run:
- Raw **CLIP Text-to-Image** positives average **`0.2658`** (`0.18–0.34`), whereas negatives already reach `0.1915`.
- Raw **CLIP Image-to-Image** positives reach **`0.72–0.99`**, and geometric negatives score `~0.51`!
- Raw **TF-IDF** negatives score `0.02`, while positives score `0.34–0.60`.

If you added them raw (`0.25 + 0.90 + 0.50`), **CLIP Image-to-Image would completely drown out CLIP Text-to-Image**.
And if you used **per-query min-max normalization** (`(s - min) / (max - min)`), a completely unrelated absent query (`0.19` max!) would get stretched to **`1.00`** and look like a perfect match!
Instead, `NormalizationConfig("calibrated_piecewise")` applies **fixed pre-registered calibration bounds** (`tfidf: [0.00, 0.70]`, `clip_ti: [0.15, 0.40]`, `clip_ii: [0.35, 0.90]`) clipped cleanly to `[0, 1]`.

---

## 3. Weighted Fusion vs Reciprocal Rank Fusion (RRF)

1. **Weighted Score Fusion (`fixed_mode_denominator`):**
   $$\text{Score}(d) = \frac{\sum_{s \in \text{available}(d)} w_s \cdot \text{norm}_s(d)}{\sum_{s \in \text{active\_mode}} w_s}$$
   Notice the denominator uses **all weights of the active mode**, NOT just the weights present for item $d$. Why? A photo-exception item only has TF-IDF (`w=0.25`); renormalizing by `0.25` alone would turn a decent text match into `1.00` and beat an item matched strongly on text + CLIP text-image + photo!
2. **Reciprocal Rank Fusion (`RRF`, $k = 60$):**
   $$\text{RRF}(d) = \sum_{s \in \text{ranked signals}} \frac{1}{k + \text{rank}_s(d)}$$
   - Completely scale-invariant! Only **ranks (`1, 2, 3...`)** matter.
   - Zero TF-IDF overlap gets **no rank credit** (so background noise doesn't sneak in).
   - Achieved the highest calibration score in Mode A (**`27/28` Top-1, `0.9821` MRR@3, `0.0328` neg max**).

---

## 4. Security & Privacy Architecture Built Into Hybrid Retrieval

1. **Authorization First:** `select_candidates()` enforces user, report, custody location, discovery date, and publication review visibility **before** decoding uploads or loading CLIP.
2. **Single-Pass Freshness:** One bounded PG16 `ItemEmbedding` lookup + mandatory live SHA-256 `public_derivative` check (`verify_checksums=True`) protects all signals together, followed by final `revalidate_candidates()` + per-photo checksum recomputation before delivery.
3. **Hardened Ephemeral Temp Files:** Even if `temp_root=None` or shared, every query gets its own `lf_query_dir_*` (`0o700`) and `lf_query_*.img` (`0o600`), cleaned in `try/finally`, with safe failure codes (`temp_file_unlink_failed`) and `reconcile_stale_query_temp_dirs()` for crash recovery.
4. **No Query Leaks & Safe Output Separation:** `suggestions` (`HybridPublicSuggestion`) exposes strictly `<= 3` public candidate fields (`requires_staff_verification=True, threshold_calibrated=False`) without leaking raw scores, file paths, or vectors.

---

## 5. AI/ML & Backend Interview Q&A (12 Key Questions)

1. **Why use `fixed_mode_denominator` instead of renormalizing weights per item when an item lacks photos?**
   Renormalizing over present modalities lets a `photo_exception` item with only a `0.25`-weight text score equal `1.00`, beating items backed by both visual and textual evidence.
2. **Why did RRF (`k=60`) beat weighted `0.40/0.60` fusion in Mode A calibration?**
   CLIP TI cosine scores cluster tightly (`0.18–0.34`) with higher background noise (`0.19`), whereas TF-IDF has sharp lexical spikes; rank-based RRF smoothly rewards consensus across both without sensitivity to piecewise slope tuning.
3. **Why shouldn't hybrid scores (`0.72` weighted or `0.032` RRF) be displayed as percentages to end users?**
   Neither weighted normalized cosines nor RRF values are calibrated posterior probabilities; showing `"72% match"` misleads users/staff prior to Phase 4.14 empirical threshold calibration.
4. **How do you prevent per-query min-max normalization from causing false matches?**
   By using fixed, pre-registered calibration bounds on the candidate signal ranges (`NormalizationConfig`) instead of rescaling each query's top noise candidate up to `1.0`.
5. **What happens if CLIP crashes (`RuntimeError` / missing dependency) during a combined or text search?**
   Under default `encoder_failure_policy="error"`, it raises `HybridEncoderError` explicitly; under `"degrade_to_lexical"` in text/combined modes, it falls back cleanly with `status="degraded_lexical_only"` and explicit warning notice.
6. **Why do you run `validate_temp_root()` before creating temporary query files?**
   To block path traversal (`..`), symlinked spool paths, wrong filesystem ownership, or non-sticky world-writable directories (`unsafe_temp_root`) while leaving shared root permissions intact.
7. **Why isn't `try/finally` enough by itself for temporary upload cleanup?**
   `SIGKILL` or host power loss bypasses Python `finally` blocks, so `reconcile_stale_query_temp_dirs()` cleans orphaned `lf_query_dir_*` directories older than TTL (`1800s`) without touching active leases.
8. **Why does `audit_personal_dataset_permissions()` track `approved`, `pending`, `denied`, `quarantined`, `unreviewed`, and `invalid_or_excluded` separately?**
   Counting only `"pending"` and subtracting from total silently treats denied, blank/unreviewed, or quarantined files as approved! Requiring explicit positive approval tokens closes that loophole.
9. **In our hard-negative power-bank test (`ext-itm-0017` vs `ext-itm-0016`), how did hybrid help?**
   Pure image similarity scored high on the wrong power bank (`0.7550` vs `0.9705`), while adding bilingual text + TF-IDF separated the target (`0.7944` vs `0.5916` combined).
10. **Why did `mean` multi-image aggregation hurt the 3-photo item (`0.4803` vs `0.5679` competitor) while `max` won?**
    Averaging across an item's auxiliary/off-angle photos drags down a clean front-view match (`max` = `0.8514`); item-level deduplication ensures multiple photos never occupy extra result slots.
11. **Why assert PostgreSQL identity (`current_database()`, `current_user`, psycopg `port`) in `db_safety.py` instead of just checking `POSTGRES_PORT != "55432"`?**
    A misconfigured host/env fallback could still point at a persistent dev or staging database on another port; checking both `psql` session identity and `psycopg` connection info prevents accidental fixture writes/resets.
12. **How does `hybrid.py` keep core `.venv` startup fast without PyTorch/scikit-learn installed?**
    Only stdlib/Django modules load at import time; NumPy, scikit-learn, PyTorch, and Transformers are lazy-imported inside execution paths and fail with typed `HybridEncoderError` when missing.
