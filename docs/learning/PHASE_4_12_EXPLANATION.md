# Phase 4.12 — Image-to-Image Matching Explained

This guide explains how **Lost & Found Matchmaker** compares an owner-uploaded query photograph against sanitized public found-item photographs stored in PostgreSQL 16 — cleanly protecting user privacy, preventing duplicate-image leakage, and separating visual similarity from proof of ownership.

---

## 1. What Is Image-to-Image Matching?

Instead of searching by typed words, **image-to-image matching** lets a user submit an independently taken photograph (for example, an older photo of their own brown leather wallet or wireless earbuds) and ranks public found-item photos by visual similarity.

In Lost & Found Matchmaker, both **gallery photos** (already pre-encoded offline into `ItemEmbedding` rows in PostgreSQL) and **ephemeral query photos** (encoded on demand during search and deleted immediately) pass through the **same** OpenCLIP Vision Transformer (`laion/CLIP-ViT-B-32-laion2B-s34B-b79K`, `512`-D FP32 L2-normalized vectors).

---

## 2. How CLIP Extracts Image Embeddings & Compares Vectors

1. **Patch extraction:** A clean `224 × 224` RGB image is split into a `7 × 7` grid of `32 × 32` pixel patches (49 patches + `[CLS]` token).
2. **Self-attention layers:** The ViT-B/32 transformer passes those tokens through 12 attention blocks, combining color, texture, shape, contours, and semantic object features (`wallet`, `strap`, `LED indicator`).
3. **Linear projection & L2 normalization:** The `[CLS]` representation is projected to `512` floats and divided by its L2 norm (`||v||_2 = 1.0`).
4. **Cosine similarity via dot product:** Because both query vector $\hat{\mathbf{Q}}$ and gallery vector $\hat{\mathbf{G}}$ have unit length `1.0`:
   $$\text{cosine\_similarity}(\hat{\mathbf{Q}}, \hat{\mathbf{G}}) = \frac{\hat{\mathbf{Q}} \cdot \hat{\mathbf{G}}}{\|\hat{\mathbf{Q}}\|_2 \|\hat{\mathbf{G}}\|_2} = \hat{\mathbf{Q}} \cdot \hat{\mathbf{G}}$$

### Hand-Worked Example

Suppose $\hat{\mathbf{Q}} = [0.6, 0.8]$ ($\|\hat{\mathbf{Q}}\|_2 = \sqrt{0.36 + 0.64} = 1.0$) and a candidate photo has $\hat{\mathbf{G}}_1 = [0.8, 0.6]$:
- **Dot product:** $(0.6 \times 0.8) + (0.8 \times 0.6) = 0.48 + 0.48 = \mathbf{0.96}$.
- Notice if a candidate photo is unnormalized $[8, 6]$ ($\|\mathbf{G}\|_2 = 10$), raw dot product would be `9.6` (`> 1.0`) — meaningless until normalized! That is why `validate_unit_vector()` enforces unit norm (`±1e-5`).

---

## 3. Semantic Similarity vs. Physical Identity

A crucial lesson from our PostgreSQL 16 benchmarks is the difference between **same physical object** and **same product category**:
- Two **different** portable power banks (`ext-itm-0016` white Romoss vs `ext-itm-0017` silver metallic power bank) produced **`0.7404` cosine similarity**.
- Meanwhile, a cropped/rotated view of a single item dropped as low as **`0.6740`**!
- Why? CLIP was trained to align captions like `"a portable power bank with a USB cable"` across web images — so different physical items sharing a category, color, or texture naturally land near one another on the 512-D hypersphere (**hard negatives**).

Real-world variations also pull vectors apart:
- **Viewpoint changes:** Closed vs. open wallet, dial vs. clasp side of a wristwatch, top vs. sole view of wedge sandals.
- **Lighting & exposure:** Warm indoor tungsten vs. bright daylight shifts color histograms and shadows.
- **Background clutter:** Desks, keyboards, hands, or reflections can inject unrelated visual features into patches.
- **Occlusion:** Fingers holding a bottle or an umbrella sleeve hiding color patterns reduce shared visual cues.

Therefore, **high cosine similarity never proves ownership** — it only shortlists candidates for human verification and claim evidence review.

---

## 4. Independent Multi-View Datasets vs. Duplicate-Image Leakage

To measure real-world image-to-image retrieval honestly, gallery images (`gallery`) and evaluation query images (`independent_query`) must come from **separate physical camera captures** of the same object.

- **Duplicate-image leakage:** If you crop, rotate, or re-save the exact same JPEG file as both gallery and query, the model matches pixel/composition shortcuts (`0.8978` mean cosine, `30/30` Top-1 in our synthetic diagnostic) and gives an **artificially inflated** score that collapses on real alternate camera angles.
- **Our duplicate guard (`check_evaluation_pair_independence`):** During evaluation, pairs sharing `image_id`, `original_capture_id`, `source_sha256`, `sanitized_sha256`, or `derived_from_image_id` are explicitly rejected.
- **Personal dataset governance:** Our `24` personal staged/reserve photos (`6` physical objects, `24/24` unique SHA-256 and `dhash`) currently remain `pending` owner confirmation in `owner_review_checklist.csv`, so real multi-view accuracy stays explicitly marked pending while our system code and synthetic/external diagnostics are verified.

---

## 5. Privacy-Preserving Query Handling & Lifecycle

1. **No filesystem path inputs:** `search_image_to_image()` accepts ONLY bounded `bytes` or `BinaryIO` streams (`<= 8 MiB`), rejecting paths and symlinks cleanly.
2. **Decode & strip metadata:** Pillow `formats=("JPEG", "PNG")` blocks unsupported codecs; `MAX_IMAGE_PIXELS=12M`, `<= 6000 px`, and single-frame checks block decompression bombs and multi-frame payloads; EXIF orientation is transposed onto fresh RGB pixel buffers, stripping GPS, camera serials, and ICC/XMP metadata; RGBA alpha is flattened onto white.
3. **Ephemeral `0o700`/`0o600` temp file:** `ephemeral_query_image_file()` writes to a private `0o600` temp file inside an isolated `0o700` directory, encodes off all DB locks (`<= 2` CPU threads), and deletes files + directory inside `try/finally` across **success, decode failure, model errors, similarity errors, and DB failures**.
4. **Zero persistence:** Query images and query embeddings are **never** written to `ItemEmbedding`, `AuditLog`, caches, or media storage.
5. **Revalidation before return:** Mandatory live derivative SHA-256 checksums + `revalidate_candidates()` drop any item or individual photo revoked, altered, reserved, or unpublished during inference, recomputing the item score from any remaining valid photos.

---

## 6. Code Walkthrough

- [backend/matching/image_image.py](../../backend/matching/image_image.py): Implements `EvaluationPhotoRecord`, `check_evaluation_pair_independence()`, `InvalidQueryImageError`, and `search_image_to_image()` (`select_candidates` -> `_read_and_validate_query_image` -> `verify_model_version_compatible` -> `get_fresh_ready_embeddings(verify_checksums=True)` -> `ephemeral_query_image_file` -> `DualEncoder.encode_image` -> `cosine_similarity_vector_vs_matrix` -> `max` item aggregation -> `revalidate_candidates` + per-photo SHA-256 recheck).
- [backend/matching/image_preprocessing.py](../../backend/matching/image_preprocessing.py): Hardened `ephemeral_query_image_file()` to isolate `temp_root=None` inside an isolated `0o700` directory cleaned in `finally`.
- [backend/matching/encoders.py](../../backend/matching/encoders.py): Added resolved `artifact_dir` into `_SHARED_ENCODERS` cache key so distinct artifact paths never alias in memory.

---

## 7. AI/ML & Python Security Interview Q&A (20 Questions)

1. **Why must gallery and query images come from independent captures during evaluation?**
   Same-capture crops/rotations preserve lighting, lens perspective, and background cues, inflating accuracy (`30/30`) compared to real lost-and-found photos taken on different days/cameras.
2. **Why shouldn't we use an aggressive perceptual-hash threshold to reject application queries?**
   In production, two genuinely distinct photos of standard products (or an authorized test of an existing photo) could look close under coarse dHash; `check_evaluation_pair_independence` blocks duplicate lineage cleanly in evaluation without silently hiding valid candidates in live retrieval.
3. **Why accept `bytes | BinaryIO` instead of file paths in `search_image_to_image()`?**
   Exposing path strings to callers creates path-traversal and arbitrary local-file-read vulnerabilities; bounded byte streams force callers to transfer explicit payload bytes (`<= 8 MiB`).
4. **Why flatten RGBA transparency onto a fixed white `(255, 255, 255)` background?**
   Black/zeroed alpha backgrounds distort edge contrast and RGB statistics on transparent PNGs; pinning white matches our gallery preprocessing contract (`IMAGE_PREPROCESSING_VERSION = 4.9.0`).
5. **What happens if someone renames a WebP or executable file to `photo.jpg`?**
   Pillow verifies actual binary file headers (`formats=("JPEG", "PNG")`) and calls `header.verify()` + `img.load()`, rejecting spoofed signatures with `"corrupt_image"`.
6. **Why does `image_image.py` strip EXIF/GPS before inference even when the query image is deleted right after?**
   Defense in depth: raw metadata never touches downstream tensors/objects, and EXIF Orientation tag `274` must still be applied first so rotated portrait photos aren't fed sideways to CLIP.
7. **Why run `DualEncoder.encode_image()` inside `try/finally` outside PostgreSQL transactions?**
   CPU inference takes `~133 ms`; keeping transactions closed prevents lock contention, and `finally` guarantees `0o600` temp file removal even if inference or DB revalidation throws.
8. **If an item has 2 approved photos and 1 is revoked mid-inference, why recompute the aggregate instead of dropping the whole item?**
   The second approved photo is still valid and authorized! Dropping only the revoked photo and recomputing over `verified_entries` keeps genuine items searchable while enforcing zero stale-photo leakage.
9. **Why did physically different power banks score `0.7404` cosine similarity?**
   CLIP embeds visual semantics (`"white rectangular device with USB cable"`), not unique factory serials or subtle scratches — making same-category hard negatives overlap with genuine positive views.
10. **Why shouldn't `search_image_to_image()` allow callers to disable SHA-256 checksum verification (`verify_checksums=False`)?**
    Caller-controlled bypass flags create security regressions under load; application retrieval enforces mandatory freshness checks (`get_fresh_ready_embeddings(..., verify_checksums=True)`).
11. **What does `exact_copy_detected=True` tell the backend internally?**
    It indicates `query_meta.input_digest == emb.input_digest` (identical derivative bytes), warning internal/future calibration pipelines not to treat an exact byte copy as independent verification.
12. **How do you prevent two models with equal dimensions (`512`) from being mixed in `similarity.py`?**
    `assert_recipes_compatible()` checks `code`, `model_name`, `model_revision`, `numeric_dtype`, `normalization`, and `artifact_digest`/`preprocessing_version`.
13. **Why did we add `artifact_dir` to `_SHARED_ENCODERS` cache keying in `encoders.py`?**
    Without `artifact_dir` in the cache key, swapping `artifact_dir` on the same `code`+`revision` in tests/config would return an already-cached encoder instead of validating the new directory's SHA-256 manifest.
14. **How does `read_bounded_stream` defend against memory exhaustion on `BinaryIO`?**
    It reads `64 KiB` chunks stopping at `MAX_IMAGE_BYTES + 1` (`8 MiB`), rejecting oversized streams before calling `PIL.Image.open`.
15. **What protects against decompression bombs inside small compressed PNG/JPEG files?**
    Setting `Image.MAX_IMAGE_PIXELS = 12_000_000`, capturing `DecompressionBombWarning` as an error, and enforcing `max(width, height) <= 6000` before `img.load()`.
16. **Why return `item_public_id` instead of raw `ItemImage.id` database primary keys externally?**
    UUIDv4 public identifiers avoid enumerable sequential integer IDs across tenants while keeping internal `id` joins compact in PostgreSQL.
17. **What happens in `image_image.py` if all eligible items use photo exceptions (`has_photo_exception=True`)?**
    No item has a ready `ItemEmbedding`; `search_image_to_image()` returns typed `status="no_image_signals"` with `photo_exception_candidate_count` diagnostics instead of fabricating `0.0` scores.
18. **What happens if `torch` or `numpy` is missing at runtime?**
    It raises `MissingMLDependencyError` or `MissingNumPyError` explicitly so callers never mistake an environment outage for a `"No close match"` result.
19. **Why limit CPU PyTorch threads to `2` on an i5-7200U (`2` cores / `4` threads)?**
    Exceeding physical core count causes OpenMP thread oversubscription and slows batch-1 inference while starving Django and PostgreSQL workers.
20. **What distinguishes Phase 4.12 from Phase 4.13 and Phase 4.14?**
    Phase 4.12 builds pure image-to-image retrieval and hard-negative diagnostics; Phase 4.13 combines lexical, text-to-image, and image-to-image signals (hybrid/RRF); Phase 4.14 calibrates final acceptance thresholds (`No close match`).
