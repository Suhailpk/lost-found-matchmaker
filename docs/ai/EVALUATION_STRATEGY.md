# Independent evaluation strategy

**Proposal.** No Phase 4 algorithm accuracy, CPU latency, memory or model measurements exist yet. These are planned experiments for a small portfolio dataset, not a production validation claim.

## Data separation and repeatability

Freeze manifest v01, image digests, split seed and explicit physical-item group assignment. 30 gallery items plus independent query shots, with 18 calibration and 12 held-out groups proposed. Diverse near-duplicates of the same physical object stay together. Each object's stored images and query photos share partition membership. All fixed gallery items may be searched together as distractors, because unsupervised retrieval indexes the searchable catalog. Fit TF-IDF on permitted reviewed labels only (transductive gallery indexing), never on independent queries or their ground truth. If later training or corpus-policy tuning is introduced, keep held-out groups outside supervised fitting and provide a disjoint-gallery experiment. Freeze preprocessing, recipe, candidate filters, vocabulary rules, calibration thresholds and ranker before final queries. Do not revise them on held-out failures without assigning a new holdout in a new dataset version.

Independent annotator writes queries without seeing reviewed inventory labels. Store answer item IDs and allowed scope in the private answer key. Adjudicate ambiguous same-model items before scoring, record alternate acceptable IDs or mark separate ambiguous cohort. Generate no-match scenarios and intentionally high visual distractors without using private records. Ground truth refers to correct eligible item identity, not user ownership.

## Query matrix (planned minimum)

| Cohort | Calibration | Held-out | Definition |
| --- | ---: | ---: | --- |
| Four language text forms | 72 | 48 | One independent en/ml/Manglish/mixed per physical group |
| Short, incomplete or misspelled text | 18 | 12 | Further independent variant per group, balance categories |
| Image-only | 36 | 24 | Two independent photos per object, from different conditions |
| Combined | 18 | 12 | One independent description and distinct photo per group, include conflicting/partial cues in separate diagnostic subset |
| Negatives | 30 | 24 | Balanced absent item, wrong location, wrong date, withdrawn, unauthorized and no-photo cases, each mode where applicable |

Targets are proposed counts, not actual samples. Annotate similar-looking distractors, Unicode NFC/NFD equivalents, color differences, missing keywords, conflicting descriptions, no-photo exceptions, unknown discovery dates, and authorized explicit expanded search. Keep related positive and negative variants of a physical object in its partition. Include at least 10 staged sensitive exception/withdrawn/ineligible fixtures through controlled scenarios, without changing the main source-photo count. Keep pure access violations separate from relevance negatives. Track owner-private query access, inactive tenant/location/category, reserved/returned listing, stale proof image and direct ID attempts.

## Comparison methodology

For each query freeze eligible IDs (same filtering and current review snapshot for every comparable algorithm), gallery source type, category, modality and language. Record eligibility hash and candidate count without exposing private data. An image-only method has no valid text-only comparison, and a no-photo item has no image-positive target. Report modality-appropriate cohorts (also report coverage, including missing signals), compare hybrid and components on matched subsets.

| Method | Input and comparison |
| --- | --- |
| Phase 3 literal substring, raw and NFC | Text-only on reviewed descriptions; deterministic order via public UUID for ties, reject if none |
| TF-IDF word, character, and fusion | Same text queries; test per-language lexical variants |
| Pretrained text-image | Same text queries on photo-eligible subset; English and language strategies separately |
| Image-image | Separate query shot and approved gallery image, never identical indexed shot |
| Hybrid | Compare keyword and text-image against text hybrid, and image-image, combined and RRF/weighted fusion where both inputs are present |

Evaluate primary staged corpus independently. Optional generated/licensed images get their own provenance cohort and separate metrics. Record if used as distractors, compare a staged-only run and an explicitly mixed-corpus run, never combine primary headline metric with supplementary samples.

> **Phase 4.3 Pilot Partition Note:** Until the full 30-item staged dataset and owner confirmations are complete, `dataset/v01/private_ground_truth/split.json` records an **unfrozen pilot split** (`seed=20261220`, `14` calibration / `9` held-out items, `21` calibration / `14` held-out queries) across `primary_staged`, `pilot_extension`, and `licensed_external` cohorts, with single-view external items strictly limited to text-to-image and distractor roles.

> **Phase 4.7 Synthetic Baseline Note:** Because owner privacy/rights confirmations for personal staged photographs remain pending (`ready_for_final_evaluation = false`), Phase 4.7 evaluated `literal_raw`, `literal_nfc`, `word`, `char`, and `combined` strictly on a synthetic bilingual fixture corpus (`24` items, `22` positive queries across `en`, `ml`, `manglish`, `mixed`, `typo_partial`, plus `6` negative queries) without inspecting held-out dataset partitions; real-dataset calibration stays explicitly pending owner approval. See [Phase 4.7 TF-IDF report](PHASE_4_7_TFIDF_REPORT.md).

> **Phase 4.8 Model Selection Note:** Sequential CPU benchmarking (`wkcn/TinyCLIP-8M`, `laion/CLIP-ViT-B-32-laion2B-s34B-b79K`, `google/siglip-base-patch16-224`) evaluated `10` approved CC0/CC-BY/CC-BY-SA `licensed_external` calibration items (`28` queries + `4` negative queries) alongside Phase 4.7 TF-IDF on the identical `10`-item corpus, without touching `heldout` partitions or pending personal photos; real staged multi-view image-to-image benchmarking remains pending owner rights/privacy confirmation. See [Phase 4.8 report](PHASE_4_8_MODEL_SELECTION_REPORT.md).

> **Phase 4.9 Gallery Embedding Note:** [generate_gallery_embeddings.py](../../experiments/generate_gallery_embeddings.py) encoded only the `17` approved external gallery images (`10` calibration + `7` heldout) into gitignored `experiments/private_outputs/gallery_embeddings_clip_vit_b32.npz` (`allow_pickle=False`), skipping all `24` pending personal photos and `7` quarantined records without altering split assignments or inspecting held-out queries. See [Phase 4.9 report](PHASE_4_9_IMAGE_PREPROCESSING_AND_EMBEDDINGS.md).

> **Phase 4.11 Calibration Benchmark Note:** End-to-end PostgreSQL 16 evaluation of `search_text_to_image()` (`use_alternatives=True`) on the `10`-item `32`-query `licensed_external` cohort achieved `25/28` (`0.8929`, Wilson 95% CI `[0.7280, 0.9629]`) Top-1, `27/28` (`0.9643`) Top-3, `0.9286` MRR@3 (`178.24 ms` warm mean, `12` PG queries) alongside `26/28` Top-1 / `28/28` Top-3 for `tfidf_combined` and `3/3` Top-1 on the `3`-query original `dataset/v01` external calibration subset, without touching held-out queries or pending personal photos. See [Phase 4.11 report](PHASE_4_11_TEXT_TO_IMAGE_MATCHING.md).

> **Phase 4.12 Image-to-Image Diagnostic Note:** Because all `24` personal staged photos (`6` physical objects) remain `pending` owner approval, Phase 4.12 measured hard-negative (`0.7404` `power_banks` / `0.4488` `backpacks`), cross-category (`0.3538` mean across `86` pairs), absent-object (`0.5011–0.5307`), and explicitly labelled synthetic crop/rotate/brightness diagnostics (`30/30` on `10` approved external items; `288.80 ms` warm mean) while keeping real independent multi-view evaluation pending and enforcing duplicate-source rejection via `check_evaluation_pair_independence()`. See [Phase 4.12 report](PHASE_4_12_IMAGE_TO_IMAGE_MATCHING.md).

> **Phase 4.13 Hybrid & Combined Calibration Note:** Verified Mode A/B/C/D fusion strategies in [hybrid.py](../../backend/matching/hybrid.py) strictly against the `10` approved external calibration items (`28` bilingual pos + `4` neg queries) and clearly labelled synthetic transforms (`24` personal photos remain `0` approved / `24` `pending` via `audit_personal_dataset_permissions()`, and `heldout` stayed isolated). Mode A `rrf (k=60)` achieved `27/28` (`0.9643`, Wilson 95% CI `[0.8229, 0.9937]`) Top-1 / `28/28` Top-3 / `0.9821` MRR@3 (`167.92 ms` mean, `12` PG queries); synthetic `300`-item combined hybrid latency averaged `1,148.76 ms`. Final acceptance thresholds remain deferred to Phase 4.14. See [Phase 4.13 report](PHASE_4_13_HYBRID_COMBINED_MATCHING.md).
>
> **Phase 4.14 Ranking & Threshold Calibration Note:** Implemented [ranking.py](../../backend/matching/ranking.py) (`v4.14.0`), [thresholds_v4_14.json](../../backend/matching/config/thresholds_v4_14.json) (`is_provisional=true`, `NO_CLOSE_MATCH_MESSAGE="No close match."`, `max_results=3`), and [threshold_metrics.py](../../experiments/threshold_metrics.py) reporting Wilson 95% CIs, item-group cluster bootstrap CIs, explicit `wrong_item_accepted` accounting, and safe `None` zero-denominator handling. PG16 (`55444`) calibration sweeps selected Mode A weighted `50/50` at `t=0.20` (`26/28` Top-1, `28/28` Top-3, `0.9643` MRR@3, `0.9655` P / `1.0000` R / `0.9825` F1, `0/4` orig FPR / `1/20 = 0.05` expanded FPR), synthetic Mode B `t=0.55` (`28/28`, `0/8` FPR), and synthetic Mode C `t=0.30` (`28/28`, `0/20` FPR), while documenting why pure RRF fails scalar rejection (`19/20 = 95%` FPR at `t=0.030`) and keeping `require_final_frozen=True` blocked until the `24` pending personal photos receive owner review. See [Phase 4.14 report](PHASE_4_14_RANKING_THRESHOLD_CALIBRATION.md).
>
> **Phase 4.16 Independent Pilot Evaluation Note:** Executed reproducible calibration, policy freeze ([thresholds_v4_16.json](../../backend/matching/config/thresholds_v4_16.json), `v4.16.0`, `is_provisional=true`), and limited pilot held-out evaluation via [evaluate_matching.py](../../experiments/evaluate_matching.py) and [evaluation_metrics.py](../../experiments/evaluation_metrics.py) using all `24` owner-approved personal photo derivatives (`TD-039`). Independent multi-view personal calibration (`8` photos across `4` objects + `8` absent negatives) revised Mode B threshold from `0.55` (`min_raw=0.6525`) to `0.50` (`min_raw=0.6250`, achieving `7/8 = 87.5%` Top-3, `0/8 = 0%` FPR). Frozen pilot held-out evaluation achieved **`4/4` (`100%`) Top-1/Top-3** across real multi-view umbrella & wristwatch images, **`9/10` (`90%`) Top-1/Top-3** (`0.90` MRR@3) across authored held-out queries, **`0`** API parity mismatches, and **`0`** unauthorized exposures, alongside **`2/4` (`50%`)** text FPR (`3/4` before fixing `q-0026` date-filter harness omission) due to same-category colour/attribute overlap (wrong-colour wallet and dark protective case probes), while `ready_for_final_evaluation` stays `false` due to the `25`-item primary staged shortfall (`5/30`). See [Phase 4.16 report](PHASE_4_16_AI_EVALUATION_AND_VISUALIZATION.md).
>
> **Phase 4.17 Optimization Parity Note:** Phase 4.17 performance optimizations left `thresholds_v4_16.json` (`a2b9d4c9...`) and the held-out evaluation split untouched, proving `0.000000` fused score delta across calibration parity probes while cutting 23-item pilot API latency by `28.7%–40.0%` (`300`-image combined p50 `1,254.32 ms`, p95 `1,502.32 ms` vs `3,000 ms` target ceiling). See [Phase 4.17 report](PHASE_4_17_PERFORMANCE_OPTIMIZATION.md).

## Metrics and preliminary targets

Let N+ be eligible positive queries where at least one correct item is present, N− absent or scope-excluded queries, r the first returned relevant rank (infinite if missing), and K=3 after threshold.

| Metric | Definition | Preliminary target |
| --- | --- | --- |
| Top-1 | count(r=1)/N+ | ≥70% |
| Top-3 | count(r≤3)/N+ | ≥85% |
| MRR@3 | mean(1/r) across N+, zero if no relevant in returned list | Report |
| No-match false-positive rate | Negative queries receiving any returned result / N− | ≤10% |
| False rejection rate | Eligible positive queries with no returned candidates / N+ | Report separately from wrong returned item |
| Query latency | Wall time from request validation through final scoring, cleanup and response | Warm p95 ≤3 s proposed |
| Model load time | Cold process start model-load duration, exclude download | Report |
| Peak memory | Max process RSS, system available memory and swap change | Fit laptop with headroom |
| Storage | Total pinned artifacts, env, cache and database vector relation bytes | Report |
| Unauthorized result exposure | Count of ineligible item or preview disclosures under attempted restricted searches | **0 required** |

Return at most three distinct results. Report pre-threshold Top-K as a diagnostic separately from post-threshold headline. For N+=12, 10 successful top-3 results = 83.3%, 11 = 91.7%. For N−=24, two false positives = 8.3%. These illustrate small-sample resolution. Always show numerator/denominator, confidence intervals (Wilson binomial, report correlation from repeated item queries; item-group bootstrap when feasible), and failures by class/language. Report p50, p95, max and number of repetitions including preprocessing, inference, retrieval, serialization and cleanup. Distinguish cold from warm, actual CPU vs Colab, and missing query/failed encoder counts. Never discard failures from the main denominator without reporting them.

## Calibration procedure

1. On calibration only, freeze model candidates and compare ranking performance before thresholds, with errors by language and similar-item confusion.
2. Calibrate each mode's candidate signals, test rank fusion and weighted fusion against single methods. Choose thresholds on calibration grid to meet no-match false-positive target while maximizing top-three accuracy, recording trade-offs and false rejections.
3. Pre-register chosen weights, threshold, recipe, unknown-date policy, model and token handling. Include missing-photo/missing-signal policy. If goals conflict, report limitation and obtain decision instead of lowering integrity requirements.
4. Run held-out evaluation once with frozen settings. Record exact commit, seed, split hash, data version, encoder artifacts, preprocessing and ranker version, model license, environment and all metric denominators. Use paired queries for comparison and stratify by language. Document per-category and per-source uncertainty.
5. Keep notebooks' markdown concept and small hand-worked example before running. Show histograms of positive/negative scores, top-three accuracy bars with raw counts, latency summaries and failure-case table. Clear private outputs before Git. Integrate validated approach and regression tests, compare service results to offline frozen examples.

## Automated acceptance tests

Unit tests for Unicode, tokenization, zero vector, finite/dimension guards, normalization, ordering, threshold boundary, no-close-match exact text, photo aggregation and fusion. PostgreSQL tests use actual authorized services, site selection and query snapshots, invalid scope and date ranges, unknown dates, explicit expansion, current publication revision, competing claim/withdrawal and hold-aware cleanup. Test same input twice with stable deterministic ranking and revocation during computation. API tests cover authentication/CSRF, uploads/limits and cleanup, stale previews, safe result fields, service errors and no hidden expansion. Retain Phase 3's tests.

Final evaluation in 4.18 is evidence-based. Research targets can fall short with documented reasons and owner decision; authorization exposure or privacy/integrity failure blocks progression. A real deployment requires separate policy, licensing, security and operational readiness.

## Phase 4.18 review

Phase 4.18 preserved the 4.16 freeze and did not repeat the held-out run. The corrected authored diagnostic had 9/10 Top-1 and Top-3, 2/4 no-match false positives (target missed). The 4/4 photo cohort covers two physical objects and has no negatives. A new calibration set and untouched held-out evaluation are required before full readiness. See [final review](PHASE_4_18_FINAL_AI_READINESS_REVIEW.md).
