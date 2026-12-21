# Phase 4.16 Learning Guide — AI Evaluation, Uncertainty & Failure Analysis

## 1. Why Independent Evaluation Matters
A retrieval system can look deceptively strong on synthetic transforms or self-written calibration text (`100%` Top-3 in Phase 4.14 synthetic checks) while still failing in the real world on different camera angles, double typos, or lookalike categories. Phase 4.16 tests the **actual frozen system** (`laion/CLIP-ViT-B-32-laion2B-s34B-b79K` + multilingual TF-IDF + Django candidate filtering) without letting held-out failures secretly alter parameters.

---

## 2. Ground Truth, Capture Independence & Data Leakage
- **Item Identity vs. Category:** Finding *another* brown leather wallet (`ext-itm-0010`) when searching for *the user's* brown wallet (`itm-0015`) is **not** a match. Our metric evaluator counts any query returning only wrong items as `wrong_item_accepted` (`FP`, never `TP`).
- **Independent Multi-View Captures:** Crops, rotations, and brightness changes of a gallery shot test pixel invariance, **not** cross-view matching. `check_evaluation_pair_independence()` enforces distinct `original_capture_id`, `source_image_id`, `source_sha256`, and `sanitized_sha256` on the same item & partition.
- **Calibration vs. Held-Out Isolation:** Thresholds (`thresholds_v4_16.json`) are chosen strictly on `calibration` (`14` items, `15` personal photos) and written cleanly before any `heldout` query (`9` items, `9` personal photos) is read.

---

## 3. Core Metrics & Hand-Worked Formulas
For $N_+$ positive queries and $N_-$ negative queries (max $K=3$ returned after threshold):

1. **Top-1 / Top-3 (`Recall@1`, `Recall@3`):** Fraction of $N_+$ where the exact target `item_id` appears in position $1$ or top $3$.
2. **MRR@3 (`Mean Reciprocal Rank`):** $\frac{1}{N_+}\sum_{i=1}^{N_+} \frac{1}{r_i}$ where $r_i \in \{1, 2, 3\}$ is the first correct rank ($0$ if absent). Rewarding rank $1$ (`1.0`) over rank $3$ (`0.3333`) reveals ranking quality lost in binary Top-3.
3. **Precision, Recall & F1 (with Wrong-Item Accounting):**
   - $TP$ = positive queries containing the true target in returned top-3.
   - $FP = \text{FP}_{\text{neg}} + \text{WrongItemAccepted}$ (negative queries returning results *plus* positive queries returning wrong items!).
   - $\text{Precision} = \frac{TP}{TP + FP}$, $\text{Recall} = \frac{TP}{N_+}$, $F_1 = \frac{2PR}{P+R}$.
4. **No-Match FPR vs. FRR:** $\text{FPR} = \frac{\text{FP}_{\text{neg}}}{N_-}$ measures false alarms on absent items; $\text{FRR} = \frac{\text{FN}_{\text{no\\_result}}}{N_+}$ measures missed genuine items rejected as `"No close match."`.
5. **Undefined Denominators:** When $N_- = 0$ or $TP+FP = 0$, returning `None` prevents misleading `0%` or `100%` scores.

---

## 4. What Calibration vs. Held-Out Showed Us
- **Real Camera Angles Adjusted Image Mode Thresholds:** Synthetic crops in Phase 4.14 suggested normalized threshold `0.55` (`min_raw = 0.6525`). On `8` real personal multi-view calibration photos, tightening to `0.55` rejected `1` genuine OnePlus earbuds angle (`6/8`), whereas `0.50` (`min_raw = 0.625`) achieved **`7/8` (`87.5%`) Top-3** and **`0/8` (`0%`) FPR** on absent shapes — and went on to score **`4/4` (`100%`) Top-1 and Top-3** on held-out personal umbrella & wristwatch photographs!
- **Why Text Mode Had False Positives (`2/4` Authored Held-Out FPR):** Same-category wrong-colour queries (e.g., querying a contrasting-colour leather wallet against a brown wallet) and absent-category queries sharing generic colour/container nouns (e.g., a dark hard protective case against black earbuds charging cases) still clear `t=0.20` under unweighted bag-of-word + semantic category tokens.
- **Harness Defect Caught During Verification:** The first held-out run returned `3/4` FPR (`q-0026` returned `itm-0011`) only because the harness omitted `selected_date_from` / `selected_date_until` on `heldout` queries! Preserving the initial count, fixing the harness bug without touching `thresholds_v4_16.json`, and labeling the rerun explicitly diagnostic models honest scientific discipline.

---

## 5. Statistical Uncertainty & Pilot Limitations
With only `6` personal objects (`4` calibration, `2` held-out vs. `30` planned staged items), Wilson 95% binomial confidence intervals are intentionally wide (e.g., `9/10 = 0.90`, CI `[0.5958, 0.9821]`; `2/4 = 0.50`, CI `[0.1500, 0.8500]`). Meeting a pilot latency or Top-3 target on small samples proves the end-to-end engineering works safely — it does **not** prove production statistical readiness, which is why `is_provisional` remains `true`, `ready_for_final_evaluation` remains `false`, and staff ownership verification remains mandatory.
