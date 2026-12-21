# Phase 4.12 — Secure Image-to-Image Matching Report

**Date:** 2026-12-20
**Branch:** `feature/ai-matching-engine`
**Base Commit:** `d16e874dc15631d8e5316821d29353ca93c09e90`

---

## 1. Executive Summary

Phase 4.12 implemented reusable, privacy-preserving image-to-image retrieval in [backend/matching/image_image.py](../../backend/matching/image_image.py) (`v4.12.0`), hardened ephemeral temporary isolation in [backend/matching/image_preprocessing.py](../../backend/matching/image_preprocessing.py), fixed shared-encoder artifact cache keying in [backend/matching/encoders.py](../../backend/matching/encoders.py), verified duplicate-source evaluation guards, and benchmarked PostgreSQL 16 integration, hard-negative behavior, synthetic robustness diagnostics, and 30/100/300 vector scaling.

- **Personal Dataset Permissions (`24` photos / `6` objects):** Inspected [owner_review_checklist.csv](../../dataset/v01/manifests/owner_review_checklist.csv), `images.csv`, and `items.csv`. All **`24` personal photographs remain `pending`** (`0` approved, `24/24` unique SHA-256 and `dhash`, `0` EXIF/XMP in sanitized derivatives). Real multi-view image-to-image retrieval evaluation therefore remains **pending owner permission confirmation**; software correctness and diagnostics ran strictly on synthetic fixtures and the `10` approved external calibration items.
- **No Unapproved Scope:** No Phase 4.13 hybrid fusion, thresholds, public search endpoints, or `pgvector` added.

---

## 2. Personal Dataset Review & Consolidated Owner Checklist

| Item ID | Category | Partition | Photos (Gallery / Query / Reserve) | SHA-256 / dHash Unique | Privacy & Rights Status | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| `itm-0007` | `water_bottles` | `calibration` | `4` (`1` / `1` / `2`) | `4/4` (`min dHash 27`) | `pending` | Confirm clear background / no labels |
| `itm-0011` | `umbrellas` | `heldout` | `5` (`1` / `2` / `2`) | `5/5` (`min dHash 20`) | `pending` | Confirm indoor background privacy |
| `itm-0015` | `wallets` | `calibration` | `3` (`1` / `2` / `0`) | `3/3` (`min dHash 27`) | `pending` | Confirm zero visible bank cards / IDs / cash |
| `itm-0018` | `headphones` (`earbuds`) | `calibration` | `4` (`1` / `2` / `1`) | `4/4` (`min dHash 11`) | `pending` | Confirm no serial labels / personal surfaces |
| `itm-0024` | `watches` | `heldout` | `4` (`1` / `2` / `1`) | `4/4` (`min dHash 23`) | `pending` | Confirm no faces / reflections |
| `pilot-sandals-0001` | `footwear` | `calibration` | `4` (`1` / `3` / `0`) | `4/4` (`min dHash 14`) | `pending` | Pending footwear-category confirmation + privacy |

All `24` sanitized files have `0` EXIF/XMP metadata remaining, `15` belong to `calibration` and `9` to `heldout` (all split assignments preserved untouched).

---

## 3. Architecture, Security Hardening & Duplicate-Source Guards

### 3.1 `backend/matching/image_image.py` (`v4.12.0`)
- **Strict Input Contract:** `search_image_to_image()` accepts ONLY bounded `bytes | bytearray | BinaryIO` (`<= 8 MiB`), rejecting `str`/`Path` paths immediately (`failure_code="invalid_source"`).
- **Mandatory Freshness:** Reuses `select_candidates()`, `verify_model_version_compatible()`, and `get_fresh_ready_embeddings(..., verify_checksums=True)` without exposing any caller-disableable checksum bypass.
- **Ephemeral Query Lifecycle:** Uses `ephemeral_query_image_file()` (hardened in `image_preprocessing.py` to create an isolated `0o700` dir even when `temp_root=None`, plus `0o600` temp file) -> `DualEncoder.encode_image(..., allowed_root=tmp_path.parent)` off all DB locks -> `try/finally` unlink + vector reference release (`cleanup_ms` `0.13 ms` mean).
- **Cosine Scoring & Per-Photo Revalidation:** Computes `cosine_similarity_vector_vs_matrix()` (`dot(Q, G)` on L2 unit vectors, negatives preserved), aggregates distinct physical items (`max` default, `mean`/`top2_mean` supported), runs `revalidate_candidates()`, re-checks `verify_ready_embedding_source()` on **every** contributing gallery photo (dropping stale photos and recomputing over surviving valid photos), and sorts by `(-score, item_public_id, winning_image_public_id)`.
- **Shared Encoder Cache Fix ([encoders.py](../../backend/matching/encoders.py)):** Included resolved `artifact_dir` in `_SHARED_ENCODERS` cache keying so recipes with identical `code`+`revision` pointing at different artifact directories never alias cached instances.

### 3.2 Duplicate-Source Evaluation Exclusion (`check_evaluation_pair_independence`)
Evaluated `6` synthetic capture-lineage pairs (`1` independent capture accepted; `5` excluded cleanly for `identical_image_id`, `same_capture_identity`, `identical_source_sha256`, `identical_derivative_sha256`, and `derived_transformation`) without relying on arbitrary perceptual-hash thresholds that could exclude similar distinct objects. In live application queries, exact derivative copies set internal diagnostic `exact_copy_detected=True` without falsifying ownership.

---

## 4. PostgreSQL 16 Calibration Diagnostics & Benchmarks

Measured on **disposable PostgreSQL 16 (`55444`)** via [benchmark_image_to_image.py](../../experiments/benchmark_image_to_image.py) using the `10` approved `licensed_external` calibration items (`clip-vit-b32-laion2b-fp32`, rev `1a25a446712b`):

- **Parity:** PG16 stored preview embeddings vs fresh preview re-encoding: **`0.0` max abs diff**.
- **Same-Category Hard Negatives vs Cross-Category Pairs:**
  - Different power banks (`ext-itm-0016` vs `ext-itm-0017`): **`0.7404`** cosine.
  - Different backpacks (`ext-itm-0001` vs `ext-itm-0002`): **`0.4488`** cosine.
  - `86` cross-category pairs: `min 0.1955`, `mean 0.3538`, `median 0.3538`, `max 0.5539`.
  - `4` synthetic absent-object geometric images: max cosine `0.5011–0.5307`.
- **Synthetic Robustness Diagnostics (`30` derived crop/rotate/brightness transforms — NOT independent multi-view accuracy):** `30/30` Top-1, `1.0000` MRR@3, score `min 0.6740`, `mean 0.8978`, `max 0.9912`. Notice hard-negative power bank cosine (`0.7404`) exceeds `0.6740`, demonstrating why independent multi-view evaluation and Phase 4.14 calibration are required.
- **CPU Latency & Memory (`10`-item PG16 gallery, `12` DB queries/search):**
  - Cold load: `6,938.14 ms`; Peak process RSS: `859.51 MB`.
  - Warm retrieval: **`288.80 ms` mean** (`265.62 ms` median, **`401.42 ms` p95**; `query_encoding` `132.57 ms`, `image_preprocessing` `43.25 ms`, `checksum_validation` `30.52 ms`, `revalidation` `26.72 ms`, `input_validation` `26.63 ms`, `candidate_filter` `19.20 ms`, `similarity_scoring` `3.42 ms`, `db_retrieval` `2.90 ms`, `cleanup` `0.13 ms`).
- **PG16 Scale (`30` / `100` / `300` vectors, `12` DB queries constant):** `103.28 ms` / `260.22 ms` / `642.89 ms` (live checksums enabled).

---

## 5. Verification & Phase 4.13 Readiness

- **Notebook:** [09_image_to_image_matching.ipynb](../../experiments/notebooks/09_image_to_image_matching.ipynb) executed cleanly in **`31.21s`** (`4/4` code cells, `2` plots, `0` errors) on disposable PG16 (`55444`); private archive saved to `experiments/private_outputs/`; tracked notebook cleared.
- **Automated Regression Suite:** **`334/334` passing** (`284/284` Django PG16 backend tests incl. `3` new [test_image_image_django.py](../../backend/matching/test_image_image_django.py); `35/35` AI/ML tests incl. `2` new [test_image_image_ml.py](../../experiments/test_image_image_ml.py); `15/15` dataset tests), plus `manage.py check`, `makemigrations --check --dry-run`, and `pip check` in `.venv` and `.venv-ai`.
- **Phase 4.13 Readiness:** Image-to-image scoring (`image_image.py`), text-to-image scoring (`text_image.py`), and TF-IDF (`keywords.py`) are ready for **Phase 4.13 hybrid fusion**, while real multi-view image-to-image quality metrics remain pending owner approval of the `24` personal photographs.
