# Phase 4 implementation plan

Phase 4 is AI retrieval, followed by frontend work in a later phase. Start each milestone from its verified predecessor on the AI feature branch, read AGENTS.md/GEMINI.md and shared docs, inspect Git state, preserve unrelated work, and update CURRENT_TASK, DEVELOPMENT_PROGRESS, learning and decisions as applicable. Each row below is a discrete milestone with dependencies and measurable exit conditions. A later milestone requires separate authorization.

The owner-approved learning workflow applies to each major algorithm (Unicode and lexical variants, TF-IDF, neural embeddings, cosine/ranking, hybrid and calibration). For each, write an explanation and hand-calculation, run an isolated notebook, evaluate on the correct split, integrate the validated logic into Django as scheduled, add automated tests, and document evidence and limits. Never use evaluation answers in the searchable index.

## 4.1 — AI architecture and requirements

- Objective: approve retrieval design and agree experiments before coding.
- Dependencies/prerequisites: verified merged Phase 3, reviewed publication and data controls.
- Tasks: inspect existing services, research checkpoints/licenses, define requirements, storage, dataset, metrics and roadmap.
- Learning: retrieval, embeddings, cosine and evaluation fundamentals.
- Deliverables: this directory and Phase 4.1 learning guide.
- Required checks: docs links, Mermaid syntax, schema and scope consistency, references and sensitive-data scan.
- Acceptance checklist
  - [x] Verify baseline and review approved decisions
  - [x] Validate documentation (local links, JSON, tables, Mermaid static syntax and primary references)
  - [x] Prepare and review the documentation-only change set. Final commit and push verification are recorded by Git.
- Stop before dataset capture.

## 4.2 — Dataset preparation

- Objective: gather primary physical objects and independent photographs.
- Dependencies/prerequisites: 4.1, permission to stage objects and capture photos, adequate storage.
- Tasks: follow nine-category capture plan, one gallery and at least one (prefer two) distinct query viewpoints, real staged first, separately record permitted supplementary sources.
- Learning: data collection, representativeness, provenance and image quality.
- Deliverables: local ignored dataset version and capture manifest.
- Required tests: count, format/size preliminary validation, checksum duplicate check, permission/provenance completeness.
- Acceptance checklist
  - [ ] ~30 distinct gallery items
  - [ ] independent query images
  - [ ] no identifying content
  - [ ] source/license tracked
  - [x] Preparation workspace, capture slots and checker verified with synthetic test fixtures.
  - [x] Nothing private staged in Git. [Capture guide](PHASE_4_2_CAPTURE_GUIDE.md)

Status at final review: pilot capture and annotation infrastructure complete, 5/30 primary staged objects; owner-approved personal photos and external sources support pilot experimentation. Primary capture target remains open.

## 4.3 — Dataset annotation and validation

- Objective: produce a reproducible annotated corpus with independent ground truth.
- Dependencies/prerequisites: 4.2 captures and approved rights.
- Tasks: bilingual public labels, attributes, staged locations/dates, split physical groups, independent descriptions and negative scenarios; create empty reusable schemas.
- Learning: labels, class imbalance, group leakage and consent.
- Deliverables: UTF-8 versioned manifests, private answer key, split hash and validation report.
- Required tests: uniqueness/FKs, valid file decode, checksums, same-object grouping, rights, no gallery query duplicate, no held-out query leakage.
- Acceptance checklist
  - [x] validated pilot manifests
  - [x] rights reviewed for the approved local pilot (TD-039)
  - [x] frozen pilot split
  - [x] ground truth isolated
  - [x] labeled pilot query types and source cohorts
  - [ ] full final evaluation dataset

## 4.4 — AI environment and Jupyter setup

- Objective: prepare reproducible lightweight local experiments.
- Dependencies/prerequisites: 4.3, free RAM/disk checks, approval to install dependencies for this milestone.
- Tasks: separate ignored experiment venv, CPU-compatible pins, Jupyter kernel, NumPy/SciPy/scikit-learn baseline and plotting; test import/small CPU math. Neural packages may be staged only as budget and milestone authorization permit.
- Learning: virtualenv, reproducibility, tensors and profiling.
- Deliverables: environment recipe/lock, smoke notebook, resource record.
- Required tests: CPU imports, deterministic math, no unexpected GPU packages, core backend unaffected; no model download until 4.8.
- Acceptance checklist
  - [x] pinned compatible Python packages
  - [x] notebook runs locally
  - [x] resource limits documented
  - [x] no private artifacts committed. [Hardware](HARDWARE_AND_DEPENDENCIES.md)

Phase 4.4 completed. See the [environment and verification report](PHASE_4_4_ENVIRONMENT.md). Dataset pilot-ready, final evaluation false.

## 4.5 — Multilingual text preprocessing

- Objective: preserve meaningful Malayalam/Manglish and mixed-language input.
- Dependencies/prerequisites: 4.3 and 4.4.
- Tasks: explain Unicode and variants, hand-worked token examples, notebook comparing NFC, mark-aware tokenization, mappings and transliteration/translation design, then integrate validated pure preprocessing functions; reserve heavier translation models for approved benchmark if needed.
- Learning: Unicode, segmentation, code-switching and local NLP.
- Deliverables: versioned preprocessing and bilingual fixtures, notebook and comparison report.
- Required tests: NFC equivalence, marks, brand, color, negation, unknown tokens, empty and partial input, no query persistence.
- Acceptance checklist
  - [x] preserved distinguishing text
  - [x] tested language variations
  - [x] limitations recorded
  - [x] shared preprocessing used consistently

Phase 4.5 completed on synthetic fixtures. See [Phase 4.5 preprocessing report](PHASE_4_5_PREPROCESSING_REPORT.md).

## 4.6 — Location and date filtering

- Objective: construct authorized candidate snapshots independent of ranking.
- Dependencies/prerequisites: 4.5 and existing Phase 3 eligibility and owner helpers.
- Tasks: resolve UUIDs, owner/open report scope, multiple locations, flexible inclusive dates, unknown-date and explicit expansion contract; record any owner policy decision.
- Learning: querysets, NULL semantics, intersection, security boundaries.
- Deliverables: candidate service, staged fixture and filter notebook/example.
- Required tests: multiple tenants, closed/foreign report, invalid ID, missing dates, range boundary, stale listing, category/site/tenant opt-out and no silent expansion on PostgreSQL.
- Acceptance checklist
  - [x] scope matches existing public query
  - [x] eligible only
  - [x] selected date policy documented
  - [x] owner-private links protected
  - [x] permission regression tests pass

Phase 4.6 completed on disposable PostgreSQL 16 (`backend/matching/candidates.py`, `03_location_date_filtering.ipynb`). See [Phase 4.6 candidate filtering report](PHASE_4_6_CANDIDATE_FILTERING.md).

## 4.7 — TF-IDF keyword baseline

- Objective: establish transparent multilingual lexical retrieval.
- Dependencies/prerequisites: 4.5–4.6, calibration manifest.
- Tasks: reproduce literal substring baseline on reviewed labels, explain/formula example, notebook word/character grams and cosine, test vocabulary refresh and partial inputs, integrate validated sparse scoring.
- Learning: sparse vectors, document frequency, L2 and retrieval error.
- Deliverables: baseline notebook, score/metric results on calibration, pure keyword module and tests.
- Required tests: unseen/empty vocabulary, identical/canonical inputs, stable tie, no private text, snapshot refresh and scope.
- Acceptance checklist
  - [x] reproducible baseline
  - [x] comparable eligible inventory
  - [x] word/char ablation
  - [x] query counts and calibration errors documented

Phase 4.7 completed on synthetic bilingual fixtures and disposable PostgreSQL 16 integration (`backend/matching/keywords.py`, `04_tfidf_keyword_matching.ipynb`; staged real-dataset calibration marked pending owner confirmations). See [Phase 4.7 TF-IDF report](PHASE_4_7_TFIDF_REPORT.md).

## 4.8 — Pretrained model selection and benchmarking

- Objective: select a permissible checkpoint using measured local CPU and language evidence.
- Dependencies/prerequisites: 4.4, 4.7, licensed staged dataset, owner approval before research-only use or external transfer.
- Tasks: verify checkpoint licenses and exact hashes, install CPU adapter dependencies if needed, download single approved artifact per experiment, explain pretrained inference and math, notebook compare shortlisted variants on calibration including translation path and distinct query photos, measure memory/disk/latency; record selection.
- Learning: contrastive dual encoders, model cards, artifact reproducibility, CPU profiling.
- Deliverables: benchmark notebook, pinned model recipe and decision log.
- Required tests: correct dimensions, no network during inference, byte verification, finite vectors, cosine alignment, language and resource tests.
- Acceptance checklist
  - [x] artifact/terms reviewed
  - [x] measured CPU results
  - [x] Malayalam/Manglish limitations honest
  - [x] chosen or blocked with reasons
  - [x] no real media uploaded

Phase 4.8 completed on `.venv-ai` CPU (`laion/CLIP-ViT-B-32-laion2B-s34B-b79K`, `MIT`, pinned in `experiments/selected_model_recipe.json`; staged personal-photo I2I remains pending owner confirmations). See [Phase 4.8 selection report](PHASE_4_8_MODEL_SELECTION_REPORT.md).

## 4.9 — Image preprocessing and embeddings

- Objective: establish safe, consistent image and text feature generation.
- Dependencies/prerequisites: 4.8 approved selected recipe.
- Tasks: demonstrate pixel transform and unit vector math, notebook resize/orientation/normalization, implement tested paired adapters and ephemeral query-image pipeline, generate local gallery arrays.
- Learning: image tensors, preprocessing, inference and normalization.
- Deliverables: encoder and image processing modules, notebook and parity report.
- Required tests: JPEG/PNG limits, EXIF and alpha, corrupt/decompression failure, no fabricated vector, deterministic dimensions/norm, cleanup on errors.
- Acceptance checklist
  - [x] pinned transforms
  - [x] independent photo tests (synthetic + `17` approved external gallery photos; staged personal photos remain pending owner approval)
  - [x] validated finite vectors
  - [x] query input removed
  - [x] safe output on failure

Phase 4.9 completed (`backend/matching/image_preprocessing.py`, `backend/matching/encoders.py`, `experiments/generate_gallery_embeddings.py`, `06_image_preprocessing_and_embeddings.ipynb`; staged personal-photo encoding skipped cleanly pending owner confirmations). See [Phase 4.9 report](PHASE_4_9_IMAGE_PREPROCESSING_AND_EMBEDDINGS.md).

## 4.10 — Embedding database integration

- Objective: persist versioned approved candidate embeddings.
- Dependencies/prerequisites: 4.9 and owner-reviewed logical schema.
- Tasks: implement EmbeddingModelVersion before ItemEmbedding, migrations, normalized vectors and revision/token/digest guards, idempotent generation command, reconciliation, retention/hold coordination.
- Learning: versioned metadata, stale reads, transaction locks and arrays.
- Deliverables: two models, migrations, refresh command, schema update, learning note.
- Required tests: fresh/upgrade/reversible DB checks, duplicate/invalid dimensions and nonfinite values, concurrent revocation, failed job retry, hold and source purge, reindex and no owner-query vector persistence.
- Acceptance checklist
  - [x] 21 V1 models
  - [x] actual PostgreSQL integrity tests
  - [x] scope protected
  - [x] retry safe
  - [x] old features never serve

Phase 4.10 completed (`backend/matching/models.py`, `matching/0001`–`0003`, `backend/matching/embeddings.py`, `backend/matching/management/commands/refresh_embeddings.py`, hold-aware purge hook in `backend/inventory/image_services.py`, `07_embedding_database_integration.ipynb`; local dev `55432` migrated & recipe registered cleanly after `pg_dump` backup; staged personal-photo evaluation stays pending owner confirmations). See [Phase 4.10 report](PHASE_4_10_EMBEDDING_DATABASE_INTEGRATION.md).

## 4.11 — Text-to-image matching

- Objective: retrieve candidate items from independent text.
- Dependencies/prerequisites: 4.7, 4.9, 4.10.
- Tasks: explain shared vector space, hand cosine example, notebook compare cross-modal features by language, score current gallery and integrate validated scorer.
- Learning: shared embedding space and cross-modal relevance.
- Deliverables: text-image scorer, calibration notebook and report.
- Required tests: recipe/dimension mismatch, missing photo, zero vector, language/translation variants and stale revisions.
- Acceptance checklist
  - [x] eligible only
  - [x] per-language counts
  - [x] no original photo used
  - [x] independent query comparison with keyword

Phase 4.11 completed (`backend/matching/similarity.py`, `backend/matching/text_image.py`, Phase 4.10 Finding A/B fixes in `backend/matching/embeddings.py`, `experiments/benchmark_text_to_image.py`, `08_text_to_image_matching.ipynb`; staged personal-photo evaluation stays pending owner confirmations). See [Phase 4.11 report](PHASE_4_11_TEXT_TO_IMAGE_MATCHING.md).

## 4.12 — Image-to-image matching

- Objective: retrieve same or visually similar items from private photo input.
- Dependencies/prerequisites: 4.9–4.10, independent query photographs.
- Tasks: explain image cosine, hand calculation, notebook alternate-view comparisons, integrate scorer with ephemeral handling.
- Learning: viewpoint robustness, object identity limitations.
- Deliverables: image-image scorer, notebook, results and cleanup tests.
- Required tests: distinct query vs gallery hash, decode/cleanup, no-photo exclusion, stale/owner unauthorized image, transformed query never persisted.
- Acceptance checklist
  - [x] no self-photo leakage
  - [ ] same-object retrieval counts (real personal multi-view pairs pending owner permission confirmation; `30/30` synthetic external diagnostics measured)
  - [x] privacy tests
  - [x] CPU profile reported

Phase 4.12 code, privacy/cleanup/concurrency tests, duplicate-source guards, synthetic external diagnostics, and notebook completed (`backend/matching/image_image.py`, `09_image_to_image_matching.ipynb`); real personal-photo multi-view quality evaluation remains pending owner confirmation of the `24` staged photos. See [Phase 4.12 report](PHASE_4_12_IMAGE_TO_IMAGE_MATCHING.md).

## 4.13 — Hybrid and combined matching

- Objective: combine calibrated lexical and dense signals and test multimodal input.
- Dependencies/prerequisites: 4.7, 4.11, 4.12.
- Tasks: explain fusion/RRF math, notebook compare word/image/text-image components and combined mode, evaluate weights and missing/contradictory modalities, integrate validated ranker.
- Learning: incomparable scores, rank fusion, ablation.
- Deliverables: fusion module, notebook and per-mode comparison.
- Required tests: missing signals, conflicting inputs, rank tie, duplicate item photos, recipe mismatch.
- Acceptance checklist
  - [x] compared components
  - [x] calibration only
  - [x] no fabricated modality
  - [x] combined decision documented

Phase 4.13 completed (`backend/matching/hybrid.py` `v4.13.0`, Phase 4.12 temp/provenance/audit/DB-safety fixes, `experiments/benchmark_hybrid.py`, `experiments/notebooks/10_hybrid_combined_matching.ipynb`, `test_hybrid_django.py`, `test_hybrid_ml.py`; Mode A RRF reached `27/28` Top-1 / `0.9821` MRR@3 on `10` approved external items while independent personal-photo multi-view calibration stays `pending_owner_confirmation`; final acceptance thresholds remain deferred to Phase 4.14). See [Phase 4.13 report](PHASE_4_13_HYBRID_COMBINED_MATCHING.md).

## 4.14 — Ranking and threshold calibration

- Objective: deliver up to three distinct candidates or explicit rejection.
- Dependencies/prerequisites: 4.13 and frozen calibration split.
- Tasks: explain threshold and error tradeoffs, hand-worked rejection example, notebook positive/negative distributions and threshold sweep, choose per-mode calibration and freeze ranker.
- Learning: precision/recall, operating points and no-match detection.
- Deliverables: versioned threshold artifact metadata, ranking implementation and calibration evidence.
- Required tests: below/equal/above cutoff, stable ties, ≤3, no zero-vector candidates, exact no-match message and revalidation.
- Acceptance checklist
  - [x] thresholds derived from calibration (provisional pilot artifact [thresholds_v4_14.json](../../backend/matching/config/thresholds_v4_14.json))
  - [x] counts/FPR (confusion counts, Wilson 95% CIs, and cluster bootstrap reported in Phase 4.14)
  - [ ] frozen settings before held-out (`is_provisional=true`; final freeze blocked until owner approves `24` pending personal photos)
  - [x] documented target shortfalls

Phase 4.14 software & provisional pilot calibration completed (`backend/matching/ranking.py` `RANKING_VERSION = "4.14.0"`, `backend/matching/config/thresholds_v4_14.json`, `experiments/threshold_metrics.py`, `experiments/benchmark_threshold_calibration.py`, `experiments/notebooks/11_ranking_threshold_calibration.ipynb`, `test_ranking_django.py`, `test_ranking_ml.py`). Mode A `weighted` (`0.50/0.50` at `t=0.20`) achieved `26/28` (`0.9286`) Top-1, `28/28` (`1.0000`) Top-3, `0.9643` MRR@3, `0.9655` Precision, `1.0000` Recall, `0.9825` F1, `0/4` (`0%`) orig FPR, and `1/20` (`5%`) expanded FPR (`"No close match."` rejection); synthetic Mode B (`t=0.55`) and Mode C (`t=0.30`) reached `28/28` Top-3 with `0/8` and `0/20` FPR, while `24` personal photos remain `0` approved / `24` `pending` and `require_final_frozen=True` blocks premature held-out promotion. See [Phase 4.14 report](PHASE_4_14_RANKING_THRESHOLD_CALIBRATION.md).

## 4.15 — Django REST API integration

- Objective: deliver authenticated versioned search endpoints with privacy boundary.
- Dependencies/prerequisites: 4.6 and 4.10–4.14, accepted operational upload/rate policy.
- Tasks: POST JSON/multipart, owner scope, explicit filters/expansion, bounded inference, cleanup and guarded public projection, lazy optional dependencies, use existing claim route.
- Learning: service boundaries, CSRF, multipart APIs and concurrency.
- Deliverables: search service and API contract, tests and documentation.
- Required tests: session/CSRF, field allowlist, inactive user/org, prohibited scope, image limits/cleanup/interrupt sweeper, throttle, inference failure and publication revocation race.
- Acceptance checklist (verified in Phase 4.15; final calibrated threshold sign-off & owner photo confirmation pending Phase 4.16)
  - [x] zero unauthorized exposure (`test_api_django.py` + `test_api_ml.py` + live `public_found_items()` revalidation)
  - [x] safe preview URLs (`public-item-image` URLs only; zero `preview_token`, storage path, or numeric score exposure)
  - [x] no query persistence (0 `0o700`/`0o600` spool leftovers, zero query image/vector DB persistence)
  - [x] exact no-match and explicit errors (`"No close match."`, typed `400`/`403`/`404`/`413`/`415`/`429`/`503` errors)
  - [x] existing backend suite passes (`backend/matching/test_api_django.py` + `experiments/test_api_ml.py`)

## 4.16 — AI evaluation and visualization

- Objective: independently evaluate frozen algorithms with held-out queries.
- Dependencies/prerequisites: 4.14 frozen calibration and 4.15 integrated routes.
- Tasks: run independent query protocol, separate staged and supplementary cohorts, calculate Top-1/Top-3/MRR, FPR and rejection, visualize counts, timing and errors, compare notebook and service.
- Learning: ground truth, confidence intervals, leakage and visualization.
- Deliverables: evaluation notebook, aggregate metrics/plots, failure analysis and learning guide.
- Required tests: metric examples, split/hash isolation, unauthorized result zero, regression to frozen offline result.
- Acceptance checklist (limited pilot software/evaluation complete; full 30-item final evaluation blocked by 25-item staged shortfall)
  - [x] raw counts and sample sizes (reported with Wilson 95% CIs across all cohorts/modalities/languages)
  - [x] no held-out tuning (`thresholds_v4_16.json` frozen before held-out access; initial `q-0026` date harness omission fixed diagnostically without touching weights/thresholds)
  - [x] per-language/modal metrics (`en`/`ml`/`manglish`/`mixed`/`n/a` and `text`/`image`/`combined` reported with denominators)
  - [x] target gaps and uncertainty (`4/4` personal held-out image, `9/10` authored held-out, `2/4` FPR gap & `5/30` primary staged shortfall documented)

## 4.17 — Performance optimization

- Objective: optimize measured bottlenecks within CPU and disk limits.
- Dependencies/prerequisites: 4.16 and reproducible performance baseline.
- Tasks: profile warm/cold queries, RAM, gallery batch and relations at 30–300 images, compare thread counts/caching/optional quantization, verify output parity or new calibration. Freeze any changed recipe on calibration and use a new untouched holdout if selection changes.
- Learning: profiling, memory versus speed, numerical precision.
- Deliverables: before/after report and justified targeted improvements.
- Required tests: deterministic behavior, zero scope leakage, stale cache and race checks, quality comparison, failure fallback.
- Acceptance checklist
  - [x] measured evidence (`experiments/profile_matching.py`, `experiments/benchmark_performance.py`, `experiments/benchmark_precision.py`, and `experiments/analyze_performance.py` on disposable PG16 `55444`)
  - [x] no unnecessary infrastructure (no Redis, Celery, pgvector, or GPU dependencies added)
  - [x] resource budget (`DEFAULT_MAX_THREADS=2`, bounded `<=8` LRU caches, `1,002.72 MiB` peak RSS across 80+ scaling searches, 300-image combined p95 `1,502.32 ms` <= `3,000 ms`, `.venv` remains ML-free)
  - [x] no reduced security or coverage (`0.000000` max parity delta across all calibration probes, live `public_found_items()` + SHA-256 derivative verification + `0o700`/`0o600` cleanup preserved)

Phase 4.17 completed (`keywords.py`, `candidates.py`, `embeddings.py`, `hybrid.py`, `ranking.py`, `encoders.py`, `search_service.py`, `test_optimization_django.py`, `test_optimization_ml.py`, `13_performance_optimization.ipynb`, `phase_4_17_performance_summary.json`, 4 comparison charts). Pilot API p50 dropped `28.7%–40.0%` (`220.77 ms` text, `287.61 ms` image, `397.66 ms` combined, `142.52 ms` no-match), 300-image combined p50 dropped `30.8%` (`1,812.40 -> 1,254.32 ms`), dynamic INT8 quantization was empirically rejected (`0.83–0.90` vector drift and `1,671.49 MiB` RSS), and `thresholds_v4_16.json` remains preserved untouched ahead of Phase 4.18. See [Phase 4.17 report](PHASE_4_17_PERFORMANCE_OPTIMIZATION.md).

## 4.18 — Final AI readiness review

- Objective: decide AI prototype readiness against documented requirements.
- Dependencies/prerequisites: 4.16–4.17 and completed integration.
- Tasks: verify all 1D–8D requirements, rerun full PostgreSQL backend and deployment-relevant checks, validate migrations and production build, review privacy, licenses, data provenance, metrics and operational issues, update documentation and provide READY / READY WITH LIMITATIONS / BLOCKED verdict.
- Learning: reproducibility, system validation and release risk.
- Deliverables: final review, learning summary and checkpoint with verified Git status.
- Required tests: full backend, migrations, integration/concurrency, end-to-end searches and human claims, input cleanup, stale previews, frontend build smoke.
- Acceptance checklist
  - [x] count and report actual tests (`310` Django + `15` Dataset + `41` AI/ML + `8` Pretrained = `374/374` passing, `0` failed, `0` skipped)
  - [x] zero unauthorized exposure in executed security checks
  - [x] quality/latency targets assessed, no-match target failed (`2/4` authored negative FPR)
  - [x] licenses and policy limits documented (`thresholds_v4_16.json` `a2b9d4c9...`, `is_provisional=true`)
  - [x] owner approval for `feature/ai-matching-engine` -> `develop` PR & conditional merge; no production approval or `main` merge

Phase 4.18 & Phase 4 Finalization completed with documented limitations ([integration report](PHASE_4_FINALIZATION_AND_INTEGRATION.md), [Phase 5 handoff](../frontend/PHASE_5_HANDOFF.md), [final review](PHASE_4_18_FINAL_AI_READINESS_REVIEW.md), [handoff summary](PHASE_4_COMPLETION_SUMMARY.md), and [learning guide](../learning/PHASE_4_FINAL_LEARNING_GUIDE.md)). Full independent evaluation and production deployment remain blocked.
