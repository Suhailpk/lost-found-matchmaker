# Phase 4.11 — Text-to-Image Matching Explained

This guide explains how **Lost & Found Matchmaker** matches natural-language search descriptions (English, Malayalam, Manglish, and mixed text) against approved lost-and-found photographs stored in PostgreSQL 16 — and why similarity scores guide ranking without ever proving ownership.

---

## 1. Semantic Search vs. Keyword Search

| Aspect | Keyword Search (TF-IDF, Phase 4.7) | Semantic Search (CLIP Text-to-Image, Phase 4.11) |
| --- | --- | --- |
| **What it compares** | Exact tokens and character n-grams between query and staff-written descriptions | Concepts and visual attributes between query text and image pixels |
| **Handles synonyms?** | Only if words overlap or share aliases (`backpack` vs `rucksack` fails) | Yes — CLIP learned shared concepts across 2 billion image-caption pairs |
| **Cross-script without translation** | Relies on shared characters or curated bilingual synonyms | Understands English directly; struggles on pure Malayalam script unless paired with Phase 4.5 lexical alternatives |
| **Visual details omitted by staff** | Cannot match details left out of the written description | Matches visual clues visible in the approved photo (straps, bezel, LED dots) |

---

## 2. How CLIP Understands Images & Text in One Shared Embedding Space

CLIP (`laion/CLIP-ViT-B-32-laion2B-s34B-b79K`) uses two encoders trained jointly with **contrastive learning**:
- An **image encoder** (Vision Transformer ViT-B/32) splits a `224 × 224` photo into `32 × 32` patches and outputs one `512`-dimensional vector.
- A **text encoder** (Transformer with BPE tokenizer, max `77` tokens) converts words into a matching `512`-dimensional vector.

During pretraining, matching `(image, caption)` pairs are pulled closer together in cosine angle on a 512-D hypersphere, while mismatched pairs are pushed apart. Because both encoders project into the **exact same `512`-D space**, we can directly compare a query's text vector against candidate photo vectors using vector geometry (**cross-modal retrieval**).

---

## 3. Vector Math: Dot Product, Normalization, Cosine Similarity & Euclidean Distance

### Formula

$$\text{cosine\_similarity}(\mathbf{A}, \mathbf{B}) = \frac{\mathbf{A} \cdot \mathbf{B}}{\|\mathbf{A}\|_2 \times \|\mathbf{B}\|_2} = \frac{\sum_{i=1}^{d} A_i B_i}{\sqrt{\sum A_i^2} \times \sqrt{\sum B_i^2}}$$

### Hand-Worked Calculation

Let $\mathbf{A} = [3, 4]$ and $\mathbf{B} = [4, 3]$:
1. **Dot product:** $\mathbf{A} \cdot \mathbf{B} = (3 \times 4) + (4 \times 3) = 12 + 12 = 24$.
2. **Vector magnitudes (L2 norms):**
   - $\|\mathbf{A}\|_2 = \sqrt{3^2 + 4^2} = \sqrt{25} = 5$
   - $\|\mathbf{B}\|_2 = \sqrt{4^2 + 3^2} = \sqrt{25} = 5$
3. **Cosine similarity:** $24 / (5 \times 5) = 24 / 25 = \mathbf{0.96}$.

### Why Unit Normalization Makes Dot Product Equal Cosine Similarity

Once **vector normalization** divides each vector by its L2 norm ($\hat{\mathbf{A}} = \mathbf{A} / \|\mathbf{A}\|_2 = [0.6, 0.8]$, $\hat{\mathbf{B}} = [0.8, 0.6]$), both denominators equal `1.0`. Therefore:
- $\text{cosine\_similarity}(\hat{\mathbf{A}}, \hat{\mathbf{B}}) = \hat{\mathbf{A}} \cdot \hat{\mathbf{B}} = 0.6(0.8) + 0.8(0.6) = 0.96$.
- **Euclidean distance** relates strictly monotonically on unit vectors:
  $$\|\hat{\mathbf{A}} - \hat{\mathbf{B}}\|_2^2 = 2 - 2(\hat{\mathbf{A}} \cdot \hat{\mathbf{B}}) = 2 - 2(0.96) = 0.08$$
  So maximizing cosine similarity is mathematically identical to minimizing Euclidean distance on unit vectors.

### Vectorized Matrix Multiplication

In `backend/matching/similarity.py`, instead of looping row-by-row over $N$ gallery photos and $K$ query variants, `cosine_similarity_matrix()` multiplies `(K, 512) @ (512, N)` in one BLAS operation (`q @ g.T`), yielding all `K × N` scores in a few milliseconds (`~4 ms` for 10 items, `~104 ms` including full validation on 300 items).

---

## 4. Candidate Filtering, Aggregation & Deterministic Ranking

1. **Candidate filtering FIRST (`select_candidates`):** Before encoding queries or loading embeddings, Phase 4.6 narrows PostgreSQL to currently `LISTED` items inside the user's permitted locations, date range, and active participating organizations. A private `lost_report` photo or quarantined/reserved item never enters the scoring matrix.
2. **Query variants (`build_query_variants` & max pooling):** Phase 4.5 supplies up to `3` deduplicated NFC variants (original text plus bounded bilingual/Manglish aliases). We score each variant independently and take `max(cosine(variant_k, image_j))` so adding aliases bridges Malayalam (`1/6 -> 4/6` Top-1) without double-counting scores.
3. **Multi-image item aggregation (`max` default):** If a single found item has `3` approved photos, all `3` cannot take `3` slots in the results. We group photos by `item_public_id` and aggregate via `item_score = max(photo_scores)` while tracking the winning `image_public_id` and `preview_token`. (Notice `max` gives multi-photo items multiple angles to match, whereas `mean` penalizes an item if one angle doesn't show the queried feature.)
4. **Deterministic sorting:** Results sort by `(-score, str(item_public_id), str(winning_image_public_id))` so equal scores always stay reproducible.
5. **Final revalidation (`revalidate_candidates` + checksum recheck):** Right before returning, we recheck actor permissions, saved report state, publication revision, preview token, and live derivative SHA-256 bytes so concurrently unpublished or tampered items are dropped immediately.

---

## 5. Evaluation Metrics, Negative Queries & Model-Version Safety

- **Top-1 / Top-3 Accuracy:** Fraction of positive queries (`N+ = 28`) whose ground-truth item appears at Rank `1` (`25/28 = 89.3%`) or Ranks `1–3` (`27/28 = 96.4%`).
- **Mean Reciprocal Rank (MRR@3):** Average of `1 / rank` across top-3 hits (`0` if outside top 3). Rank 1 contributes `1.0`, Rank 2 contributes `0.5`, Rank 3 contributes `0.3333`.
- **Negative Queries & False Matches (`N- = 4`):** Queries for absent items (`gold diamond necklace`, `സ്വർണ്ണ മാല`) still produce non-zero cosines (`0.1719–0.1915`), because CLIP always returns the nearest geometric angle even when nothing matches! That is why **similarity scores are NOT probabilities or proof of ownership**, and Phase 4.14 calibrates an explicit rejection cutoff (`No close match`).
- **Model-Version Compatibility & Stale Embeddings:** Comparing a CLIP vector against a SigLIP vector (even if both were 512-D) produces meaningless numbers because their axes have no alignment. `assert_recipes_compatible()` checks exact `code`, `model_name`, `model_revision`, `dimensions`, `numeric_dtype`, and `normalization`. Meanwhile, `get_fresh_ready_embeddings()` excludes `stale`, `failed`, or `input_digest`-mismatched rows before scoring.
- **Calibration vs. Held-Out Evaluation:** Calibration (`14` items / Phase 4.8 `10`-item `32`-query benchmark) lets us compare variants and debug misses; **held-out** (`9` items, `14` queries) stays untouched until frozen final evaluation in Phase 4.18 so metrics never suffer data leakage.

---

## 6. Code Walkthrough

- [backend/matching/similarity.py](../../backend/matching/similarity.py): Lazy-NumPy vector/matrix validator (`validate_unit_vector`, `validate_unit_matrix`), `assert_recipes_compatible()`, `cosine_similarity_pair()`, `cosine_similarity_vector_vs_matrix()`, `cosine_similarity_matrix()` (accumulating in `float64`, tolerance-clipping tiny float overshoot cleanly while preserving negatives), and `pool_query_variant_scores()`.
- [backend/matching/text_image.py](../../backend/matching/text_image.py): `search_text_to_image()` orchestrating `select_candidates()` -> `build_query_variants()` -> `verify_model_version_compatible()` -> `get_fresh_ready_embeddings()` -> `get_shared_encoder().encode_text()` -> `vectors_as_float32()` -> `cosine_similarity_matrix()` -> item aggregation -> `revalidate_candidates()`.
- [backend/matching/embeddings.py](../../backend/matching/embeddings.py) (Phase 4.10 review fixes): Added `verify_ready_embedding_source()` + `get_fresh_ready_embeddings()` for bounded live SHA-256 checks (Finding A), and fixed `prepare_pending_embedding()` to enforce inflight/backoff/`MAX_RETRY_ATTEMPTS=5` bounds before touching missing files while preserving clean reset on genuine source restoration (Finding B).

---

## 7. AI/ML & Python Interview Q&A (20 Questions)

1. **Why use cosine similarity instead of Euclidean distance on CLIP vectors?**
   Cosine measures vector direction invariant to raw magnitude; once vectors are L2-normalized (`||v||_2 = 1`), cosine equals dot product and `||a-b||^2 = 2 - 2 cos(a,b)`, giving identical ranking order.
2. **Prove that dot product equals cosine similarity for normalized vectors.**
   In $\frac{A \cdot B}{\|A\|\|B\|}$, normalizing sets $\|A\| = \|B\| = 1$, reducing the fraction directly to $A \cdot B$.
3. **What does a negative cosine similarity mean in CLIP, and why shouldn't you clamp negatives to 0 inside `similarity.py`?**
   Negative cosine (`< 0`) means the angle exceeds $90^\circ$ (semantic opposition/dissimilarity). Clamping mid-computation hides ranking separation; `similarity.py` preserves `[-1, 1]` and only clips tiny floating-point overshoot within `1e-5`.
4. **Why accumulate matrix dot products in `float64` when vectors are stored as `float32`?**
   Summing 512 products in `float32` can slightly drift past `±1.0`; `float64` intermediate dot products reduce rounding error before returning `float32` scores.
5. **Can you compare 512-D embeddings from two different CLIP checkpoints?**
   No. Independently trained or modified checkpoints rotate and warp their latent spaces differently; equal dimensionality never implies shared coordinates. `assert_recipes_compatible()` blocks mismatches.
6. **Why does CLIP struggle on Malayalam script (`1/6` Top-1) without lexical alternatives?**
   LAION-2B pretraining captions were overwhelmingly English/Latin script, leaving Malayalam Unicode tokens poorly aligned in the BPE text encoder. Pairing with Phase 4.5 lexical alternatives lifted Malayalam Top-1 from `1/6` to `4/6` (`5/6` Top-3).
7. **Why did Phase 4.5 alternatives slightly reduce English Top-1 (`10/10 -> 9/10`) while improving overall MRR (`0.8036 -> 0.9286`)?**
   Max-pooling over multiple query representations gives extra chances to trigger an accidental visual false positive (`matte black wireless earbuds` lost rank 1 by `0.0005` to a black/silver power bank). Documenting that trade-off guides Phase 4.13 hybrid weighting.
8. **Why return `item_score = max(photo_scores)` instead of returning top-3 individual photos?**
   A single physical item with 5 photos could otherwise occupy all 3 result slots and crowd out distinct candidates. We aggregate per physical `FoundItem` and track the winning image token internally.
9. **What is the trade-off between `max` and `mean` photo aggregation?**
   `max` works well when one clear angle matches the user's query (e.g., side pocket or watch dial) while other photos show the back; however, items with many photos have more "shots on goal" under pure `max`.
10. **Why is candidate filtering executed BEFORE vector scoring (`select_candidates` -> scoring)?**
    Authorization first guarantees private `lost_report` images, held/reserved items, or out-of-scope locations never enter the scoring matrix or leak via timing/top-K side effects, and keeps the matrix tiny (`N <= ~300`).
11. **What race condition can happen between reading PG embeddings and returning search results?**
    Staff might revoke a photo preview, unpublish an item, or close an organization's catalog during CPU text encoding (~88 ms). Final `revalidate_candidates()` + live checksum checks drop stale results before returning.
12. **Why did `get_valid_ready_embeddings()` alone miss silent file tampering?**
    Checking `publication_revision` and `preview_token` in SQL ignores disk-level storage changes if a file is modified or deleted without rotating metadata. `get_fresh_ready_embeddings()` verifies the live derivative SHA-256 against `ItemEmbedding.input_digest` on the bounded candidate set.
13. **What was the Phase 4.10 missing-file retry bug, and how did we fix it?**
    Reading storage before checking `existing.status == FAILED` caused missing derivatives to bypass backoff timers and exceed `MAX_RETRY_ATTEMPTS=5` (`attempts` kept growing) while storing `"0"*64` placeholders. Checking backoff/exhaustion first and distinguishing `MISSING_INPUT_DIGEST` fixed runaway retries without blocking genuine file replacement.
14. **Why shouldn't a cosine score like `0.28` be displayed as `"28% match probability"`?**
    CLIP cosines depend on temperature/logit scaling and typically cluster around `0.18–0.35` even for perfect photo-text pairs. Calling `0.28` "28% confidence" or "ownership proof" misleads users; scores require domain threshold calibration and human verification.
15. **What is MRR@3 and how is it computed?**
    Mean Reciprocal Rank at cutoff 3 averages `1 / r` (rank of first relevant result in top 3, or `0` if absent). It rewards placing the correct item at Rank 1 (`1.0`) over Rank 2 (`0.5`) or Rank 3 (`0.333`).
16. **Why avoid holding PostgreSQL `SELECT ... FOR UPDATE` locks during CLIP inference?**
    CPU inference takes `80–180 ms` per item/query; holding row locks across inference blocks concurrent staff claims/handovers and risks deadlocks. Two-phase snapshot -> inference -> locked revalidation avoids lock contention.
17. **Why do we check `allow_pickle=False` on `.npz` caches and keep zero query vectors in PostgreSQL?**
    `allow_pickle=False` blocks arbitrary code execution when reading offline NumPy archives. Omitting query text/vectors from PostgreSQL prevents private user loss descriptions from leaking through logs or DB backups.
18. **Why skip `pgvector` at V1 pilot scale?**
    Our measured dense `float8[]` fetch + validation + matrix dot product for `300` items runs in `~116 ms` (`DB read` `11.63 ms` in retrieval) without extension maintenance or ANN recall loss. Exact vectorized NumPy dot product is fast and exact.
19. **How do you distinguish an empty search failure from a system/model failure?**
    `empty_candidates` and `no_image_signals` are typed successful states (`0` eligible items or `0` usable previews/embeddings), whereas missing dependencies (`MissingNumPyError`), corrupt weights (`ArtifactVerificationError`), or invalid queries (`InvalidTextImageQueryError`) raise explicit errors so failures never masquerade as `"No close match"`.
20. **Why separate calibration metrics (`N+=28`) from the held-out dataset partition (`9` items, `14` queries)?**
    Tuning thresholds or rules on held-out queries invalidates unbiased evaluation. Keeping held-out untouched preserves an honest final test set in Phase 4.18.
