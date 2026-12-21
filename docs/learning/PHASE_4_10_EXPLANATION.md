# Phase 4.10 Learning Guide — Embedding Database Integration

## Why Persist Candidate Image Embeddings in PostgreSQL

Encoding a photograph with OpenCLIP ViT-B/32 takes ~`157 ms` on our laptop CPU. Re-encoding `300` gallery items on every search would take over `47 seconds`! By generating embeddings once when staff approve a photo derivative and storing them in PostgreSQL (`ItemEmbedding`) alongside an immutable recipe record (`EmbeddingModelVersion`), future searches only encode the user's single query (~`28 ms`–`157 ms`) and compare against precomputed vectors in milliseconds—without sacrificing tenant isolation, revocation safety, or retention rules.

---

## Relational Architecture & ER Diagram

```mermaid
erDiagram
    EMBEDDING_MODEL_VERSION ||--o{ ITEM_EMBEDDING : "defines feature space"
    ITEM_IMAGE ||--o{ ITEM_EMBEDDING : "provides approved derivative"
    FOUND_ITEM ||--o{ ITEM_IMAGE : "owns custody photos"
    FOUND_ITEM ||--o| PUBLICATION_REVIEW : "holds current revision"
    FOUND_ITEM ||--o{ DISPUTE_HOLD : "protects records"
```

- **Total V1 models:** `19` Phase 3 models (`User`..`DisputeHold`) + `2` matching models (`EmbeddingModelVersion` + `ItemEmbedding`) = **`21` models**.
- **Single-source scope:** `ItemEmbedding` links to `ItemImage` (`on_delete=PROTECT`) rather than duplicating `organization` or `found_item` foreign keys, so visibility always flows from `public_images()` and `public_found_items()`.

---

## Core Concepts in Simple English

### 1. Relational Records vs Numerical Vectors
Relational columns (`status`, `publication_revision`, `preview_token`, `input_digest`) enforce exact business invariants via foreign keys, uniqueness, and `CHECK` constraints. Vectors (`vector`) are dense coordinates in a 512-dimensional geometric space. Storing both in one ACID table keeps semantic data bound to its exact security state.

### 2. PostgreSQL `ArrayField(FloatField)` vs `pgvector`
- **PostgreSQL `ArrayField(FloatField)`:** Maps cleanly to native PostgreSQL `double precision[]` (`float8[]`) with zero third-party C extensions, simple `migrate`/backup portability, and fast exact NumPy scoring (`float64` -> `float32`) for our `30`–`300` item gallery.
- **`pgvector`:** Adds specialized approximate nearest-neighbor indexes (`HNSW`, `IVFFlat`) helpful only at tens of thousands of vectors, at the cost of extra extension installation and upgrade maintenance.

### 3. Storage Math (512 Dimensions)
- **In-memory inference (`float32`):** `512 * 4 bytes = 2,048 bytes` (`2 KiB`) per vector (`~60 KiB` for `30`, `~600 KiB` for `300`).
- **PostgreSQL `double precision[]`:** `512 * 8 bytes = 4,096 bytes` (`4 KiB`) of array payload before PostgreSQL `24-byte` heap tuple header, `array` header (`~24 bytes`), optional TOAST compression/storage, and indexes (`~120 KiB` for `30`, `~1.17 MiB` for `300` raw elements).

### 4. Primary Keys, Foreign Keys, Unique Constraints & Indexes
- **Primary Key (`id`):** `BigAutoField` keeps B-tree indexes compact (`8 bytes`), matching `User` and `ItemImage`.
- **Foreign Keys (`on_delete=PROTECT`):** Prevent accidental silent deletion of a referenced `EmbeddingModelVersion` or an `ItemImage` outside the coordinated, hold-checked `purge_requested_image()` service.
- **Unique Constraint `(image, model_version)`:** Guarantees at most **one** row per photo per recipe, enabling clean upserts and preventing duplicate vectors.
- **Composite Index `(model_version, status)`:** Makes pending-work scans (`WHERE model_version_id = ? AND status IN ('pending', 'failed')`) fast without adding wasteful indexes on `vector`.

### 5. Model Versioning & SHA-256 Fingerprints
- `EmbeddingModelVersion.artifact_digest` hashes the **entire canonical recipe manifest JSON** (`model_name`, `model_revision`, `artifact_sha256` map, `preprocessing_version`, `dimensions`, `dtype`, `normalization`), distinct from the individual `model.safetensors` weight SHA-256 inside `artifact_manifest`.
- `ItemEmbedding.input_digest` hashes the **exact approved `public_derivative` bytes** consumed during encoding. Changing preprocessing or re-uploading a sanitized image changes the fingerprint and invalidates the old vector.

### 6. Idempotency, Lifecycle States & Snapshot-Inference-Commit
Every `ItemEmbedding` tracks `status` across four states:
- `pending`: Snapshot acquired, CPU encoding in progress (`vector=NULL, generated_at=NULL`).
- `ready`: Validated finite `512`-D unit vector stored (`generated_at` set, `failure_code=""`).
- `failed`: Bounded sanitized failure code stored (`retry_after` backoff timestamp, `attempts <= 5`).
- `stale`: Source image changed, revoked, unpublished, or model superseded—never served in matching.

**Why Snapshot -> Inference -> Commit avoids DB lock timeouts:**
1. **Step 1 (Short TX, locked):** Lock `Organization -> FoundItem -> ItemImage -> ItemEmbedding`, verify `public_images()`, increment `attempts`, mark `pending`, read derivative bytes, **commit & release locks**.
2. **Step 2 (No DB locks held):** Run `157 ms` CPU OpenCLIP forward pass + vector validation outside any database transaction.
3. **Step 3 (Short TX, locked):** Re-lock in the exact same order; commit `ready` **only if** `public_images()`, `publication_revision`, `preview_token`, `input_digest`, `status='pending'`, and `attempts == snapshot_attempts` all still match!

### 7. Reconciliation, Retention & Ephemeral Queries
- **Reconciliation (`reconcile_embeddings`):** Does not rely solely on Django signals—periodically marks any `ready` row whose item became ineligible/revoked/unpublished as `stale`, and recovers `pending` jobs stalled past `15 minutes` to `failed (interrupted_pending)`.
- **Dispute Holds & Retention:** `item_embedding_dispute_hold_guard` (PostgreSQL trigger) + `purge_requested_image()` guarantee active `DisputeHold` rows protect both `ItemImage` and `ItemEmbedding` from deletion; once holds release and retention windows pass, `purge_requested_image()` deletes `ItemEmbedding` rows inside the parent lock before deleting `ItemImage`.
- **Query Privacy:** Only approved found-item gallery vectors live in `ItemEmbedding`; owner query text, owner query photos, and query embeddings remain strictly ephemeral in Phase 4.9.

---

## Important Code & SQL Enforcement Layers

- **Database CHECKs & Triggers (`matching/migrations/0003_guard_embedding_integrity.py`):** Reject empty `{}`, 2-D `{{...}}`, non-1-based `[2:513]` PG arrays, `NULL` array elements, `NaN`/`Infinity`/`-Infinity`, wrong `dimensions` vs `model_version`, all-zero vectors, recipe `UPDATE`s, and `DELETE` under active `DisputeHold`.
- **Service Validation (`matching/embeddings.py`):** Checks IEEE-754 FP32 rounding, exact dimension count, finiteness, and strict L2 unit norm (`| ||v||_2 - 1.0 | <= 1e-5`) using Python stdlib (`math`, `struct`) so core `.venv` runs without NumPy/PyTorch.

---

## 20 Interview Questions & Practical Answers

**1. Why use PostgreSQL `ArrayField(FloatField)` before adopting `pgvector`?**
For 30–300 items, loading `300 x 512` vectors takes `< 2 MiB` and exact NumPy dot products take under a millisecond. Native `ArrayField` avoids extra PostgreSQL extensions, keeps backups/migrations portable, and postpones infrastructure complexity until measured scale proves it necessary.

**2. Why convert PostgreSQL `FloatField` arrays (`double precision`, 8 bytes) back to `float32` (`4 bytes`) for scoring?**
OpenCLIP runs inference in `float32`. PostgreSQL `float8[]` stores 64-bit IEEE floats; unpacking into contiguous `np.float32` halves scoring RAM bandwidth and preserves exact numerical parity with Phase 4.9 query embeddings.

**3. Why implement `EmbeddingModelVersion` before `ItemEmbedding` in migrations?**
`ItemEmbedding` holds a `PROTECT` foreign key to `EmbeddingModelVersion`. Creating `EmbeddingModelVersion` first establishes referential integrity cleanly from migration `0001` forward.

**4. What is the difference between `EmbeddingModelVersion.artifact_digest` and the weight file's SHA-256?**
`model.safetensors` SHA-256 identifies only neural weights. `artifact_digest` hashes the complete canonical recipe JSON (`tokenizer.json` hash, `preprocessor_config.json` hash, normalization mean/std, dimensions, code versions), so any tokenizer or preprocessing change produces a distinct immutable version.

**5. Why override `save()` on `EmbeddingModelVersion` AND add a PostgreSQL `BEFORE UPDATE` trigger?**
ORM `.save()` checks are bypassed by `.objects.filter(...).update()` and raw SQL. Combining ORM rejection with a PostgreSQL trigger enforces true append-only immutability even against accidental bulk updates.

**6. Why does `matching_itemembedding` use `array_ndims(vector) IS NOT DISTINCT FROM 1` in SQL CHECK instead of `array_ndims(vector) = 1`?**
In PostgreSQL, `array_ndims('{}'::float8[])` returns `NULL`! Because SQL `CHECK (NULL)` evaluates as *passing*, `= 1` would accidentally permit empty `{}` arrays unless checked with `IS NOT DISTINCT FROM 1` and `array_length(vector, 1) IS NOT NULL`.

**7. Why does PostgreSQL check finiteness and non-zero norms in SQL while leaving `| ||v||_2 - 1.0 | <= 1e-5` in the service?**
`CHECK` constraints (`NaN`/`Infinity`, `NULL` elements, 1-D shape) and a lightweight `BEFORE INSERT OR UPDATE` trigger (matching `dimensions` and nonzero values) prevent garbage rows on raw SQL writes without computing floating-point square-root tolerances inside PL/pgSQL triggers across every element, which is cleaner in transactional service code.

**8. Why separate snapshot locking, CPU inference, and commit locking into three steps?**
Running `157 ms` CPU inference inside a database transaction would hold `FOR NO KEY UPDATE` row locks on `Organization`, `FoundItem`, and `ItemImage`, blocking concurrent staff claims, revocations, or publications.

**9. How do you stop a slow stale worker from overwriting a newer worker's `ready` embedding?**
Step 1 increments `attempts` (`snapshot_attempts`). Step 3 locks `ItemEmbedding` and requires `status == 'pending' AND attempts == job.snapshot_attempts`. If a second worker recovered the job and committed first, the stale worker sees mismatched state and aborts (`stale_superseded`).

**10. What happens if staff revoke or unpublish a photo while Step 2 inference is mid-flight?**
Step 3 re-queries `public_images()`, `publication_review.revision`, `image.preview_token`, and derivative `input_digest` before saving `ready`. Any change causes it to write `status='stale'` with `vector=NULL` instead of publishing a stale vector.

**11. Why must `get_valid_ready_embeddings()` still join `public_images()` when `status='ready'` already exists?**
A `ready` row only records that the vector *was* valid at generation time. If an organization later turns off `public_catalog_enabled`, an item is reserved by an approved claim, or staff request deletion, joining `public_images()` excludes it immediately at query time without waiting for background reconciliation.

**12. Why not rely on Django `post_save` / `post_delete` signals for embedding invalidation?**
Signals miss `.update()` bulk queries, direct SQL changes, crashes, and transaction rollbacks if not carefully wrapped, and can stall request transactions. Query-time `public_images()` scoping + `reconcile_embeddings()` reconciliation stays safe even if every signal is skipped.

**13. How do `on_delete=models.PROTECT` and `DisputeHold` work together during retention?**
`PROTECT` prevents accidental `image.delete()` calls from silently wiping derived vectors. When `operations.retention` stages an expired image, `purge_requested_image()` acquires parent locks, confirms `item_held()` / `report_held()` is `False`, and explicitly deletes `ItemEmbedding` rows before removing `ItemImage` and storage files—while a PostgreSQL `BEFORE DELETE` trigger independently blocks direct SQL deletion during any active `DisputeHold`.

**14. How do you handle failed or crashed workers without infinite retry loops?**
Every failure sets `status='failed'`, records a short allowlisted `failure_code` (never raw exception paths), increments `attempts`, and sets exponential `retry_after` (`60s -> 300s -> 900s -> 3600s`, capped at `5` attempts). Crashed `pending` jobs exceeding `15 minutes` are transitioned by `reconcile_embeddings()` to `failed (interrupted_pending)`.

**15. Why exclude `FoundItem` and `Organization` foreign keys from `ItemEmbedding`?**
`ItemImage` already owns the authoritative link to `FoundItem` (and thus `Organization`). Avoiding duplicate foreign keys eliminates denormalization bugs when items transfer custody or transition states.

**16. How does `--dry-run` differ from normal execution in `refresh_embeddings`?**
`--dry-run` reads current eligible images and existing SHA-256 digests without registering recipes, acquiring write locks, creating `pending` rows, or running CPU model loads.

**17. How can `.venv-ai` run `manage.py refresh_embeddings` without bloating Django's `.venv` with PyTorch?**
Core `.venv` stays `105 MiB` with zero ML packages for web workers and tests, while `.venv-ai` includes lightweight pinned `Django` and `psycopg[binary]` wheels alongside CPU PyTorch so one codebase and one model cache handle CLI inference cleanly.

**18. Why can't users choose between multiple `EmbeddingModelVersion` recipes through an API parameter?**
Incompatible embedding spaces cannot be compared meaningfully, and uncalibrated recipes lack threshold tuning. Model selection belongs exclusively to trusted server configuration and calibrated Phases 4.14–4.15.

**19. What prevents `embedding` generation from persisting private owner photos from `LostReport`?**
`select_eligible_images()` and `prepare_pending_embedding()` filter strictly through `public_images()`, which requires `visibility='public'`, `found_item__in=public_found_items()`, and non-empty `public_derivative`—excluding `lost_report` photos by definition.

**20. What database metric would tell you in Phase 4.17 when PostgreSQL arrays should be migrated to `pgvector`?**
Rising exact scan read latency (`> 50–100 ms` per query) or relation memory pressure as active gallery rows grow from hundreds into tens of thousands of vectors—measured before adding index complexity.
