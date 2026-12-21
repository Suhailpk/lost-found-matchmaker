# Phase 4.18 — Final AI readiness review

Review date: 2026-12-21 (IST). The reviewed baseline is `72d7547` on `feature/ai-matching-engine`, already synchronized with origin at the start. Phase 3 entered develop at `69281cd2b6b995b944372779eb40d4d52b6a6fcf`. No Phase 5 implementation, data collection, policy retuning, model download or production deployment was authorized.

## Executive assessment

| Scope | Verdict | Evidence and boundary |
| --- | --- | --- |
| AI implementation | READY WITH LIMITATIONS | Text, image and combined retrieval, persisted versioned gallery embeddings, ranking, authenticated API, safeguards and CPU optimization work as integrated prototype services. Search quality is provisional. |
| Controlled local MVP | READY WITH LIMITATIONS | API-based demonstration with approved local fixtures and mandatory human claim verification. The React application is a setup/health screen. A complete browser workflow remains future work. |
| Full independent evaluation | BLOCKED | Five of 30 primary staged physical objects, 25-object shortfall; pilot authored no-match false positives 2/4; fresh negative and untouched test sets required. |
| Production deployment | BLOCKED | Provisional rankings, failed quality target, single-process controls, unresolved retention, transport and deployment policies, independent evaluation and licensing/distribution review. |

The Phase 4.18 review is a separate deliverable from full evaluation approval. The local photo reviews under TD-039 remain valid for their approved purpose. `ready_for_final_evaluation=false` and both threshold policies remain provisional.

## 1. Original requirements and milestone traceability

Source of truth: [approved decisions 1D–8D](AI_REQUIREMENTS.md), [implementation plan](IMPLEMENTATION_PLAN.md), [Phase 3 functional/security baseline](../PHASE_3_FINAL_SUMMARY.md). Status refers to the original milestone requirements, including data and quality gates.

| Milestone | Objective and implementation evidence | Tests/experiment evidence | Status and remaining gate |
| --- | --- | --- | --- |
| 4.1 — AI architecture and requirements | Product decisions, architecture, research, storage and evaluation plans in this directory | Documentation validation in [plan](IMPLEMENTATION_PLAN.md), [learning](../learning/PHASE_4_1_EXPLANATION.md) | Completed |
| 4.2 — Dataset preparation | Capture guide, `prepare_dataset.py`, local import and licensed collector | Dataset suite, [capture guide](PHASE_4_2_CAPTURE_GUIDE.md), [external sources](EXTERNAL_DATASET_SOURCES.md) | Partially completed. 5/30 primary objects collected |
| 4.3 — Dataset annotation and validation | `dataset_pipeline.py`, `preprocess_images.py`, local manifests and answer isolation | `test_phase_4_3.py`, provenance tests, [validation report](DATASET_VALIDATION_REPORT.md) | Completed with limitations. Pilot labels and rights validated; final dataset incomplete |
| 4.4 — AI environment and Jupyter setup | Separate `.venv-ai`, hash-pinned lock, startup scripts and notebook 01 | Import/math and pip checks, [environment](PHASE_4_4_ENVIRONMENT.md) | Completed |
| 4.5 — Multilingual text preprocessing | `text_preprocessing.py`, `vocabulary.py`; NFC, mark-aware NLP and local alternatives | Preprocessing tests, notebook 02, [report](PHASE_4_5_PREPROCESSING_REPORT.md) | Completed with limitations. Finite vocabulary and transliteration, no general translation service |
| 4.6 — Location and date filtering | `candidates.py`; live scope, date and expansion, report owner checks | `test_candidates.py`, notebook 03, [report](PHASE_4_6_CANDIDATE_FILTERING.md) | Completed |
| 4.7 — TF-IDF keyword baseline | `keywords.py`; word/char n-grams and literal baseline | Keyword Django/ML tests, notebook 04, [report](PHASE_4_7_TFIDF_REPORT.md) | Completed with limitations. Lexical-only ambiguity |
| 4.8 — Pretrained model selection and benchmarking | Pinned recipe, CPU CLIP-B/32; TinyCLIP and SigLIP comparisons | `test_pretrained_model.py`, notebook 05, [report](PHASE_4_8_MODEL_SELECTION_REPORT.md) | Completed with limitations. Model generalization and license boundaries |
| 4.9 — Image preprocessing and embeddings | `image_preprocessing.py`, `encoders.py`, gallery generation | Preprocessing/embedding ML tests, notebook 06, [report](PHASE_4_9_IMAGE_PREPROCESSING_AND_EMBEDDINGS.md) | Completed |
| 4.10 — Embedding database integration | `models.py`, migrations 0001–0003, `embeddings.py`, refresh command and hold-aware purge | Direct SQL and transactional tests, notebook 07, [report](PHASE_4_10_EMBEDDING_DATABASE_INTEGRATION.md) | Completed |
| 4.11 — Text-to-image matching | `similarity.py`, `text_image.py`, live derivative freshness | Django/ML retrieval tests, notebook 08, [report](PHASE_4_11_TEXT_TO_IMAGE_MATCHING.md) | Completed with limitations. Semantic similarity and language errors |
| 4.12 — Image-to-image matching | `image_image.py`, bounded private query lifecycle and pair independence | Django/ML tests and four independent held-out views, notebook 09, [report](PHASE_4_12_IMAGE_TO_IMAGE_MATCHING.md) | Completed with limitations. Two held-out physical objects, no independent negatives in this cohort |
| 4.13 — Hybrid and combined matching | `hybrid.py`, weighted/RRF ranking with fixed denominators | Hybrid tests, notebook 10, [report](PHASE_4_13_HYBRID_COMBINED_MATCHING.md) | Completed with limitations. Contradictory modalities can pass |
| 4.14 — Ranking and threshold calibration | `ranking.py`, v4.14 policy and threshold metrics | Ranking tests, notebook 11, [report](PHASE_4_14_RANKING_THRESHOLD_CALIBRATION.md) | Completed with limitations. Provisional pilot calibration |
| 4.15 — Django REST API integration | `api.py`, `search_service.py`, upload and admission guards; TD-038 | Session/CSRF, API ML and concurrency tests, [contract](MATCHING_API_CONTRACT.md) | Completed with limitations. Single-process pilot and browser integration deferred |
| 4.16 — AI evaluation and visualization | `evaluate_matching.py`, `evaluation_metrics.py`, v4.16 frozen pilot | Notebook 12, committed aggregate JSON, [report](PHASE_4_16_AI_EVALUATION_AND_VISUALIZATION.md) | Completed with limitations. Full final evaluation blocked; FPR target failed |
| 4.17 — Performance optimization | Snapshot-keyed lexical cache, SQL projections, validated vector operations, one decode, shared encoder | Django/ML optimization tests, notebook 13, [report](PHASE_4_17_PERFORMANCE_OPTIMIZATION.md) | Completed with limitations. Local single-process measurements |
| 4.18 — Final AI readiness review | This report, targeted hardening, final regression, learning guide and handoff | Review results below | Completed with limitations, subject to review evidence and remote checkpoint |

| Owner decision | Trace to milestone | Result |
| --- | --- | --- |
| 1D — independently compare TF-IDF, pretrained image-text, image-image, hybrid | 4.7–4.16, same eligible pilot catalog where applicable, separate calibration and modality cohorts | Pilot comparisons available, representative independent quality gate open |
| 2C — English, Malayalam, Manglish, mixed | 4.5, 4.7, 4.11, 4.16; mark-aware Unicode and local vocabulary | Implemented and tested, broader language/typo accuracy evidence needed |
| 3D — personal staged primary; licensed/approved supplemental separate | 4.2–4.3, TD-039, provenance audit | All 24 personal derivatives locally approved; 17 external items separately reported; 7 quarantined |
| 4D — near 30 primary objects and capacity 100–300 | 4.2, 4.16, 4.17 | 5/30 primary physical objects; 300-image workload is a scaling simulation |
| 5C — local CPU, optional approved Colab, privacy | 4.4, 4.8, 4.17 | CPU-only offline deployment demonstrated locally; no cloud transfer |
| 6C — text/image and proposed combined search | 4.11–4.15 | All three API modes, private temporary query photo; combined is provisional |
| 7D — selected location, flexible date, unknown date and explicit expansion | 4.6, 4.15 | Scope tests cover date/null/location and report expansion; explicit eligible selection required |
| 8D — concept, math, notebook, evaluation, integration, tests, documentation | 4.1–4.17 | 13 tracked notebooks and milestone learning notes, tested implementation and measured reports. Full quality evidence remains pending |

## 2. Integrated architecture and data integrity

Session/CSRF and the private multipart handler precede model work. `search_service.execute_matching_search` validates feature flags, user, mode and source, then uses per-account/IP throttling, resolves own open report or ad hoc inputs, validates text and decodes an image if present. One inference slot bounds neural work. `candidates.select_candidates` derives currently eligible scope from `public_found_items()`, reviewed descriptions, active opted-in tenants and active custody locations; `public_images()` restricts sanitized, approved previews. Category, date, unknown-date, location and explicit expansion remain in the candidate snapshot.

`hybrid.search_hybrid` uses the lexical gallery corpus, current compatible persisted gallery embeddings, normalized CLIP query vectors, max aggregation across photos of each item and per-mode fusion. `ranking.search_ranked` applies relevance gates, fixed-denominator missing-signal rules, acceptance and three-item limit. Fresh candidate revalidation includes publication revision, preview token and live SHA-256 derivative checks; `_project_safe_results` checks the live public projection again. Photo-exception items have no fabricated CLIP features. Text-only availability follows surviving signal and policy rules; degraded acceptance remains disabled. Error conditions such as missing runtime return controlled errors when applicable. The response is explicitly staff-verification-required. Claim submission independently checks current eligibility; claim approval reserves the item and handover changes custody only through the existing authorized services.

Database state remains the 21 project model implementation (19 Phase 3 plus two matching models). `EmbeddingModelVersion` freezes recipe metadata; `ItemEmbedding` uses a PostgreSQL double-precision array with one row per image/version. Inference consumes normalized FP32 512-dimensional vectors. Matching 0003 checks finite, one-dimensional nonempty arrays and uses triggers to reject incompatible dimensions, near-zero vectors, model-version mutation and deletion under active holds. Model version and source image are protected by FKs. Freshness is additionally a service check of recipe, version, publication revision, token and actual bytes. Retention coordinates stale/deleted embeddings with image purge while preserving held records. No matching result history, vectors for search queries, database extension, vector service or new migration was added in this review.

See [database design](../database/DATABASE_DESIGN.md), [dictionary](../database/DATA_DICTIONARY.md), [constraints](../database/DATABASE_CONSTRAINTS.md), [embedding design](EMBEDDING_DESIGN.md), [architecture](AI_ARCHITECTURE.md) and [API contract](MATCHING_API_CONTRACT.md).

## 3. Model and license audit

- Selected model is LAION/OpenCLIP ViT-B/32 `laion/CLIP-ViT-B-32-laion2B-s34B-b79K` revision `1a25a446712ba5ee05982a381eed697ef9b435cf`, 151,277,313 parameters, 512-D normalized FP32, 224px input, 77-token limit, two CPU threads. [Pinned recipe](../../experiments/selected_model_recipe.json)
- All eight pinned artifact SHA-256 values verified against local files, including the 605,157,884-byte safetensors weight file `74813fbcdc750f235c9784c367ca1394d2a5c25eb0aac92761752ac239db7cff`. Config and tokenizer are pinned too. Local encoder uses `local_files_only=True`, `trust_remote_code=False`, safe weights and mandatory integrity checks. No model or external inference request was needed during lookup. Offline regression tests separately cover inference; artifacts are ignored by Git.
- Pinned model metadata endpoint returned the exact revision and `mit` license. MIT permits use and redistribution subject to retaining copyright/license notices. The actual pinned README also identifies the model as a research output, places deployed use outside its intended scope, cautions against constrained non-deployed use without thorough in-domain testing, and limits intended language usage to English because other languages were not purposefully trained or evaluated. The license grant and card's intended-use limitations are separate evidence. This is a production model suitability blocker; local multilingual demonstrations are experimental. Consider a checkpoint with appropriate intended-use documentation and independent validation before any deployment. The local artifact directory does not contain a standalone license notice. Before distributing weights include complete applicable licenses/notices and review model-card use limitations. [Pinned provider metadata](https://huggingface.co/api/models/laion/CLIP-ViT-B-32-laion2B-s34B-b79K/revision/1a25a446712ba5ee05982a381eed697ef9b435cf) · [Pinned model card](https://huggingface.co/laion/CLIP-ViT-B-32-laion2B-s34B-b79K/blob/1a25a446712ba5ee05982a381eed697ef9b435cf/README.md)
- Correct the interpretation of the historical recipe's combined code-license label: OpenCLIP is MIT, Transformers 4.57.3 Apache-2.0, installed Torch 2.9.1+cpu BSD-3-Clause; tokenizers and safetensors metadata list Apache Software License; NumPy/SciPy/scikit-learn BSD-family, Pillow MIT-CMU, Django and DRF BSD-3-Clause. React, react-dom and Vite metadata MIT, TypeScript Apache-2.0. Transitive notices and redistribution requirements need a release inventory; package metadata is evidence of declared licenses. [OpenCLIP license](https://github.com/mlfoundations/open_clip/blob/main/LICENSE) · [Transformers license](https://github.com/huggingface/transformers/blob/v4.57.3/LICENSE)
- Previous alternatives remain rejected: TinyCLIP quality, SigLIP CPU/RAM cost and retrieval comparison, MobileCLIP research-license restrictions, original OpenAI checkpoint serialization/card limitation, multilingual two-model footprint and unverified Malayalam alignment. See [4.8 report](PHASE_4_8_MODEL_SELECTION_REPORT.md). No checkpoint replacements or new weights.

## 4. Policy freeze and evaluation integrity

| Policy | Text TF-IDF / CLIP threshold | Image normalized / raw minimum | Combined lexical / text-image / image-image threshold | Default |
| --- | --- | --- | --- | --- |
| v4.14.0 | .50 / .50 at .20 | .55 / .6525 | .25 / .30 / .45 at .30 | Runtime default with no override |
| v4.16.0 | .50 / .50 at .20 | .50 / .6250 | .25 / .30 / .45 at .30 | Explicit selection by evaluation and optimization harness |

Both use provisional policy with degraded acceptance disabled, max three and exact `No close match.` message. Historical v4.14 SHA-256 `cb6bae8a9ce26b03aa0236671473448f89455e8e2fb259fc120c35d17c1df731`; v4.16 SHA-256 `a2b9d4c99c9d47d19916d83e2cf3f00454e9b6efcc1f54b74e83fcbf32609384` matches TD-041. Runtime explicit `MATCHING_THRESHOLD_CONFIG_PATH` can choose the frozen pilot; API includes policy version. Model code, revision, weights, text/image preprocessing and ranking compatibility checked by policy loading and regression tests. No default, weights or thresholds changed. `require_final_frozen=True` rejects the artifacts.

## 5. Dataset, provenance, leakage and licensing

TD-038 approves the local pilot operational values; TD-039 approves 24 personal sanitized derivatives for local evaluation. Actual local v01 manifests show 23 active item records, 48 image records, 35 authored queries (21 calibration, 14 held-out), 24 personal (6 gallery, 12 independent query, 6 reserve) and 24 external (17 approved single-view gallery, 7 quarantine). Five primary staged objects, one footwear extension and 17 licensed external objects are distinct records. Personal physical groups: water bottle, wallet, earbuds and sandals in calibration (15 photos), umbrella and wristwatch held out (9 photos). All 24 checklist rights approved, none pending; the older own-capture license label is historical and the owner checklist establishes the limited approval. No permissions were added or photographs redistributed.

Four manifest SHA-256s, split SHA-256 and reconstructed calibration snapshot SHA-256 exactly match v4.16; original and derived hashes from all 24 local imports match files. All 24 external original and collected derivative digests were also located in the archive. Final sanitized derivatives are separately versioned in the images manifest and validated by the pipeline; re-sanitization produces distinct bytes. The existing provenance test verifies 12 independent personal gallery/query pairs, 8 calibration and 4 held-out, by capture/source IDs, raw and sanitized digests and partition. All 7 quarantined items remain excluded. All 17 active external sources have source URL, creator, license/reference, attribution requirement and recorded checksums and privacy approval. Active license breakdown CC0 1.0 (5), CC BY-SA 4.0 (7), CC BY-SA 3.0 (4), CC BY 3.0 (1). Public reuse must honor attribution, change notices and applicable share-alike terms. External items are single-view distractors and text-image evidence rather than independent multi-view positives. Prior license evidence: [external source report](EXTERNAL_DATASET_SOURCES.md). This review verifies records and stored hashes; it does not re-license every third-party source or authorize public display of private assets.

TF-IDF fits only scoped gallery descriptions and category labels, held-out query text is transformed against the fitted vocabulary. Phase 4.16 freeze records manifest, split and calibration configuration hashes, tests validate partition agreement and independent pair provenance. Historical summaries contain pseudonymous evaluation record identifiers and aggregate metrics, while full private manifests, source files, ground truth, query outputs and embeddings remain ignored. The historical evaluation procedure and artifacts support separation of calibration and test data; procedural isolation cannot be independently observed retroactively. No held-out evaluation was repeated in 4.18. Smoke performance uses approved calibration probes and the eligible gallery. Synthetic transformations and copied scaling images remain diagnostic rather than new independent captures.

A wider final evaluation requires 25 additional primary staged physical objects against the original 30-object plan, independently captured query viewpoints, permission/privacy reviews, independently authored multilingual queries and hard negatives, group-wise splits and a new untouched holdout. Do not count supplemental objects, reserve photos or synthetic copies toward the primary requirement. Preserve the current holdout as previously inspected evidence.

## 6. Quality and target assessment

The committed [4.16 aggregate JSON](../../experiments/evaluation_results/phase_4_16_evaluation_summary.json) records five API/offline parity checks with no mismatch and four security probes with zero unauthorized exposure. It distinguishes real personal multi-view, authored and synthetic cohorts.

| Metric | Target | Observed evidence | Assessment |
| --- | --- | --- | --- |
| Top-1 | >=70% | 9/10 authored positive queries, 90%; 4/4 independent personal image queries across two objects | Met in pilot evaluation |
| Top-3 | >=85% | 9/10, 90%; 4/4 personal image queries | Met in pilot evaluation |
| No-match false-positive rate | <=10% | 2/4 authored negatives incorrectly accepted, 50%; 0 independent negatives in four-shot cohort | **Not met** |
| Warm API p95 | <=3,000 ms | Historical pilot 20/mode: text 296.35, image 339.83, combined 492.19, no-match 177.76 ms; final smoke below | Met in pilot evaluation |
| Unauthorized result exposure | 0 | 0/4 explicit historical security probes; 5/5 parity, scoped final regression tests | Met in pilot evaluation, tested scope only |

Authored harness-corrected diagnostic confusion counts: 9 correct positive returns, 1 wrong item accepted, 0 positive query rejects, 2 false-positive negative queries and 2 correctly rejected negatives. Precision 9/12 = 75%, recall 9/10 = 90%, F1 81.82%, MRR@3 .90. Zero false rejection (0/10) does not imply zero false negatives in retrieval: one positive was given a wrong suggestion. Wilson 95% intervals reported for 9/10 accuracy [0.596, 0.982], 2/4 FPR [0.15, 0.85], 4/4 image accuracy [0.510, 1.0]. The image cohort lacks independent negatives; its FPR is undefined. Correlated views of two objects and small language strata limit generalization. English positive 3/4, Malayalam 2/2, Manglish 1/1, mixed 1/1, image n/a language 2/2 in authored diagnostic cohort.

The first authored holdout run omitted a requested date window in the harness, resulting in 3/4 false positives. The date-filter correction kept frozen policy and answer keys intact; the 2/4 rerun is a harness-corrected diagnostic on already inspected data. It cannot serve as a new untouched holdout. Raw substring, lexical and CLIP comparison on calibration data, independent personal 8 positive calibration photos (6/8 Top-1, 7/8 Top-3 at selected image threshold, 0/8 absent synthetic negatives), synthetic transformations (30/30 Top-3 and 0/8 synthetic negatives), and combined calibration (7/8 Top-1, 8/8 Top-3, 2/6 negative acceptances) answer different questions. Both combined false positives involved contradictory modalities. The diagnostic errors were same-category wrong-color wallet, shared dark-case category language and dual-misspelled positive. Improve hard-negative coverage, distinguishing attributes, contradictory evidence and vocabulary using fresh calibration only. [4.16 report](PHASE_4_16_AI_EVALUATION_AND_VISUALIZATION.md)

## 7. Phase 4.17 optimization and final performance

The committed [4.17 aggregate JSON](../../experiments/evaluation_results/phase_4_17_performance_summary.json) and local ignored raw benchmark agree on 23-image warm p50/p95 and 300-image scaling. LRU keyword indexes are bounded to eight, keyed after live candidate selection by corpus fingerprint including IDs, public text and source metadata. Model and policy metadata caches depend on resolved path plus digest, and encoder loading is thread-safe and shared. SQL projection reduces repeated ORM hydration; NumPy validates finite vectors and norms in batches, with core fallback. C-level streaming SHA-256 is still used at score and revalidation; single decoded clean RGB is forwarded instead of decoding twice. Optional prewarm defaults off.

| Historical optimized 23-item API mode | n | p50 ms | p95 ms | DB queries/request |
| --- | --- | --- | --- | --- |
| Text | 20 | 220.77 | 296.35 | 16 |
| Image | 20 | 287.61 | 339.83 | 16 |
| Combined | 20 | 397.66 | 492.19 | 16 |
| No-match | 20 | 142.52 | 177.76 | 14 |

Historical 300-image/245-item synthetic combined n=10: p50 1,254.32 ms, reported p95 1,502.32 ms, max 1,781.74 ms (all ten below 3s); small-n historical percentile uses floor-index and underestimates the nearest-rank p95, so even the conservative maximum meets this observed workload. Peak historical RSS 1,002.72 MiB, two threads optimal in tested configuration, genuine cold n=2 median 7,041.27 ms; cold p95 from two runs is unsuitable as a population estimate. Six of six parity probes matched exactly, max fused score difference zero, zero spool leftovers. Dynamic INT8 rejected: minimum cosine agreement about .85 text/.83 image against FP32, RSS 1,671.49 MiB versus 929.14 MiB FP32 in precision test. Weights/FP32 recipe stay frozen. [4.17 report](PHASE_4_17_PERFORMANCE_OPTIMIZATION.md)

### Phase 4.18 controlled smoke

Executed `.venv-ai/bin/python experiments/benchmark_performance.py --mode optimized --pilot-only --threads 2` on the disposable PostgreSQL 16 instance using the real approved 23-item gallery, explicit v4.16 and calibration probes. Two genuine cold subprocess starts and 20 warm requests per mode (80 total); reused historical scaling evidence rather than generating a new 300-image workload. Aggregate evidence: [4.18 JSON](../../experiments/evaluation_results/phase_4_18_readiness_summary.json).

| Mode | n | Fresh p50 ms | Fresh p95 ms | Max ms | DB queries |
| --- | --- | --- | --- | --- | --- |
| text | 20 | 334.21 | 572.37 | 572.53 | 16 |
| image | 20 | 414.96 | 491.89 | 492.18 | 16 |
| combined | 20 | 545.67 | 710.92 | 715.17 | 16 |
| no_match | 20 | 204.88 | 346.29 | 350.17 | 14 |

80/80 warm calls completed below 3 seconds. Fresh combined p95 710.92 ms, about 44% above the prior 492.19 ms; text, image and no-match p95 also increased materially (about 93%, 45% and 95% respectively). Query counts unchanged and peak RSS 988.03 MiB versus historical 1,002.72 MiB. Cold median 8,028.90 ms (max 8,148.54 ms, two runs). Host shared load/resource variability prevents attributing the difference to a specific change; this smoke still meets the pilot latency ceiling. Repeated controlled capacity measurements are needed before production. The existing parity analyzer canonicalizes the historical unmapped bottle UUID and confirmed 6/6 exact probes, identical accepted decisions and zero max fused score difference; no held-out re-tuning. Zero temporary spool leftovers. Twenty observations per mode describe this sample rather than a statistically reliable deployment p95.

## 8. Security, privacy, operational limits and localized changes

| Boundary | Code and verification |
| --- | --- |
| Authentication and CSRF | SessionAuthentication, active account, method/content allowlist, enforce_csrf_checks clients, inactive/foreign user tests |
| Tenant and owner scope | `test_candidates.py`, `test_api_django.py`, `test_api_ml.py`; foreign report generic 404, restricted location 400, no implicit expansion, withdrawn/reserved/returned inventory excluded |
| Output | `_project_safe_results`, API tests assert exact keys, public-safe bilingual description/category/approximate label and opaque item ID plus revision-bound previews. No private fields, raw scores, original paths or claimant details. No-store, private responses |
| Media validity and cleanup | JPEG/PNG single-frame, bounded file/body and decoded dimensions, EXIF stripping, symlink/path checks, 0700 isolated directory/0600 file, request-finally cleanup and explicit sweeper |
| Embedding integrity | PostgreSQL triggers, artifact checks, live source checks, preview token/revision, direct SQL/finiteness tests, invalidation and hold tests |
| Concurrent inference and cache | Immediate 429 on full slot, rate/IP tests, cache eviction, concurrent cache access, disabled/revoked inventory and tamper tests, slot release after failure |
| Ownership | Existing claim, verification and handover services use current custody and transactional mandatory audits; matching response has no mutation or ownership authority |

Confirmed TD-038 pilot values: 512 query characters, JPEG/PNG one image, 8 MiB per file, 8.25 MiB multipart, 12M decoded pixels, 6,000px max edge; account 5/minute and IP 20/minute, 1 heavy inference slot, 0s queue/immediate 429, 30s processing budget, 1800s orphan TTL. Default trusted proxy count zero. No stored ad hoc text, query embeddings, uploaded images, transformed text/images or result history; query content stays local, transient memory and private spool. Privacy-safe telemetry logs outcomes and elapsed time; no request snapshots. Saved owner reports/photos are normal authorized business records. A process or OS crash can leave files until orphan reconciliation runs. Python memory disposal cannot guarantee physical DRAM/swap erasure.

Phase 4.18 fixed two concrete issues and one launcher risk, preserving rank behavior and schema:

1. The 30s guard previously checked only before inference. Late results are now discarded with 503 after processing and cleanup. This is a cooperative deadline, not forcible cancellation of a native C++ op, and does not enforce the entire upstream HTTP upload duration. The slot remains held until inference returns or raises. Regression checks exercise late completion and subsequent request.
2. Age-only cleanup could remove a directory leased by a very long active request. Both multipart and inference spool contexts now hold an exclusive nonblocking POSIX directory flock, and actual/dry-run cleanup checks the same lock before considering a stale directory. Normal cleanup removes it within the lease. Process termination releases the lock; an expired orphan can be reconciled. This is verified on Ubuntu/local filesystem and does not supply distributed storage leases. Tests age two active spools and confirm both survive real and simulated cleanup.
3. The local matching launcher now rejects DEBUG=0 rather than setting pilot allowances in that environment; normal settings default all three matching permissions false when DEBUG=0. Local explicitly authorized test configurations remain available. The local launcher was smoke-tested on an isolated database and port, and the lightweight environment loads no NumPy/Torch/Transformers/scikit-learn on Django setup.

Production still requires secure HTTPS and cookies, correct proxy/IP and request size/deadline controls, shared multi-worker rate limits/admission, retention cleanup scheduling, backup/restore, least-privilege roles, monitoring without raw queries, secret management, and final validated policy. Django deployment checks report W004 (HSTS), W008 (redirect), W012 (session cookie), W016 (CSRF cookie), existing local-only development settings. They are production blockers, expected for HTTP localhost; no settings were weakened to suppress warnings. Process-local rate-limiter keys can accumulate over long operation with many distinct accounts/IPs; shared bounded-expiry backing should replace this for public deployment. No dependency upgrades were performed.

## 9. Verification results

| Suite | Previous 4.17 | Final executed | Passed | Failed | Skipped | Duration (s) |
| --- | --- | --- | --- | --- | --- | --- |
| Django backend (.venv) | 308 | 310 | 310 | 0 | 0 | 91.065 |
| Dataset (.venv) | 15 | 15 | 15 | 0 | 0 | 1.098 |
| AI/ML integration (.venv-ai, test_*ml.py) | Included in 49 | 41 | 41 | 0 | 0 | 113.095 |
| Pretrained model (.venv-ai) | Included in 49 | 8 | 8 | 0 | 0 | 8.980 |
| Total | 372 | 374 | 374 | 0 | 0 | 214.238 |

Commands: in backend, `../.venv/bin/python manage.py test --noinput`; from root, `.venv/bin/python -m unittest experiments/test_prepare_dataset.py experiments/test_dataset_collection.py experiments/test_phase_4_3.py`, `.venv-ai/bin/python -m unittest discover -s experiments -p 'test_*ml.py'`, and `.venv-ai/bin/python -m unittest experiments/test_pretrained_model.py`. Initial discovery overlapped source edits and hit three import errors, an invalid mixed-version run. The subsequent stable-code suite exposed a genuine test fixture isolation problem in Phase 4.16's plain unittest API/offline test (one leftover image caused 7 vs 6 in a later test). It now uses TransactionTestCase with a verified disposable database guard before cleanup; no assertion was weakened. The final clean run passed all 41 and the separate eight model tests. Backend tests ran after application changes; the later fixture-only fix affects experiments. After the final suite, the real API test was extended to cover three more language inputs, out-of-date exclusion and an opted-out tenant, then rerun successfully (1 test in 18.497s). This targeted rerun is part of the same 374 unique tests. Token-length warnings from deliberate long-text probes, slow processor warning and psycopg ResourceWarnings were observed, with no final failures.

All migrations applied from empty on two disposable databases. A second disposable schema was migrated to matching zero and 0001–0003 reapplied successfully; all matching FK/check/unique constraints, three named integrity triggers and expected indexes were inspected in PostgreSQL. The existing direct-SQL test suite covers dimension/finite/nonzero guards and hold protections. No persistent development DB was queried for this review. No new migrations. Frontend build produced static JS/CSS and isolated Vite preview returned 200 for the root and both bundled assets; no frontend unit-test or lint script is defined. Both environment pip checks passed. No dependency upgrade performed.

Verification environments: isolated PostgreSQL 16.14 Alpine at 127.0.0.1:55444, database/user matchmaker_test positively checked via `experiments/db_safety.py` prior to writes; test database and temporary media paths separate from 55432. Fresh migration application and `showmigrations`, Django `check`, `makemigrations --check --dry-run`, both `pip check`, deployment checks, frontend `npm ls --depth=0`, `npm run build` (tsc and Vite), and `npm audit --json` executed. No new migrations. Core API health returned database ready from the isolated pilot launcher. Resource constraints: 7,802 MiB RAM, initially 2,898 MiB available, 2,749 MiB swap used of 5,721 MiB, 5.8 GiB free disk. Python 3.12.3, Node 20.20.2, npm 10.8.2, CPU Intel i5-7200U 2c/4t. Existing services and workspace private data preserved. npm audit reported zero known vulnerabilities at query time; Python pip-audit unavailable, pip check only verifies dependency consistency. No exhaustive security certification.

| Workflow | Actual verification |
| --- | --- |
| Text | Real authenticated API English, Malayalam, Manglish and mixed-language matching, out-of-date no-match, opted-out tenant rejection, exact no-match message; candidate scope/date tests and multilingual real text-image/TF-IDF service tests. 4.16 explicit policy parity, runtime defaults to 4.14. |
| Image | Actual OpenCLIP synthetic PNG, real approved derivative and persisted embedding, matching and no-match, tampered/revoked image exclusion, private preview URL and no spool/query embedding persistence. Invalid type/size/decode tests and single decode regression. |
| Combined | Actual multimodal API and saved-report image/text integration, fixed-denominator and degraded-policy tests, explicit v4.16 parity. Contradictory modalities remain a known quality limitation. |
| Saved report | Owner's open report, own image, cross-user generic 404, draft/closed and scope revalidation tests. No private report body returned. |
| Claim/handover | Extended real OpenCLIP API integration follows a matching suggestion on a genuinely published synthetic backpack, submits competing claims and evidence via API, rejects foreign staff access and incorrect claim, approves one, confirms reservation removes suggestion, schedules and completes handover, verifies final status and exactly one recovery audit. Phase 3 claim concurrency, elevated risk and retry tests also retained. |
| Privacy/concurrency | Repeated search, same-scope cache hit/miss/eviction, stale publication/derivative, tenant/user scope, busy 429, exception slot release, lease-aware cleanup, late response discard and transaction protections exercised. |

Thirteen committed notebooks parse and validate with nbformat and all committed code cells have empty outputs. Notebooks 12/13 aggregate findings and reproducibility instructions are available. Notebooks 12 and 13 were executed from committed source in memory using the project kernel: six code cells each, 2.92s and 2.22s respectively, zero errors. They read aggregate evidence and run lightweight examples; no held-out evaluation or full model benchmark notebook rerun. The working user's modified notebook 01 and an untracked scratch notebook are deliberately excluded from the review commit.

Frontend source is a connection-check page in `frontend/src/main.tsx`, with a health fetch, status, session label and retry. No authentication screens, private-report, intake, claim or AI search UI presently implemented. The production build verifies the existing scaffold only. The future UI must use session/CSRF, scoped APIs and safe preview endpoints.

## 10. Prioritized backlog and integration decision

| Priority | Finding/evidence | Impact/next action | Blocking scope |
| --- | --- | --- | --- |
| High | AI-007 authored negative FPR 2/4, wrong item 1/10; contradiction 2/6 combined calibration negatives | Collect hard negatives, enrich attribute/contradiction handling and calibrate on fresh calibration; retain a new untouched test set | Full evaluation, production |
| High | AI-003, 5/30 primary objects | At least 25 additional distinct staged objects and independent viewpoints, rights/privacy and partition validation | Full evaluation |
| High | Both policies provisional, default 4.14 distinct from 4.16 frozen pilot | Freeze non-provisional policy only on authorized adequate data; explicitly agree runtime selection and re-evaluate | Production |
| High | OP-001/002 single-process admission/rate limits, cold ~7s, cooperative deadline | Shared expiring rate limits and admission, trusted proxy hard body/timeouts, stale sweep and operating limits, monitor | Production |
| High | KI-013 and existing audit verification retention limits | Owner-approved production retention bounds, controlled purge mechanism, role separation and dispute/backup rules | Production |
| Medium | Limited multilingual/Manglish evidence, double typo failure | Add independent varied multilingual and mixed descriptions across categories | Full evaluation |
| Medium | No browser AI or business workflow UI | Phase 5 scoped frontend session, CSRF and explicit claim handoff, with accessibility and privacy tests | Browser MVP |
| High | Pinned model card limits intended use to research/English and places deployed use outside its scope; license notices and external attribution | Review deployment-suitable model options and appropriate notices/rights with owner; keep local research demo only | Production/distribution |
| Medium | Cold starts and timing sample size | Measure warmed p95 and genuine cold over adequate samples on target environment; keep two-thread pilot and optional prewarm explicit | Production capacity |
| Low | Optional quantization / new indexes | Consider only validated quality-identical model recipe or measured benefit | Optional |

No verified authorization exposure was observed in the executed regression scope. Remaining Phase 3 security and production issues are tracked in [known issues](../KNOWN_ISSUES.md), particularly KI-013, KI-014 and KI-006. KI-012 publication remains resolved through real service workflow tests.

### Git integration recommendation and proposed pull request

At review start origin/develop had zero commits absent from the feature branch and feature had 20 commits beyond develop; origin/main had zero unique commits and was 38 behind. No open PR from this feature branch was returned by `gh pr list`. Develop remains the documented integration target. Phase 4.10 matching migrations apply cleanly from blank PostgreSQL, and Phase 3 migrations precede them. No divergence requiring merge conflict resolution at review start.

Proposed PR title: **Phase 4 — AI matching engine, evaluation and optimization**

Summary: implement versioned local-CPU multimodal retrieval using TF-IDF, CLIP and hybrid weighted/RRF ranking; multilingual NFC and local vocabulary; scoped session-authenticated matching API, transparent provisional policy, private bounded query lifecycle, tenant/preview revalidation, independent human claim workflow; add calibration/limited holdout evaluation and bounded retrieval caches with measured CPU improvements. Include final test table and latency measurements above. Explicitly disclose 5/30 primary objects, 2/4 pilot diagnostic FPR (failed target), provisional policies, API-only demonstration and fail-closed production settings. Recommend integration into develop for controlled prototype development after owner review, preserving feature branch and production gates. No PR or merge initiated by this review. Markdown relative-link scan found zero missing links; Mermaid code blocks were checked statically (renderer unavailable).

See [handoff](PHASE_4_COMPLETION_SUMMARY.md) and [learning guide](../learning/PHASE_4_FINAL_LEARNING_GUIDE.md). The next major work is owner-approved frontend integration, with the independent data and quality improvement backlog proceeding as a separate gate before full final evaluation and deployment. Git checkpoint recorded by the final review commit on the existing feature branch; exact remote verification is reported at completion.
