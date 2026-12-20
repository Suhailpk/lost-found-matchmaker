# Logical embedding storage design

The [approved Phase 3 plan](../database/IMPLEMENTATION_PLAN.md#v1-dedicated-ai-phase) reserved `EmbeddingModelVersion` and `ItemEmbedding` for the AI milestone. **Phase 4.10 implemented both models (`matching/0001`–`0003`) following explicit owner schema approval (`TD-033`), bringing V1 to 21 implemented project models (30 PostgreSQL public tables); Phase 4.11 hardened bounded live SHA-256 checksum verification (`get_fresh_ready_embeddings()`) and bounded missing-file retries (`prepare_pending_embedding()`); Phase 4.12 confirmed transient ephemeral image-query vector lifecycle (`image_image.py`) with zero query-vector persistence.** This document extends the fields in the [data dictionary](../database/DATA_DICTIONARY.md#embeddingmodelversion-mvp); see [Phase 4.10 report](PHASE_4_10_EMBEDDING_DATABASE_INTEGRATION.md), [Phase 4.11 report](PHASE_4_11_TEXT_TO_IMAGE_MATCHING.md), and [Phase 4.12 report](PHASE_4_12_IMAGE_TO_IMAGE_MATCHING.md).

## Proposed relationships

```mermaid
erDiagram
    EMBEDDING_MODEL_VERSION ||--o{ ITEM_EMBEDDING : "defines"
    ITEM_IMAGE ||--o{ ITEM_EMBEDDING : "provides approved input"
    FOUND_ITEM ||--o{ ITEM_IMAGE : "owns found images"
    FOUND_ITEM ||--o| PUBLICATION_REVIEW : "has current review"
```

Use existing ItemImage foreign key. The V1 worker indexes only its approved found-item derivative. Phase 3 permits owner-scoped lost-report images too in a future authorized recipe, but Phase 4.1 proposes processing those as transient owner query inputs, with no persisted owner search embedding. The relationship remains compatible with the original plan. No additional MatchResult history until V2.

## Model version

Immutable created row identifies an entire compatible feature space. For a paired model, include both encoders and all preprocessing. Active version selection belongs to trusted configuration or a separately reviewed activation mechanism, with no mutation of the recipe.

| Field | Proposed storage | Rule |
| --- | --- | --- |
| id, created_at | BigAutoField, DateTimeField | Internal key and creation timestamp |
| code | SlugField(100) unique | Immutable readable recipe key |
| model_name | CharField(100) | Exact checkpoint identifier or paired recipe name |
| model_revision | CharField(128) | Pinned upstream revision |
| artifact_digest | CharField(64) | SHA-256 of canonical artifact manifest with individual SHA-256 digests |
| artifact_manifest | JSONField | Model IDs, revisions, weight/tokenizer/config digests, format, encoder pairing, license reference and package versions. No credentials or paths to private files. |
| preprocessing_version | CharField(64) | Immutable image and text preprocessing recipe version |
| dimensions | PositiveIntegerField | Model output length, bounded in service |
| numeric_dtype | CharField(16) | FP32 inference first, changes create a new recipe |
| normalization | CharField(16) | L2 for cosine comparison, immutable |

No weight blobs. Model code is globally accessible only to trusted matching workers; no client model-selection route initially. Distinct revisions, tokenizer, image crop/resize policy, vector type or quantization version define a different recipe. A ranker/threshold calibration report references the exact recipe, dataset and candidate policy versions.

## ItemEmbedding

| Field | Proposed Django type | Constraint and purpose |
| --- | --- | --- |
| id, created_at, updated_at | BigAutoField, DateTimeField | Internal key and timestamps |
| image | ForeignKey(ItemImage) | Source image, unique with model_version |
| model_version | ForeignKey(EmbeddingModelVersion) | PROTECT version history |
| input_digest | CharField(64) | SHA-256 of canonical approved derivative bytes consumed |
| publication_revision | UUIDField | Current reviewed listing revision at generation |
| preview_token | UUIDField | Exact approval token at generation |
| vector | ArrayField(FloatField, null=True) | Ready vectors only, no fabricated values. Null for pending/failed/stale when no retained vector. |
| status | CharField choices | pending, ready, failed, stale |
| generated_at | DateTimeField(null=True) | Successful generation timestamp |
| attempts | PositiveIntegerField(default=0) | Retry count |
| retry_after | DateTimeField(null=True) | Bounded retry backoff |
| failure_code | CharField(blank=True) | Enumerated reason, never raw exception/input |

Unique constraint `(image, model_version)` allows one current job/result per recipe. Ready requires positive timestamp presence, finite nonzero vector of correct length and normalized norm within tested tolerance, SHA shape and revision/token. Check status and vector presence through same-row checks. Cross-table dimension equality, finite component and norm validation in trusted service, plus database checks where practicable after evaluating PostgreSQL array operators and direct SQL bypass tests. Index by model version and status for pending batches; measure before adding any further index. Scope always derived through image's found item and current public eligibility. No user-readable endpoint for embeddings.

Prefer explicit `PROTECT` on ItemImage until the retention service removes derived vectors inside existing parent locks and rechecks holds. If a simpler CASCADE is approved, confirm it has equivalent hold and storage safeguards. Avoid a protected row blocking authorized cleanup indefinitely, and do not enable retention execution without integration. No new FK to PublicationReview because the review record is reused, while revision is immutable identity of a particular snapshot.

## Storage trade-offs

| Format | Advantages | Cost or limitation |
| --- | --- | --- |
| PostgreSQL arrays (recommended baseline) | Native PostgreSQL 16 and Django ArrayField, transactional lifecycle, simple introspection | Django FloatField maps to double precision in PostgreSQL, so payload is 8 bytes/component. Fetch and convert to float32 in bounded NumPy batches for scoring. |
| PostgreSQL bytea | Compact packed float32, one contiguous buffer | Must define endianness, version, length, validation, and decode tooling. Less inspectable. |
| pgvector | Exact/approximate search and native similarity operators | Extension setup, migration/deployment maintenance, additional indexing complexity; no need proven for small corpus. |
| Local NumPy npy/npz | Portable quick exact scoring, no database integration for notebooks | Needs private path, manifests, snapshot consistency and cleanup. Use allow_pickle=False and only known generated numeric arrays. |

For a 512-dimensional vector, float32 uses 2,048 bytes, about 60 KiB/600 KiB for 30/300 images. PostgreSQL double precision arrays use 4,096 bytes of elements each, about 120 KiB/1.17 MiB for 30/300 before headers, tuple/TOAST, indexes and metadata. At 768 dimensions, 300 vectors use roughly 0.88 MiB float32 or 1.76 MiB double precision. Multiply by photo count and number of stored recipes. Exact matrix cosine is small compared with encoder processing. Measure actual relation size and wall time before selecting pgvector or packed storage. Ordinary PostgreSQL arrays plus offline NumPy are the simplest compatible baseline.

## Generation and maintenance

1. Snapshot eligible photo and review revision, read approved derivative only, verify decodable bytes and compute SHA-256. Mark a pending job for exact source and recipe. Do inference without row locks in bounded batches.
2. In a short transactional write, lock parent then relevant image/embedding rows in existing domain order. Re-query eligibility, revision, token and checksum (or trusted immutable digest). If approval changed, drop output. Avoid concurrent stale overwrite via conditional compare of snapshot fields. A unique constraint/idempotent upsert prevents duplicates.
3. Validate dtype, dimension, finiteness and norm. Ready rows have a generated timestamp. Missing/invalid files, inference and timeout failures produce typed failure codes and bounded retry schedule. Retried success replaces only matching current revision. Skip inactive sources.
4. A reusable management command takes recipe and batch limit and dry-run mode, reports aggregate progress. Avoid repeated work for unchanged source. A separate refresh can regenerate eligible images after new model selection. Cache immutable candidate snapshots keyed by recipe, revision and safe text/derivative digest; initially recompute lightweight keyword index when snapshot changes.
5. At search time rejoin current `public_images()` and `public_found_items()` and exact review revision/token. Digest must match trusted current derivative identity. An old ready vector can never authorize visibility. Recheck immediately before response. Handle corruption with reconciliation and missing-signal behavior.

```mermaid
stateDiagram-v2
    [*] --> pending
    pending --> ready: validated and current
    pending --> failed: generation failure
    failed --> pending: bounded retry
    ready --> stale: source or recipe invalid
    pending --> stale: source changed
    stale --> pending: eligible source again
    stale --> [*]: authorized purge
```

## Invalidation and retention

| Trigger | Serving behavior | Maintenance behavior |
| --- | --- | --- |
| Image replacement or changed approved derivative | Exclude old token/digest/revision immediately | Mark stale, regenerate from freshly approved derivative |
| Preview revocation/deletion request | Exclude immediately | Mark stale and purge with source policy |
| Unpublication or changed review | Exclude old review, text and image signals | Rebuild safe text index, regenerate/rebind after fresh review |
| Organization deactivation/opt-out or location/category deactivation | Exclude in current query | Pause generation and reconcile stale data |
| Claim approval/reservation | Exclude immediately through status | Reconcile inactive features |
| Completed handover/return | Exclude immediately | Purge when retention permits |
| Model version change | Only active calibrated recipe scores | Build new bounded recipe, switch atomically after validation, maintain previous only if needed and permitted |
| Authorized retention deletion | No search exposure | Remove derived vectors and keyword/cache entries before source removal in hold-aware operation |
| Active dispute hold | Does not grant public access | Preserve protected source/derived records pending retention policy, defer destructive cleanup until hold release |

A hold can apply directly to a found item or via linked lost report/claim. Use the Phase 3 hold helpers and existing transaction ordering. Treat cached derived data as sensitive after withdrawal. Reconcile independent of event delivery and test restart, interrupted work, stale rows, concurrent revocation and held cleanup. KI-013 covers actual purge approval.
