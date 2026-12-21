# Phase 4.14 Learning Guide — Ranking & Threshold Calibration

**Module Reference:** [backend/matching/ranking.py](../../backend/matching/ranking.py) (`RANKING_VERSION = "4.14.0"`), [backend/matching/config/thresholds_v4_14.json](../../backend/matching/config/thresholds_v4_14.json), [experiments/notebooks/11_ranking_threshold_calibration.ipynb](../../experiments/notebooks/11_ranking_threshold_calibration.ipynb)

---

## 1. Plain-English Explanation: Why Ranking Isn't Enough Without Thresholds

Even a great search engine always sorts the catalog from best to worst—which means **even when an owner searches for a silver MacBook charger that doesn't exist in the lost-and-found desk**, an unthresholded ranker would still return the closest-looking item (`Top-3` power bank or umbrella!).

In a real lost-and-found office:
- Returning an unrelated item wastes the owner's and staff's time and erodes trust.
- Returning **no match** (`"No close match."`) when nothing resembles the query is just as important as ranking the true item at Rank #1 when it *is* present.
- Returning **1, 2, or 3** genuinely plausible items (`suggestions <= 3`, never padded up to 3) keeps human ownership verification focused without hiding close lookalikes.

`search_ranked()` and `apply_ranking_policy()` wrap `search_hybrid()` with a **versioned, validated threshold gate** (`thresholds_v4_14.json`) that cleanly returns either `1–3` safe `HybridPublicSuggestion` items or `status="no_match"` with exact copy `"No close match."`.

---

## 2. Why Pure RRF Fails Threshold Rejection (And How Weighted + Relevance Gate Fix It)

In Phase 4.13, **Reciprocal Rank Fusion (`rrf_k=60`)** topped unthresholded Top-1 (`27/28`), because rank fusion ignores raw score magnitudes. **That exact strength breaks threshold calibration:**

$$\text{RRF}(d) = \sum_{s \in \text{ranked signals}} \frac{1}{60 + \text{rank}_s(d)}$$

- Any arbitrary unrelated query that produces at least one background CLIP match and one TF-IDF term overlap receives `1/61 + 1/61 = 0.03279`—the exact mathematical ceiling for `k=60` across 2 signals!
- Across our Mode A sweep (`28` bilingual positives vs `20` absent negatives):
  - At `t = 0.030`: RRF accepted **`19/20` (`95%` FPR)** absent queries!
  - At `t = 0.0325`: RRF still had **`45%` FPR (`9/20`)** while already losing a true positive (`27/28` Top-3).
  - At `t = 0.0328`: RRF dropped to **`0/28` Recall (`100%` FRR)**!

**Solution implemented in Phase 4.14 (`ranking.py`):**
1. **Continuous Weighted Mode A (`0.50 TF-IDF + 0.50 CLIP TI` with `t = 0.20`):** Uses calibrated piecewise `[0, 1]` bounds (`[0.0, 0.70]` TF-IDF, `[0.15, 0.40]` CLIP TI) so weak queries stay low (`[0.055, 0.4139]` neg max, only `1/20 = 5%` FPR) while achieving **`26/28` (`92.86%`) Top-1, `28/28` (`100%`) Top-3, `0.9643` MRR@3, Precision `0.9655`, Recall `1.0000`, F1 `0.9825`**.
2. **Independent `RelevanceGatePolicy` for RRF:** Even when RRF is selected, `evaluate_candidate_acceptance()` recomputes the candidate's **underlying calibrated weighted score** (`min_underlying_weighted_score`) and raw signal floors (`min_raw_scores`), ensuring high rank without genuine similarity is blocked with `below_relevance_gate`.

---

## 3. Threshold Trade-Offs & Precision / Recall Confusion Accounting

In retrieval calibration, a positive query that accepts **only wrong items** (the true item is never in `suggestions`) is **double-jeopardy bad**: it failed to return the owner's item *and* falsely suggested a wrong item! In `experiments/threshold_metrics.py`:
- **`TP` (`tp_correct`):** Positive query where `expected_item_id` appears in accepted `<= 3` suggestions.
- **`wrong_item_accepted`:** Positive query that returned wrong item(s) (`!= expected_item_id`) -> counted in **both** `FP` (lowers Precision) and missed recall (`1 - Recall`), **never** as a `TP`.
- **`FN` (`fn_no_result`):** Positive query rejected as `"No close match."`.
- **`FP` (`fp_negative_accepted`):** Absent/out-of-scope query that falsely accepted >= 1 candidate (`No-Match FPR = FP_neg / N-`).
- **`TN` (`tn_negative_rejected`):** Absent/out-of-scope query cleanly returning `"No close match."`.
- **Zero-denominator safety:** If `reject_all` rejects every query (`TP + FP == 0`), `safe_div()` returns `None` instead of misleadingly printing `Precision = 0.0` or `1.0`.

---

## 4. Safety Invariants in `backend/matching/ranking.py`

1. **Corrupt Configs Must Never Fail Quietly:** `load_threshold_policy()` strictly verifies `schema_version`, component versions (`text_preprocessing_version`, `image_preprocessing_version`, `keywords_version`, `normalization_version`, `hybrid_version`), pinned `model_revision`, finite bounds, valid `max_results in [1, 3]`, and `require_final_frozen`. Broken configs raise `InvalidThresholdConfigError` rather than silently defaulting or faking `"No close match."`.
2. **Errors vs No Match:** Inactive users (`PermissionDenied`), restricted locations (`InvalidCandidateScopeError`), invalid paths (`InvalidQueryImageError`), and missing ML libraries in core `.venv` (`HybridEncoderError`) propagate explicitly—they are **never** swallowed into `"No close match."`.
3. **Uniform Per-Candidate Gating & Strict `<= 3` Cap:** `apply_ranking_policy()` sorts deterministically by `(-final_score, item_public_id, winning_image_public_id)`, deduplicates repeated items, applies thresholds **to every candidate** (not only Rank #1), truncates at `max_results <= 3`, preserves `requires_staff_verification=True, threshold_calibrated=False`, and hides raw similarity numbers from public `HybridPublicSuggestion` objects.
4. **Provisional Guard:** `thresholds_v4_14.json` carries `is_provisional=true` and `calibration_readiness_status="provisional_pilot_calibration"` because Mode B/C image calibration still rests on external items + synthetic transforms while all `24` personal staged photos remain `pending`. Mode D (`degraded_lexical_only`) auto-acceptance stays disabled (`allow_degraded_acceptance=false`).

---

## 5. AI/ML & Backend Interview Q&A (12 Key Questions)

1. **Why couldn't we use Phase 4.13's Mode A `rrf_k=60` score (`0.0328`) directly with a single scalar cutoff?**
   Because RRF sums reciprocals of ranks (`1/(60+rank)`); unrelated absent queries still get Rank 1 and reach up to `0.03279`, causing `95%` FPR at `t=0.030`. Pairing continuous weighted fusion (or attaching an independent `RelevanceGatePolicy`) restores absolute similarity separation.
2. **Why did Mode A weighted `50/50` (`t=0.20`) replace RRF as the Phase 4.14 default?**
   At `t=0.20`, `50/50` matches RRF's `28/28` (`100%`) Top-3 recall (`26/28` Top-1, `0.9643` MRR@3) with `0.9825` F1, `0.0%` false rejection (`0/28`), `0/4` FPR on the original negatives, and `1/20` (`5%`) on the expanded absent cohort—without arbitrary dual-stage cutoffs.
3. **How do you classify a positive query that returns a lookalike wrong item above the threshold?**
   `wrong_item_accepted` is tracked separately from `fn_no_result` and counts toward `FP` (lowering Precision) as well as missed true-item Recall, never inflating `TP`.
4. **Why is `threshold_calibrated=False` on `HybridPublicSuggestion` even after Phase 4.14?**
   `threshold_calibrated` distinguishes a *probability-calibrated confidence score* from our empirical pilot similarity cutoffs (`is_provisional=True`); suggestions still never claim ownership probability and require staff verification.
5. **Why does `load_threshold_policy(require_final_frozen=True)` refuse `thresholds_v4_14.json` right now?**
   Because personal photos (`24/24`) remain `pending` owner confirmation and `N-` real-world negative scale is small; `require_final_frozen=True` prevents promoting provisional pilot thresholds to final held-out/production sign-off prematurely.
6. **Why did `search_hybrid()` need `fixed_mode_denominator` fixed inside `hybrid.py` during Phase 4.14?**
   When a whole modality signal (e.g., query image or CLIP text) was unavailable at the query level, `active_signals` became a subset and `validate_fusion_weights` normalized `weights` to sum to `1.0`, masking `expected_mode_weights` and inflating partial scores. Passing full `expected_mode_weights` preserves fixed denominators cleanly.
7. **Why do we evaluate thresholds on `<= 3` per candidate instead of thresholding only Rank #1 and returning all 3 neighbors?**
   Returning weaker Rank #2 and #3 distractors just because Rank #1 passed would expose irrelevant items to claimants; `evaluate_candidate_acceptance()` rejects weak items individually so `1` or `2` matches stay concise.
8. **Why is `allow_degraded_acceptance=false` when CLIP crashes in Mode D?**
   TF-IDF scores under degraded fallback were calibrated jointly with CLIP (`50/50`); returning automatic lexical-only acceptances without a calibrated lexical threshold risks false positives (`degraded_mode_acceptance_disabled` -> `"No close match."`).
9. **What happens if a threshold JSON file is edited to `NaN` or an old `hybrid_version`?**
   `load_threshold_policy()` raises `InvalidThresholdConfigError` with typed error codes (`invalid_threshold_range`, `incompatible_component_version`), blocking silent threshold drift.
10. **Why don't we pass `top_k=3` directly into `search_hybrid()` from `search_ranked()`?**
    Post-threshold rules check deduplication, uniform gating, and projection validity across authorized candidates; requesting full authorized revalidated results (`top_k=None`) ensures consistent evaluation before applying the `<= 3` public cap.
11. **Why aren't normalized similarity scores (`0.55`, `0.20`, `0.30`) shown to users as percentages like `"85% match"`?**
   Piecewise-normalized cosines depend on corpus composition and modality bounds, not Bayesian posterior probabilities; showing percentages creates false certainty prior to staff verification.
12. **What unlocks `is_provisional=false` in Phase 4.16/later?**
   Owner confirmation of the `24` staged personal photographs (`owner_review_checklist.csv`), independent multi-view Mode B/C calibration on approved calibration captures (`15` photos across `4` items), and larger negative verification prior to the one-shot held-out run.
