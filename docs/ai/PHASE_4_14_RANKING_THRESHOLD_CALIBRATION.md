# Phase 4.14 — Ranking & Threshold Calibration Technical Report

**Date:** 2026-12-20 / 2026-12-21
**Branch:** `feature/ai-matching-engine`
**Base Commit:** `c7ef1205ee964ed5e4f98830082ecc464b49d5fd` (Phase 4.13)

---

## 1. Executive Summary & Completion Status Separation

Phase 4.14 implemented calibrated ranking, relevance gating, and explicit `"No close match."` rejection in [backend/matching/ranking.py](../../backend/matching/ranking.py) (`RANKING_VERSION = "4.14.0"`, `THRESHOLD_SCHEMA_VERSION = "4.14.0"`) governed by the versioned provisional policy artifact [backend/matching/config/thresholds_v4_14.json](../../backend/matching/config/thresholds_v4_14.json), alongside [experiments/threshold_metrics.py](../../experiments/threshold_metrics.py), [experiments/benchmark_threshold_calibration.py](../../experiments/benchmark_threshold_calibration.py), and [experiments/notebooks/11_ranking_threshold_calibration.ipynb](../../experiments/notebooks/11_ranking_threshold_calibration.ipynb).

- **Software Implementation:** **Completed** (`ranking.py`, `thresholds_v4_14.json`, Phase 4.13 `hybrid.py` `fixed_mode_denominator` / `require_all_active` subset-weight fix, `test_ranking_django.py`, `test_ranking_ml.py`).
- **Provisional Pilot Text Calibration (Mode A):** **Completed on Disposable PG16** against `10` approved `licensed_external` calibration items (`28` bilingual pos queries + `20` absent negatives [`4` orig + `16` expanded]). Selected **`text_weighted_50_50` at `t = 0.20`**.
- **Provisional Synthetic Image/Combined Calibration (Modes B & C):** **Completed (`provisional_synthetic_only`)** on synthetic geometric transforms + absent negatives; Mode D lexical auto-acceptance disabled (`allow_degraded_acceptance = false`).
- **Independent Personal Multi-View Image Calibration:** **`pending_owner_confirmation`** (`0` approved / `24` `pending` across `6` physical groups: `15` calibration, `9` held-out; `heldout` never inspected).
- **Final Held-Out Readiness & Deployment Freeze:** **`false` / Deferred** (`is_provisional = true`, `calibration_readiness_status = "provisional_pilot_calibration"`, `requires_staff_verification = True`, `threshold_calibrated = False`; `load_threshold_policy(require_final_frozen=True)` raises `InvalidThresholdConfigError("provisional_config_not_final")`).

---

## 2. Phase 4.13 Defect Fix & Architectural Decisions

1. **Missing-Signal Denominator Bug Fix ([backend/matching/hybrid.py](../../backend/matching/hybrid.py)):**
   - Resolved a query-level denominator bug in `compute_weighted_fusion()` / `search_hybrid()` where `validate_fusion_weights()` normalized partial `active_signals` subsets to sum to `1.0` instead of preserving `expected_mode_weights` under `fixed_mode_denominator` and `require_all_active`. Verified via regression tests in `test_ranking_django.py` (`0.70` TF-IDF alone under `50/50` keeps `0.50` fused coverage/score instead of inflating to `1.00`).
2. **Versioned JSON Policy Artifact (`thresholds_v4_14.json`):**
   - Stores immutable schema/component/model versions, `NO_CLOSE_MATCH_MESSAGE = "No close match."`, `max_results = 3`, `threshold_comparison = "gte"`, `calibrated_piecewise` bounds, dataset manifest SHA-256 provenance, and per-mode weights/cutoffs/gates without introducing premature schema migrations ahead of Phase 4.15.
   - `load_threshold_policy()` strictly rejects missing/corrupt JSON, unknown schema or component versions, blank `model_revision`, `max_results` outside `[1, 3]`, booleans, `NaN`/`Inf`, out-of-range cutoffs, or `require_final_frozen=True` when `is_provisional=true`.
3. **Pure-RRF Rejection Diagnosis & Dual `RelevanceGatePolicy`:**
   - Pure `rrf_k=60` compresses positives (`[0.03252, 0.03279]`) and negatives (`[0.01639, 0.03279]`) because unrelated queries ranking #1 in background TF-IDF + CLIP TI hit the theoretical maximum `1/61 + 1/61 = 0.03279`.
   - At `t = 0.030`, pure RRF accepted `19/20` (`95%` FPR) absent queries; at `t = 0.0325`, `9/20` (`45%` FPR, losing 1 Top-3 hit); at `t = 0.0328`, `0/28` (`100%` FRR).
   - Phase 4.14 therefore adopts continuous weighted fusion (`0.50/0.50`) as Mode A default and enforces an independent underlying `RelevanceGatePolicy` (`min_underlying_weighted_score`, `min_raw_scores`, `require_any_nonzero_evidence`) whenever RRF is configured.

---

## 3. Dataset Provenance & Owner Permission Audit (`dataset/v01`)

Verified via `audit_personal_dataset_permissions()` (`heldout` completely isolated; `0` personal photos unapproved/exposed):
- `items_csv` SHA-256: `0532ebbc5dfe6e4600f30ae4b98ecee6c19914c98825145c625af6c63a01981e`
- `images_csv` SHA-256: `7bb5f689cf5ea561e103a47317dafd4dc88b4cb4055547a448965e1350636163`
- `queries_csv` SHA-256: `256ace54bde8b1afd23b47295177a0f5c1d2a717955f40f009fc95b27fcb3b47`
- `checklist_csv` SHA-256: `807c69a326cd71c511e8be871fc8de26ec18c7a2dbda12729fdfbb27e8416cdd`
- `split_json` SHA-256 (`seed=20261220`, `calibration: 14, heldout: 9`, `pilot_only=True`, `frozen_for_final_evaluation=False`): `5a74fed73110fd1c884a1b2cc91f23aabae6c14e6d2adbd5d34a1303977040d7`
- **Personal dataset counts:** `24` total photos across `6` groups (`15` calibration, `9` held-out; `24/24` unique SHA-256 & `dhash`), **`approved = 0`**, **`pending = 24`**, `denied = 0`, `quarantined = 0`, `unreviewed = 0`, `real_multiview_evaluation_status = "pending_owner_confirmation"`.

---

## 4. Calibration Sweep Results (Disposable PG16 Port `55444`)

Executed via [benchmark_threshold_calibration.py](../../experiments/benchmark_threshold_calibration.py) (`cold_load_ms = 7172.72 ms`, `peak_process_rss_mb = 996.29 MB`, `temp_spool_leftovers = 0`; wrong location & wrong date scope checks both yielded `empty_candidates`).

### 4.1 Per-Mode Comparison & Operating Points

| Mode / Cohort | Config & Cutoff | Top-1 (`28`) | Top-3 (`28`) [Wilson 95% CI] | Cluster BS 95% | MRR@3 | Precision | Recall | F1 | No-Match FPR (`N-`) [Wilson 95%] | FRR | Mean / p95 ms | Status |
| --- | --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| **Mode A (`text`)** | `weighted 50/50`, `t=0.20` **(Selected)** | **`26/28` (`92.86%`)** | **`28/28` (`100%`) `[0.8794, 1.0]`** | `[1.0, 1.0]` | **`0.9643`** | **`0.9655`** | **`1.0000`** | **`0.9825`** | **`1/20` (`0.05`) `[0.0089, 0.2361]`** *(Orig `0/4 = 0.0`)* | **`0.0000`** | `184.62` / `262.66` | **Provisional (External Bilingual)** |
| Mode A (`text`) | `weighted 50/50`, `t=0.15` | `26/28` | `28/28` `[0.8794, 1.0]` | `[1.0, 1.0]` | `0.9643` | `0.8750` | `1.0000` | `0.9333` | `4/20` (`0.20`) `[0.0807, 0.4160]` | `0.0000` | `184.62` / `262.66` | Swept |
| Mode A (`text`) | `weighted 50/50`, `t=0.25` | `25/28` | `26/28` (`1 wrong, 1 FN`) | `[0.8462, 1.0]` | `0.9107` | `0.9286` | `0.9286` | `0.9286` | `1/20` (`0.05`) `[0.0089, 0.2361]` | `0.0357` | `184.62` / `262.66` | Swept |
| Mode A (`text`) | `weighted 40/60`, `t=0.25` | `25/28` | `27/28` (`1 wrong`) | `[0.8889, 1.0]` | `0.9286` | `0.9310` | `0.9643` | `0.9474` | `1/20` (`0.05`) `[0.0089, 0.2361]` | `0.0000` | `187.76` / `261.71` | Swept |
| Mode A (`text`) | `rrf_k=60` pure `t=0.030` | `26/28` | `28/28` | `[1.0, 1.0]` | `0.9643` | `0.5957` | `1.0000` | `0.7467` | **`19/20` (`0.95`)** | `0.0000` | `186.92` / `260.76` | **Rejected (fails FPR)** |
| Mode A (`text`) | `rrf_k=60 + w_gate 0.22` | `26/28` | `27/28` (`1 wrong`) | — | `0.9464` | `0.9310` | `0.9643` | `0.9474` | `1/20` (`0.05`) `[0.0089, 0.2361]` | `0.0000` | `186.92` / `260.76` | Secondary Option |
| Baseline (`reject_all`) | Reject everything | `0/28` | `0/28` | `[0.0, 0.0]` | `0.0000` | `None` | `0.0000` | `None` | `0/20` (`0.00`) | `1.0000` | — | Diagnostic Baseline |
| **Mode B\* (`image`)** | `clip_ii=1.0`, `t=0.55`, `raw>=0.6525` | **`28/28` (`100%`)** | **`28/28` (`100%`) `[0.8794, 1.0]`** | `[1.0, 1.0]` | **`1.0000`** | **`1.0000`** | **`1.0000`** | **`1.0000`** | **`0/8` (`0.00`) `[0.0, 0.3244]`** | **`0.0000`** | `294.82` / `430.50` | **`provisional_synthetic_only`** |
| **Mode C\* (`combined`)** | `25/30/45`, `t=0.30` | **`28/28` (`100%`)** | **`28/28` (`100%`) `[0.8794, 1.0]`** | `[1.0, 1.0]` | **`1.0000`** | **`1.0000`** | **`1.0000`** | **`1.0000`** | **`0/20` (`0.00`) `[0.0, 0.1611]`** | **`0.0000`** | `368.15` / `533.70` | **`provisional_synthetic_only`** |

- **Mode A Selected (`50/50`, `t=0.20`) Language Breakdown:** `en 10/10`, `manglish 4/5`, `mixed 4/4`, `ml 5/6`, `short_typo 3/3` Top-1; **`100%` Top-3 across all 5 languages**; `tp_correct=28, wrong_item_accepted=0, fn_no_result=0, fp_negative_accepted=1, tn_negative_rejected=19`. Note negative range is `[0.0550, 0.4139]` vs positive `[0.2291, 0.6899]`.
- **Mode C Special Probes & Hard Negatives:**
  - `contradictory_book_vs_powerbank`: surfaced both `ext-itm-0020` (`0.4551`, strong text) and `ext-itm-0016` (`0.4462`, strong image).
  - `weak_text_strong_img_wallet`: `ext-itm-0010` (`0.3736 >= 0.30`, accepted).
  - `strong_text_weak_img_wallet`: `ext-itm-0010` (`0.2257 < 0.30`, rejected cleanly).
  - Phase 4.12 same-category lookalike external power banks (`0.7404` raw cosine / `~0.7098` normalized) still exceed `t = 0.55` in Mode B—reaffirming why suggestions require human staff ownership verification and never assert physical ownership.
- **Mode D Probe:** `photo_exception` item positive `raw_tfidf = 0.6832` (`weighted_40_60 = 0.3904`) vs negative `0.0`; automatic degraded lexical acceptance stays **off** (`allow_degraded_acceptance = false`), returning `"No close match."` with `degraded_mode_acceptance_disabled`.

---

## 5. Verification Summary

- **Jupyter Notebook (`experiments/notebooks/11_ranking_threshold_calibration.ipynb`):** Executed cleanly on kernel `Lost & Found Matchmaker AI` against disposable PG16 (`19.16s`, `9` total cells / `4` code cells / `1` 6-panel chart / `0` errors); executed copy archived in gitignored `experiments/private_outputs/11_ranking_threshold_calibration.executed.ipynb` and tracked notebook verified clean (`0` outputs, `execution_count = null`).
- **Full Regression Suite (`353/353` passing, `0` failed, `0` skipped — up from `344` in Phase 4.13):**
  - **Django PG16 (`backend/manage.py test -v 1`, `.venv`):** **`296/296`** passed in `107.202s` (includes `7` new unit/PG16 boundary tests in [backend/matching/test_ranking_django.py](../../backend/matching/test_ranking_django.py)).
  - **AI/ML PG16 + OpenCLIP (`.venv-ai`):** **`42/42`** passed in `84.565s` (includes `2` new tests across Modes A/B/C/D, unpublish withdrawal, derivative tampering, restricted org isolation, `24` pending photos, and notebook cleanliness in [experiments/test_ranking_ml.py](../../experiments/test_ranking_ml.py)).
  - **Dataset pipeline (`.venv`):** **`15/15`** passed in `0.963s`.
  - **Framework & Dependency Integrity:** `manage.py check` (`0` issues), `makemigrations --check --dry-run` (`No changes detected`), `pip check` clean in both `.venv` and `.venv-ai`.
- **Host Resources & Cleanup:** Disposable container `lfm-disposable-pg16` removed after checks (`fumus_*` and `jobagent_*` containers unaffected). Measured resources: `7,802 MiB` RAM (`2,663 MiB` available), `95G` root filesystem (`6.2G` avail, `94%` used).

---

## 6. Next Steps (Before Phase 4.16 Final Evaluation)

1. Proceed to **Phase 4.15 — Django REST API Integration** exposing authenticated search endpoints over `search_ranked()`, ephemeral multipart uploads, strict field allowlists, and CSRF/throttling protections.
2. Collect explicit owner review confirmations in `dataset/v01/manifests/owner_review_checklist.csv` for the `24` pending personal photos and perform independent multi-view Mode B/C calibration before setting `is_provisional = false` ahead of Phase 4.16 held-out evaluation.
