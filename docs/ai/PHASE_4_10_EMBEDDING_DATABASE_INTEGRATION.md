# Phase 4.10 — Embedding Database Integration Report

**Date:** 2026-12-20
**Branch:** `feature/ai-matching-engine`
**Owner Schema & Migration Approval:** Approved on 2026-12-20 (`TD-033`)

---

## 1. Executive Summary

Phase 4.10 integrated persistent, model-versioned image embeddings into PostgreSQL 16 and Django using Django `ArrayField(FloatField)`, SQL integrity constraints and triggers, lock-free two-phase inference persistence, dispute-hold/retention purge coordination, and an idempotent management command (`refresh_embeddings`).

All migration, constraint, concurrency, privacy, and regression tests passed on an **isolated disposable PostgreSQL 16 database (`55444`)** (`276` Django backend tests, `29` AI/ML tests, `15` dataset tests, plus migration reversal/preservation and OpenCLIP CLI end-to-end verification) before applying additive migrations (`30` total public tables, `21` non-framework models) and registering the pinned OpenCLIP recipe (`clip-vit-b32-laion2b-fp32`) on the verified local development database (`matchmaker` on `127.0.0.1:55432`).

- **Core `.venv` isolation preserved:** Core Django remains free of PyTorch and Transformers at startup (`105M` `.venv`, `manage.py check` passes with zero issues).
- **Dataset governance preserved:** `24` personal staged photographs remain pending owner permissions (`ready_for_final_evaluation = false`); notebook experiments executed strictly on disposable PostgreSQL `55444` with temporary media storage.
- **No Phase 4.11+ work started:** Text-to-image / image-to-image vector retrieval, hybrid scoring, `MatchResult`, REST matching endpoints, and `pgvector` remain deferred.

---

## 2. Schema Architecture & Integrity Controls

### 2.1 Implemented Models (`backend/matching/models.py`)

1. **`EmbeddingModelVersion`** (`matching_embeddingmodelversion`):
   - Fields: `id`, `created_at`, `code` (unique), `model_name`, `model_revision`, `artifact_digest`, `artifact_manifest`, `preprocessing_version`, `dimensions`, `numeric_dtype`, `normalization`.
   - Immutability: `save()` rejects post-creation updates with `ValidationError`; PostgreSQL `BEFORE UPDATE` trigger `embedding_model_version_immutable_guard` (`matching_guard_model_version_immutable()`) raises SQLSTATE `42501` if any SQL client bypasses Django.
   - `artifact_digest` records the SHA-256 of the canonical `artifact_manifest` (separating manifest identity from individual weight SHA-256 and keeping local filesystem paths out of the database).

2. **`ItemEmbedding`** (`matching_itemembedding`):
   - Fields: `id`, `created_at`, `updated_at`, `image` (`ForeignKey(inventory.ItemImage, on_delete=PROTECT)`), `model_version` (`ForeignKey(EmbeddingModelVersion, on_delete=PROTECT)`), `input_digest`, `publication_revision`, `preview_token`, `vector` (`ArrayField(FloatField, null=True)`), `status` (`pending`, `ready`, `failed`, `stale`), `generated_at`, `attempts`, `retry_after`, `failure_code`.
   - Uniqueness & Indexing: `UniqueConstraint(fields=["image", "model_version"], name="item_embedding_unique_image_version")` and composite index `(model_version, status)`.

### 2.2 PostgreSQL 16 Migrations & Triggers

| Migration | Responsibility |
| --- | --- |
| `matching/0001_embedding_model_version.py` | Creates `matching_embeddingmodelversion` plus positive/nonblank/hex/dtype/normalization `CHECK` constraints. |
| `matching/0002_item_embedding.py` | Creates `matching_itemembedding`, `PROTECT` foreign keys, `(image, model_version)` unique constraint, `(model_version, status)` index, status/failure/digest `CHECK` constraints, and `item_embedding_vector_shape_finite`. |
| `matching/0003_guard_embedding_integrity.py` | Adds reversible PostgreSQL PL/pgSQL triggers (`embedding_model_version_immutable_guard`, `item_embedding_vector_guard`, `item_embedding_dispute_hold_guard`) and fixes empty/2D array guards via `IS NOT DISTINCT FROM 1` and `array_length(vector, 1) IS NOT NULL`. |

Key SQL guards verified directly via `psql` and raw `INSERT`/`UPDATE`/`DELETE` tests:
- Rejects `NULL` elements, `NaN`, `Infinity`, `-Infinity`, empty `{}` arrays, multi-dimensional arrays, length mismatch (`!= model_version.dimensions`), and zero / near-zero vectors (`sum(v^2) <= 1e-24`).
- `item_embedding_dispute_hold_guard` reuses `operations_lock_item_reports()` before checking active item/linked-report dispute holds (`ERRCODE = '23514'`).
- Reversing `matching` migrations back to `zero` drops only `matching_*` tables cleanly while preserving existing Phase 3 `FoundItem`, `ItemImage`, `Organization`, `Category`, and `User` rows.

---

## 3. Lifecycle, Concurrency & Retention Coordination

Implemented in [backend/matching/embeddings.py](../../backend/matching/embeddings.py) and [backend/inventory/image_services.py](../../backend/inventory/image_services.py):

- **Eligibility Boundary:** `select_eligible_images()` and `get_valid_ready_embeddings()` reuse `inventory.authorization.public_images()`, requiring `ItemImage.preview` + valid `preview_token`, `FoundItem.status == LISTED`, `PublicationReview.state == PUBLISHED`, matching `publication_revision` and `preview_token`, active organization with `public_catalog_enabled=True`, active custody location, and active category. Private owner `lost_report` images, unapproved uploads, reserved/returned/unpublished items, and photo-exception items without previews are never embedded.
- **Lock-Free Two-Phase Inference:**
  1. `prepare_pending_embedding()` acquires `lock_organization_for_child_write()` -> `FoundItem` -> `ItemImage` -> `ItemEmbedding` in a short transaction, verifies public eligibility and canonical derivative SHA-256 (`input_digest`), reads only the approved `preview` bytes (`ImagePreprocessingError` checks symlinks, paths, size), marks `pending`, increments `attempts`, and commits/releases database locks before CPU inference.
  2. Outside all DB locks, the encoder generates a 512-D FP32 L2-normalized vector (`torch.inference_mode()`, `local_files_only=True`, max 2 threads).
  3. `commit_ready_embedding()` / `record_embedding_failure()` re-acquire locks, re-verify public eligibility, `attempts == snapshot_attempts`, `input_digest`, `publication_revision`, and `preview_token`. Concurrent stale workers or rows revoked/unpublished during CPU inference are rejected as `stale_superseded` or `stale` without saving stale vectors.
- **Backoff & Interruption Recovery:** Failures record allowlisted `failure_code` values only (`Retry` delays: `60s`, `300s`, `900s`, `3600s`; max `5` attempts unless `input_digest`/`publication_revision`/`preview_token` changes). `reconcile_embeddings()` uses `select_for_update(no_key=True, of=("self",))` to mark changed `ready` rows `stale` and recover `pending` rows stalled past `15 minutes` as `interrupted_pending`.
- **Hold-Aware Retention Deletion:** `image_services.purge_requested_image()` now deletes associated `ItemEmbedding` rows inside the active hold-checked parent lock immediately before `image.delete()`, resolving `on_delete=PROTECT` cleanly while dispute holds still block deletion at both service and SQL trigger levels.
- **CLI Command:** `backend/matching/management/commands/refresh_embeddings.py` supports `--recipe-code`, `--recipe-file`, `--limit`, `--dry-run`, `--register-recipe-only`, `--reconcile-only`, `--retry-failed`, `--recover-stale-pending`, and `--threads`.

---

## 4. Storage Accounting & PostgreSQL 16 Scale Benchmarks

- **In-memory NumPy (`float32`):** `512 × 4 = 2,048 bytes` per vector.
- **PostgreSQL (`float8[]` via `ArrayField(FloatField)`):** `512 × 8 = 4,096 bytes` + array header = **`4,116 bytes` measured per dense vector** via `AVG(pg_column_size(vector))` (note: sparse all-zero toy vectors TOAST-compress to `85 bytes`, whereas dense CLIP vectors reflect realistic ~4 KB/row storage).
- **Round-Trip Precision (`float32 -> float8[] -> float32`):** Max absolute error `0.000e+00` (`vectors_as_float32()`).

Measured on **disposable PostgreSQL 16 (`55444`)** via [experiments/verify_embeddings_pg16.py](../../experiments/verify_embeddings_pg16.py) with dense 512-D unit vectors:

| Vectors (`N`) | Bulk Insert (`ms`) | Read Mean (`ms`, `1` query) | Validate + FP32 Cast (`ms`) | Avg `pg_column_size` (`B`) | Table Heap (`B`) | Indexes (`B`) | Total Relation (`B`) |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `30` | `67.30` | `14.31` | `8.78` | `4,116` | `8,192` | `65,536` | `286,720` (`280.0 KiB`) |
| `100` | `203.63` | `40.66` | `28.96` | `4,116` | `24,576` | `65,536` | `868,352` (`848.0 KiB`) |
| `300` | `581.60` | `115.65` | `80.82` | `4,116` | `90,112` | `98,304` | `2,637,824` (`2,576.0 KiB`) |

`ArrayField(FloatField)` handles 300+ vectors in `~116 ms` read + `~81 ms` validation/cast (`2.5 MiB` total relation), making `pgvector` unnecessary at V1 pilot scale.

---

## 5. Local Development DB & Environment Verification

- **Pre-migration Backup:** `backups/pre_phase_4_10_20261220_185832.sql` (`28K`, gitignored).
- **Verified Dev DB (`127.0.0.1:55432`, `matchmaker`):** Migrated cleanly from `10` to `30` public tables (`21` non-framework models). Registered recipe `id=1`:
  - `code`: `clip-vit-b32-laion2b-fp32`
  - `model_name`: `laion/CLIP-ViT-B-32-laion2B-s34B-b79K`
  - `model_revision`: `1a25a446712ba5ee05982a381eed697ef9b435cf`
  - `preprocessing_version`: `img:4.9.0|enc:4.9.0|txt:4.5.1|rec:4.8.0`
  - `artifact_digest`: `e30f7e54c1aac82984081bf6dbebc9b368f3649854ed418cad36fc617ea73820`
  - Re-running `--register-recipe-only` confirmed idempotency (`created: false`).
- **Environment Footprint:** `.venv` `105M`, `.venv-ai` `1.7G` (updated `experiments/requirements-ai.in` & `.lock` with pinned `Django==5.2.20`, `djangorestframework==3.18.3`, `psycopg==3.3.10`, `psycopg-binary==3.3.10` matching `.venv`), `models/` `581M`, system RAM available `~3,039 MiB`, `/` free `6.8 GiB` (`df -h`).
- **Tests Executed & Passing:**
  - `276/276` Django backend tests (`matching.test_embeddings_db`: `7/7`, including concurrency race, retention purge, dispute hold, and direct SQL vector integrity tests).
  - `29/29` AI/ML unit & integration tests (`test_keywords_ml.py`, `test_pretrained_model.py`, `test_embeddings_ml.py`).
  - `15/15` dataset tests.
  - Real OpenCLIP CLI E2E on disposable PG16 (`verify_embeddings_pg16.py`): migration `zero` reversal & Phase 3 preservation, `1` eligible image encoded (`L2 = 1.0`, `[1, 512]`), second run idempotent (`already_ready_count = 1`), `30/100/300` scale benchmarks.
  - Jupyter notebook [07_embedding_database_integration.ipynb](../../experiments/notebooks/07_embedding_database_integration.ipynb): all code cells executed cleanly via `nbclient` on disposable PG16 (`55444`); executed archive saved to gitignored `experiments/private_outputs/07_embedding_database_integration.executed.ipynb`; tracked notebook stripped of outputs.

---

## 6. Post-4.10 Code-Review Hardening (Completed in Phase 4.11)

During pre-4.11 source inspection, two lifecycle gaps were verified and resolved in [backend/matching/embeddings.py](../../backend/matching/embeddings.py):
- **Source checksum freshness:** Added `verify_ready_embedding_source()`, `get_fresh_ready_embeddings()`, and checksum-aware `reconcile_embeddings()` so silent derivative byte replacement or missing storage files invalidate stale vectors even when `publication_revision` and `preview_token` did not rotate.
- **Bounded missing-file retries & recipe batching:** Moved in-flight `PENDING` lock checks, `retry_after` backoff, and `MAX_RETRY_ATTEMPTS=5` enforcement ahead of missing-file failure updates (`MISSING_INPUT_DIGEST = "0" * 64`, resetting attempts to `1` only upon genuine source restoration), and added `validate_embeddings_compatible()` to reject mixed `model_version_id` rows cleanly. See [Phase 4.11 report](PHASE_4_11_TEXT_TO_IMAGE_MATCHING.md).
