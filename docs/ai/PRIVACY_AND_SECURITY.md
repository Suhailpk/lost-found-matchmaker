# Privacy and security design

Approved Phase 3 controls remain authoritative for all business records. Matching consumes public-safe projections and owner-authorized queries only. The proposed service is read-only relative to the claims, handover, custody and publication state machines.

## Data boundaries

| Input | Permitted use |
| --- | --- |
| Current published review, public category, approved sanitized derivative | Candidate feature extraction, ranking and public field projection |
| Eligible custody location and optional discovery date | Internal filtering only, return existing approximate label and allowed fields |
| Owner's open lost report, owner image and ad hoc query | Authorized search within one request. Never index as public inventory. |
| Raw intake description, private clues, original found photos, evidence, finder details, internal notes and verification | Excluded from all candidate models, search indexes, logs, artifacts and response |
| Inventory embeddings and keyword corpus | Internal trusted worker data derived from approved input, excluded from public API, guarded by current eligibility and retention |
| Query embeddings, transformed query text and image | Ephemeral private inputs, deleted/discarded after processing |

Sensitive listings with photo exceptions may qualify for text-only search. Use no fabricated image or substitute original. Never run face recognition, biometric identification, emotion detection, person matching or identity inference. Restrict images to staged object photos and human-reviewed approved derivatives for this project. A model suggestion carries no claim authorization.

## Temporary image workflow

```mermaid
flowchart TD
    A["Active account, session and CSRF"] --> B["Check quota and multipart size"]
    B --> C["Private temporary file or bounded memory"]
    C --> D["Validate format and decoded dimensions"]
    D --> E["EXIF orient, RGB and remove metadata"]
    E --> F["Create request-only query embedding"]
    F --> G["Score current eligible candidates"]
    G --> H["Cleanup in finally and return safe response"]
    D -->|Invalid| I["Cleanup and generic validation error"]
    E -->|Error| I
    F -->|Error| I
    C -->|Process interrupted| J["Startup and scheduled recovery sweep"]
```

1. Require an active authenticated account and DRF session/CSRF before processing. For saved loss reports use `own_lost_reports(actor)`, open state, current ownership and owner image access. Verify authorization again if changed during inference.
2. Use POST only with explicit content type and mode allowlist. One query file. Reuse existing [bounded image validation](../../backend/inventory/image_content.py) limits of 8 MiB file, JPEG/PNG, single frame, at most 12 million decoded pixels and 6,000 px on either edge. Enforce actual received bytes at upload and proxy, do not trust browser MIME, file extension, announced length or file headers alone. Configure multipart parser temporary spool outside public media and static roots. Reject decompression bombs, corrupt files, archives, SVG, animated files or remote URLs. Check decoder output before processing.
3. Apply EXIF orientation, convert/flatten safely to RGB, copy into fresh pixel buffer without metadata (GPS, comments or original name), then use pinned model-specific size, normalization and crop. Preserve useful visual context based on experiments. The existing `sanitized_preview` path provides a tested privacy pattern. Do not create a persistent ItemImage record for an ad hoc query.
4. Use generated random file names and a dedicated restricted directory with mode 0700, file mode 0600, no shared web serving, no symlink following or untrusted paths. Prefer bounded memory when possible, stream and close handles deterministically. Remove parser spool and all temporary preprocessing files using request context/finally on success, validation failure, timeout, inference error and client abort. Dispose query vectors and transformed text from runtime caches. Python object disposal is not a guarantee of physical RAM or swap erasure; harden operating-system access for production.
5. Use a narrowly scoped sweeper for interrupted uploads under the dedicated directory. Record nonpersonal lease/creation timestamp, skip active leases, delete orphan files after a configured expiry, sweep at service startup and later approved schedule. Proposed maximum abandoned temporary TTL 30 minutes with request deadline shorter than TTL, confirm operational values in 4.15. Test crash simulation/cleanup after lease expiry, including races. Any hold-based exception to temporary input disposal would require separately authorized policy and storage; transient search files are not ownership evidence. Existing permanent owner photos retain their existing hold/retention behavior.

## Abuse and failure controls

Proposed starting budget for prototype testing is one in-flight heavy inference job across the service, bounded input length 512 characters, no more than one image per request, per-account and global/IP limits with bounded request and processing time. Propose experimenting with 5 searches per minute per account and queue depth 2 under actual laptop load. Values are provisional. Validate and rate-limit before file decode or model load. Reject overflow with 429 and a generic retry message, never queue unlimited bytes. Rate-limit implementation must work across deployment workers before real use; local one-process control is adequate for experiments. No Redis/Celery unless a later measured requirement exists. Use clear 400, 403, 429 and 503 responses for invalid, unauthorized, throttled and unavailable operations. Do not silently downgrade or turn a failure into no-match.

Keep model artifacts pinned, checksum verified and permission controlled. Prefer approved safe tensor formats, avoid arbitrary remote code and untrusted pickle, offline inference, dependency and license review. Disable downloads at request time and outbound query transfer. Optional Colab may receive approved staged data only after explicit approval. Never transmit originals, evidence, user query text/media, production database contents or credentials to external services.

## Logs, caching and retention

Record only coarse aggregate duration, mode, outcome/error code, model version, candidate counts in controlled internal telemetry and resource use. Avoid plaintext query data, original names, IDs tied to requests unnecessarily, raw exceptions with paths, vectors, file paths or unrestricted request bodies. No query/result-level persistent history in V1. Apply no-store responses and current eligibility checks, including revision-bound preview URLs; stale previously downloaded bytes cannot be recalled. Use existing scoped audit services for business actions only, no automatic match events that store queries.

Treat withdrawn-candidate features as restricted derived data, enforce deletion with hold checks and retry handling. [Embedding design](EMBEDDING_DESIGN.md) · [KI-013](../KNOWN_ISSUES.md). Current local prototype retention dry-run protections stay enabled. Production roles, TLS, upload proxy limits, backup and durable storage decisions remain open. Test that unauthorized identifiers, expired leases, token changes, hold status and model errors never reveal private or stale inventory.

> **Phase 4.9 Implementation Note:** [image_preprocessing.py](../../backend/matching/image_preprocessing.py) and [encoders.py](../../backend/matching/encoders.py) enforce `8 MiB`, JPEG/PNG, single-frame, `<= 12M` px, `<= 6000 px`, decompression-bomb protection, symlink/path-traversal blocks, white-canvas alpha flattening, metadata-free RGB buffers, and `ephemeral_query_image_file()` `0o700`/`0o600` cleanup on both validation and inference failures. See [Phase 4.9 report](PHASE_4_9_IMAGE_PREPROCESSING_AND_EMBEDDINGS.md).

> **Phase 4.10 Database & Retention Note:** `ItemEmbedding` persists vectors **only** for `public_images()` found-item `preview` derivatives (`lost_report` owner photos remain excluded and never stored as vectors), strips paths from `artifact_manifest`, stores only allowlisted `failure_code` strings, enforces `DisputeHold` `BEFORE DELETE` guards at PostgreSQL trigger level (`23514`), and removes embeddings cleanly inside hold-checked `purge_requested_image()` transactions. See [Phase 4.10 report](PHASE_4_10_EMBEDDING_DATABASE_INTEGRATION.md).

> **Phase 4.11 Retrieval Privacy & Freshness Note:** `search_text_to_image()` selects authorized candidates via `select_candidates()` before loading models or embeddings, verifies live derivative SHA-256 checksums (`get_fresh_ready_embeddings()`), revalidates `revalidate_candidates()` and winning-source SHA-256s after CPU encoding, exposes no file paths/vectors/originals, and writes zero query text or embeddings to PostgreSQL or `AuditLog`. See [Phase 4.11 report](PHASE_4_11_TEXT_TO_IMAGE_MATCHING.md).

> **Phase 4.12 Image-Query Lifecycle Note:** `search_image_to_image()` accepts only bounded `bytes | BinaryIO` (rejecting filesystem paths), enforces mandatory `verify_checksums=True` and per-contributing-photo revalidation, strips EXIF/GPS and flattens alpha into ephemeral RGB buffers inside isolated `0o700`/`0o600` directories removed in `try/finally` across all error paths, and never persists query uploads or vectors. See [Phase 4.12 report](PHASE_4_12_IMAGE_TO_IMAGE_MATCHING.md).

> **Phase 4.13 Hybrid & Hardened Cleanup Note:** [hybrid.py](../../backend/matching/hybrid.py) preserves strict authorization/checksum boundaries, separates uncalibrated public suggestions (`HybridPublicSuggestion`) from internal score diagnostics, and reuses Phase 4.12 hardening in [image_preprocessing.py](../../backend/matching/image_preprocessing.py): `validate_temp_root()` rejects symlinks/traversals/world-writable roots, every query creates a dedicated `0o700`/`0o600` temp subdirectory without altering shared root permissions, cleanup failures log privacy-safe error codes without raw paths, and `reconcile_stale_query_temp_dirs()` cleans orphaned temp dirs past lease TTL (`1800s`). See [Phase 4.13 report](PHASE_4_13_HYBRID_COMBINED_MATCHING.md).
>
> **Phase 4.15 API Security & Upload Spool Note:** Implemented authenticated CSRF-enforced search at `POST /api/v1/matching/search/` ([matching/api.py](../../backend/matching/api.py)) guarded by `MatchingUploadSecurityMiddleware` **ahead of `CsrfViewMiddleware`** in [settings.py](../../backend/config/settings.py) so multipart uploads stream strictly through `BoundedPrivateUploadHandler` (`<= 8 MiB`, `<= 8.25 MiB` total, `<= 1` `query_image`, private `backend/private/matching-tmp/lf_query_dir_*` `0o700`/`0o600` spool) before `request.POST` can ever spill to `/tmp`. Enforces fail-closed provisional & single-process safeguards in `DEBUG=0` (`MATCHING_ALLOW_PROVISIONAL_POLICY`, `MATCHING_ALLOW_SINGLE_PROCESS_LIMITS`), `5/min/account` & `20/min/IP` sliding-window limits before decoding/ML load (`MATCHING_TRUSTED_PROXY_COUNT=0`), `1`-slot immediate capacity rejection (`429`), `Cache-Control: no-store`, zero query persistence/logging, and safe orphan recovery via `manage.py cleanup_matching_temp_files`. Operational prototype defaults (`512` chars, `5/min`, `20/min/IP`, `30s` deadline, `1800s` TTL) were approved for the local pilot by TD-038. See [Matching API Contract](MATCHING_API_CONTRACT.md).
>
> **Phase 4.17 Optimization Security Note:** All performance improvements preserve authorization and data-lifecycle guarantees: `KeywordIndex` caching never stores raw queries and keys strictly on `corpus_fingerprint(snapshot)` computed *after* live `select_candidates()` scope filtering; `hashlib.file_digest` verifies live derivative bytes at both Step 6 and Step 8 to defeat same-size disk tampering; single-pass RGB forwarding still spools and cleans `0o700`/`0o600` temporary files inside `finally` blocks (`0` leftovers); and optional `MATCHING_PREWARM_ON_STARTUP` defaults to `0`. See [Phase 4.17 report](PHASE_4_17_PERFORMANCE_OPTIMIZATION.md).

## Phase 4.18 review

Phase 4.18 added local POSIX directory flock leases to protect active multipart and inference spool directories from age-based cleanup; stale unlocked orphans can be removed after the approved TTL. The 30s deadline now also discards late successful inference results, without force-stopping native computation. TD-038 approves the pilot values; the local launcher rejects DEBUG=0 and deployment gates remain closed by default. See [final review](PHASE_4_18_FINAL_AI_READINESS_REVIEW.md).
