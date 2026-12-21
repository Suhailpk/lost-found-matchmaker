# Phase 4.16 — AI Evaluation and Visualization Report

- **Phase Status:** Limited pilot independent evaluation completed (`thresholds_v4_16.json`, `v4.16.0`, `calibration_readiness_status = "pilot_frozen_evaluation"`, `is_provisional = true`); full `30`-item final evaluation readiness remains **`false`** (`ready_for_final_evaluation = false`) due to the `25`-item primary staged dataset shortfall (`5/30` primary staged items).
- **Branch / Base Commit:** `feature/ai-matching-engine` (built on commit `763fd20a63cdc67095df1d0ca92ad98e4e124910`).
- **Frozen Evaluation Policy Artifact:** [thresholds_v4_16.json](../../backend/matching/config/thresholds_v4_16.json) (historical [thresholds_v4_14.json](../../backend/matching/config/thresholds_v4_14.json) preserved unchanged).
- **Database Migrations Added:** `0` (`makemigrations --check --dry-run` verified cleanly).

---

## 1. Phase 4.15 Review & Owner Approvals Verified

- **Phase 4.15 Review:** Verified authenticated CSRF-enforced `POST /api/v1/matching/search/`, active-user/owner checks, `0o700`/`0o600` pre-CSRF private upload spooling, rate/concurrency admission controls, live `public_found_items()`/`public_images()` projection allowlists, exact `"No close match."` rejection, safe preview URLs, and existing `POST /api/v1/owner/claims/` handoff. Explicitly documented that Phase 4.15's earlier `"cold_api_text_ms": 226.47` ran after encoder preload and was **not** a genuine cold start; measured genuine cold-start subprocess initialization separately below (`7,128.66 ms`). Added `MATCHING_THRESHOLD_CONFIG_PATH` support in [settings.py](../../backend/config/settings.py) / [search_service.py](../../backend/matching/search_service.py) and allowed schema `"4.16.0"` in [ranking.py](../../backend/matching/ranking.py) while keeping `DEFAULT_THRESHOLD_CONFIG_PATH` & `require_final_frozen=True` strict protections intact.
- **Owner Approvals Verified:**
  - `TD-038`: Operational MVP/pilot settings approved (`512` chars, `8 MiB` file, `8.25 MiB` multipart, `5/min/account`, `20/min/IP`, `1` slot / immediate `429`, `30.0s` deadline, `1800s` spool TTL); `DEBUG=0` production guards remain fail-closed (`503`).
  - `TD-039`: All `24` personal photo sanitized derivatives approved (`15` calibration, `9` held-out with held-out isolation preserved; `7` quarantined external photos excluded; `dataset/` uncommitted).

---

## 2. Dataset Composition, Provenance & Shortfall Audit

- **Total Dataset (`dataset/v01`):** `23` distinct active items (`5` `primary_staged`, `1` `pilot_extension` footwear, `17` `licensed_external` single-view distractors), `48` total image records (`24` personal derivatives + `17` approved external + `7` quarantined external), and `35` authored queries (`21` calibration, `14` held-out).
- **Primary Target Shortfall:** `primary_staged` contains `5` physical objects (`3` calibration + `2` held-out) against the planned `30`-item target (**`25`-item primary staged shortfall**). Consequently, `ready_for_final_evaluation` stays **`false`** and this phase constitutes a **limited pilot evaluation**, not production validation.
- **Independent Capture Provenance (`check_evaluation_pair_independence()`):** All `12` personal `(independent_query, gallery)` pairs (`8` calibration across `4` objects, `4` held-out across `2` objects) verified unique `original_capture_id`, `source_image_id`, raw `source_sha256`, sanitized `sanitized_sha256`, same item, and strict partition agreement. Synthetic transforms (`crop`, `rotate`, `brightness`) stayed cleanly separated.

---

## 3. Calibration Results & Policy Freeze (`thresholds_v4_16.json`)

Evaluated **strictly on calibration partitions** before any held-out query or answer was read:

### Text Strategy Comparison (23-Item PG16 Gallery)

| Method | Authored Cal (`N+=12, N-=3`) Top-1 / Top-3 / MRR / FPR | Ext Bilingual Cal (`N+=28, N-=20`) Top-1 / Top-3 / MRR / F1 / FPR |
| --- | --- | --- |
| `literal_raw` | `5/12` / `5/12` / `0.4167` / `0/3 (0.00)` | `6/28` / `7/28` / `0.2321` / `0.3784` / `1/20 (0.05)` |
| `literal_nfc` | `5/12` / `5/12` / `0.4167` / `0/3 (0.00)` | `6/28` / `7/28` / `0.2321` / `0.3784` / `1/20 (0.05)` |
| `tfidf` (threshold `0.30`) | `5/12` / `6/12` / `0.4583` / `0/3 (0.00)` | `12/28` / `15/28` / `0.4821` / `0.6667` / `2/20 (0.10)` |
| `clip_text_image` (threshold `0.20`) | `10/12` / `12/12` / `0.8889` / `2/3 (0.67)` | `14/28` / `24/28` / `0.6429` / `0.6667` / `16/20 (0.80)` |
| `hybrid_text_40_60` (`t=0.20`) | `11/12` / `12/12` / `0.9444` / `2/3 (0.67)` | `17/28` / `27/28` / `0.7857` / `0.8182` / `10/20 (0.50)` |
| `hybrid_text_50_50` (`t=0.20`) | **`12/12` / `12/12` / `1.0000` / `1/3 (0.33)`** | **`17/28` / `28/28` / `0.7976` / `0.8750` / `8/20 (0.40)`** |
| `hybrid_text_rrf_60_gated` | `12/12` / `12/12` / `1.0000` / `1/3 (0.33)` | `16/28` / `28/28` / `0.7798` / `0.8750` / `8/20 (0.40)` |

*Note on `ext_neg` `8/20` (`40%`) on the 23-item catalog:* `EXPANDED_TEXT_NEGATIVES` originally assumed only `10` external items (`1/20 = 5%` in Phase 4.14), but adding the real umbrella (`itm-0011`), black earbuds (`itm-0018`), and plastic bottle (`itm-0007`) caused umbrella/case/bottle negative probes (`"ചുവന്ന കുട"`, `"neela kuda umbrella"`) to overlap the real catalog items.

### Personal Multi-View Image Calibration (`8` real photos across `4` objects + `8` absent shapes)

- `norm >= 0.35` (`raw >= 0.5425`): `6/8` Top-1, `8/8` Top-3, `1/8` (`12.5%`) FPR
- **`norm >= 0.50` (`raw >= 0.6250`, Selected):** **`6/8` (`75%`) Top-1, `7/8` (`87.5%`) Top-3, `0.8125` MRR@3, `0.875` P/R/F1, `0/8` (`0%`) FPR**
- `norm >= 0.55` (`raw >= 0.6525`, Phase 4.14 synthetic): `6/8` Top-1, `6/8` (`75%`) Top-3, `0/8` FPR (rejected a genuine OnePlus earbuds viewpoint)
- Separate synthetic crop/rotate/brightness diagnostic cohort (`30` pos + `8` neg at `0.50`/`0.6250`): `30/30` (`100%`) Top-3, `0/8` (`0%`) FPR.
- **Combined Calibration (`8` real photo+text pairs + `4` absent + `2` contradictory pairs):** Selected weighted `0.25/0.30/0.45 @ 0.30` achieved `7/8` (`87.5%`) Top-1, `8/8` (`100%`) Top-3, `0.9167` MRR@3, `2/6` (`33.3%`) FPR (both FPs were `contradictory_modalities` probes passing because strong text alone clears `0.30`).

---

## 4. Held-Out Evaluation, Incident Record & Target Comparisons

### Held-Out Readiness Gate & Harness Incident Note
- Readiness gate passed (`24` approved personal photos, `0` validation errors, `thresholds_v4_16.json` `pilot_frozen_evaluation`, `require_final_frozen=True` blocked cleanly).
- **Initial Held-Out Run vs Harness-Corrected Diagnostic Run:** In the initial run (`task-2676`), `evaluate_matching.py` omitted `selected_date_from`/`selected_date_until` when evaluating held-out `queries.csv`, causing `q-0026` (`incorrect_date`, `2026-11-01..2026-11-15` vs `2026-12-12`) to return `itm-0011` (`3/4 = 0.75` FPR; `9/10` Top-1/Top-3; `4/4` real 4-shot image). Fixing the date-filter harness omission **without altering any frozen weight, threshold, or answer key** yielded the harness-corrected diagnostic run (`task-2703`) reported below:

| Evaluation Set | N+ / N- | Top-1 (95% Wilson CI) | Top-3 (95% Wilson CI) | MRR@3 / MAP@3 | Precision / Recall / F1 | FPR (95% Wilson CI) / FRR | Confusion (`TP, Wrong, FN, FP, TN`) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **Held-Out 4-Shot Real Personal Image** (`itm-0011` x2, `itm-0024` x2) | `4` / `0` | **`4/4` (`100%`)** (`[0.5101, 1.0]`) | **`4/4` (`100%`)** (`[0.5101, 1.0]`) | `1.0000` / `1.0000` | `1.0000` / `1.0000` / `1.0000` | `n/a` / `0.0` | `(4, 0, 0, 0, 0)` |
| **Held-Out Authored (14q, Harness-Fixed)** | `10` / `4` | **`9/10` (`90%`)** (`[0.5958, 0.9821]`) | **`9/10` (`90%`)** (`[0.5958, 0.9821]`) | `0.9000` / `0.9000` | `0.7500` / `0.9000` / `0.8182` | **`2/4` (`50%`)** (`[0.15, 0.85]`) / `0.0` | `(9, 1, 0, 2, 2)` |
| Held-Out Authored Text Only (`11q`) | `7` / `4` | `6/7` (`85.7%`) | `6/7` (`85.7%`) | `0.8571` / `0.8571` | `0.6667` / `0.8571` / `0.7500` | `2/4` (`50%`) / `0.0` | `(6, 1, 0, 2, 2)` |
| Initial Held-Out Pre-Date-Fix (`14q`, Archived) | `10` / `4` | `9/10` (`90%`) | `9/10` (`90%`) | `0.9000` / `0.9000` | `0.6923` / `0.9000` / `0.7826` | `3/4` (`75%`) / `0.0` | `(9, 1, 0, 3, 1)` |

- **Stratified Breakdown (Held-Out Authored 14q):**
  - By language: `en` `3/4` Top-1/Top-3 (`N-=4`, `FPR=2/4=0.50`), `ml` `2/2` (`100%`), `manglish` `1/1` (`100%`), `mixed` `1/1` (`100%`), `n/a` (image) `2/2` (`100%`).
  - By modality: `text` `6/7` (`FPR=2/4`), `image` `2/2` (`100%`), `combined` `1/1` (`100%`).
  - By cohort: `primary_staged` `7/8` (`87.5%`), `licensed_external` `2/2` (`100%`), `synthetic_negative` `FPR=2/4` (`50%`).

### Failure Analysis (Section 27)
1. **Dual-Misspelling Positive Miss (`1` held-out `wrong_item_returned`):** Simultaneous typos in colour and object words broke exact English word tokens and weakened CLIP caption alignment, allowing a distractor category item to outrank the target.
2. **Same-Category Wrong-Colour Negative (`1` held-out `false_positive_above_threshold`):** A same-category wrong-colour query cleared `t=0.20` against catalog leather wallets via shared material and category cues.
3. **Overlapping Absent-Category Nouns (`1` held-out `false_positive_above_threshold`):** An absent category query referencing a dark protective case cleared `t=0.20` against catalog black earbuds charging cases due to shared colour/noun overlap.

### Target Comparison Table (Held-Out Authored 14q Pilot)

| Metric | Target | Measured (Raw) | Delta | Status |
| --- | --- | --- | --- | --- |
| Top-1 Accuracy | `>= 70%` | `9/10` (`0.9000`) | `+0.2000` | Meets pilot target (small-sample caveat) |
| Top-3 Accuracy | `>= 85%` | `9/10` (`0.9000`) | `+0.0500` | Meets pilot target (small-sample caveat) |
| No-Match False-Positive Rate | `<= 10%` | `2/4` (`0.5000`) | `+0.4000` | **Above limit** (same-category lookalike text overlap) |
| Warm API p95 Latency | `<= 3000 ms` | `521.71 ms` | `-2478.29 ms` | Meets pilot target |
| Unauthorized Result Exposure | `== 0` | `0` | `0` | Meets strict requirement |

---

## 5. Parity, Privacy, Performance Baseline & Artifacts

- **API vs Offline Parity:** `5/5` parity checks (`text_pos`, `image_pos`, `combined_pos`, `text_no_match`, `saved_report_text`) passed with **`0` mismatches**, enforcing `policy_version = "4.16.0"`, `requires_staff_verification = true`, `threshold_calibrated = false`, strict public field allowlists, `404` on cross-user report probes, `400` on restricted locations, `0` exposure across withdrawn/private-org/no-photo security probes, and **`0` temp spool leftovers**.
- **Phase 4.17 Performance Baseline (CPU, 2 threads, 23+ items):**
  - Genuine Cold Start (fresh `.venv-ai` subprocess): **`7,042.94 ms`** model load + **`85.73 ms`** first text encode = **`7,128.66 ms`** total (`1,036.88 MiB` cold RSS).
  - Warm Authenticated API Latencies (`POST /api/v1/matching/search/`): `text` (`n=8`) median `365.55 ms` / p95 `454.89 ms` / max `461.77 ms`; `image` (`n=4`) median `423.13 ms` / p95 `437.39 ms` / max `440.50 ms`; `combined` (`n=4`) median `500.51 ms` / p95 `521.71 ms` / max `628.70 ms`; `no_match` (`n=4`) median `252.52 ms` / p95 `252.86 ms`; mean `18.6` DB queries/request; peak evaluation RSS `1,036.88 MiB`; host free RAM `3,588 MiB`, free disk `5.9 GiB`.
- **Notebook 12 (`12_ai_evaluation_and_visualization.ipynb`):** Executed cleanly from fresh `lost-found-matchmaker-ai` kernel in `6s` (`10` cells, `6` code cells, `1` embedded composite chart image in private executed copy, `0` errors; outputs cleared in committed notebook).
- **Privacy-Safe Artifacts:**
  - Aggregate metrics: [phase_4_16_evaluation_summary.json](../../experiments/evaluation_results/phase_4_16_evaluation_summary.json)
  - Figures: [dataset_composition](../../experiments/figures/phase_4_16_dataset_composition.png), [strategy_comparison](../../experiments/figures/phase_4_16_strategy_comparison.png), [heldout_and_latency](../../experiments/figures/phase_4_16_heldout_and_latency.png), [confusion_and_stratified](../../experiments/figures/phase_4_16_confusion_and_stratified.png)
- **Full Regression Suite (Post-Final Edit, Disposable PG16 `55444`):**
  - `.venv` & `.venv-ai` `pip check`, `manage.py check`, `makemigrations --check --dry-run`: Clean (`0` issues, `0` migrations).
  - Django backend suite (`.venv`): **`301 / 301`** (`119.023s`)
  - Dataset suite (`.venv`): **`15 / 15`** (`1.094s`)
  - Full AI/ML suite (`.venv-ai`): **`48 / 48`** (`100.032s`)
  - **Combined Total:** **`364 / 364`** passing tests (`0` failures, `0` skipped).
